"""Score a workbench sheet using a campaign's recorded cross-validation protocol.

A sheet opened from an optimization-campaign candidate keeps the campaign's
validation scope. Its terminal evaluator is not scored on the rows the model
was fitted on. Instead the sheet's analysis chain (every step between the data
boundary and the evaluator) is re-admitted as a validation graph and run
through the same fold executor the campaign used, on folds rebuilt from the
sheet's data. Data identity and positional fold identity are compared separately
with the campaign. New data may be evaluated, but the result explicitly discloses
when original sample identity or fold membership is not verified.

Only the evaluator's result changes. Upstream steps still run on all rows so
the sheet remains inspectable; their outputs are full-data fits, as on any
other sheet.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.services.dag.executor_types import WorkflowEdge, WorkflowNode
from spectra_sherpa.sdk.validate import (
    SplitPlan,
    make_classification_split_plan,
    make_leave_one_group_out_classification_plan,
    make_split_plan,
)

SHEET_FOLD_VALIDATION_VERSION = "spectrasherpa-sheet-fold-validation/1"
HELD_OUT_SHEET_FOLD_VALIDATION_VERSION = "spectrasherpa-sheet-fold-validation/2"
GROUPED_SHEET_FOLD_VALIDATION_VERSION = "spectrasherpa-sheet-fold-validation/3"
SHEET_FOLD_VALIDATION_RESULT_VERSION = "spectrasherpa-sheet-fold-validation-result/1"
_PLAN_FIELDS = frozenset(
    {"schema_version", "task_type", "outer_splits", "split_digest", "dataset_content_digest", "origin"}
)
_BOUNDARY_TYPES = frozenset(
    {
        "data.file_load",
        "data.load_group",
        "data.collection_load",
        "data.attach_target",
        "data.filter_samples",
        "deploy.input",
    }
)
_EVALUATOR_TYPES = frozenset({"diagnostics.regression_evaluator", "diagnostics.classification_evaluator"})
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class SheetFoldValidationError(ValueError):
    """The sheet cannot be scored with its recorded folds; the message is user-facing."""


@dataclass(frozen=True)
class SheetFoldValidationPlan:
    """The campaign's validation scope, attached to one sheet."""

    task_type: str
    outer_splits: int
    split_digest: str
    dataset_content_digest: str | None
    origin: str
    holdout: dict[str, Any] | None = None
    group_column: str | None = None

    @classmethod
    def from_dict(cls, value: object) -> "SheetFoldValidationPlan":
        if not isinstance(value, Mapping):
            raise SheetFoldValidationError("Sheet fold-validation plan must be an object")
        version = value.get("schema_version")
        grouped = version == GROUPED_SHEET_FOLD_VALIDATION_VERSION
        held_out = version == HELD_OUT_SHEET_FOLD_VALIDATION_VERSION or (grouped and "holdout" in value)
        if not grouped and version not in (SHEET_FOLD_VALIDATION_VERSION, HELD_OUT_SHEET_FOLD_VALIDATION_VERSION):
            raise SheetFoldValidationError("Sheet fold-validation plan version is unsupported")
        expected = _PLAN_FIELDS | ({"holdout"} if held_out else set()) | ({"group_column"} if grouped else set())
        if set(value) != expected:
            raise SheetFoldValidationError("Sheet fold-validation plan fields are closed")
        column = value.get("group_column")
        if grouped and (not isinstance(column, str) or not column or column != column.strip() or len(column) > 255):
            raise SheetFoldValidationError("Sheet fold-validation group column is invalid")
        outer_splits = value["outer_splits"]
        content = value["dataset_content_digest"]
        origin = value["origin"]
        if value["task_type"] not in {"regression", "classification"}:
            raise SheetFoldValidationError("Sheet fold-validation task is unsupported")
        if isinstance(outer_splits, bool) or not isinstance(outer_splits, int) or not 2 <= outer_splits <= 512:
            raise SheetFoldValidationError("Sheet fold-validation fold count is invalid")
        if not isinstance(value["split_digest"], str) or _DIGEST.fullmatch(value["split_digest"]) is None:
            raise SheetFoldValidationError("Sheet fold-validation split identity is invalid")
        if content is not None and (not isinstance(content, str) or _DIGEST.fullmatch(content) is None):
            raise SheetFoldValidationError("Sheet fold-validation dataset identity is invalid")
        if not isinstance(origin, str) or not origin.strip() or len(origin) > 200:
            raise SheetFoldValidationError("Sheet fold-validation origin is invalid")
        holdout = None
        if held_out:
            from .retained_holdout import read_retained_holdout

            try:
                holdout = read_retained_holdout(value["holdout"])
            except ValueError as exc:
                raise SheetFoldValidationError(str(exc)) from exc
        return cls(value["task_type"], outer_splits, value["split_digest"], content, origin, holdout, column)

    def as_dict(self) -> dict[str, Any]:
        version = HELD_OUT_SHEET_FOLD_VALIDATION_VERSION if self.holdout else SHEET_FOLD_VALIDATION_VERSION
        return {
            "schema_version": GROUPED_SHEET_FOLD_VALIDATION_VERSION if self.group_column else version,
            **({"group_column": self.group_column} if self.group_column else {}),
            **({"holdout": self.holdout} if self.holdout else {}),
            "task_type": self.task_type,
            "outer_splits": self.outer_splits,
            "split_digest": self.split_digest,
            "dataset_content_digest": self.dataset_content_digest,
            "origin": self.origin,
        }


