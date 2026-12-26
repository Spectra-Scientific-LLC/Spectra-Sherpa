"""Cross-validated PLS calibration curve with the preprocessing chain refitted inside every fold.

``model.fitted_pls`` can tune its latent-variable count by contiguous k-fold CV
on data that was preprocessed upstream. That refuses population-fitted
transforms (MSC, EMSC), whose reference would otherwise leak the held-out
fold, and it only offers contiguous blocks. This evaluator takes the raw
spectra, the preprocessing steps as declared node specifications, and the
fold design. For each fold it re-runs every step on the training rows only
(reference-based steps are fitted on those rows and applied to the held-out
rows), fits SIMPLS once up to the maximum LV count, and predicts the held-out
rows at every LV. The output is the RMSECV / Q² curve, the LV selected by the
declared rule, and the pooled out-of-fold predictions.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any

import numpy as np
from sklearn.model_selection import GroupKFold, KFold

from spectra_sherpa.app.services.dag.io_contracts import coerce_to_sherpa, require_active_input
from spectra_sherpa.app.services.dag.node_base import (
    Node,
    NodeMetadata,
    NodeParameter,
    NodePolicy,
    NodeResult,
    PortMetadata,
    register_node,
)
from spectra_sherpa.app.services.dag.stable_execution_contract import bind_stable_execution_contract
from spectra_sherpa.core import group_identity
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)

from . import pls_core
from .pls_core import fit_simpls_exact

CV_METHODS = ("contiguous", "venetian", "random", "leave_one_out", "group", "published")
SELECTION_RULES = ("fixed", "minimum", "one_standard_error")
MAX_COMPONENTS = 30
MAX_REPEATS = 50
MAX_STEPS = 8
# Explicit, documented work bound (cells × components × fits). Large enough for
# the bundled multi-instrument Raman sets; the run states it when it refuses.
DEFAULT_WORK_LIMIT = 2_000_000_000
_REFERENCE_FITTED_STEPS = frozenset({"preprocess.msc", "preprocess.emsc"})
_SAMPLE_LOCAL_STEPS = frozenset(
    {
        "preprocess.normalize",
        "preprocess.smooth",
        "preprocess.derivative",
        "preprocess.clip_range",
        "preprocess.clip_floor",
        "preprocess.resample_grid",
        "preprocess.cosmic_ray",
        "baseline.rubberband",
        "baseline.penalized_ls",
    }
)
ALLOWED_STEPS = _SAMPLE_LOCAL_STEPS | _REFERENCE_FITTED_STEPS


def _int(value: object, name: str, lower: int, upper: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not float(value).is_integer():
        raise ValueError(f"{name} must be an integer")
    number = int(value)
    if not lower <= number <= upper:
        raise ValueError(f"{name} must be between {lower} and {upper}")
    return number


def canonical_calibration_cv_parameters(parameters: dict[str, object]) -> dict[str, object]:
    allowed = {
        "preprocessing",
        "cv_method",
        "folds",
        "repeats",
        "random_seed",
        "group_column",
        "max_components",
        "selection_rule",
        "n_components",
        "scale",
        "work_limit",
    }
    unknown = set(parameters) - allowed
    if unknown:
        raise ValueError(f"calibration CV does not accept {sorted(unknown)}")
    steps = parameters.get("preprocessing", [])
    if not isinstance(steps, list) or len(steps) > MAX_STEPS:
        raise ValueError(f"preprocessing must be a list of at most {MAX_STEPS} steps")
    normalized_steps: list[dict[str, object]] = []
    for step in steps:
        if not isinstance(step, dict) or set(step) - {"node_type", "parameters"} or "node_type" not in step:
            raise ValueError("each preprocessing step must be {node_type, parameters}")
        node_type = step["node_type"]
        if node_type not in ALLOWED_STEPS:
            raise ValueError(f"{node_type!r} is not admitted inside calibration CV; admitted: {sorted(ALLOWED_STEPS)}")
        step_parameters = step.get("parameters", {})
        if not isinstance(step_parameters, dict):
            raise ValueError("preprocessing step parameters must be an object")
        normalized_steps.append({"node_type": str(node_type), "parameters": dict(step_parameters)})
    method = parameters.get("cv_method", "contiguous")
    if method not in CV_METHODS:
        raise ValueError(f"cv_method must be one of {list(CV_METHODS)}")
    rule = parameters.get("selection_rule", "one_standard_error")
    if rule not in SELECTION_RULES:
        raise ValueError(f"selection_rule must be one of {list(SELECTION_RULES)}")
    folds = _int(parameters.get("folds", 5), "folds", 2, 100_000)
    repeats = _int(parameters.get("repeats", 1), "repeats", 1, MAX_REPEATS)
    if repeats > 1 and method != "random":
        raise ValueError("repeats are only meaningful for random fold assignment")
    seed = _int(parameters.get("random_seed", 42), "random_seed", 0, 4_294_967_295)
    max_components = _int(parameters.get("max_components", 10), "max_components", 1, MAX_COMPONENTS)
    n_components = _int(parameters.get("n_components", 1), "n_components", 1, MAX_COMPONENTS)
    if rule == "fixed" and n_components > max_components:
        raise ValueError("n_components must not exceed max_components")
    group_column = parameters.get("group_column", "")
    if not isinstance(group_column, str):
        raise ValueError("group_column must be a sample-table column name")
    if method in {"group", "published"} and not group_column:
        raise ValueError("group cross-validation requires group_column")
    scale = parameters.get("scale", False)
    if not isinstance(scale, bool):
        raise ValueError("scale must be a boolean")
    work_limit = _int(parameters.get("work_limit", DEFAULT_WORK_LIMIT), "work_limit", 1, 10**12)
    return {
        "preprocessing": normalized_steps,
        "cv_method": method,
        "folds": folds,
        "repeats": repeats,
        "random_seed": seed,
        "group_column": group_column,
        "max_components": max_components,
        "selection_rule": rule,
        "n_components": n_components,
        "scale": scale,
        "work_limit": work_limit,
    }


def effective_fold_count(n_samples: int, *, method: str, folds: int) -> int:
    """Folds the design actually evaluates (leave-one-out evaluates one per sample)."""

    return int(n_samples) if method == "leave_one_out" else int(folds)


def iter_fold_plan(
    n_samples: int,
    *,
    method: str,
    folds: int,
    repeat: int = 0,
    random_seed: int = 42,
    groups: np.ndarray | None = None,
) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Yield training/held-out index pairs one fold at a time (never all at once)."""

    indices = np.arange(n_samples)
    if method == "leave_one_out":
        for row in range(n_samples):
            yield np.delete(indices, row), indices[row : row + 1]
        return
    if method in {"group", "published"}:
        if groups is None:
            raise ValueError("group cross-validation requires group labels")
        # Validate before string conversion can turn missing IDs into apparently real groups.
        if groups.shape != (n_samples,) or not all(group_identity.valid_group(value) for value in groups):
            raise ValueError("Group cross-validation requires one non-empty, finite group identity per sample")
        text = [isinstance(value, str) for value in groups]
        if any(text) and not all(text):
            raise ValueError("Group cross-validation cannot mix text and numeric group identities")
        # Object dtype avoids rounding large integers through a common floating dtype.
        # Equal numbers (including signed zero) receive the same fold key.
        keys = [group_identity.group_key(v) for v in groups]
        labels, groups = np.unique(np.asarray(keys, dtype=object), return_inverse=True)
        distinct = len(labels)
        if folds > distinct:
            raise ValueError(f"folds ({folds}) exceeds the number of distinct groups ({distinct})")
        if method == "published":
            if distinct != folds:
                raise ValueError("The published fold column must have exactly one label per declared fold")
            for key in range(distinct):
                yield np.flatnonzero(groups != key), np.flatnonzero(groups == key)
            return
        for a, b in GroupKFold(n_splits=folds).split(indices, groups=groups):
            yield np.asarray(a), np.asarray(b)
        return
    if folds > n_samples:
        raise ValueError(f"folds ({folds}) exceeds the number of samples ({n_samples})")
    if method == "venetian":
        for k in range(folds):
            yield np.flatnonzero(indices % folds != k), np.flatnonzero(indices % folds == k)
        return
    shuffle = method == "random"
    splitter = KFold(
        n_splits=folds, shuffle=shuffle, random_state=_repeat_seed(random_seed, repeat) if shuffle else None
    )
    for a, b in splitter.split(indices):
        yield np.asarray(a), np.asarray(b)


