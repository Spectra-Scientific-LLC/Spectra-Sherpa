"""Closed, bounded projections of existing public retained scientific facts."""

from __future__ import annotations

import asyncio
import hashlib
import json
from types import SimpleNamespace
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, String, cast, func, select

from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.inspection_claims import Claim, retained_claims
from spectra_sherpa.app.services.inspection_evidence import (
    MAX_LISTED_OUTPUTS,
    ClassificationFact,
    ReadGap,
    RetainedContext,
    classification_facts,
    retained_context,
)
from spectra_sherpa.app.services.inspection_lineage import ModelPopulation, PriorUse, prior_use, selection_identity
from spectra_sherpa.app.services.inspection_navigation import ArtifactUid
from spectra_sherpa.app.services.inspection_readers import authorize_policy
from spectra_sherpa.app.services.inspection_reproduction import RetainedReproduction, retained_reproduction
from spectra_sherpa.app.services.inspection_runs import authorize_run_reader
from spectra_sherpa.app.services.retained_study_metrics import StudyMetric, StudyReadGap
from spectra_sherpa.app.services.tools.builtin.runs import RunArguments
from spectra_sherpa.sdk.validate import REGRESSION_METRIC_FIELDS

# Reading limits, not response limits. A run that fits 40 models saves about 700
# outputs and 600 kB of diagnostics. Responses keep their own smaller bounds.
MAX_FIELD_CHARS = 4 * 1024 * 1024
MAX_INVENTORY_NODES = 1024
MAX_INVENTORY_OUTPUTS = 8192
MAX_FILE_READ_BYTES = 64 * 1024 * 1024
Text = Annotated[str, Field(max_length=256)]
Number = Annotated[float | int, Field(allow_inf_nan=False)]


class ScientificArguments(RunArguments):
    pass


class ResultArguments(ScientificArguments):
    model_id: ArtifactUid | None = Field(
        default=None, description="Limit results to one fitted model of this Run, by the model_id that get_run lists."
    )


class DiagnosticArguments(ScientificArguments):
    node_id: str = Field(min_length=1, max_length=128)
    response_index: int = Field(default=0, ge=0, le=127)


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class UnitContext(ClosedModel):
    state: Literal["recorded", "missing", "ambiguous"]
    value: Text | None


class RegressionFact(ClosedModel):
    node_id: Text
    source_port: Text
    target: Text
    role: Literal["calibration", "cross_validation", "held_out_test", "unqualified_evaluation"]
    units: Text
    unit_context: UnitContext
    bias_definition: Literal["predicted_minus_reference"]
    registry_version: Text
    metrics: dict[str, Number | None]
    reference_min: Number | None
    reference_max: Number | None
    reference_sd: Number | None
    prediction_rpd: Number | None = None
    reference_mean: Number | None


class ResultModel(ClosedModel):
    model_id: Text
    node_id: Text
    label: Text | None
    method: Text
    evaluation_state: Literal["linked", "not_evaluated", "unverified", "unsupported", "unavailable"]


class UnattributedResult(ClosedModel):
    """A result of this Run that the saved evidence does not tie to the requested model."""

    node_id: Text
    kind: Literal["regression", "classification", "study_metric", "reproduction"]
    reason: Literal["another_model", "unverified_link", "run_level"]


class MetricSummary(ClosedModel):
    publication_claims: list[Claim] = Field(default_factory=list, max_length=12)
    run_prior_use: PriorUse = Field(default_factory=PriorUse)
    selection_identity: str | None = None
    model_population: ModelPopulation | None = None
    run_id: int
    evidence_identity: str
    availability: Literal["available", "unavailable"]
    reason: str | None
    regression_results: list[RegressionFact] = Field(max_length=128)
    classification_results: list[ClassificationFact] = Field(max_length=128)
    classification_read_gaps: list[ReadGap] = Field(max_length=128)
    retained_context: RetainedContext
    study_read_gaps: list[StudyReadGap] = Field(default_factory=list, max_length=16)
    study_metrics: list[StudyMetric] = Field(default_factory=list, max_length=48)
    reproduction: RetainedReproduction | None = None
    # Set only when the caller asked for one model.
    model: ResultModel | None = None
    unattributed_results: list[UnattributedResult] = Field(default_factory=list, max_length=256)
    limitations: list[str]


