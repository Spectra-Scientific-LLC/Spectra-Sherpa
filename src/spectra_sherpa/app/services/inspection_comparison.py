"""Bounded two-run projection of the existing public comparison authority."""

from __future__ import annotations

import asyncio
from typing import Literal

from pydantic import Field, model_validator

from spectra_sherpa.app.schemas.scientific_comparison import ComparisonReasonCode, EvaluationRole
from spectra_sherpa.app.services.inspection_navigation import ArtifactUid
from spectra_sherpa.app.services.inspection_science import (
    MAX_FILE_READ_BYTES,
    ClosedModel,
    Number,
    ResultModel,
    ScientificArguments,
    Text,
    authorize_scientific_reader,
)
from spectra_sherpa.app.services.inspection_settings import SettingDifference
from spectra_sherpa.sdk.validate import REGRESSION_METRIC_FIELDS


class ComparisonArguments(ClosedModel):
    run_ids: list[int] = Field(
        min_length=1, max_length=2, description="Two runs, or one run when model_ids selects two of its models."
    )
    model_ids: list[ArtifactUid] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description="Two model_id values from get_run for the single run in run_ids. The first is left.",
    )

    @model_validator(mode="after")
    def distinct_positive_runs(self):
        if any(value <= 0 for value in self.run_ids):
            raise ValueError("Select positive run IDs")
        if self.model_ids is None:
            if len(set(self.run_ids)) != 2:
                raise ValueError("Select two distinct positive run IDs")
        elif len(self.run_ids) != 1 or len(set(self.model_ids)) != 2:
            raise ValueError("Select one run and two distinct models of that run")
        return self


class Population(ClosedModel):
    source_count: int | None
    admitted_count: int | None
    excluded_count: int | None
    development_count: int | None
    held_out_count: int | None
    evaluation_count: int | None
    group_count: int | None
    grouped: bool | None
    response: Text | None
    units: Text | None
    fold_count: int | None
    verification: Literal["verified", "partial", "unknown"]


class Section(ClosedModel):
    role: EvaluationRole
    state: Literal["verified", "descriptive_only", "unavailable"]
    population: Population
    metrics: dict[str, Number]


class ComparedRun(ClosedModel):
    run_id: int
    evidence_identity: str
    sections: list[Section] = Field(max_length=4)
    # Set only when comparing two models of one run.
    model: ResultModel | None = None


class ComparisonSection(ClosedModel):
    reason_code: ComparisonReasonCode | None = None  # Older retained projections have no typed reason.
    role: EvaluationRole
    state: Literal["comparable", "descriptive_only", "reevaluation_needed", "unavailable"]
    metric_values: dict[str, dict[Literal["left", "right"], Number]]


class ModelRanking(ClosedModel):
    """Order of two fits by held-out error on identical samples, or why there is none."""

    state: Literal["ranked", "not_ranked"]
    metric: Literal["rmse"]
    lower_error: Literal["left", "right", "equal"] | None
    reason: Text


class ExplainedChange(SettingDifference):
    activity: Literal["effective", "inactive", "uncertain"] = "uncertain"


class ComparisonSummary(ClosedModel):
    runs: list[ComparedRun] = Field(min_length=2, max_length=2)
    sections: list[ComparisonSection] = Field(max_length=4)
    # Visible recorded settings that differ (left = first run), matched by step id;
    # null if incomplete with no visible changes. See limitations.
    setting_differences: list[ExplainedChange] | None = None
    # Set only when comparing two models of one run.
    model_ranking: ModelRanking | None = None
    limitations: list[str]


async def authorize_comparison(session, identity, arguments, result=None):
    if arguments.model_ids is not None:
        from spectra_sherpa.app.services.inspection_run_models import model_snapshot

        scope = ScientificArguments(run_id=arguments.run_ids[0])
        previous = result["runs"][0] if result is not None else None
        if previous is not None and result["runs"][1]["evidence_identity"] != previous["evidence_identity"]:
            from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

            raise InspectionRefused("retained_evidence_changed")
        _, digest = await authorize_scientific_reader(session, identity, scope, previous)
        return [await model_snapshot(session, identity, scope.run_id, digest)]
    snapshots = []
    for index, run_id in enumerate(arguments.run_ids):
        previous = result["runs"][index] if result is not None else None
        snapshots.append(
            await authorize_scientific_reader(session, identity, ScientificArguments(run_id=run_id), previous)
        )
    return snapshots


