"""Fitted models within one retained Run, linked only by verified graph evidence.

Nothing here fits, applies or ranks a model. A model is identified by the
artifact ID its own training step retained. Names, labels and list positions
never establish a link.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Literal

from pydantic import Field, JsonValue

from spectra_sherpa.app.schemas.execution_runs import RunListItem
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.inspection_science import MAX_FILE_READ_BYTES, ClosedModel, ResultModel, Text

MAX_RUN_MODELS = 32
# The Run page receives every model of any realistic Run. Its response has a separate size limit.
MAX_PAGE_MODELS = 256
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


class RunModels:
    """One request's verified view. Never cache it across requests.

    Every model the Run produced can be requested by its ID. Only a listing is
    bounded, so a large Run costs no more to ask about than a small one.
    """

    def __init__(self, run):
        from spectra_sherpa.app.services.retained_regression_comparison import _BoundedOutputReader
        from spectra_sherpa.app.services.saved_model_overview import verified_run_definition

        self.exact = _BoundedOutputReader(run, RunEvidence.model_validate(run.evidence_completeness or {}))
        self._budget = self.exact.budget
        self._recorded = run.params_snapshot if isinstance(run.params_snapshot, dict) else {}
        self._steps: dict[str, Any] | None = None
        self.produced: list[str] = list(dict.fromkeys(run.produced_artifact_uids or []))
        self.graph, self.types = None, {}
        try:
            graph = verified_run_definition(self.exact("__workflow__", "definition"), run.integrity_hash)
            types = {node["node_id"]: node["node_type"] for node in graph["nodes"]} if graph else {}
            if graph and len(types) == len(graph["nodes"]):
                self.graph, self.types = graph, types
        except (ValueError, OSError, TypeError, KeyError):
            pass
        self.trained: dict[str, list[str]] = {}
        for node in self.types:
            if "model_id" not in self.exact.evidence.outputs.get(node, {}):
                continue
            try:
                uid = self.exact(node, "model_id")
            except (ValueError, OSError, TypeError):
                continue
            if isinstance(uid, str):
                self.trained.setdefault(uid, []).append(node)

    def node(self, model_id: str) -> str | None:
        nodes = self.trained.get(model_id, [])
        return nodes[0] if len(nodes) == 1 else None

    def describe(self, model_id: str) -> RunModel:
        from spectra_sherpa.app.services.inspection_settings import project_steps

        node = self.node(model_id)
        if node is None or self.graph is None:
            return RunModel(
                model_id=model_id,
                node_id=None,
                label=None,
                method=None,
                settings={},
                preparation=[],
                evaluations=[],
                evaluation_state="unavailable",
            )
        if self._steps is None:
            steps = project_steps(self.graph["nodes"], self.graph["edges"], self._recorded, [])
            self._steps = {step["node_id"]: step for step in steps}
        # Each proof has its own allowance. Outputs already read are not charged again.
        self.exact.budget = self._budget
        evaluations, state = _evaluations(self.graph, self.types, node, self.exact)
        step = self._steps[node]
        return RunModel(
            model_id=model_id,
            node_id=node,
            label=step["label"],
            method=self.types[node],
            settings=step["settings"],
            preparation=[
                ModelStep(
                    node_id=key,
                    node_type=self.types[key],
                    label=(
                        ("Before split · " + (self._steps[key]["label"] or self.types[key]))
                        if before
                        else self._steps[key]["label"]
                    ),
                    settings=self._steps[key]["settings"],
                )
                for key, before in _preparation(self.graph, self.types, node)
            ],
            evaluations=evaluations,
            evaluation_state=state,
        )

    def require(self, model_id: str) -> RunModel:
        from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

        # A model of another Run, project or scientist is indistinguishable from none.
        if model_id not in self.produced:
            raise InspectionRefused("object_unavailable")
        model = self.describe(model_id)
        if model.node_id is None:
            raise InspectionRefused("model_origin_unavailable")
        return model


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
    """Follow the fitted feature path only, never the response or test branch."""
    incoming, seen, found = _inputs(graph), set(), []
    from .pls_review_evidence import SHARED_SCALE

    current, before, output = fit, False, None
    while current not in seen:
        seen.add(current)
        ports = (
            ("reference",)
            if types.get(current) == SHARED_SCALE and output == "reference_scaled"
            else (None, "default", "X")
        )
        edges = [(src, key) for src, key, port in incoming.get(current, []) if port in ports]
        if len(edges) != 1:
            break
        current, output = edges[0]
        kind = types.get(current, "data.")
        if kind == "data.train_test_split" and output == "X_train" and not before:
            before = True
        elif kind == "data.filter_samples" and current not in seen:
            # Follow the feature input across row selection, never the mask.
            found.append((current, before))
        elif kind.startswith("data.") or current in seen:
            break
        else:
            found.append((current, before))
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


@contextmanager
def run_models(run) -> Iterator[RunModels]:
    """Caller has admitted this Run. Every read counts against one retained budget."""
    from spectra_sherpa.app.services.run_output_retention import retained_read_budget

    with retained_read_budget(MAX_FILE_READ_BYTES):
        yield RunModels(run)


def _listing(run, limit: int, model_id: str | None = None) -> tuple[list[RunModel], int]:
    with run_models(run) as found:
        chosen = [model_id] if model_id is not None else found.produced[:limit]
        if model_id is not None:
            found.require(model_id)
        return [found.describe(uid) for uid in chosen], len(found.produced)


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
        return [model.model_dump(mode="json") for model in _listing(run, MAX_PAGE_MODELS)[0]]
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
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused
    from spectra_sherpa.app.services.inspection_runs import _navigation, authorize_run_reader

    async with sessions() as session:
        user = await authorize_run_reader(session, identity, arguments)
        facts = await _navigation(session, user, identity.project_id, arguments)
        try:
            run, digest = await model_snapshot(session, identity, arguments.run_id)
        except (ValueError, TypeError, UnicodeError):
            run = digest = None
    models = None
    if run is not None:
        try:
            models, total = await asyncio.to_thread(_listing, run, MAX_RUN_MODELS, arguments.model_id)
        except InspectionRefused:
            raise
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            digest = None
    if models is None:
        if arguments.model_id is not None:
            raise InspectionRefused("model_origin_unavailable")
        # Navigation facts never depended on this evidence, so keep answering them.
        return RunDetail(
            **facts,
            evidence_identity=None,
            model_count=len(facts["produced_artifact_uids"] or []),
            models=[],
            model_notes=["The saved evidence behind this Run's models could not be read. No model was inferred."],
        ).model_dump(mode="json")
    notes = list(MODEL_NOTES)
    if arguments.model_id is None and total > len(models):
        notes.append(
            f"This Run produced {total} models. The first {len(models)} are described here. "
            "produced_artifact_uids names them all. Pass one ID as model_id to get_run or get_results. "
            "To compare two, call compare_runs with run_ids=[this run] and model_ids=[left ID, right ID]."
        )
    return RunDetail(**facts, evidence_identity=digest, model_count=total, models=models, model_notes=notes).model_dump(
        mode="json"
    )


async def authorize_run_detail(session, identity, arguments, result=None):
    """Recheck the navigation facts and the evidence behind the model links."""
    from spectra_sherpa.app.services.inspection_runs import authorize_run_reader

    facts = None if result is None else {name: result[name] for name in RunListItem.model_fields}
    user = await authorize_run_reader(session, identity, arguments, facts)
    if result is not None and result["evidence_identity"] is not None:
        await model_snapshot(session, identity, arguments.run_id, result["evidence_identity"])
    return user
