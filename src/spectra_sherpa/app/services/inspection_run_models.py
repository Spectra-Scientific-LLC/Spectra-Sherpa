"""Fitted models within one retained Run, linked only by verified graph evidence.

Nothing here fits, applies or ranks a model. A model is identified by the
artifact ID its own training step retained. Names, labels and list positions
never establish a link.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Literal

from pydantic import Field, JsonValue

from spectra_sherpa.app.schemas.execution_runs import RunListItem
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.inspection_science import MAX_FILE_READ_BYTES, ClosedModel, ResultModel, Text

MAX_RUN_MODELS = 32
REGRESSION_MODELS = frozenset({"model.fitted_pls", "model.fitted_pcr"})
_REGRESSION_EVALUATOR = "diagnostics.labeled_regression_evaluator"
_CLASSIFICATION_EVALUATOR = "diagnostics.classification_evaluator"


class ModelStep(ClosedModel):
    node_id: Text
    node_type: Text
    label: Text | None
    settings: dict[str, JsonValue]


class ModelEvaluation(ClosedModel):
    node_id: Text
    role: Literal["calibration", "held_out_test"]


class RunModel(ClosedModel):
    # Earlier releases could retain other identifier formats. Report them as recorded.
    model_id: Text
    # Null when the Run lists the artifact but its training step cannot be verified.
    node_id: Text | None
    label: Text | None
    method: Text | None
    settings: dict[str, JsonValue]
    # Steps between the data or split and this fit, in execution order.
    preparation: list[ModelStep] = Field(max_length=64)
    evaluations: list[ModelEvaluation] = Field(max_length=32)
    evaluation_state: Literal["linked", "not_evaluated", "unverified", "unsupported", "unavailable"]


class RunDetail(RunListItem):
    """Navigation facts plus the models this Run fitted."""

    evidence_identity: str | None = Field(description="Null when the saved model evidence could not be read.")
    model_count: int
    models: list[RunModel] = Field(max_length=MAX_RUN_MODELS)
    model_notes: list[str]


MODEL_NOTES = [
    "Each model is linked by the artifact ID its own training step retained. Names and labels can repeat.",
    "linked means the saved graph proves that the evaluation scored this fit on the held-out split. "
    "unverified means an evaluation cites this fit but the saved evidence cannot prove the link.",
    "unavailable means the saved Run cannot show which step trained the model.",
    "Pass model_id to get_results for one model. Pass two model_ids to compare_runs to compare fits in this Run.",
]


@dataclass
class RunModels:
    """One request's verified view. Never cache it across requests."""

    graph: dict[str, Any] | None
    exact: Any
    models: list[RunModel] = field(default_factory=list)
    total: int = 0

    def require(self, model_id: str) -> RunModel:
        from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

        found = [model for model in self.models if model.model_id == model_id]
        # A model of another Run, project or scientist is indistinguishable from none.
        if len(found) != 1:
            raise InspectionRefused("object_unavailable")
        if found[0].node_id is None:
            raise InspectionRefused("model_origin_unavailable")
        return found[0]


def reference(model: RunModel) -> ResultModel:
    return ResultModel(**{name: getattr(model, name) for name in ResultModel.model_fields})


def _inputs(graph):
    incoming: dict[str, list[tuple[str, str | None, str | None]]] = {}
    for edge in graph["edges"]:
        incoming.setdefault(edge.get("to_node_id"), []).append(
            (edge.get("from_node_id"), edge.get("from_output"), edge.get("to_input"))
        )
    return incoming


def _applied_evaluators(graph, types, fit):
    """Evaluators that score a prediction made with this fit, before any proof."""
    incoming = _inputs(graph)
    predictors = {
        node for node, sources in incoming.items() if any(s == (fit, "fitted_state", "fitted_state") for s in sources)
    }
    return {
        node
        for node, sources in incoming.items()
        if types.get(node) in {_REGRESSION_EVALUATOR, _CLASSIFICATION_EVALUATOR}
        and any(source in predictors and port == "default" for source, _, port in sources)
    }


def _preparation(graph, types, fit):
    """Transforms upstream of the fit, stopping at a split or a data step."""
    incoming, found, pending = _inputs(graph), [], [fit]
    while pending:
        for source, _, port in incoming.get(pending.pop(), []):
            if port == "default" and source not in found and not str(types.get(source, "data.")).startswith("data."):
                found.append(source)
                pending.append(source)
    return found[::-1]


def _evaluations(graph, types, node, exact):
    from spectra_sherpa.app.services.saved_model_overview import (
        heldout_evaluator_nodes,
        heldout_regression_evaluator_nodes,
    )

    kind = types[node]
    if kind in REGRESSION_MODELS:
        proven = heldout_regression_evaluator_nodes(graph, node, exact)
    elif kind == "classification.plsda":
        proven = heldout_evaluator_nodes(graph, node)
    else:
        return [], "unsupported"
    rows = [ModelEvaluation(node_id=evaluator, role="held_out_test") for evaluator in proven]
    if "calibration_comparison" in exact.evidence.outputs.get(node, {}):
        rows.insert(0, ModelEvaluation(node_id=node, role="calibration"))
    applied = _applied_evaluators(graph, types, node)
    if applied - set(proven):
        # Report the gap. Never drop an evaluator that cites this fit in silence.
        return rows, "unverified"
    return rows, "linked" if proven else "not_evaluated"