class DiagnosticFact(ClosedModel):
    value: Number | None
    meaning: Text
    population: Text | None = None
    units: Text | None = None


class DiagnosticResponse(ClosedModel):
    index: int
    name: Text | None
    units: Text | None
    unit_context: UnitContext


class DiagnosticSummary(ClosedModel):
    run_id: int
    node_id: Text
    evidence_identity: str
    availability: Literal["available", "unavailable"]
    reason: str | None
    model_kind: Literal["pca", "pls", "plsda"] | None
    response: DiagnosticResponse | None
    populations: dict[str, dict[str, int]]
    facts: dict[str, DiagnosticFact]
    limitations: list[str]
    methods: dict[str, Text] = Field(default_factory=dict)


async def _snapshot(session, identity, run_id):
    # Never load full ORM rows or decode unbounded historical JSON.
    names = (
        "id",
        "user_id",
        "project_id",
        "workflow_id",
        "status",
        "integrity_hash",
        "evidence_completeness",
        "params_snapshot",
        "source_metadata",
        "node_statuses",
        "diagnostics",
        "source_type",
    )
    columns = {name: getattr(ExecutionRun, name) for name in names}
    query = select(
        *[
            (
                func.substr(cast(column, String), 1, MAX_FIELD_CHARS + 1).label(name)
                if isinstance(column.type, (JSON, String))
                else column
            )
            for name, column in columns.items()
        ]
    ).where(
        ExecutionRun.id == run_id,
        ExecutionRun.user_id == identity.actor_id,
        ExecutionRun.project_id == identity.project_id,
    )
    row = (await session.execute(query)).mappings().one_or_none()
    if row is None:
        raise ValueError("Run unavailable")
    values = dict(row)
    for name, value in values.items():
        if isinstance(value, str) and len(value) > MAX_FIELD_CHARS:
            raise ValueError("Retained metadata exceeds inspection budget")
        if isinstance(columns[name].type, JSON) and value is not None:
            values[name] = json.loads(value)
    digest = hashlib.sha256(json.dumps(values, sort_keys=True, allow_nan=False).encode()).hexdigest()
    evidence = RunEvidence.model_validate(values["evidence_completeness"] or {})
    if len(evidence.outputs) > MAX_INVENTORY_NODES or sum(map(len, evidence.outputs.values())) > MAX_INVENTORY_OUTPUTS:
        raise ValueError("Retained inventory exceeds inspection budget")
    return SimpleNamespace(**values), digest


async def authorize_scientific_reader(session, identity, arguments, result=None):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not {"metadata", "metrics", "statistics"} <= identity.disclosures:
        raise InspectionRefused("disclosure_denied")
    await authorize_run_reader(session, identity, RunArguments(run_id=arguments.run_id))
    await authorize_policy(session, identity, [DataType.SPECTRA])
    try:
        snapshot, digest = await _snapshot(session, identity, arguments.run_id)
    except (ValueError, TypeError, UnicodeError) as exc:
        raise InspectionRefused("inspection_failed") from exc
    if result is not None and result["evidence_identity"] != digest:
        raise InspectionRefused("retained_evidence_changed")
    return snapshot, digest


