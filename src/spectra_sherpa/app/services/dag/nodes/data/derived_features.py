"""Explicit derived feature tables: band areas, weighted band summaries, metadata covariates.

Each node turns a spectral dataset (or its sample table) into a small, labelled
feature table that keeps the source sample order, targets and identity, so the
result can feed ``data.merge_features`` and the regression models directly.
None of these nodes estimates anything from the response.
"""

from __future__ import annotations

import itertools
import math
from copy import deepcopy
from typing import Any

import numpy as np

from spectra_sherpa.app.lib.sample_identity import require_matching_sample_identity
from spectra_sherpa.app.lib.sherpa_dataset import FeatureAxis, SherpaDataset
from spectra_sherpa.app.services.dag.io_contracts import bind_X
from spectra_sherpa.app.services.dag.meta_helpers import add_processing_step
from spectra_sherpa.app.services.dag.node_base import (
    Node,
    NodeMetadata,
    NodeParameter,
    NodePolicy,
    PortMetadata,
    register_node,
)
from spectra_sherpa.app.services.dag.stable_execution_contract import bind_stable_execution_contract
from spectra_sherpa.execution_contract_vocabulary import (
    DatasetRankPolicy,
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)

_trapezoid = np.trapezoid if hasattr(np, "trapezoid") else np.trapz

_TYPE = "spectrasherpa://types/SpectralDataset/1.0"
MAX_WINDOWS = 64
MAX_METADATA_COLUMNS = 32


# --------------------------------------------------------------------------- shared helpers


def _windows(value: object, *, name: str = "windows") -> list[tuple[float, float]]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name} must be a non-empty list of [lower, upper] pairs")
    if len(value) > MAX_WINDOWS:
        raise ValueError(f"{name} may contain at most {MAX_WINDOWS} windows")
    result: list[tuple[float, float]] = []
    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError(f"each entry in {name} must be a [lower, upper] pair")
        lower, upper = item
        for bound in (lower, upper):
            if isinstance(bound, bool) or not isinstance(bound, (int, float)) or not math.isfinite(bound):
                raise ValueError(f"{name} bounds must be finite numbers")
        if float(lower) >= float(upper):
            raise ValueError(f"{name} lower bound must be strictly less than upper bound")
        result.append((float(lower), float(upper)))
    return result