def study_split_plan(
    n_samples: int,
    *,
    method: str,
    folds: int,
    repeat: int = 0,
    random_seed: int = 42,
    groups: Sequence[Any] | None = None,
    published_folds: Sequence[Any] | None = None,
) -> SplitPlan:
    """Materialize one study repeat for managed scoring, preserving its original row order."""
    from spectra_sherpa.sdk.validate import Fold

    from .nodes.modeling.calibration_cv_node import CV_METHODS, iter_fold_plan

    if method not in CV_METHODS or (method == "published") != (published_folds is not None):
        raise ValueError("Choose a supported fold design and supply a fold column only for published folds")
    if method == "leave_one_out":
        folds = n_samples
    if not 2 <= folds <= n_samples or folds * n_samples > 10_000_000:
        raise ValueError("Study fold count exceeds the materialized split limit")
    labels = published_folds if method == "published" else groups
    pairs = iter_fold_plan(
        n_samples,
        method=method,
        folds=folds,
        repeat=repeat,
        random_seed=random_seed,
        groups=np.asarray(labels, dtype=object) if labels is not None else None,
    )
    plan = SplitPlan(
        method=method, n_samples=n_samples, folds=tuple(Fold(a, b) for a, b in pairs), grouped=groups is not None
    )
    plan.validate(groups)
    return plan


def evaluator_design(graph) -> str | None:
    for node in graph.nodes:
        if getattr(node, "operation_id", None) == "diagnostics.regression_evaluator":
            method = node.parameters.get("cv_method", "reference")
            return None if method == "reference" else method
    return None