def _metrics(run, digest, steps=None):
    from spectra_sherpa.app.services.run_output_retention import retained_read_budget
    from spectra_sherpa.app.services.run_population_summary import RetainedDefinitionRead
    from spectra_sherpa.app.services.run_validation_summary import validation_summary

    with retained_read_budget(MAX_FILE_READ_BYTES):
        reader = RetainedDefinitionRead()
        evidence = RunEvidence.model_validate(run.evidence_completeness or {})
        try:
            definition = reader.read(run.user_id, evidence.outputs.get("__workflow__", {}).get("definition"))
        except (ValueError, OSError):
            definition = None
        summary = validation_summary(
            run, definition, population_definition_read=reader, collapse_repeated_calibration=True
        )
        records = []
        for record in summary["regression_results"]:
            # Report records may contain future fields or raw observations.
            # Select a closed scientific projection, never forward **record.
            metrics = record["metrics"]
            component_metrics = {}
            if record["role"] == "calibration" and record["source_port"] == "calibration_comparison":
                component_metrics = _selected_rmsecv(run, evidence, record)
            records.append(
                RegressionFact(
                    **{
                        key: record[key]
                        for key in (
                            "node_id",
                            "source_port",
                            "target",
                            "role",
                            "units",
                            "unit_context",
                            "bias_definition",
                            "reference_min",
                            "reference_max",
                            "reference_sd",
                        )
                    },
                    reference_mean=record.get("reference_mean"),
                    prediction_rpd=record.get("prediction_rpd") if record["role"] == "held_out_test" else None,
                    registry_version=metrics["registry_version"],
                    metrics={
                        **{key: metrics.get(key) for key in sorted(REGRESSION_METRIC_FIELDS - {"registry_version"})},
                        **component_metrics,
                    },
                )
            )
        classification, classification_gaps = classification_facts(run, evidence)
        context, omitted = retained_context(run, evidence, reader, steps=steps)
        reproduction = retained_reproduction(run.user_id, evidence.outputs.get("__workflow__", {}).get("reproduction"))
        study_metrics = summary["study_metrics"]
        available = bool(records or classification or reproduction or study_metrics)
        return MetricSummary(
            run_prior_use=prior_use(getattr(run, "source_metadata", None)),
            selection_identity=selection_identity(run.id, run.params_snapshot, run.evidence_completeness),
            run_id=run.id,
            evidence_identity=digest,
            availability="available" if available else "unavailable",
            reason=None if available else "No supported qualified statistics were retained.",
            publication_claims=(
                retained_claims(run, definition, evidence, records, study_metrics, reproduction)
                if steps is None
                else []
            ),
            reproduction=reproduction,
            study_metrics=study_metrics,
            study_read_gaps=summary["study_read_gaps"],
            regression_results=records,
            classification_results=classification,
            classification_read_gaps=classification_gaps,
            retained_context=context,
            limitations=[
                "Validation metrics are retained canonical statistics; "
                "reference means are descriptive retained-value arithmetic.",
                "Prediction RPD uses held-out reference sample SD divided by RMSEP.",
                "No validation metric reconstruction or fit.",
                "Cross-validation is not an external held-out test; population roles remain separate.",
                "Missing or ambiguous units are not inferred. Missing metrics are not zero.",
                "Classification train/cv/test splits are retained labels, not proof of independent validation.",
                "Retention state describes the saved inventory; current read gaps are not zero error.",
                "This projection covers supported retained statistics, not every result family or validation claim.",
                *(
                    [f"retained_context.outputs lists {MAX_LISTED_OUTPUTS} outputs and leaves out {omitted}."]
                    if omitted
                    else []
                ),
            ],
        ).model_dump(mode="json")


def _steps(model):
    return {row.node_id for row in model.evaluations}


def _model_metrics(run, digest, model_id):
    """Keep results that the saved graph ties to one fit, and name the rest."""
    from spectra_sherpa.app.services.inspection_run_models import _applied_evaluators, reference, run_models

    with run_models(run) as found:
        model = found.require(model_id)
        from spectra_sherpa.app.services.inspection_lineage import model_population

        population = model_population(found.graph, model, found.exact)
    summary = _metrics(run, digest, {model.node_id, *(s.node_id for s in model.preparation), *_steps(model)})
    own = {model.node_id} | {row.node_id for row in model.evaluations}
    claimed = _applied_evaluators(found.graph, found.types, model.node_id) - own
    others = set()
    for uid in found.produced:
        node = found.node(uid)
        if node not in (None, model.node_id):
            others |= {node} | _applied_evaluators(found.graph, found.types, node)
    left_out = []

    def keep(rows, kind):
        kept = []
        for row in rows:
            node = row["node_id"]
            if node in own:
                kept.append(row)
                continue
            reason = "unverified_link" if node in claimed else "another_model" if node in others else "run_level"
            left_out.append((("node_id", node), ("kind", kind), ("reason", reason)))
        return kept

    summary["regression_results"] = keep(summary["regression_results"], "regression")
    summary["classification_results"] = keep(summary["classification_results"], "classification")
    summary["study_metrics"] = keep(summary["study_metrics"], "study_metric")
    if summary["reproduction"] is not None:
        left_out.append((("node_id", "__workflow__"), ("kind", "reproduction"), ("reason", "run_level")))
        summary["reproduction"] = None
    available = any(summary[key] for key in ("regression_results", "classification_results", "study_metrics"))
    summary.update(
        model_population=population.model_dump(mode="json") if population else None,
        model=reference(model).model_dump(mode="json"),
        unattributed_results=[dict(row) for row in dict.fromkeys(left_out)],
        availability="available" if available else "unavailable",
        reason=None if available else "No retained result is linked to this model.",
    )
    summary["limitations"].append(
        "Results are limited to one model. retained_context.outputs lists this model's steps. "
        "Source populations and read gaps describe the whole Run. "
        "unattributed_results were not assigned by name or position."
    )
    return MetricSummary.model_validate(summary).model_dump(mode="json")


