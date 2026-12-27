"""Nested cross-validation of a weighted blend of regression models.

A blend averages the predictions of two or three models. Its weights are a
fitted choice, so scoring a blend on the rows that chose the weights is
optimistic. This evaluator keeps the two apart. For every outer fold it builds
inner out-of-fold predictions from the training rows, picks the weights with
the highest inner R², refits each member on all training rows and predicts the
held-out rows once. Band selection, scaling and model fitting use training rows
only. Preprocessing that needs no fitting stays visible in the graph upstream.

It evaluates a modelling recipe on one cohort. It does not emit a deployable
model.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from copy import deepcopy
from types import SimpleNamespace
from typing import Any

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.feature_selection import f_regression
from sklearn.kernel_ridge import KernelRidge
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

from spectra_sherpa.app.lib.sherpa_dataset import Provenance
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
from spectra_sherpa.core import specimen_independence
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)

from . import component_validation, pls_core

SCHEMA_VERSION = "spectrasherpa-blended-cv/1"
INPUT_PORTS = ("default", "second", "third")
MAX_SAMPLES = 2_000
MAX_TREES = 500
_MAX_SEED = 2**32 - 1
_TREES = {"extra_trees": ExtraTreesRegressor, "random_forest": RandomForestRegressor}
# Closed model schemas: every field is required, so a saved graph never relies on a library default.
_MODEL_FIELDS = {
    "pls": {"n_components"},
    "kernel_ridge": {"alpha", "gamma"},
    "linear_svr": {"C", "epsilon"},
    "extra_trees": {"n_estimators", "max_depth", "min_samples_leaf", "max_features"},
    "random_forest": {"n_estimators", "max_depth", "min_samples_leaf", "max_features"},
}


def _whole(value: object, name: str, lower: int, upper: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not lower <= value <= upper:
        raise ValueError(f"{name} must be a whole number from {lower} to {upper}")
    return value


def _real(value: object, name: str, lower: float, upper: float, *, open_lower: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if not lower <= value <= upper or (open_lower and value == lower):
        raise ValueError(f"{name} must be {'above' if open_lower else 'at least'} {lower:g} and at most {upper:g}")
    return float(value)


def _closed(value: object, fields: set[str], name: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or set(value) != fields:
        raise ValueError(f"{name} must contain exactly {sorted(fields)}")
    return value


def _canonical_model(value: object, name: str) -> dict[str, object]:
    family = value.get("family") if isinstance(value, Mapping) else None
    if not isinstance(family, str) or family not in _MODEL_FIELDS:
        raise ValueError(f"{name} family must be one of {sorted(_MODEL_FIELDS)}")
    model = _closed(value, _MODEL_FIELDS[family] | {"family"}, f"{name} {family} model")
    if family == "pls":
        return {"family": family, "n_components": _whole(model["n_components"], f"{name} n_components", 1, 30)}
    if family == "kernel_ridge":
        return {
            "family": family,
            "alpha": _real(model["alpha"], f"{name} alpha", 0.0, 1e6, open_lower=True),
            "gamma": _real(model["gamma"], f"{name} gamma", 0.0, 1e6, open_lower=True),
        }
    if family == "linear_svr":
        return {
            "family": family,
            "C": _real(model["C"], f"{name} C", 0.0, 1e6, open_lower=True),
            "epsilon": _real(model["epsilon"], f"{name} epsilon", 0.0, 1e6),
        }
    depth = model["max_depth"]
    return {
        "family": family,
        "n_estimators": _whole(model["n_estimators"], f"{name} n_estimators", 1, MAX_TREES),
        "max_depth": None if depth is None else _whole(depth, f"{name} max_depth", 1, 100),
        "min_samples_leaf": _whole(model["min_samples_leaf"], f"{name} min_samples_leaf", 1, 100),
        "max_features": _real(model["max_features"], f"{name} max_features", 0.0, 1.0, open_lower=True),
    }


DEFAULT_MEMBERS: list[dict[str, object]] = [
    {
        "input": "default",
        "row_norm": "none",
        "bin_channels": 1,
        "band_channels": 0,
        "model": {"family": "pls", "n_components": 3},
    },
    {
        "input": "default",
        "row_norm": "none",
        "bin_channels": 1,
        "band_channels": 0,
        "model": {
            "family": "extra_trees",
            "n_estimators": 100,
            "max_depth": None,
            "min_samples_leaf": 2,
            "max_features": 0.5,
        },
    },
]


def canonical_blended_cv_parameters(parameters: dict[str, object]) -> dict[str, object]:
    """Return the closed blend definition. Nothing is repaired or guessed."""

    defaults: dict[str, object] = {
        "members": deepcopy(DEFAULT_MEMBERS),
        "folds": 5,
        "inner_folds": 5,
        "strata": 5,
        "random_seed": 42,
        "inner_seed_offset": 1000,
        "weight_step": 0.05,
        "minimum_weight": 0.0,
    }
    unknown = set(parameters) - set(defaults)
    if unknown:
        raise ValueError(f"blended cross-validation does not accept {sorted(unknown)}")
    resolved = {**defaults, **parameters}
    members = resolved["members"]
    if not isinstance(members, list) or not 2 <= len(members) <= 3:
        raise ValueError("members must list two or three models")
    canonical_members = []
    for number, item in enumerate(members, start=1):
        name = f"member {number}"
        member = _closed(item, {"input", "row_norm", "bin_channels", "band_channels", "model"}, name)
        if member["input"] not in INPUT_PORTS:
            raise ValueError(f"{name} input must be one of {list(INPUT_PORTS)}")
        if member["row_norm"] not in {"none", "l2", "snv"}:
            raise ValueError(f"{name} row_norm must be none, l2 or snv")
        canonical_members.append(
            {
                "input": member["input"],
                "row_norm": member["row_norm"],
                "bin_channels": _whole(member["bin_channels"], f"{name} bin_channels", 1, 1000),
                "band_channels": _whole(member["band_channels"], f"{name} band_channels", 0, 10_000),
                "model": _canonical_model(member["model"], name),
            }
        )
    step = _real(resolved["weight_step"], "weight_step", 0.01, 0.5)
    if not math.isclose(1.0 / step, round(1.0 / step), abs_tol=1e-9):
        raise ValueError("weight_step must divide 1 evenly, for example 0.01, 0.02 or 0.05")
    minimum = _real(resolved["minimum_weight"], "minimum_weight", 0.0, 1.0 / len(members))
    if not math.isclose(minimum / step, round(minimum / step), abs_tol=1e-9):
        raise ValueError("minimum_weight must be a multiple of weight_step")
    seed = _whole(resolved["random_seed"], "random_seed", 0, _MAX_SEED)
    offset = _whole(resolved["inner_seed_offset"], "inner_seed_offset", 0, 1_000_000)
    folds = _whole(resolved["folds"], "folds", 2, 20)
    inner_folds = _whole(resolved["inner_folds"], "inner_folds", 2, 20)
    if seed + max(offset + folds, 100 * folds + inner_folds) + len(members) > _MAX_SEED:
        raise ValueError("random_seed leaves no room for the seeds derived from it")
    return {
        "members": canonical_members,
        "folds": folds,
        "inner_folds": inner_folds,
        "strata": _whole(resolved["strata"], "strata", 1, 20),
        "random_seed": seed,
        "inner_seed_offset": offset,
        "weight_step": step,
        "minimum_weight": minimum,
    }


def blend_weights(members: int, *, step: float, minimum: float) -> np.ndarray:
    """Every weight vector on the grid that sums to one, first member ascending."""

    total, lowest = round(1.0 / step), round(minimum / step)
    grid = [
        (*head, total - sum(head))
        for head in itertools.product(range(lowest, total + 1), repeat=members - 1)
        if total - sum(head) >= lowest
    ]
    return np.asarray(grid, dtype=np.float64) / total


def response_strata(y: np.ndarray, strata: int) -> np.ndarray:
    """Equal-count response bands. Ties keep their row order."""

    ranks = np.empty(len(y), dtype=np.int64)
    ranks[np.argsort(y, kind="stable")] = np.arange(len(y))
    return ranks * strata // len(y)


def _block_edges(dataset: Any) -> list[tuple[int, int]]:
    """Channel blocks that were measured apart, so a bin never averages across a gap."""

    merge = (getattr(dataset, "extra", None) or {}).get("feature_merge")
    if isinstance(merge, Mapping) and isinstance(merge.get("blocks"), list):
        edges = [(int(block["start"]), int(block["stop"])) for block in merge["blocks"]]
        position = 0
        for start, stop in edges:
            if start != position or stop <= start:
                break
            position = stop
        else:
            if position == int(dataset.n_features):
                return edges
        raise ValueError("Merged feature blocks do not match the channel count")
    return [(0, int(dataset.n_features))]


def _member_matrix(dataset: Any, member: Mapping[str, Any]) -> np.ndarray:
    """Row scaling, then channel binning. Neither looks at another row."""

    X = np.asarray(dataset.X, dtype=np.float64)
    if member["row_norm"] == "l2":
        size = np.linalg.norm(X, axis=1, keepdims=True)
        if not np.all(size > 0.0):
            raise ValueError("L2 row scaling requires non-zero spectra")
        X = X / size
    elif member["row_norm"] == "snv":
        spread = X.std(axis=1, ddof=1, keepdims=True)
        if not np.all(spread > 0.0):
            raise ValueError("SNV row scaling requires spectra that vary across channels")
        X = (X - X.mean(axis=1, keepdims=True)) / spread
    width = int(member["bin_channels"])
    if width == 1:
        return X
    blocks = []
    for start, stop in _block_edges(dataset):
        kept = (stop - start) // width * width
        if kept:
            blocks.append(X[:, start : start + kept].reshape(len(X), -1, width).mean(axis=2))
    if not blocks:
        raise ValueError(f"bin_channels ({width}) is wider than every channel block")
    return np.hstack(blocks)


def _band(X: np.ndarray, y: np.ndarray, width: int) -> tuple[int, int]:
    """Contiguous band around the training rows' strongest univariate F statistic."""

    if width == 0 or width >= X.shape[1]:
        return 0, X.shape[1]
    score = np.nan_to_num(f_regression(X, y, force_finite=True)[0], nan=0.0, posinf=1e12)
    start = max(0, int(np.argmax(score)) - width // 2)
    stop = min(X.shape[1], start + width)
    return max(0, stop - width), stop


def _fit_predict(model: Mapping[str, Any], X: np.ndarray, y: np.ndarray, X_new: np.ndarray, *, seed: int) -> np.ndarray:
    scaler = StandardScaler().fit(X)
    train, new = scaler.transform(X), scaler.transform(X_new)
    options = {key: value for key, value in model.items() if key != "family"}
    family = model["family"]
    if family == "pls":
        fit = pls_core.fit_simpls_exact(train, y.reshape(-1, 1), n_components=options["n_components"], scale=False)
        predicted = fit.predict(new)
    elif family == "kernel_ridge":
        predicted = KernelRidge(kernel="rbf", **options).fit(train, y).predict(new)
    elif family == "linear_svr":
        predicted = SVR(kernel="linear", **options).fit(train, y).predict(new)
    else:
        predicted = _TREES[family](random_state=seed, n_jobs=1, **options).fit(train, y).predict(new)
    result = np.asarray(predicted, dtype=np.float64).reshape(-1)
    if result.shape != (len(X_new),) or not np.isfinite(result).all():
        raise ValueError(f"{family} did not produce one finite prediction per held-out row")
    return result


def _r2(y: np.ndarray, predicted: np.ndarray) -> float:
    return float(1.0 - np.sum((y - predicted) ** 2) / np.sum((y - y.mean()) ** 2))


def _rmse(y: np.ndarray, predicted: np.ndarray) -> float:
    return float(np.sqrt(np.mean((y - predicted) ** 2)))


def _sample_identity(dataset: Any) -> list[str] | None:
    labels = getattr(dataset.sample_axis, "labels", None) if dataset.sample_axis is not None else None
    return None if labels is None else [str(label) for label in labels]


def _require_row_local_history(dataset: Any, name: str) -> None:
    """Refuse a step that learned from the rows this evaluator will hold out."""

    history = list(dataset.provenance)
    merges = [entry for entry in history if entry.op_id == "data.merge_features"]
    if merges:
        blocks = (dataset.extra.get("feature_merge") or {}).get("blocks") or []
        earlier = [Provenance.from_list(block["provenance"]) for block in blocks]
        # One merge keeps the full history of both inputs. A merge of merges does not.
        if len(merges) > 1 or not blocks or any(e.op_id == "data.merge_features" for part in earlier for e in part):
            raise ValueError(f"{name} input: merge at most two inputs, so that every earlier step can be checked")
        history = [entry for part in (history, *earlier) for entry in part if entry.op_id != "data.merge_features"]
    # Explicit column and row choices are fixed settings. They learn nothing from the cohort.
    history = [e for e in history if e.op_id not in {"selection.select_columns", "data.filter_samples"}]
    reason = component_validation.cv_unavailable_reason(SimpleNamespace(provenance=history))
    if reason:
        raise ValueError(f"{name} input cannot be cross-validated here. {reason}")


def _require_independent_rows(dataset: Any) -> None:
    """Folds are drawn by row, so every row must be its own specimen."""

    table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else None
    violations = specimen_independence.independence_violations(
        table,
        n_samples=dataset.n_samples,
        target_type="continuous",
        target_names=dataset.target_context.target_names or (),
    )
    grouped = (dataset.meta.get("supervision_binding") or {}).get("group_column")
    if violations or grouped:
        field = grouped or violations[0].field
        raise ValueError(
            f"This evaluator draws folds by row and cannot keep the groups in {field!r} together. "
            "Use Regression Evaluation with grouped cross-validation, or one row per specimen."
        )


def _admit(inputs: Mapping[str, Any], members: list[dict[str, Any]]) -> tuple[dict[str, Any], np.ndarray]:
    used = {str(member["input"]) for member in members}
    connected = {name for name, value in inputs.items() if value is not None}
    if "default" not in connected:
        raise ValueError("blended cross-validation requires the default input, which carries the response")
    if used - connected:
        raise ValueError(f"members use unconnected inputs {sorted(used - connected)}")
    if connected - used - {"default"}:
        raise ValueError(f"connected inputs {sorted(connected - used - {'default'})} are not used by any member")
    datasets = {name: coerce_to_sherpa(inputs[name], input_name=name) for name in connected}
    base = datasets["default"]
    y = None if base.target is None else np.asarray(base.target, dtype=np.float64)
    if y is not None and y.ndim == 2 and y.shape[1] == 1:
        y = y[:, 0]
    if y is None or y.ndim != 1 or len(y) != base.n_samples or not np.isfinite(y).all():
        raise ValueError("blended cross-validation requires one finite continuous response per row")
    if len(y) > MAX_SAMPLES:
        raise ValueError(f"blended cross-validation admits at most {MAX_SAMPLES:,} rows")
    if float(np.ptp(y)) == 0.0:
        raise ValueError("blended cross-validation requires a response that varies")
    _require_independent_rows(base)
    identity = _sample_identity(base)
    for name, dataset in datasets.items():
        require_active_input(dataset, name=f"blended cross-validation {name} input")
        _require_row_local_history(dataset, name)
        X = np.asarray(dataset.X, dtype=np.float64)
        if X.ndim != 2 or not np.isfinite(X).all():
            raise ValueError(f"{name} input must be a finite two-dimensional matrix")
        if len(X) != len(y) or (name != "default" and (identity is None or _sample_identity(dataset) != identity)):
            raise ValueError(f"{name} input must hold the same labelled samples in the same order as default")
        if name != "default" and dataset.target is not None:
            if not np.array_equal(np.asarray(dataset.target, dtype=np.float64).reshape(-1), y):
                raise ValueError(f"{name} input carries different response values from default")
    return datasets, y


def blended_cv(inputs: Mapping[str, Any], parameters: dict[str, object]) -> dict[str, Any]:
    """Run the declared nested design and return every held-out prediction."""

    resolved: dict[str, Any] = canonical_blended_cv_parameters(parameters)
    members: list[dict[str, Any]] = resolved["members"]
    datasets, y = _admit(inputs, members)
    folds, inner_folds, seed = resolved["folds"], resolved["inner_folds"], resolved["random_seed"]
    if len(y) < folds * inner_folds:
        raise ValueError(f"{len(y)} rows are too few for {folds} outer and {inner_folds} inner folds")
    matrices = [_member_matrix(datasets[member["input"]], member) for member in members]
    weights = blend_weights(len(members), step=resolved["weight_step"], minimum=resolved["minimum_weight"])

    def require_variation(rows: np.ndarray) -> None:
        if float(np.ptp(y[rows])) == 0.0:
            raise ValueError("A training fold holds one response value only; use more strata or fewer folds")

    def member_predictions(train: np.ndarray, new: np.ndarray, tree_seed: int) -> tuple[np.ndarray, list[list[int]]]:
        require_variation(train)
        columns, bands = [], []
        for position, (member, X) in enumerate(zip(members, matrices, strict=True)):
            start, stop = _band(X[train], y[train], member["band_channels"])
            bands.append([start, stop])
            columns.append(
                _fit_predict(
                    member["model"],
                    X[np.ix_(train, range(start, stop))],
                    y[train],
                    X[np.ix_(new, range(start, stop))],
                    seed=tree_seed + position,
                )
            )
        return np.column_stack(columns), bands

    def split(rows: np.ndarray, count: int, split_seed: int):
        labels = response_strata(y[rows], resolved["strata"])
        if np.bincount(labels).min() < count:
            raise ValueError(f"strata hold too few rows for {count} folds; use fewer strata or folds")
        return StratifiedKFold(count, shuffle=True, random_state=split_seed).split(rows, labels)

    blended = np.zeros(len(y))
    alone = np.zeros((len(y), len(members)))
    held_out_fold = np.zeros(len(y), dtype=np.int64)
    evidence = []
    every = np.arange(len(y))
    for fold, (train, test) in enumerate(split(every, folds, seed), start=1):
        require_variation(train)
        inner = np.zeros((len(train), len(members)))
        for number, (fit_rows, score_rows) in enumerate(
            split(train, inner_folds, seed + resolved["inner_seed_offset"] + fold), start=1
        ):
            inner[score_rows] = member_predictions(train[fit_rows], train[score_rows], seed + 100 * fold + number)[0]
        scores = [_r2(y[train], inner @ candidate) for candidate in weights]
        chosen = weights[int(np.argmax(scores))]
        alone[test], bands = member_predictions(train, test, seed + fold)
        blended[test] = alone[test] @ chosen
        held_out_fold[test] = fold
        evidence.append(
            {
                "fold": fold,
                "training_rows": len(train),
                "held_out_rows": len(test),
                "weights": [round(float(value), 6) for value in chosen],
                "inner_r2": max(scores),
                "held_out_rmse": _rmse(y[test], blended[test]),
                "bands": bands,
            }
        )
    context = datasets["default"].target_context
    units = context.target_units or (context.target_units_by_name or {}).get(context.target_name)
    return {
        "schema_version": SCHEMA_VERSION,
        "target": context.target_name,
        "units": units,
        "target_units": units,
        "evaluation_role": "cross_validation",
        "n_samples": len(y),
        "rmse": _rmse(y, blended),
        "r2": _r2(y, blended),
        "mae": float(np.mean(np.abs(y - blended))),
        "members": [
            {**member, "rmse": _rmse(y, alone[:, i]), "r2": _r2(y, alone[:, i])} for i, member in enumerate(members)
        ],
        **{key: value for key, value in resolved.items() if key != "members"},
        "fold_results": evidence,
        "sample_labels": _sample_identity(datasets["default"]),
        "observations": y.tolist(),
        "out_of_fold_predictions": blended.tolist(),
        "held_out_fold": held_out_fold.tolist(),
        "evidence_scope": "nested_cross_validation_of_one_cohort",
        "caution": (
            "Weights and bands were chosen inside each training fold. The model settings were given, so this score "
            "is optimistic if they were tuned on the same samples."
        ),
    }


def execute_blended_cv(inputs: Mapping[str, Any], *, parameters: dict[str, object]) -> NodeResult:
    result = blended_cv(inputs, parameters)
    return NodeResult(
        outputs={
            "default": result,
            "predictions": np.asarray(result["out_of_fold_predictions"], dtype=np.float64).reshape(-1, 1),
        },
        diagnostics={key: result[key] for key in ("rmse", "r2", "mae", "folds", "n_samples")},
    )


@register_node
class BlendedCVNode(Node):
    metadata = NodeMetadata(
        node_type="diagnostics.blended_cv",
        category="validation",
        label="Cross-Validated Model Blend",
        description=(
            "Score a weighted average of two or three regression models by nested cross-validation. Each outer fold "
            "picks the weights, and any spectral band, from its training rows only, then predicts its held-out rows "
            "once. Members can be PLS, kernel ridge, linear SVR, extra trees or random forest, each on its own "
            "preprocessed input. Evaluates a recipe on one cohort; it does not produce a deployable model."
        ),
        policy=NodePolicy(),
        input_types=["SherpaDataset"],
        output_type="dict",
        input_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="First input, with response",
                description="Preprocessed spectra with one continuous response. Its row order defines the samples.",
                accepted_data_roles=["X_spectra", "X_features"],
            ),
            *(
                PortMetadata(
                    name=name,
                    type_ref="spectrasherpa://types/SpectralDataset/1.0",
                    required=False,
                    label=f"{name.capitalize()} input",
                    description="The same samples in the same order, preprocessed differently.",
                    accepted_data_roles=["X_spectra", "X_features"],
                )
                for name in INPUT_PORTS[1:]
            ),
        ],
        output_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/ValidationResult/1.0",
                required=True,
                label="Nested CV result",
                description="Pooled held-out error, each member alone, and the weights and bands of every fold.",
            ),
            PortMetadata(
                name="predictions",
                type_ref="spectrasherpa://types/TargetMatrix/1.0",
                required=True,
                label="Held-out predictions",
                description="One prediction per row, made while that row was held out.",
            ),
        ],
        parameters=[
            NodeParameter(
                name="members",
                label="Models in the blend",
                param_type="json",
                default=deepcopy(DEFAULT_MEMBERS),
                description=(
                    "Two or three {input, row_norm, bin_channels, band_channels, model}. row_norm is none, l2 or snv. "
                    "bin_channels averages neighbouring channels (1 = off). band_channels keeps that many channels "
                    "around the strongest F statistic of the training rows (0 = all). Every model is autoscaled."
                ),
                required=True,
            ),
            NodeParameter(
                name="folds",
                label="Outer folds",
                param_type="number",
                default=5,
                min_value=2,
                max_value=20,
                max_value_reason="Every outer fold repeats the whole inner search.",
                description="Folds that score the blend.",
            ),
            NodeParameter(
                name="inner_folds",
                label="Inner folds",
                param_type="number",
                default=5,
                min_value=2,
                max_value=20,
                max_value_reason="Every inner fold refits every member.",
                description="Folds inside each training set that choose the weights.",
            ),
            NodeParameter(
                name="strata",
                label="Response bands",
                param_type="number",
                default=5,
                min_value=1,
                max_value=20,
                max_value_reason="More bands than this leave too few rows in each.",
                description="Equal-count response bands spread evenly over the folds (1 = plain shuffling).",
            ),
            NodeParameter(
                name="random_seed",
                label="Random seed",
                param_type="number",
                default=42,
                min_value=0,
                max_value=_MAX_SEED,
                max_value_reason="NumPy seeds are unsigned 32-bit integers.",
                description="Seed of the outer folds. Tree seeds derive from it.",
            ),
            NodeParameter(
                name="inner_seed_offset",
                label="Inner seed offset",
                param_type="number",
                default=1000,
                min_value=0,
                max_value=1_000_000,
                max_value_reason="Keeps derived seeds inside NumPy's range.",
                description="Inner folds use random seed + this offset + the outer fold number.",
                category="advanced",
            ),
            NodeParameter(
                name="weight_step",
                label="Weight step",
                param_type="number",
                default=0.05,
                min_value=0.01,
                max_value=0.5,
                max_value_reason="A coarser grid has no intermediate blend.",
                description="Spacing of the candidate weights, which always sum to 1.",
            ),
            NodeParameter(
                name="minimum_weight",
                label="Smallest weight",
                param_type="number",
                default=0.0,
                min_value=0.0,
                max_value=0.5,
                max_value_reason="Two members cannot both exceed one half.",
                description="Lowest weight any member may get.",
            ),
        ],
        canonical_parameter_validator=canonical_blended_cv_parameters,
    )

    async def execute(
        self, input_data: Any = None, default: Any = None, second: Any = None, third: Any = None, **kwargs: Any
    ) -> NodeResult:
        del kwargs
        first = input_data if input_data is not None else default
        return execute_blended_cv(
            {"default": first, "second": second, "third": third}, parameters=dict(self._resolve_params())
        )

    def generate_python(self, inputs: dict[str, str], indent: str = "    ", use_scp: bool = True) -> list[str]:
        del use_scp
        ports = ", ".join(f"{name!r}: {inputs[name]}" for name in INPUT_PORTS if name in inputs)
        return [
            f"{indent}from spectra_sherpa.app.services.dag.nodes.modeling.blended_cv_node import execute_blended_cv",
            f"{indent}results[{self.node_id!r}] = execute_blended_cv(",
            f"{indent}    {{{ports}}}, parameters={dict(self._resolve_params())!r},",
            f"{indent}).outputs",
        ]