def fold_plan(
    n_samples: int,
    *,
    method: str,
    folds: int,
    repeat: int = 0,
    random_seed: int = 42,
    groups: np.ndarray | None = None,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """All training/held-out index pairs for one repeat (small designs and tests)."""

    return list(
        iter_fold_plan(n_samples, method=method, folds=folds, repeat=repeat, random_seed=random_seed, groups=groups)
    )


def _feature_bound(n_features: int, steps: list[dict[str, object]]) -> int:
    """Largest feature count any declared step can produce inside a fold.

    Sample-local steps keep or reduce the feature count, except resampling,
    which can expand it to its grid; an unparsable grid is bounded by the
    resampler's own maximum.
    """

    from spectra_sherpa.app.services.dag.nodes.preprocessing import resample_grid_node

    bound = int(n_features)
    for step in steps:
        if step["node_type"] != "preprocess.resample_grid":
            continue
        parameters = step["parameters"]
        assert isinstance(parameters, dict)
        try:
            start, stop, grid_step = (float(parameters[key]) for key in ("start", "stop", "step"))
            points = resample_grid_node._grid_point_count(start, stop, grid_step)
        except (KeyError, TypeError, ValueError):
            points = resample_grid_node.MAX_GRID_POINTS
        bound = max(bound, min(max(points, 1), resample_grid_node.MAX_GRID_POINTS))
    return bound


def _repeat_seed(random_seed: int, repeat: int) -> int:
    """Seed of one random repeat, kept inside NumPy's unsigned 32-bit range."""

    return (int(random_seed) + int(repeat)) % 2**32


def _validation_graph(steps: list[dict[str, object]]) -> Any:
    """Admit the declared preprocessing as one canonical validation graph (or None for no steps)."""

    if not steps:
        return None
    from spectra_sherpa.app.services.dag.executor_types import WorkflowEdge, WorkflowNode
    from spectra_sherpa.app.services.dag.validation_graph import admit_validation_graph
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    # A spawned execution worker starts without the application's loaded type
    # registry, and validation-graph admission runs the shared preflight.
    ensure_type_registry_loaded()
    nodes = [
        WorkflowNode(f"cv_step_{position}", str(step["node_type"]), dict(step["parameters"]))  # type: ignore[arg-type]
        for position, step in enumerate(steps)
    ]
    edges = [WorkflowEdge(nodes[i].node_id, nodes[i + 1].node_id) for i in range(len(nodes) - 1)]
    return admit_validation_graph(nodes, edges)


def _capability(dataset: Any) -> Any:
    """Bind the spectra, axis and response (not sample metadata) as the fold capability."""

    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
    from spectra_sherpa.app.services.dag.spectral_capability import SpectralDatasetCapability

    plain = SherpaDataset(
        X=np.asarray(dataset.X, dtype=np.float64),
        feature_axis=dataset.feature_axis.model_copy(deep=True) if dataset.feature_axis is not None else None,
        target=np.asarray(dataset.target, dtype=np.float64),
        units=dataset.units if isinstance(getattr(dataset, "units", None), str) else None,
    )
    return SpectralDatasetCapability.from_dataset(plain, custody_id="calibration-cv")


async def _fold_matrices(
    graph: Any, capability: Any, dataset: Any, train_rows: np.ndarray, test_rows: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Preprocess one fold through the canonical fold executor (fitted steps see training rows only)."""

    if graph is None:
        X = np.asarray(dataset.X, dtype=np.float64)
        return X[train_rows], X[test_rows]
    from spectra_sherpa.app.services.dag.fold_graph_executor import execute_validation_fold
    from spectra_sherpa.app.services.dag.fold_lifecycle import FoldPartition

    partition = FoldPartition.create(
        [int(i) for i in train_rows], [int(i) for i in test_rows], sample_count=int(dataset.n_samples)
    )
    execution = await execute_validation_fold(graph, capability, partition)
    return (
        np.asarray(execution.train_output.X, dtype=np.float64),
        np.asarray(execution.test_output.X, dtype=np.float64),
    )


def _q2(reference: np.ndarray, predicted: np.ndarray) -> float | None:
    total = float(np.sum((reference - reference.mean()) ** 2))
    if total <= 0.0:
        return None
    return float(1.0 - np.sum((predicted - reference) ** 2) / total)


async def calibration_cv(dataset: Any, **parameters: Any) -> dict[str, Any]:
    """Run the declared fold design and return the evaluated curve."""

    resolved = canonical_calibration_cv_parameters(parameters)
    # Explicitly excluded samples or variables are never folded into a calibration.
    require_active_input(dataset, name="calibration CV input")
    if not np.isfinite(np.asarray(dataset.X, dtype=np.float64)).all():
        raise ValueError("calibration CV spectra must be finite; repair or exclude non-finite values first")
    target = getattr(dataset, "target", None)
    if target is None:
        raise ValueError("calibration CV requires a dataset with one continuous response")
    y = np.asarray(target, dtype=np.float64)
    if y.ndim == 2:
        if y.shape[1] != 1:
            raise ValueError("calibration CV requires exactly one response column")
        y = y[:, 0]
    if not np.isfinite(y).all():
        raise ValueError("calibration CV response values must be finite")
    n_samples = int(dataset.n_samples)
    groups = None
    if resolved["cv_method"] in {"group", "published"}:
        table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else None
        column = str(resolved["group_column"])
        if not table or column not in table:
            raise ValueError(f"group column {column!r} is not in the sample table")
        groups = np.asarray(table[column], dtype=object)
    max_components = int(resolved["max_components"])
    repeats = int(resolved["repeats"])
    # Admission uses the folds the design really evaluates: leave-one-out fits one
    # model per sample whatever the folds setting says.
    fold_count = effective_fold_count(n_samples, method=str(resolved["cv_method"]), folds=int(resolved["folds"]))
    # In-fold preprocessing can expand the feature count (resampling), so admission
    # uses the largest width any declared step can produce.
    feature_bound = _feature_bound(int(dataset.n_features), list(resolved["preprocessing"]))  # type: ignore[arg-type]
    work = int(n_samples) * feature_bound * max_components * repeats * max(fold_count, 1)
    if work > int(resolved["work_limit"]):
        raise ValueError(
            f"calibration CV work estimate {work:,} exceeds work_limit {int(resolved['work_limit']):,}; "
            "raise work_limit deliberately or reduce folds, repeats or max_components"
        )

    graph = _validation_graph(list(resolved["preprocessing"]))  # type: ignore[arg-type]
    capability = _capability(dataset) if graph is not None else None
    curves = np.zeros((repeats, max_components))
    q2 = np.zeros((repeats, max_components))
    # One repeat's out-of-fold predictions plus a running sum across repeats, so
    # memory does not grow with the number of repeats.
    pooled_predictions = np.zeros((n_samples, max_components))
    prediction_sum = np.zeros((n_samples, max_components))
    # One-based fold numbers align with observations and predictions in input order.
    # An average over random repeats has no single held-out fold per observation.
    held_out_fold = np.zeros(n_samples, dtype=np.int32) if repeats == 1 else None
    fold_rmse: list[list[list[float]]] = []
    effective_components = max_components
    for repeat in range(repeats):
        plan = iter_fold_plan(
            n_samples,
            method=str(resolved["cv_method"]),
            folds=int(resolved["folds"]),
            repeat=repeat,
            random_seed=int(resolved["random_seed"]),
            groups=groups,
        )
        repeat_fold_rmse: list[list[float]] = []
        evaluated_folds = 0
        pooled_predictions.fill(0.0)
        for train_rows, test_rows in plan:
            evaluated_folds += 1
            if held_out_fold is not None:
                held_out_fold[test_rows] = evaluated_folds
            X_train, X_test = await _fold_matrices(graph, capability, dataset, train_rows, test_rows)
            rank_bound = min(X_train.shape[0] - 1, X_train.shape[1])
            components = min(max_components, rank_bound)
            if components < 1:
                raise ValueError("a training fold is too small to fit one latent variable")
            effective_components = min(effective_components, components)
            model = fit_simpls_exact(
                X_train, y[train_rows].reshape(-1, 1), n_components=components, scale=bool(resolved["scale"])
            )
            row_rmse = []
            for lv in range(1, components + 1):
                prediction = np.asarray(model.predict(X_test, n_components=lv), dtype=np.float64)[:, 0]
                pooled_predictions[test_rows, lv - 1] = prediction
                row_rmse.append(float(np.sqrt(np.mean((prediction - y[test_rows]) ** 2))))
            row_rmse += [float("nan")] * (max_components - components)
            repeat_fold_rmse.append(row_rmse)
        fold_rmse.append(repeat_fold_rmse)
        prediction_sum += pooled_predictions
        for lv in range(max_components):
            residual = pooled_predictions[:, lv] - y
            curves[repeat, lv] = float(np.sqrt(np.mean(residual**2)))
            score = _q2(y, pooled_predictions[:, lv])
            # Q² of exactly zero is a valid baseline-level score; only a constant
            # response (no variance) leaves it undefined.
            q2[repeat, lv] = float("nan") if score is None else score

    limit = effective_components
    rmsecv = curves.mean(axis=0)[:limit]
    q2_mean = q2.mean(axis=0)[:limit]
    per_fold = np.asarray([row for repeat_rows in fold_rmse for row in repeat_rows])[:, :limit]
    fold_mean = per_fold.mean(axis=0)
    fold_se = per_fold.std(axis=0, ddof=1) / math.sqrt(per_fold.shape[0]) if per_fold.shape[0] > 1 else np.zeros(limit)
    minimum = int(np.argmin(rmsecv)) + 1
    rule = str(resolved["selection_rule"])
    if rule == "fixed":
        requested = int(resolved["n_components"])
        if requested > limit:
            raise ValueError(
                f"fixed selection requests {requested} latent variables, but the smallest training fold "
                f"supports at most {limit}; use fewer components or larger training folds"
            )
        selected = requested
    elif rule == "minimum":
        selected = minimum
    else:
        best = int(np.argmin(fold_mean))
        selected = int(np.argmax(fold_mean <= fold_mean[best] + fold_se[best])) + 1
    rows = [
        {
            "components": lv + 1,
            "rmsecv": float(rmsecv[lv]),
            "q2": None if math.isnan(q2_mean[lv]) else float(q2_mean[lv]),
            "rmsecv_repeat_sd": float(curves[:, lv].std(ddof=1)) if repeats > 1 else None,
            "fold_rmse_mean": float(fold_mean[lv]),
            "fold_rmse_standard_error": float(fold_se[lv]),
        }
        for lv in range(limit)
    ]
    return {
        "schema_version": "spectrasherpa-calibration-cv/1",
        "n_samples": n_samples,
        "n_features": int(dataset.n_features),
        "cv_method": resolved["cv_method"],
        "folds": evaluated_folds,
        **({"held_out_fold": held_out_fold.tolist()} if held_out_fold is not None else {}),
        "repeats": repeats,
        "random_seed": resolved["random_seed"] if resolved["cv_method"] == "random" else None,
        "group_column": resolved["group_column"] or None,
        "preprocessing": resolved["preprocessing"],
        "preprocessing_scope": "every step refitted on the training rows of each fold",
        "validation_graph_digest": graph.digest if graph is not None else None,
        "scale": resolved["scale"],
        "selection_rule": rule,
        "selected_components": selected,
        "minimum_rmsecv_components": minimum,
        "selected": rows[selected - 1],
        "curve": rows,
        "fold_rmse": per_fold.tolist(),
        "out_of_fold_predictions": (prediction_sum[:, selected - 1] / repeats).tolist(),
        "observations": y.tolist(),
        "caution": "Cross-validation tunes the model; it is not an independent estimate of prediction error.",
    }


@register_node
class CalibrationCVNode(Node):
    metadata = NodeMetadata(
        node_type="diagnostics.calibration_cv",
        category="validation",
        label="Cross-Validated Calibration Curve",
        description=(
            "PLS RMSECV and Q² for every latent-variable count, with the listed preprocessing refitted inside "
            "each fold (MSC and EMSC are fitted on the fold's training rows). Fold designs: contiguous blocks, "
            "venetian blinds, seeded random (with repeats), leave-one-out, or whole groups from a sample-table "
            "column. Selects the LV count by a fixed value, the minimum, or the one-standard-error rule."
        ),
        policy=NodePolicy(),
        input_types=["SpectralDataset"],
        output_type="dict",
        input_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="Raw spectra with response",
                description="Unpreprocessed spectra and one continuous response; preprocessing is declared below.",
                accepted_data_roles=["X_spectra", "X_features"],
            )
        ],
        output_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/ValidationResult/1.0",
                required=True,
                label="CV curve",
                description="RMSECV/Q² per LV, selected LV, fold design and out-of-fold predictions.",
            )
        ],
        parameters=[
            NodeParameter(
                name="preprocessing",
                label="Preprocessing steps (refitted per fold)",
                param_type="json",
                default=[],
                description="Ordered list of {node_type, parameters}; admitted: MSC, EMSC and sample-local steps.",
            ),
            NodeParameter(
                name="cv_method",
                label="Fold design",
                param_type="select",
                default="contiguous",
                options=[
                    {"label": "Contiguous blocks", "value": "contiguous"},
                    {"label": "Venetian blinds", "value": "venetian"},
                    {"label": "Random (seeded)", "value": "random"},
                    {"label": "Leave-one-out", "value": "leave_one_out"},
                    {"label": "Whole groups", "value": "group"},
                ],
                description="How held-out folds are formed.",
            ),
            NodeParameter(
                name="folds",
                label="Folds",
                param_type="number",
                default=5,
                min_value=2,
                description="Number of folds (ignored for leave-one-out).",
                visible_when={"cv_method": [method for method in CV_METHODS if method != "leave_one_out"]},
            ),
            NodeParameter(
                name="repeats",
                label="Repeats",
                param_type="number",
                default=1,
                min_value=1,
                max_value=MAX_REPEATS,
                max_value_reason="Each repeat refits every fold; fifty repeats already bound Monte-Carlo error.",
                description="Random fold assignments averaged (random design only).",
                visible_when={"cv_method": ["random"]},
            ),
            NodeParameter(
                name="random_seed",
                label="Random seed",
                param_type="number",
                default=42,
                min_value=0,
                max_value=4_294_967_295,
                max_value_reason="NumPy seeds are unsigned 32-bit integers.",
                description="Seed of the first random repeat.",
                visible_when={"cv_method": ["random"]},
            ),
            NodeParameter(
                name="group_column",
                label="Group column",
                param_type="text",
                default="",
                description="Sample-table column whose values are held out together.",
                required=False,
                visible_when={"cv_method": ["group"]},
            ),
            NodeParameter(
                name="max_components",
                label="Maximum LVs",
                param_type="number",
                default=10,
                min_value=1,
                max_value=MAX_COMPONENTS,
                max_value_reason="Thirty latent variables exceed practical calibration rank for bundled data.",
                description="Largest latent-variable count evaluated.",
            ),
            NodeParameter(
                name="selection_rule",
                label="LV selection",
                param_type="select",
                default="one_standard_error",
                options=[
                    {"label": "One standard error", "value": "one_standard_error"},
                    {"label": "Minimum RMSECV", "value": "minimum"},
                    {"label": "Fixed", "value": "fixed"},
                ],
                description="Rule used to report one LV count.",
            ),
            NodeParameter(
                name="n_components",
                label="Fixed LVs",
                param_type="number",
                default=1,
                min_value=1,
                max_value=MAX_COMPONENTS,
                max_value_reason="Bounded by the maximum LV count.",
                description="LV count reported when the rule is Fixed.",
                visible_when={"selection_rule": ["fixed"]},
            ),
            NodeParameter(
                name="scale",
                label="Autoscale X",
                param_type="boolean",
                default=False,
                description="Scale every wavelength to unit variance inside each training fold.",
            ),
            NodeParameter(
                name="work_limit",
                label="Work limit",
                param_type="number",
                default=DEFAULT_WORK_LIMIT,
                min_value=1,
                category="advanced",
                description="Upper bound on samples × features × LVs × folds × repeats; refused above it.",
            ),
        ],
        canonical_parameter_validator=canonical_calibration_cv_parameters,
    )

    async def execute(self, input_data: Any = None, default: Any = None, **kwargs: Any) -> NodeResult:
        del kwargs
        dataset = coerce_to_sherpa(input_data if input_data is not None else default, input_name="input_data")
        result = await calibration_cv(dataset, **dict(self.parameters))
        diagnostics = {
            "selected_components": result["selected_components"],
            "rmsecv": result["selected"]["rmsecv"],
            "q2": result["selected"]["q2"],
            "cv_method": result["cv_method"],
            "folds": result["folds"],
        }
        return NodeResult(outputs={"default": result}, diagnostics=diagnostics)


bind_stable_execution_contract(
    CalibrationCVNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.EVALUATOR,
    implementation_id="spectrasherpa.diagnostics.calibration_cv",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 1800, "cpu_seconds": 1800, "memory_bytes": 4_294_967_296},
    license_id="Apache-2.0",
    help_reference="docs/nodes/selection-validation.md",
    implementation_modules=(pls_core, group_identity),
    implementation_distributions=("numpy", "scikit-learn"),
    runtime_requirements=(("numpy", "1.26.4"), ("scikit-learn", "1.9.0")),
    citations=(
        pls_core.CITATION,
        "Hastie, Tibshirani & Friedman, The Elements of Statistical Learning, 2nd ed., §7.10 (one-standard-error rule)",
        "Eigenvector Research, Using Cross-Validation (venetian blinds, contiguous blocks), "
        "https://wiki.eigenvector.com/index.php?title=Using_Cross-Validation",
    ),
    deterministic=False,
    seed_parameter="random_seed",
    target_access="required",
    group_access="optional",
)


__all__ = ["CalibrationCVNode", "calibration_cv", "canonical_calibration_cv_parameters", "fold_plan"]