COMPONENT_CURVE_BYTES = 2 * 1024 * 1024
MAX_CURVE_COMPONENTS = 30
_RULES = {
    "one_standard_error": "one-standard-error rule on cross-validation",
    "minimum_mean_fold_rmse": "minimum mean fold RMSECV",
}


def _finite(value):
    return value if type(value) in (int, float) and value == value and abs(value) != float("inf") else None


def _selected_rmsecv(run, evidence, record):
    """Expose only the selected LV for this response, without exposing rows."""
    from .run_output_retention import read_output

    item = evidence.outputs.get(record["node_id"], {}).get("component_curve")
    if item is None or item.state != "exact" or not item.byte_count or item.byte_count > COMPONENT_CURVE_BYTES:
        return {}
    try:
        curve = read_output(run.user_id, item)
        cv = curve["cross_validation"]
        if (
            curve["schema_version"] != "spectrasherpa-pls-component-curve/1"
            or cv["status"] != "available"
            or cv["role"] != "development_tuning"
            or cv["n_samples"] != record["metrics"]["n_samples"]
            or curve["response_names"].count(record["target"]) != 1
        ):
            return {}
        index = curve["response_names"].index(record["target"])
        if curve["response_units"][index] != record["unit_context"]["value"]:
            return {}
        (row,) = [
            r for r in cv["rows"] if r["components"] == curve["selected_components"] and r["status"] == "available"
        ]
        score = _finite(row["rmsecv"][index])
        return {"component_rmsecv": score} if score is not None and score >= 0 else {}
    except (TypeError, KeyError, IndexError, AttributeError, ValueError, OSError):
        return {}


def _component_selection_facts(run, evidence, node_id, response_index, units):
    """How the latent-variable count was chosen, and the curve it was chosen from.

    The component curve is development tuning on calibration samples only; it
    carries no held-out or sample-level values.
    """
    from spectra_sherpa.app.services.run_output_retention import read_output

    item = evidence.outputs.get(node_id, {}).get("component_curve")
    if item is None or item.state != "exact" or item.byte_count is None or item.byte_count > COMPONENT_CURVE_BYTES:
        return {}
    try:
        curve = read_output(run.user_id, item)
    except (ValueError, OSError, TypeError):
        return {}
    if not isinstance(curve, dict) or not str(curve.get("schema_version", "")).startswith(
        "spectrasherpa-pls-component-curve/"
    ):
        return {}
    cv = curve.get("cross_validation") if isinstance(curve.get("cross_validation"), dict) else {}
    mode = curve.get("component_fit_mode")
    rule = _RULES.get(str(mode)) if mode != "manual" else None
    folds = _finite(cv.get("n_folds"))
    if rule:
        how = f"chosen automatically by the {rule}"
        if folds is not None:
            how += f" ({folds}-fold, {cv.get('method') or 'cross-validation'})"
    else:
        how = "set manually in the step's Latent Variables setting"
    facts = {}

    def fact(key, value, meaning, fact_units=None):
        value = _finite(value)
        if value is not None:
            facts[f"calibration.{key}"] = DiagnosticFact(
                value=value, meaning=meaning[:256], population="calibration", units=fact_units
            )

    fact("selection.components", curve.get("selected_components"), f"Latent variables used by the model, {how}")
    fact("selection.curve_maximum", curve.get("maximum_components"), "Largest latent-variable count in the curve")
    if rule:
        fact("selection.cv_folds", folds, "Cross-validation folds on calibration samples used for the choice")

    def at(values):
        return values[response_index] if isinstance(values, list) and len(values) > response_index else None

    calibration = curve.get("calibration") if isinstance(curve.get("calibration"), list) else []
    validation = cv.get("rows") if isinstance(cv.get("rows"), list) else []
    for rows, metrics in ((calibration, ("rmsec",)), (validation, ("rmsecv", "q2"))):
        for row in rows[:MAX_CURVE_COMPONENTS]:
            if not isinstance(row, dict) or row.get("status") != "available":
                continue
            count = row.get("components")
            if type(count) is not int:
                continue
            for metric in metrics:
                label = {"rmsec": "RMSEC", "rmsecv": "RMSECV", "q2": "Q²"}[metric]
                fact(
                    f"curve.lv_{count}.{metric}",
                    at(row.get(metric)),
                    f"{label} with {count} latent variables (component curve)",
                    None if metric == "q2" else units,
                )
    return facts