def reconstruct_split_plan(
    *,
    task_type: str,
    n_samples: int,
    outer_splits: int,
    target: Sequence[Any],
    groups: Sequence[Any] | None,
    graph=None,
) -> SplitPlan:
    """Build the one split plan shared by campaign admission, execution, refit and sheets."""

    design = evaluator_design(graph) if graph is not None else None
    if design:
        params = next(
            node.parameters for node in graph.nodes if node.operation_id == "diagnostics.regression_evaluator"
        )
        if params.get("repeats", 1) != 1:
            raise ValueError("Optimization requires one common fold assignment")
        expected = n_samples if design == "leave_one_out" else params.get("folds", 5)
        if outer_splits != expected or task_type != "regression":
            raise ValueError("Campaign folds differ from the retained evaluator")
        return study_split_plan(
            n_samples, method=design, folds=outer_splits, random_seed=params.get("random_seed", 42), groups=groups
        )
    if outer_splits > 20:
        raise ValueError("Only a declared evaluator can use more than 20 folds")
    if task_type == "classification" and groups is not None:
        from spectra_sherpa.core.group_identity import group_key, valid_group

        if len(groups) != n_samples or not all(valid_group(v) for v in groups):
            raise ValueError("Classification needs one valid group per row")
        # Preserve exact leave-one-group-out campaigns. A smaller declared
        # count means stratified whole-group folds, never splitting replicates.
        if len({group_key(v) for v in groups}) == outer_splits:
            return make_leave_one_group_out_classification_plan(target, groups)
        return make_classification_split_plan(target, n_splits=outer_splits, groups=groups)
    if task_type == "classification":
        return make_classification_split_plan(target, n_splits=outer_splits)
    return make_split_plan(n_samples, n_splits=outer_splits, groups=groups)


def fold_validation_chain(
    nodes: Mapping[str, str],
    edges: Sequence[WorkflowEdge],
    evaluator_id: str,
    *,
    holdout: Mapping[str, Any] | None = None,
) -> tuple[str, list[str]] | None:
    """Return ``(boundary_node_id, chain_node_ids)`` for an evaluator, or ``None``.

    ``None`` means the evaluator is not a fold-validated terminal: it has an
    explicit reference-value edge (the scientist chose local scoring) or it
    is not a supervised evaluator. A malformed chain raises instead.
    """

    if nodes.get(evaluator_id) not in _EVALUATOR_TYPES:
        return None
    if any(edge.to_node == evaluator_id and edge.to_input == "y_true" for edge in edges):
        return None
    chain = [evaluator_id]
    current = evaluator_id
    while True:
        incoming = [edge for edge in edges if edge.to_node == current]
        if len(incoming) != 1:
            raise SheetFoldValidationError(
                "Cross-validation with the campaign folds needs one unbranched chain from the data to the evaluator"
            )
        upstream = incoming[0].from_node
        if holdout is not None and upstream == holdout["split_node_id"]:
            if nodes.get(upstream) != "data.train_test_split" or incoming[0].from_output != "X_train":
                raise SheetFoldValidationError("Campaign cross-validation must start from the retained training rows")
            return upstream, list(reversed(chain))
        if nodes.get(upstream) in _BOUNDARY_TYPES:
            # Target attachment is a boundary only if its input was not fitted
            # globally. Otherwise preprocessing would escape fold isolation.
            from spectra_sherpa.app.services.dag.node_base import node_registry
            from spectra_sherpa.execution_contract_vocabulary import LifecycleKind

            pending = [edge.from_node for edge in edges if edge.to_node == upstream]
            seen: set[str] = set()
            while pending:
                ancestor = pending.pop()
                if ancestor in seen:
                    continue
                seen.add(ancestor)
                metadata = node_registry.get_metadata(nodes[ancestor])
                lifecycle = metadata.resolved_execution_contract().payload["lifecycle_kind"]
                if lifecycle in {LifecycleKind.FITTED_TRANSFORM.value, LifecycleKind.FITTED_MODEL.value}:
                    raise SheetFoldValidationError(
                        "Move fitted preprocessing after target attachment so it is fitted inside each validation fold."
                    )
                pending.extend(edge.from_node for edge in edges if edge.to_node == ancestor)
            return upstream, list(reversed(chain))
        if upstream in chain or upstream not in nodes:
            raise SheetFoldValidationError("The analysis chain is not connected to a data source")
        chain.append(upstream)
        current = upstream


