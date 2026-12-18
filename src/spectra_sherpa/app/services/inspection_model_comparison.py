"""Compare exact saved fits without assigning other outputs from the same run."""

import asyncio
from typing import Literal

from pydantic import Field, model_validator

from spectra_sherpa.app.contracts.comparison_evidence import ResolvedComparisonEvidence
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.inspection_comparison import ComparisonSection
from spectra_sherpa.app.services.inspection_models import ModelArguments, ModelDetail, read_models
from spectra_sherpa.app.services.inspection_navigation import ArtifactUid, NodeId
from spectra_sherpa.app.services.inspection_science import (
    MAX_FILE_READ_BYTES,
    ClosedModel,
    ScientificArguments,
    authorize_scientific_reader,
)
from spectra_sherpa.app.services.retained_regression_comparison import (
    _BoundedOutputReader,
    retained_regression_evidence,
)
from spectra_sherpa.app.services.run_output_retention import retained_read_budget
from spectra_sherpa.app.services.saved_model_overview import heldout_regression_evaluator_nodes, verified_run_definition
from spectra_sherpa.app.services.scientific_comparison import compare_evidence, run_evidence_reference
from spectra_sherpa.sdk.validate import REGRESSION_METRIC_FIELDS


class ModelComparisonArguments(ClosedModel):
    artifact_uids: list[ArtifactUid] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def distinct(self):
        if self.artifact_uids[0] == self.artifact_uids[1]:
            raise ValueError("Select two distinct saved models")
        return self


class ComparedModel(ClosedModel):
    model: ModelDetail
    evidence_identity: str
    evaluator_node_id: NodeId | None


class ModelSection(ComparisonSection):
    reason: Literal["matched", "missing_or_ambiguous_output", "incomplete_evidence", "population_or_response_mismatch"]


class ModelComparison(ClosedModel):
    models: list[ComparedModel] = Field(min_length=2, max_length=2)
    sections: list[ModelSection] = Field(max_length=2)
    limitations: list[str]


async def authorize_model_comparison(session, identity, arguments, result=None):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not {"metadata", "metrics", "statistics"} <= identity.disclosures:
        raise InspectionRefused("disclosure_denied")
    snapshots = []
    for i, uid in enumerate(arguments.artifact_uids):
        model = await read_models(session, identity, ModelArguments(artifact_uid=uid))
        previous = result["models"][i] if result is not None else None
        if previous is not None and previous["model"] != model:
            raise InspectionRefused("retained_evidence_changed")
        if not model["training"] or not model["storage_verified"]:
            raise InspectionRefused("model_origin_unavailable")
        if (
            model["model_type"] not in {"pls", "pcr"}
            or len(model["responses"] or []) != 1
            or not (model["responses"][0]["unit"] or "").strip()
        ):
            raise InspectionRefused("model_response_unavailable")
        run, digest = await authorize_scientific_reader(
            session, identity, ScientificArguments(run_id=model["training"]["run_id"]), previous
        )
        snapshots.append((model, run, digest))
    return snapshots


def _resolve(model, run):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    node = model["training"]["node_id"]
    exact = _BoundedOutputReader(run, RunEvidence.model_validate(run.evidence_completeness))
    graph = verified_run_definition(exact("__workflow__", "definition"), run.integrity_hash)
    if not graph or exact(node, "model_id") != model["artifact_uid"]:
        raise InspectionRefused("model_origin_unavailable")
    kinds = [n["node_type"] for n in graph["nodes"] if n["node_id"] == node]
    if kinds != ["model.fitted_" + model["model_type"]]:
        raise InspectionRefused("model_origin_unavailable")
    evaluators = heldout_regression_evaluator_nodes(graph, node, exact)
    evaluator = evaluators[0] if len(evaluators) == 1 else None
    outputs = {(node, "calibration_comparison"): "calibration"}
    if evaluator:
        outputs[(evaluator, "comparison")] = "held_out_test"
    records, _, complete = retained_regression_evidence(run, selected_outputs=outputs)
    target = model["responses"][0]
    if any((r.response, r.units) != (target["name"], target["unit"]) for r in records):
        raise InspectionRefused("model_response_unavailable")
    return evaluator, ResolvedComparisonEvidence(
        run_evidence_reference(run),
        model["name"],
        records,
        incomplete_roles=frozenset() if complete else frozenset({"calibration", "held_out"}),
    )


def _compare(snapshots):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    models = []
    items = []
    with retained_read_budget(MAX_FILE_READ_BYTES):
        for model, run, digest in snapshots:
            try:
                evaluator, item = _resolve(model, run)
            except InspectionRefused:
                raise
            except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
                raise InspectionRefused("model_origin_unavailable") from exc
            items.append(item)
            models.append(ComparedModel(model=model, evidence_identity=digest, evaluator_node_id=evaluator))
    comparison = compare_evidence(items)
    reasons = {
        "comparable": "matched",
        "descriptive_only": "incomplete_evidence",
        "unavailable": "missing_or_ambiguous_output",
        "reevaluation_needed": "population_or_response_mismatch",
    }
    sections = [
        ModelSection(
            role=s.role,
            state=s.state,
            reason=reasons[s.state],
            metric_values={
                k: v for k, v in s.metric_values.items() if k in REGRESSION_METRIC_FIELDS and s.state == "comparable"
            },
        )
        for s in comparison.pairs[0].sections
        if s.role in {"calibration", "held_out"}
    ]
    return ModelComparison(
        models=models,
        sections=sections,
        limitations=[
            "Left and right follow artifact_uids order. Calibration describes fit only.",
            "Held-out comparison requires one linked evaluator per fit. Prior inspection may make reuse exploratory.",
            "Run-level cross-validation is not attributed to individual fits. Use compare_runs to check fold evidence.",
            "Missing or incompatible evidence cannot establish a ranking or qualification.",
        ],
    ).model_dump(mode="json")


async def read_model_comparison(sessions, identity, arguments):
    async with sessions() as session:
        snapshots = await authorize_model_comparison(session, identity, arguments)
    return await asyncio.to_thread(_compare, snapshots)


def register_model_comparison_catalog(registry):
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register(
        ToolDefinition(
            name="compare_models",
            mcp_name="compare_models",
            category=ToolCategory.workflow,
            description="Compare two saved single-response PCR or PLS fits in one project by artifact UID. "
            "Only matched retained calibration and held-out evidence. No execution or ranking.",
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata", "metrics", "statistics"],
            parameters=ModelComparisonArguments.model_json_schema(),
            output_schema=ModelComparison.model_json_schema(),
        ),
        read_model_comparison,
    )