def _ascending_axis(dataset: SherpaDataset, *, operation: str) -> tuple[np.ndarray, np.ndarray]:
    axis = dataset.feature_axis
    if axis is None or axis.values is None:
        raise ValueError(f"{operation} requires an explicit numeric feature axis")
    include_mask = getattr(axis, "include_mask", None)
    if include_mask is not None and not bool(np.all(np.asarray(include_mask, dtype=bool))):
        raise ValueError(f"{operation} input has excluded features; materialize the active variables first")
    coordinates = np.asarray(axis.values, dtype=np.float64)
    matrix = np.asarray(dataset.X, dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[1] != coordinates.size:
        raise ValueError(f"{operation} requires a two-dimensional spectra matrix matching its axis")
    if coordinates.size < 2 or not np.isfinite(coordinates).all():
        raise ValueError(f"{operation} requires at least two finite axis coordinates")
    differences = np.diff(coordinates)
    if np.all(differences < 0.0):
        return coordinates[::-1], matrix[:, ::-1]
    if not np.all(differences > 0.0):
        raise ValueError(f"{operation} requires a strictly monotonic feature axis")
    return coordinates, matrix


def _window_slice(coordinates: np.ndarray, lower: float, upper: float, *, operation: str) -> np.ndarray:
    if lower < float(coordinates[0]) or upper > float(coordinates[-1]):
        raise ValueError(
            f"{operation} window [{lower:g}, {upper:g}] lies outside the measured axis "
            f"[{coordinates[0]:g}, {coordinates[-1]:g}]"
        )
    inside = np.flatnonzero((coordinates >= lower) & (coordinates <= upper))
    if inside.size < 2:
        raise ValueError(f"{operation} window [{lower:g}, {upper:g}] contains fewer than two axis points")
    return inside


def _feature_table(
    source: SherpaDataset,
    values: np.ndarray,
    names: list[str],
    *,
    title: str,
    operation: str,
    parameters: dict[str, object],
    detail: dict[str, object],
    node_id: str | None,
    units: str | None = None,
) -> SherpaDataset:
    extra = deepcopy(source.extra)
    extra["feature_names"] = names
    extra[operation.replace(".", "_")] = detail
    result = SherpaDataset(
        X=np.asarray(values, dtype=np.float64),
        feature_axis=FeatureAxis(labels=names, title=title),
        sample_axis=source.sample_axis.copy() if source.sample_axis is not None else None,
        target=source.target.copy() if source.target is not None else None,
        target_context=source.target_context.model_copy(deep=True),
        domain=source.domain.model_copy(deep=True),
        descriptive=source.descriptive.model_copy(deep=True),
        source_identity=source.source_identity.model_copy(deep=True),
        source_history=source.source_history.model_copy(deep=True),
        provenance=source.provenance.copy(),
        backend=source.backend,
        title=title,
        units=units,
        extra=extra,
        is_time_series=source.is_time_series,
        data_role="X_features",
    )
    add_processing_step(
        result,
        operation,
        parameters,
        node_id=node_id,
        input_shape=source.shape,
        state_effects=["features_derived"],
    )
    return result


# --------------------------------------------------------------------------- band area


def _band_area_parameters(parameters: dict[str, object]) -> dict[str, object]:
    if set(parameters) - {"windows", "baseline"} or "windows" not in parameters:
        raise ValueError("band-area parameters must contain windows and optional baseline")
    baseline = parameters.get("baseline", "none")
    if baseline not in {"none", "linear"}:
        raise ValueError("band-area baseline must be none or linear")
    return {"windows": [list(w) for w in _windows(parameters["windows"])], "baseline": baseline}


def band_area_values(
    coordinates: np.ndarray, matrix: np.ndarray, windows: list[tuple[float, float]], baseline: str
) -> np.ndarray:
    """Trapezoid area of each window, optionally above the straight line joining the window edges."""

    areas = np.empty((matrix.shape[0], len(windows)), dtype=np.float64)
    for column, (lower, upper) in enumerate(windows):
        inside = _window_slice(coordinates, lower, upper, operation="band-area")
        x = coordinates[inside]
        y = matrix[:, inside]
        if baseline == "linear":
            slope = (y[:, -1] - y[:, 0]) / (x[-1] - x[0])
            y = y - (y[:, :1] + slope[:, None] * (x - x[0]))
        areas[:, column] = _trapezoid(y, x, axis=1)
    if not np.isfinite(areas).all():
        raise ValueError("band-area produced a non-finite area")
    return areas


def band_area(dataset: SherpaDataset, *, windows: list, baseline: str = "none", node_id: str | None = None):
    parameters = _band_area_parameters({"windows": windows, "baseline": baseline})
    resolved = [tuple(w) for w in parameters["windows"]]
    coordinates, matrix = _ascending_axis(dataset, operation="band-area")
    if not np.isfinite(matrix).all():
        raise ValueError("band-area input spectra must contain only finite values")
    areas = band_area_values(coordinates, matrix, resolved, str(parameters["baseline"]))
    axis_units = dataset.feature_axis.units or ""
    names = [f"area {lo:g}-{hi:g}{(' ' + axis_units) if axis_units else ''}" for lo, hi in resolved]
    detail = {
        "windows": [list(w) for w in resolved],
        "baseline": parameters["baseline"],
        "axis_units": axis_units or "unavailable",
        "integration": "trapezoid on the measured points inside each closed window",
    }
    return _feature_table(
        dataset,
        areas,
        names,
        title="Band areas",
        operation="selection.band_area",
        parameters=parameters,
        detail=detail,
        node_id=node_id,
    )


@register_node
class BandAreaNode(Node):
    metadata = NodeMetadata(
        node_type="selection.band_area",
        category="selection",
        label="Band Area",
        description=(
            "Integrate each spectrum over one or more closed axis windows (trapezoid rule on the measured "
            "points). Optional linear baseline: subtract the straight line joining each window's edge "
            "points first. Output: one feature column per window, same samples and targets."
        ),
        policy=NodePolicy(),
        input_types=["SpectralDataset"],
        output_type="SherpaDataset",
        input_ports=[
            PortMetadata(
                name="default",
                type_ref=_TYPE,
                required=True,
                label="Spectra",
                description="Spectra with a finite, strictly monotonic numeric axis.",
                accepted_data_roles=["X_spectra"],
            )
        ],
        output_ports=[
            PortMetadata(
                name="default",
                type_ref=_TYPE,
                required=True,
                label="Band areas",
                description="One labelled feature column per integration window.",
            )
        ],
        parameters=[
            NodeParameter(
                name="windows",
                label="Windows",
                param_type="json",
                default=[[715.0, 750.0]],
                description="List of [lower, upper] windows in the input axis units.",
                required=True,
            ),
            NodeParameter(
                name="baseline",
                label="Baseline under band",
                param_type="select",
                default="none",
                options=[
                    {"label": "None", "value": "none"},
                    {"label": "Linear between window edges", "value": "linear"},
                ],
                description="Subtract a straight line between the window edge points before integrating.",
            ),
        ],
        canonical_parameter_validator=_band_area_parameters,
    )

    async def execute(self, input_data: Any = None, default: Any = None, **kwargs: Any) -> dict[str, SherpaDataset]:
        del kwargs
        dataset = bind_X(input_data if input_data is not None else default, allow_array=False)
        parameters = _band_area_parameters(dict(self.parameters))
        return {"default": band_area(dataset, **parameters, node_id=self.node_id)}


# --------------------------------------------------------------------------- weighted band summary


def _weighted_summary_parameters(parameters: dict[str, object]) -> dict[str, object]:
    if set(parameters) - {"windows", "scale"} or "windows" not in parameters:
        raise ValueError("weighted band summary parameters must contain windows and optional scale")
    scale = parameters.get("scale", "fraction")
    if scale not in {"fraction", "percent"}:
        raise ValueError("weighted band summary scale must be fraction or percent")
    return {"windows": [list(w) for w in _windows(parameters["windows"])], "scale": scale}


def weighted_band_summary(
    reflectance: SherpaDataset,
    weights: SherpaDataset,
    transmittance: SherpaDataset | None = None,
    *,
    windows: list,
    scale: str = "fraction",
    node_id: str | None = None,
) -> SherpaDataset:
    """Weighted mean of R (and T, A = 1 - R - T) over each window, weighted by one supplied spectrum."""

    parameters = _weighted_summary_parameters({"windows": windows, "scale": scale})
    resolved = [tuple(w) for w in parameters["windows"]]
    factor = 100.0 if parameters["scale"] == "percent" else 1.0
    r_axis, r_matrix = _ascending_axis(reflectance, operation="weighted band summary")
    w_axis, w_matrix = _ascending_axis(weights, operation="weighted band summary")
    if w_matrix.shape[0] != 1:
        raise ValueError("weighted band summary weights must be exactly one spectrum")
    if not (np.isfinite(r_matrix).all() and np.isfinite(w_matrix).all()):
        raise ValueError("weighted band summary inputs must contain only finite values")
    if np.any(w_matrix < 0.0):
        raise ValueError("weighted band summary weights must be non-negative")
    w_on_r = np.interp(r_axis, w_axis, w_matrix[0], left=np.nan, right=np.nan)
    t_matrix = None
    if transmittance is not None:
        t_axis, t_matrix = _ascending_axis(transmittance, operation="weighted band summary")
        if t_matrix.shape[0] != r_matrix.shape[0] or not np.allclose(t_axis, r_axis):
            raise ValueError("transmittance must have the same samples and axis as reflectance")
        if not require_matching_sample_identity(reflectance, transmittance):
            raise ValueError("Reflectance and transmittance require matching sample_id columns in the same order")
        if not np.isfinite(t_matrix).all():
            raise ValueError("weighted band summary inputs must contain only finite values")
    columns: list[np.ndarray] = []
    names: list[str] = []
    for lower, upper in resolved:
        inside = _window_slice(r_axis, lower, upper, operation="weighted band summary")
        x = r_axis[inside]
        weight = w_on_r[inside]
        if not np.isfinite(weight).all():
            raise ValueError(f"weights do not cover window [{lower:g}, {upper:g}]")
        denominator = float(_trapezoid(weight, x))
        if denominator <= 0.0:
            raise ValueError(f"weights integrate to zero over window [{lower:g}, {upper:g}]")
        r_mean = _trapezoid(r_matrix[:, inside] * weight, x, axis=1) / denominator
        label = f"{lower:g}-{upper:g}"
        columns.append(r_mean)
        names.append(f"reflectivity {label}")
        if t_matrix is not None:
            t_mean = _trapezoid(t_matrix[:, inside] * weight, x, axis=1) / denominator
            columns += [t_mean, factor - r_mean - t_mean]
            names += [f"transmissivity {label}", f"absorptivity {label}"]
    detail = {
        "windows": [list(w) for w in resolved],
        "scale": parameters["scale"],
        "weights_interpolation": "linear onto the reflectance axis; no extrapolation",
        "absorptivity": "scale - R - T" if t_matrix is not None else "not computed (no transmittance)",
    }
    return _feature_table(
        reflectance,
        np.column_stack(columns),
        names,
        title="Weighted band summaries",
        operation="selection.weighted_band_summary",
        parameters=parameters,
        detail=detail,
        node_id=node_id,
    )


@register_node
class WeightedBandSummaryNode(Node):
    metadata = NodeMetadata(
        node_type="selection.weighted_band_summary",
        category="selection",
        label="Weighted Band Summary",
        description=(
            "Weighted mean reflectance (and, with transmittance, transmissivity and absorptivity = "
            "scale − R − T) over each window, weighted by one supplied spectrum such as a solar "
            "irradiance spectrum."
        ),
        policy=NodePolicy(),
        input_types=["SpectralDataset", "SpectralDataset", "SpectralDataset"],
        output_type="SherpaDataset",
        input_ports=[
            PortMetadata(name="default", type_ref=_TYPE, required=True, label="Reflectance"),
            PortMetadata(
                name="weights",
                type_ref=_TYPE,
                required=True,
                label="Weighting spectrum",
                description="Exactly one non-negative spectrum covering every window.",
            ),
            PortMetadata(
                name="transmittance",
                type_ref=_TYPE,
                required=False,
                label="Transmittance",
                description="Optional; same samples and axis as reflectance.",
            ),
        ],
        output_ports=[PortMetadata(name="default", type_ref=_TYPE, required=True, label="Band summaries")],
        parameters=[
            NodeParameter(
                name="windows",
                label="Windows",
                param_type="json",
                default=[[400.0, 700.0], [700.0, 1700.0]],
                description="List of [lower, upper] windows in the input axis units.",
                required=True,
            ),
            NodeParameter(
                name="scale",
                label="Reflectance scale",
                param_type="select",
                default="fraction",
                options=[{"label": "Fraction (0-1)", "value": "fraction"}, {"label": "Percent", "value": "percent"}],
                description="Scale of the input values; absorptivity is scale − R − T.",
            ),
        ],
        canonical_parameter_validator=_weighted_summary_parameters,
    )

    async def execute(self, default: Any, weights: Any, transmittance: Any = None, **kwargs: Any) -> dict:
        del kwargs
        parameters = _weighted_summary_parameters(dict(self.parameters))
        return {
            "default": weighted_band_summary(
                bind_X(default, allow_array=False),
                bind_X(weights, allow_array=False),
                bind_X(transmittance, allow_array=False) if transmittance is not None else None,
                **parameters,
                node_id=self.node_id,
            )
        }


# --------------------------------------------------------------------------- metadata covariates


def _metadata_parameters(parameters: dict[str, object]) -> dict[str, object]:
    if set(parameters) - {"columns", "degree", "interactions"} or "columns" not in parameters:
        raise ValueError("metadata-features parameters must contain columns, degree and interactions")
    columns = parameters["columns"]
    if not isinstance(columns, list) or any(not isinstance(c, str) or not c for c in columns):
        raise ValueError("columns must be a list of exact sample-table column names")
    if len(set(columns)) != len(columns) or len(columns) > MAX_METADATA_COLUMNS:
        raise ValueError(f"columns must be unique and at most {MAX_METADATA_COLUMNS}")
    degree = parameters.get("degree", 1)
    if isinstance(degree, bool) or not isinstance(degree, int) or degree not in {1, 2, 3}:
        raise ValueError("degree must be 1, 2 or 3")
    interactions = parameters.get("interactions", False)
    if not isinstance(interactions, bool):
        raise ValueError("interactions must be a boolean")
    return {"columns": list(columns), "degree": degree, "interactions": interactions}


def metadata_features(
    dataset: SherpaDataset,
    *,
    columns: list[str],
    degree: int = 1,
    interactions: bool = False,
    node_id: str | None = None,
) -> SherpaDataset:
    """Numeric sample-table columns as features, with optional powers and pairwise products."""

    parameters = _metadata_parameters({"columns": columns, "degree": degree, "interactions": interactions})
    if not parameters["columns"]:
        raise ValueError("metadata-features needs at least one sample-table column")
    table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else None
    if not table:
        raise ValueError("metadata-features requires a sample table")
    # Block before polynomial expansion, including unselected responses in a multi-target table.
    # Fall back to common assignment names for imports without an explicit binding.
    reserved = {
        "sample_id",
        "train",
        "test",
        "validation",
        "holdout",
        "cv_fold",
        "evaluation_role",
        "source_fold",
        "source_partition",
        "provider_phase",
        "fold",
        "fold_id",
        "partition",
        "split",
    }
    for key in ("csv.assignment_column", "csv.target_column"):
        column = dataset.meta.get(key)
        if isinstance(column, str):
            reserved.add(column.strip().casefold())
    context = dataset.target_context
    if context is not None:
        reserved.update(name.strip().casefold() for name in context.response_columns())
    # Older registered snapshots may only retain the full declaration in the admitted source profile.
    profile = dataset.get_extra("analysis.profile")
    if isinstance(profile, dict) and isinstance(profile.get("target_fields"), list):
        reserved.update(name.strip().casefold() for name in profile["target_fields"] if isinstance(name, str))
    base: dict[str, np.ndarray] = {}
    for name in parameters["columns"]:
        if name.strip().casefold() in reserved:
            raise ValueError("Response and evaluation assignment columns cannot be model covariates")
        if name not in table:
            raise ValueError(f"sample-table column {name!r} is not present")
        try:
            values = np.asarray(table[name], dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"sample-table column {name!r} is not numeric") from exc
        if values.shape != (dataset.n_samples,) or not np.isfinite(values).all():
            raise ValueError(f"sample-table column {name!r} must have one finite number per sample")
        base[name] = values
    names: list[str] = []
    out: list[np.ndarray] = []
    for name, values in base.items():
        for power in range(1, int(parameters["degree"]) + 1):
            names.append(name if power == 1 else f"{name}^{power}")
            out.append(values**power)
    if parameters["interactions"]:
        for left, right in itertools.combinations(base, 2):
            names.append(f"{left}×{right}")
            out.append(base[left] * base[right])
    detail = {
        "columns": parameters["columns"],
        "degree": parameters["degree"],
        "interactions": parameters["interactions"],
        "scaling": "none; values are exactly the sample-table numbers and their products",
    }
    return _feature_table(
        dataset,
        np.column_stack(out),
        names,
        title="Metadata covariates",
        operation="data.metadata_features",
        parameters=parameters,
        detail=detail,
        node_id=node_id,
    )


@register_node
class MetadataFeaturesNode(Node):
    metadata = NodeMetadata(
        node_type="data.metadata_features",
        category="data",
        label="Metadata Covariates",
        description=(
            "Turn numeric sample-table columns (for example drying time or temperature) into feature "
            "columns, with optional powers and pairwise interaction products. Combine with spectral "
            "scores using Merge Features."
        ),
        policy=NodePolicy(),
        input_types=["SherpaDataset"],
        output_type="SherpaDataset",
        input_ports=[
            PortMetadata(
                name="default",
                type_ref=_TYPE,
                required=True,
                label="Dataset with sample table",
                description="Rows carry the numeric covariates in their sample table.",
            )
        ],
        output_ports=[PortMetadata(name="default", type_ref=_TYPE, required=True, label="Covariates")],
        parameters=[
            NodeParameter(
                name="columns",
                label="Sample-table columns",
                param_type="string_list",
                default=[],
                description="Exact numeric sample-table column names.",
                required=True,
            ),
            NodeParameter(
                name="degree",
                label="Polynomial degree",
                param_type="number",
                default=1,
                min_value=1,
                max_value=3,
                max_value_reason="Higher powers of raw covariates are numerically ill-conditioned without scaling.",
                description="Add powers up to this degree for each column.",
            ),
            NodeParameter(
                name="interactions",
                label="Pairwise interactions",
                param_type="boolean",
                default=False,
                description="Add the product of every pair of selected columns.",
            ),
        ],
        canonical_parameter_validator=_metadata_parameters,
    )

    async def execute(self, input_data: Any = None, default: Any = None, **kwargs: Any) -> dict[str, SherpaDataset]:
        del kwargs
        dataset = bind_X(input_data if input_data is not None else default, allow_array=False)
        parameters = _metadata_parameters(dict(self.parameters))
        return {"default": metadata_features(dataset, **parameters, node_id=self.node_id)}


for _node, _help in (
    (BandAreaNode, "docs/nodes/selection-validation.md"),
    (WeightedBandSummaryNode, "docs/nodes/selection-validation.md"),
    (MetadataFeaturesNode, "docs/nodes/selection-validation.md"),
):
    bind_stable_execution_contract(
        _node,
        runtime_family=RuntimeFamily.SHERPA_NATIVE,
        lifecycle_kind=LifecycleKind.STATELESS_TRANSFORM,
        implementation_id=f"spectrasherpa.{_node.metadata.node_type}",
        implementation_version="1.0.0",
        required_worker_capabilities=(WorkerCapability.READ_DATASET,),
        managed_optimization_eligibility=(
            (
                ManagedOptimizationEligibility.LOCAL,
                ManagedOptimizationEligibility.DEVELOPMENT,
                ManagedOptimizationEligibility.FULL_REFIT,
            )
            if _node is BandAreaNode
            else (ManagedOptimizationEligibility.LOCAL,)
        ),
        managed_optimization_profiles=("first_party_pls",) if _node is BandAreaNode else (),
        sample_effect="preserves_samples",
        feature_effect="generates_features",
        axis_effect="changes_axis",
        unit_effect="changes_units",
        resource_hints={"timeout_seconds": 30, "cpu_seconds": 30, "memory_bytes": 1073741824},
        license_id="Apache-2.0",
        help_reference=_help,
        citations=(
            (
                "NumPy 1.26, numpy.trapz: composite trapezoidal integration, "
                "https://numpy.org/doc/1.26/reference/generated/numpy.trapz.html",
            )
            if _node is BandAreaNode
            else ()
        ),
        implementation_modules=(),
        implementation_distributions=("numpy",),
        runtime_requirements=(("numpy", "1.26.4"),),
        input_rank_policy=DatasetRankPolicy.REQUIRES_2D,
    )


__all__ = [
    "BandAreaNode",
    "MetadataFeaturesNode",
    "WeightedBandSummaryNode",
    "band_area",
    "band_area_values",
    "metadata_features",
    "weighted_band_summary",
]