def _supervised_inputs(dataset: SherpaDataset) -> tuple[np.ndarray, np.ndarray | None, str | None]:
    """Return target, groups and dataset identity exactly as a campaign binds them."""

    from spectra_sherpa.app.services.dag.supervision_binding import bind_sample_table_supervision
    from spectra_sherpa.core.target_authority import admit_target_authority

    record = dataset.meta.get("supervision_binding")
    if isinstance(record, Mapping):
        authority = admit_target_authority(record.get("target_authority"), optional=False)
        binding = bind_sample_table_supervision(
            dataset,
            target_column=authority.column,
            target_type=authority.target_type,
            group_column=record.get("group_column"),
            target_authority=authority,
        )
        if binding.digest != record.get("supervision_binding_sha256"):
            raise SheetFoldValidationError("The sheet's sample-table supervision changed since it was attached")
        return binding.target, binding.groups, binding.digest
    if dataset.target is None:
        raise SheetFoldValidationError("Cross-validation needs a target on the sheet's data")
    return np.asarray(dataset.target), None, None


def curated_specimen_groups(dataset: SherpaDataset) -> tuple[str, list[str]] | None:
    """Identify repeated specimens only for exact, complete bundled member receipts."""
    from spectra_sherpa.app.lib.local_example_pack import curated_specimen_columns, curated_specimen_ids

    authority = dataset.get_extra("ingestion.authority")
    members = authority.get("source_members") if isinstance(authority, dict) else None
    if (
        not isinstance(members, list)
        or not members
        or any(not isinstance(member, dict) or not isinstance(member.get("sha256"), str) for member in members)
    ):
        return None
    columns = curated_specimen_columns([member["sha256"] for member in members])
    if not columns:
        return None
    table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else None
    identities = curated_specimen_ids(table or {}, columns, dataset.n_samples)
    if len(set(identities)) == len(identities):
        return None
    return " + ".join(columns), identities


def _campaign_groups(dataset: SherpaDataset, column: str, attached):
    table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else None
    # Single columns keep their native type. Only a curated composite uses
    # joined labels, and only with matching source receipts.
    try:
        curated = curated_specimen_groups(dataset) if " + " in column else None
    except ValueError as exc:
        raise SheetFoldValidationError("The retained specimen grouping is incomplete") from exc
    if curated and curated[0] == column:
        labels = curated[1]
    elif table and column in table:
        labels = table[column]
    else:
        raise SheetFoldValidationError("The campaign grouping column is missing")
    if attached is not None and not np.array_equal(attached, labels):
        raise SheetFoldValidationError("The campaign grouping differs from the attached groups")
    return np.asarray(labels)


def has_campaign_exclusions(dataset: object) -> bool:
    return isinstance(dataset, SherpaDataset) and any(
        axis is not None and axis.include_mask is not None and not np.all(axis.include_mask)
        for axis in (dataset.sample_axis, dataset.get_feature_axis())
    )


def _active_campaign_input(source: SherpaDataset) -> SherpaDataset:
    """Mirror the worker's ordered row and variable selection, retaining supervision."""
    from .sample_subset_supervision import rebind_sample_subset_supervision
    from .supervision_binding import rebind_sample_preserving_supervision

    selected = source
    for dimension, axis in enumerate((source.sample_axis, source.get_feature_axis())):
        if axis is None or axis.include_mask is None or np.all(axis.include_mask):
            continue
        indices = np.flatnonzero(axis.include_mask)
        if not len(indices):
            raise SheetFoldValidationError("The campaign selection excludes every sample or feature")
        previous = selected
        if dimension == 0:
            selected = previous[indices, :]
            rebind_sample_subset_supervision(previous, selected)
        else:
            selected = previous[:, indices]
            rebind_sample_preserving_supervision(previous, selected)
    return selected