async def _diagnostics(run, digest, arguments):
    from spectra_sherpa.app.services.diagnostic_review_summary import ROLES, build_summary
    from spectra_sherpa.app.services.retained_review_receipt import retained_review_receipt
    from spectra_sherpa.app.services.run_output_retention import retained_read_budget
    from spectra_sherpa.app.services.saved_model_diagnostics import retained_plsda_sample_diagnostics

    with retained_read_budget(MAX_FILE_READ_BYTES):
        try:
            evidence = RunEvidence.model_validate(run.evidence_completeness or {})
            if "sample_diagnostics" in evidence.outputs.get(arguments.node_id, {}):
                saved = await asyncio.to_thread(
                    lambda: asyncio.run(retained_plsda_sample_diagnostics(run, arguments.node_id))
                )
                receipt = saved["receipt"]
            else:
                receipt = await retained_review_receipt(run, arguments.node_id)
        except (ValueError, OSError, TypeError, AttributeError) as exc:
            reason = {
                "Saved review evidence does not match the run graph.": "Saved diagnostics do not match this run graph.",
                "Selection unavailable — rerun to enable sample selection.": (
                    "No diagnostic receipt was retained for this node. Rerun the workflow."
                ),
                "Exact review evidence unavailable; rerun to enable diagnostic interpretation.": (
                    "The saved review receipt is missing or unreadable. Rerun the workflow."
                ),
            }.get(str(exc), "No verified diagnostic receipt for this model and graph. Rerun to capture diagnostics.")
            return DiagnosticSummary(
                run_id=run.id,
                node_id=arguments.node_id,
                evidence_identity=digest,
                availability="unavailable",
                reason=reason,
                model_kind=None,
                response=None,
                populations={},
                facts={},
                limitations=[],
            ).model_dump(mode="json")
        if receipt.get("model_kind", "pca") not in {"pca", "pls", "plsda"}:
            return DiagnosticSummary(
                run_id=run.id,
                node_id=arguments.node_id,
                evidence_identity=digest,
                availability="unavailable",
                reason="This retained diagnostic family is not supported.",
                model_kind=None,
                response=None,
                populations={},
                facts={},
                limitations=[],
            ).model_dump(mode="json")
        rows = receipt.get("rows")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 5000:
            raise ValueError("Unsupported diagnostic population")
        summary = await asyncio.to_thread(
            build_summary,
            receipt,
            selected_ids=[row["id"] for row in rows],
            response_index=arguments.response_index,
        )
        # No S1/etc. sample facts, variable profiles, current review state or
        # report-subset interpretation. Only whole retained population facts.
        prefixes = (*ROLES, "model")
        if receipt.get("model_kind") == "plsda":
            prefixes += ("screening", "selection")
        facts = {
            key: DiagnosticFact.model_validate(value)
            for key, value in summary["facts"].items()
            if key.startswith(tuple(role + "." for role in prefixes))
            and (value["value"] is None or type(value["value"]) in (int, float))
        }
        if summary["model_kind"] == "pls":
            response = summary.get("response") or {}
            facts.update(
                await asyncio.to_thread(
                    _component_selection_facts,
                    run,
                    evidence,
                    arguments.node_id,
                    arguments.response_index,
                    response.get("units"),
                )
            )
        return DiagnosticSummary(
            run_id=run.id,
            node_id=arguments.node_id,
            evidence_identity=digest,
            availability="available",
            reason=None,
            model_kind=summary["model_kind"],
            response=summary["response"],
            populations=summary["populations"],
            facts=facts,
            methods={
                key: summary["facts"][key]["value"]
                for key in ("model.q_limit_method", "screening.method", "screening.q_limit_method")
                if key in summary["facts"] and isinstance(summary["facts"][key]["value"], str)
            },
            limitations=[
                "Saved whole-population diagnostic facts; no raw observation values or identities.",
                "Quartiles use linear interpolation on finite values within each execution population.",
                "Statistical screening does not identify a cause or establish suitability.",
                "Current review decisions and private interpretation are outside this projection.",
                "PLS-DA predictor screening is calibration-only, not held-out classification performance.",
            ],
        ).model_dump(mode="json")