def _compared(snapshot, item, model=None):
    # Never forward the authority's row arrays, identifiers or free-form
    # failure reasons. Qualification states and scalar facts retain meaning.
    run, digest = snapshot
    return ComparedRun(
        run_id=run.id,
        evidence_identity=digest,
        model=model,
        sections=[
            Section(
                role=section.role,
                state=section.state,
                population=Population(**{name: getattr(section.population, name) for name in Population.model_fields}),
                metrics={key: value for key, value in section.metrics.items() if key in REGRESSION_METRIC_FIELDS},
            )
            for section in item.sections.values()
        ],
    )


def _paired(comparison):
    return [
        ComparisonSection(
            reason_code=section.reason_code,
            role=section.role,
            state=section.state,
            metric_values={
                key: value for key, value in section.metric_values.items() if key in REGRESSION_METRIC_FIELDS
            },
        )
        for section in comparison.pairs[0].sections
    ]


def _model_evidence(run, model):
    """One fit's own calibration and held-out evidence. Run-level results stay out."""
    from spectra_sherpa.app.contracts.comparison_evidence import ResolvedComparisonEvidence
    from spectra_sherpa.app.services.inspection_run_models import REGRESSION_MODELS
    from spectra_sherpa.app.services.retained_regression_comparison import (
        RetainedComparisonUnavailable,
        retained_regression_evidence,
    )
    from spectra_sherpa.app.services.scientific_comparison import run_evidence_reference

    held_out = [row.node_id for row in model.evaluations if row.role == "held_out_test"]
    outputs = {(model.node_id, "calibration_comparison"): "calibration"}
    # One proven evaluator, and no unproven one that also cites this fit.
    if len(held_out) == 1 and model.evaluation_state == "linked":
        outputs[(held_out[0], "comparison")] = "held_out_test"
    records, complete = (), False
    if model.method in REGRESSION_MODELS:
        try:
            records, _, complete = retained_regression_evidence(run, selected_outputs=outputs)
        except (RetainedComparisonUnavailable, ValueError, TypeError, KeyError, AttributeError, OSError):
            records, complete = (), False
    return ResolvedComparisonEvidence(
        run_evidence_reference(run),
        model.model_id,
        records,
        incomplete_roles=frozenset() if complete else frozenset({"calibration", "held_out"}),
    )


def _rank(models, sections, compared):
    """Order fits only by held-out error. Calibration fit is never performance."""

    def refuse(reason):
        return ModelRanking(state="not_ranked", metric="rmse", lower_error=None, reason=reason)

    states = [model.evaluation_state for model in models]
    if "unverified" in states:
        return refuse("The saved evidence cannot prove which held-out evaluation belongs to each model.")
    if any(sum(row.role == "held_out_test" for row in model.evaluations) > 1 for model in models):
        return refuse("A model has more than one held-out evaluation, and none was chosen for it.")
    if states != ["linked", "linked"]:
        return refuse("Both models need one verified held-out evaluation.")
    section = next(row for row in sections if row.role == "held_out")
    if section.state == "reevaluation_needed":
        return refuse("The held-out samples, reference values, response or units differ between the models.")
    if section.state != "comparable":
        return refuse("The held-out evidence is incomplete for at least one model.")
    sides = [next(row for row in side.sections if row.role == "held_out") for side in compared]
    if any(not (side.population.units or "").strip() for side in sides):
        return refuse("The response units were not recorded, so matching units cannot be shown.")
    values = section.metric_values.get("rmse")
    if not values:
        return refuse("No held-out error was retained for both models.")
    left, right = values["left"], values["right"]
    return ModelRanking(
        state="ranked",
        metric="rmse",
        lower_error="equal" if left == right else "left" if left < right else "right",
        reason="Same held-out samples, reference values, response and units. Lower RMSE means lower held-out error.",
    )


def _model_comparison(snapshot, model_ids):
    from spectra_sherpa.app.services.inspection_run_models import reference, run_models
    from spectra_sherpa.app.services.scientific_comparison import compare_evidence

    run, _ = snapshot
    with run_models(run) as found:
        models = [found.require(model_id) for model_id in model_ids]
        comparison = compare_evidence([_model_evidence(run, model) for model in models])
    compared = [
        _compared(snapshot, item, reference(model)) for item, model in zip(comparison.items, models, strict=True)
    ]
    sections = _paired(comparison)
    for section in sections:
        units = [
            row.population.units
            for side in compared
            for row in side.sections
            if row.role == section.role and row.state == "verified"
        ]
        if section.state == "comparable" and not all((unit or "").strip() for unit in units):
            # Two unrecorded units are equal as data but prove nothing.
            section.state = "descriptive_only"
            section.reason_code = "missing_units"
    return ComparisonSummary(
        runs=compared,
        sections=sections,
        setting_differences=None,
        model_ranking=_rank(models, sections, compared),
        limitations=[
            "Left and right follow model_ids order. Both models come from the same run.",
            "Only held-out error is ranked. Calibration results describe fit, not predictive performance.",
            "Choosing a model by its held-out error turns those samples into development data. "
            "Confirm the choice on new samples.",
            "A lower error is not a significance test and does not approve a model for use.",
            "Cross-validation in a run is not tied to one fit, so it is not compared here.",
            "Use get_run for each model's settings and preparation steps. Differences in method, preparation "
            "and component count can act together.",
            "Sample identities, row values and free-form reasons are withheld. Inspect Workbench for details.",
        ],
    ).model_dump(mode="json")