def selected_holdout_features(training: SherpaDataset, test: SherpaDataset) -> SherpaDataset:
    """Apply only the verified training feature selection to the retained test rows."""
    mask = getattr(training.get_feature_axis(), "include_mask", None)
    if mask is None or np.all(mask) or not np.array_equal(mask, getattr(test.get_feature_axis(), "include_mask", None)):
        raise SheetFoldValidationError("Held-out features differ from the verified campaign selection")
    if (
        test.sample_axis is not None
        and test.sample_axis.include_mask is not None
        and not np.all(test.sample_axis.include_mask)
    ):
        raise SheetFoldValidationError("The retained held-out membership cannot be changed")
    return _active_campaign_input(test)


def prepare_sheet_fold_validation(
    plan: SheetFoldValidationPlan,
    chain_nodes: Sequence[WorkflowNode],
    chain_edges: Sequence[WorkflowEdge],
    dataset: object,
) -> tuple[dict[str, Any], dict[str, Any], SplitPlan]:
    """Admit the chain, rebuild the recorded folds and issue the fold capability.

    Returns picklable inputs for :func:`run_sheet_fold_validation`, which is
    the scientific step and runs wherever the executor runs other nodes.
    """

    graph, capability, split, _ = prepare_sheet_inputs(plan, chain_nodes, chain_edges, dataset)
    return graph, capability, split


def prepare_sheet_inputs(
    plan: SheetFoldValidationPlan,
    chain_nodes: Sequence[WorkflowNode],
    chain_edges: Sequence[WorkflowEdge],
    dataset: object,
) -> tuple[dict[str, Any], dict[str, Any], SplitPlan, SherpaDataset]:
    """Return the verified boundary dataset for both the visible fit and its fold scorer."""
    from spectra_sherpa.app.services.dag.spectral_capability import SpectralDatasetCapability
    from spectra_sherpa.app.services.dag.validation_graph import ValidationGraphError, admit_validation_graph

    if not isinstance(dataset, SherpaDataset):
        raise SheetFoldValidationError("Cross-validation needs the sheet's spectral dataset at its data boundary")
    _ensure_type_registry()
    try:
        graph = admit_validation_graph(list(chain_nodes), list(chain_edges))
    except ValidationGraphError as exc:
        raise SheetFoldValidationError(
            f"This analysis chain cannot be cross-validated with the campaign folds: {exc}"
        ) from exc
    masked = has_campaign_exclusions(dataset)
    if masked:
        if plan.dataset_content_digest is None:
            raise SheetFoldValidationError(
                "Cross-validation with the campaign folds needs every sample and feature included "
                "unless the retained campaign verifies the exact selection"
            )
        dataset = _active_campaign_input(dataset)
    target, groups, dataset_ref_digest = _supervised_inputs(dataset)
    if plan.task_type == "classification" and target.dtype.kind == "O":
        # File selection keeps missing cells distinct from literal class names.
        # Match campaign admission before issuing the worker's Unicode vector.
        from spectra_sherpa.app.lib.collection_assembly import lossless_sample_table_scalar

        try:
            labels = [lossless_sample_table_scalar(value) for value in target]
        except (TypeError, ValueError) as exc:
            raise SheetFoldValidationError("Campaign class labels must be exact non-empty strings") from exc
        if any(not isinstance(value, str) or not value for value in labels):
            raise SheetFoldValidationError("Campaign class labels must be exact non-empty strings")
        target = np.asarray(labels, dtype=str)
        if target.tolist() != labels:
            raise SheetFoldValidationError("Campaign class labels must round-trip exactly")
    if plan.group_column:
        groups = _campaign_groups(dataset, plan.group_column, groups)
    study = evaluator_design(graph)
    if study:
        from .study_validation import require_independent_study

        params = graph.nodes[-1].parameters
        table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else {}
        column = params.get("group_column")
        if column:
            if column not in table or (groups is not None and not np.array_equal(groups, table[column])):
                raise SheetFoldValidationError(
                    "The evaluator grouping column is missing or differs from attached groups"
                )
            groups = table[column]
        try:
            require_independent_study(
                dataset, groups, published_folds=table.get(params.get("fold_column")) if study == "published" else None
            )
        except ValueError as exc:
            raise SheetFoldValidationError(str(exc)) from exc
    if any(
        node.operation_id == "model.fitted_pls" and node.parameters.get("component_fit_mode") == "one_standard_error"
        for node in graph.nodes
    ):
        from spectra_sherpa.app.services.dag.nodes.modeling.component_validation import cv_unavailable_reason
        from spectra_sherpa.core.specimen_independence import independence_violations

        reason = cv_unavailable_reason(dataset)
        if reason:
            raise SheetFoldValidationError(reason)
        violations = independence_violations(
            dataset.sample_axis.sample_table if dataset.sample_axis is not None else None,
            n_samples=dataset.n_samples,
            target_type="continuous",
            target_names=dataset.target_context.target_names or (),
            groups=groups,
        )
        if violations:
            raise SheetFoldValidationError(violations[0].message)
    try:
        split = reconstruct_split_plan(
            graph=graph,
            task_type=plan.task_type,
            n_samples=int(dataset.shape[0]),
            outer_splits=plan.outer_splits,
            target=target,
            groups=groups,
        )
    except ValueError as exc:
        raise SheetFoldValidationError(f"The campaign folds cannot be rebuilt from this data: {exc}") from exc
    if plan.group_column and split.digest != plan.split_digest:
        raise SheetFoldValidationError("The reconstructed grouped folds differ from the saved campaign plan")
    if study and split.digest != plan.split_digest:
        raise SheetFoldValidationError("The visible evaluator fold assignment differs from the saved campaign plan")
    feature_axis = dataset.get_feature_axis()
    # The same minimal projection a campaign dispatch scores: spectra, target and
    # feature axis. Sample-table columns never become fold inputs.
    features = np.asarray(dataset.X)
    if plan.group_column or masked:
        # The grouped plan records the worker's numeric projection. Preserve
        # the exact prior projection for historical /1 and /2 plans.
        features = features.astype(np.float64, copy=False)
        target = np.asarray(target, dtype=np.float64 if plan.task_type == "regression" else None)
        if target.shape == (dataset.n_samples, 1):
            target = target[:, 0]
    fold_dataset = SherpaDataset(X=features, target=target, feature_axis=feature_axis)
    capability = SpectralDatasetCapability.from_dataset(
        fold_dataset,
        custody_id="workbench-sheet-fold-validation",
        dataset_ref_digest=dataset_ref_digest,
        split_plan_digest=split.digest,
        groups=groups,
    )
    if masked and (capability.content_digest != plan.dataset_content_digest or split.digest != plan.split_digest):
        raise SheetFoldValidationError("The active samples or features differ from the recorded campaign selection")
    return graph.as_dict(), dict(capability.to_wire()), split, dataset