async def read_scientific_facts(sessions, identity, arguments):
    from spectra_sherpa.app.services.inspection_run_models import model_snapshot

    model_id = getattr(arguments, "model_id", None)
    async with sessions() as session:
        run, digest = await authorize_scientific_reader(session, identity, arguments)
        if model_id is not None:
            run, _ = await model_snapshot(session, identity, arguments.run_id, digest)
    if isinstance(arguments, DiagnosticArguments):
        return await _diagnostics(run, digest, arguments)
    if model_id is not None:
        return await asyncio.to_thread(_model_metrics, run, digest, model_id)
    return await asyncio.to_thread(_metrics, run, digest)


async def get_results(run_id, model_id=None, *, sessions, identity):
    return await read_scientific_facts(sessions, identity, ResultArguments(run_id=run_id, model_id=model_id))


async def get_diagnostics(run_id, node_id, response_index=0, *, sessions, identity):
    return await read_scientific_facts(
        sessions, identity, DiagnosticArguments(run_id=run_id, node_id=node_id, response_index=response_index)
    )


def register_scientific_catalog(registry):
    """Register in the isolated MCP instance only, never ordinary providers."""
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    for name, arguments, output, handler, description in (
        (
            "get_results",
            ResultArguments,
            MetricSummary,
            get_results,
            "Read retained model statistics, reproduction comparisons and per-source inclusion counts. "
            "publication_claims are run-level only. Empty means no verified comparison, never a match. "
            "Includes CV error and Q², pooled out-of-fold R², normalized RMSEP and PCA comparisons. "
            "RPD uses reference sample SD divided by RMSE. "
            "Pass model_id from get_run for one fitted model. unattributed_results lists what it leaves out. "
            "Run prior use covers recorded project history only. For model_id, model_population traces "
            "predictor inputs backwards from the fit. Rows are port counts, not proof of training membership. A "
            "missing mask is unknown. Match selection_identity before joining settings. Join "
            "retained_context.source_populations to get_run_settings by node_id. Counts precede branch filters. "
            "Each population source_digest binds the loaded data and source selection before workflow exclusions. "
            "Use get_run_settings for the target source identity. "
            "Exclusions can overlap. Flags alone do not establish outlier rejection. No raw rows or refit.",
        ),
        (
            "get_diagnostics",
            DiagnosticArguments,
            DiagnosticSummary,
            get_diagnostics,
            "Read whole-population saved PCA/PLS/PLS-DA facts; no sample identities, raw values or interpretation.",
        ),
    ):
        registry.register(
            ToolDefinition(
                name=name,
                description=description,
                category=ToolCategory.workflow,
                requires_user=True,
                requires_session=True,
                version="1.0",
                mutation="read",
                distribution="oss",
                disclosure=["metadata", "metrics", "statistics"],
                mcp_name=name,
                parameters=arguments.model_json_schema(),
                output_schema=output.model_json_schema(),
            ),
            handler,
        )