bind_stable_execution_contract(
    BlendedCVNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.EVALUATOR,
    implementation_id="spectrasherpa.diagnostics.blended_cv",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 600, "cpu_seconds": 600, "memory_bytes": 2_147_483_648},
    license_id="Apache-2.0",
    help_reference="docs/nodes/selection-validation.md",
    implementation_modules=(component_validation, pls_core, specimen_independence),
    implementation_distributions=("numpy", "scikit-learn"),
    runtime_requirements=(("numpy", "1.26.4"), ("scikit-learn", "1.9.0")),
    citations=(
        pls_core.CITATION,
        "Breiman, Machine Learning 24 (1996) 49-64, doi:10.1007/BF00117832 (stacked regressions)",
        "Geurts, Ernst and Wehenkel, Machine Learning 63 (2006) 3-42, doi:10.1007/s10994-006-6226-1 (extra trees)",
        "Varma and Simon, BMC Bioinformatics 7 (2006) 91, doi:10.1186/1471-2105-7-91 (nested cross-validation)",
    ),
    deterministic=False,
    seed_parameter="random_seed",
    target_access="required",
    group_access="none",
)


__all__ = ["BlendedCVNode", "blend_weights", "blended_cv", "canonical_blended_cv_parameters", "execute_blended_cv"]