def _ensure_type_registry() -> None:
    """A spawned worker starts without the application's loaded type registry."""

    from pathlib import Path

    from spectra_sherpa.app.types import type_registry

    if not type_registry.is_loaded:
        type_registry.load(Path(__file__).resolve().parents[2] / "types")


def run_sheet_fold_validation(graph_wire: dict[str, Any], capability_wire: dict[str, Any], split: SplitPlan) -> dict:
    """Worker-pool entry point: a fresh process has no running event loop."""

    return asyncio.run(run_sheet_fold_validation_async(graph_wire, capability_wire, split))


async def run_sheet_fold_validation_async(
    graph_wire: dict[str, Any], capability_wire: dict[str, Any], split: SplitPlan
) -> dict:
    """Re-admit the chain and capability, then score every recorded fold."""

    import spectra_sherpa.app.services.dag.nodes.classification  # noqa: F401
    import spectra_sherpa.app.services.dag.nodes.classification_evaluator_node  # noqa: F401
    import spectra_sherpa.app.services.dag.nodes.modeling  # noqa: F401
    import spectra_sherpa.app.services.dag.nodes.preprocessing  # noqa: F401
    import spectra_sherpa.app.services.dag.nodes.regression_evaluator_node  # noqa: F401
    from spectra_sherpa.app.services.dag.fold_graph_executor import execute_candidate_validation
    from spectra_sherpa.app.services.dag.spectral_capability import SpectralDatasetCapability
    from spectra_sherpa.app.services.dag.validation_graph import validation_graph_from_dict

    _ensure_type_registry()
    graph = validation_graph_from_dict(graph_wire)
    capability = SpectralDatasetCapability.from_wire(capability_wire)
    if evaluator_design(graph) and split.n_samples <= 100_000:
        from .fold_graph_executor import execute_candidate_validation_with_local_regression_rows

        execution, rows = await execute_candidate_validation_with_local_regression_rows(graph, capability, split)
        return {
            **execution.as_dict(),
            "validation_execution_digest": execution.digest,
            "local_rows": {key: rows[key] for key in ("observations", "predictions")},
        }
    execution = await execute_candidate_validation(graph, capability, split)
    return {**execution.as_dict(), "validation_execution_digest": execution.digest}