def _comparison(snapshots, differences, settings_note):
    from spectra_sherpa.app.services.run_output_retention import retained_read_budget
    from spectra_sherpa.app.services.scientific_comparison import compare_saved_run_evidence

    with retained_read_budget(MAX_FILE_READ_BYTES):
        comparison = compare_saved_run_evidence([run for run, _ in snapshots])
        return ComparisonSummary(
            runs=[_compared(snapshot, item) for snapshot, item in zip(snapshots, comparison.items, strict=True)],
            sections=_paired(comparison),
            setting_differences=differences,
            limitations=[
                "OSS comparison qualification stays separate for each evaluation role; no recommendation or ranking.",
                "Matching held-out rows do not prove prior independence. Reusing a test set for model selection "
                "is exploratory.",
                "Descriptive statistics do not establish comparability; unavailable evidence is not a zero score.",
                "Sample identities, row values and free-form reasons are withheld; inspect Workbench for details.",
                "Classification results remain inspectable; classification evaluation ranking is unsupported.",
                "Ambiguous outputs require inspection in Workbench; this interface does not choose a result pairing.",
                settings_note or "An empty setting_differences list means the recorded step settings match.",
                "Matching settings do not establish identical data or populations. "
                "Saved output digests also cover per-run identifiers and timestamps.",
            ],
        ).model_dump(mode="json")


async def _setting_differences(sessions, identity, run_ids):
    from spectra_sherpa.app.services.inspection_settings import (
        RunSettingsArguments,
        compare_recorded_settings,
        read_run_settings,
    )

    try:
        left, right = [
            await read_run_settings(sessions, identity, RunSettingsArguments(run_id=run_id)) for run_id in run_ids
        ]
    except ValueError:
        return None, "Settings comparison is incomplete because a run's settings could not be read."
    return explain_changes(left, right, compare_recorded_settings(left, right))


def explain_changes(left, right, comparison):
    changes, note = comparison
    indexes = [{s["node_id"]: s for s in run["steps"]} for run in (left, right)]
    for change in changes or []:
        name = change["setting"]
        steps = [index.get(change["node_id"]) for index in indexes]
        if (
            name
            and all(step and step.get("settings_source") == "effective" for step in steps)
            and steps[0]["node_type"] == steps[1]["node_type"]
        ):
            if all(name in step.get("inactive_settings", {}) for step in steps):
                change["activity"] = "inactive"
            elif all(name in step["settings"] for step in steps):
                change["activity"] = "effective"
    return changes, note


async def read_comparison(sessions, identity, arguments):
    async with sessions() as session:
        snapshots = await authorize_comparison(session, identity, arguments)
    if arguments.model_ids is not None:
        return await asyncio.to_thread(_model_comparison, snapshots[0], arguments.model_ids)
    differences, note = await _setting_differences(sessions, identity, arguments.run_ids)
    return await asyncio.to_thread(_comparison, snapshots, differences, note)


async def compare_runs(run_ids, model_ids=None, *, sessions, identity):
    return await read_comparison(sessions, identity, ComparisonArguments(run_ids=run_ids, model_ids=model_ids))


def register_comparison_catalog(registry):
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register(
        ToolDefinition(
            name="compare_runs",
            description="Compare two retained runs with existing OSS comparability rules, without ranking them. "
            "Or compare two models fitted in one run: pass that run in run_ids and two model_id values from get_run "
            "in model_ids. model_ranking orders them only when both were scored on the same held-out samples "
            "with recorded units, and otherwise says why not. No execution.",
            category=ToolCategory.workflow,
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata", "metrics", "statistics"],
            mcp_name="compare_runs",
            parameters=ComparisonArguments.model_json_schema(),
            output_schema=ComparisonSummary.model_json_schema(),
        ),
        compare_runs,
    )