def read_run_models(run) -> RunModels:
    """Caller holds a retained read budget and has admitted this Run."""
    from spectra_sherpa.app.services.inspection_settings import project_steps
    from spectra_sherpa.app.services.retained_regression_comparison import _BoundedOutputReader
    from spectra_sherpa.app.services.saved_model_overview import verified_run_definition

    exact = _BoundedOutputReader(run, RunEvidence.model_validate(run.evidence_completeness or {}))
    produced = list(dict.fromkeys(run.produced_artifact_uids or []))
    try:
        graph = verified_run_definition(exact("__workflow__", "definition"), run.integrity_hash)
        types = {node["node_id"]: node["node_type"] for node in graph["nodes"]} if graph else {}
        if graph and len(types) != len(graph["nodes"]):
            graph = None
    except (ValueError, OSError, TypeError, KeyError):
        graph = None
    if graph is None:
        types = {}
    trained: dict[str, list[str]] = {}
    for node in types:
        if "model_id" not in exact.evidence.outputs.get(node, {}):
            continue
        try:
            uid = exact(node, "model_id")
        except (ValueError, OSError, TypeError):
            continue
        if isinstance(uid, str):
            trained.setdefault(uid, []).append(node)
    recorded = run.params_snapshot if isinstance(run.params_snapshot, dict) else {}
    steps = {}
    if graph:
        steps = {step["node_id"]: step for step in project_steps(graph["nodes"], graph["edges"], recorded, [])}
    result = RunModels(graph, exact, total=len(produced))
    for uid in produced[:MAX_RUN_MODELS]:
        nodes = trained.get(uid, [])
        if len(nodes) != 1:
            result.models.append(
                RunModel(
                    model_id=uid,
                    node_id=None,
                    label=None,
                    method=None,
                    settings={},
                    preparation=[],
                    evaluations=[],
                    evaluation_state="unavailable",
                )
            )
            continue
        (node,) = nodes
        evaluations, state = _evaluations(graph, types, node, exact)
        step = steps[node]
        result.models.append(
            RunModel(
                model_id=uid,
                node_id=node,
                label=step["label"],
                method=types[node],
                settings=step["settings"],
                preparation=[
                    ModelStep(
                        node_id=key, node_type=types[key], label=steps[key]["label"], settings=steps[key]["settings"]
                    )
                    for key in _preparation(graph, types, node)
                ],
                evaluations=evaluations,
                evaluation_state=state,
            )
        )
    return result


def budgeted_run_models(run) -> RunModels:
    from spectra_sherpa.app.services.run_output_retention import retained_read_budget

    with retained_read_budget(MAX_FILE_READ_BYTES):
        return read_run_models(run)


def workbench_run_models(user_id, integrity_hash, evidence, params, produced) -> list[dict[str, Any]]:
    """The same links for the Run page. An unreadable record lists no models."""
    run = SimpleNamespace(
        user_id=user_id,
        integrity_hash=integrity_hash,
        evidence_completeness=evidence,
        params_snapshot=params,
        produced_artifact_uids=produced,
    )
    try:
        return [model.model_dump(mode="json") for model in budgeted_run_models(run).models]
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        return []


async def model_snapshot(session, identity, run_id, previous=None):
    """The scientific snapshot plus the Run's own list of produced artifacts.

    The list is read beside the snapshot. Adding it to the snapshot would change
    every recorded evidence identity.
    """
    from sqlalchemy import String, cast, func, select

    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.services.inspection_science import MAX_FIELD_CHARS, _snapshot

    run, digest = await _snapshot(session, identity, run_id)
    if previous is not None and previous != digest:
        from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

        raise InspectionRefused("retained_evidence_changed")
    text = await session.scalar(
        select(func.substr(cast(ExecutionRun.produced_artifact_uids, String), 1, MAX_FIELD_CHARS + 1)).where(
            ExecutionRun.id == run_id,
            ExecutionRun.user_id == identity.actor_id,
            ExecutionRun.project_id == identity.project_id,
        )
    )
    if text is not None and len(text) > MAX_FIELD_CHARS:
        raise ValueError("Retained metadata exceeds inspection budget")
    run.produced_artifact_uids = json.loads(text) if text else []
    return run, digest


async def read_run_detail(sessions, identity, arguments):
    from spectra_sherpa.app.services.inspection_runs import _navigation, authorize_run_reader

    async with sessions() as session:
        user = await authorize_run_reader(session, identity, arguments)
        facts = await _navigation(session, user, identity.project_id, arguments)
        try:
            run, digest = await model_snapshot(session, identity, arguments.run_id)
        except (ValueError, TypeError, UnicodeError):
            run = digest = None
    found = None
    if run is not None:
        try:
            found = await asyncio.to_thread(budgeted_run_models, run)
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            digest = None
    if found is None:
        # Navigation facts never depended on this evidence, so keep answering them.
        return RunDetail(
            **facts,
            evidence_identity=None,
            model_count=len(facts["produced_artifact_uids"] or []),
            models=[],
            model_notes=["The saved evidence behind this Run's models could not be read. No model was inferred."],
        ).model_dump(mode="json")
    notes = list(MODEL_NOTES)
    if found.total > len(found.models):
        notes.append(f"This Run produced {found.total} models. Only the first {MAX_RUN_MODELS} are listed.")
    return RunDetail(
        **facts, evidence_identity=digest, model_count=found.total, models=found.models, model_notes=notes
    ).model_dump(mode="json")


async def authorize_run_detail(session, identity, arguments, result=None):
    """Recheck the navigation facts and the evidence behind the model links."""
    from spectra_sherpa.app.services.inspection_runs import authorize_run_reader

    facts = None if result is None else {name: result[name] for name in RunListItem.model_fields}
    user = await authorize_run_reader(session, identity, arguments, facts)
    if result is not None and result["evidence_identity"] is not None:
        await model_snapshot(session, identity, arguments.run_id, result["evidence_identity"])
    return user