def sheet_fold_validation_result(
    plan: SheetFoldValidationPlan, execution: Mapping[str, Any], *, split: SplitPlan, dataset=None
):
    """Project a fold execution onto the evaluator's ordinary result ports."""

    from spectra_sherpa.app.services.dag.node_base import NodeResult

    scope = {
        "schema_version": SHEET_FOLD_VALIDATION_RESULT_VERSION,
        "scope": "cross_validation",
        "development_population": "retained_training_partition" if plan.holdout else "source_population",
        "held_out_rows_excluded": len(plan.holdout["test_indices"]) if plan.holdout else 0,
        "source_run_id": plan.holdout["source_run_id"] if plan.holdout else None,
        "origin": plan.origin,
        "method": split.method,
        "n_folds": len(split.folds),
        "split_digest": split.digest,
        "origin_split_digest": plan.split_digest,
        "data_identity": (
            "verified_same"
            if plan.dataset_content_digest is not None
            and execution.get("capability_content_digest") == plan.dataset_content_digest
            else "unknown"
        ),
        "same_fold_indices": split.digest == plan.split_digest,
        "origin_dataset_content_digest": plan.dataset_content_digest,
        "evaluated_dataset_content_digest": execution.get("capability_content_digest"),
        "comparison_notice": (
            "Original data identity and fold assignment verified."
            if plan.dataset_content_digest is not None
            and execution.get("capability_content_digest") == plan.dataset_content_digest
            and split.digest == plan.split_digest
            else "New cross-validation evaluation; original sample identity or fold membership is not verified."
        ),
        "fold_metrics": [fold["metrics"] for fold in execution["folds"]],
        "validation_execution_digest": execution["validation_execution_digest"],
    }
    receipt = {
        "schema_version": "spectrasherpa-population-authority/1",
        "role": "cross_validation",
        "population": None,
        "fitted_populations": [],
        "qualification": "fold_executor_verified",
    }
    metrics = {"task_type": execution["task_type"], **execution["metrics"], "fold_validation": scope}
    metrics["population_authority"] = receipt
    outputs = {"default": metrics}
    if "local_rows" in execution:
        from .regression_comparison import build_regression_comparison

        rows = execution["local_rows"]
        outputs["comparison"] = build_regression_comparison(
            rows["observations"],
            rows["predictions"],
            role="cross_validation",
            sample_dataset=dataset,
            target_names=dataset.target_context.target_names if dataset is not None else None,
        )
    return NodeResult(
        outputs=outputs,
        diagnostics={"fold_validation": scope, "population_authority": receipt},
    )


__all__ = [
    "SHEET_FOLD_VALIDATION_VERSION",
    "SheetFoldValidationError",
    "SheetFoldValidationPlan",
    "fold_validation_chain",
    "prepare_sheet_fold_validation",
    "reconstruct_split_plan",
    "run_sheet_fold_validation",
    "sheet_fold_validation_result",
]
