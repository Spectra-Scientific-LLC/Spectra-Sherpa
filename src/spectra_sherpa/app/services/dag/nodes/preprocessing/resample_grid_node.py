"""Canonical resampling of spectra onto an explicit, evenly spaced feature grid."""

from __future__ import annotations

import hashlib
import math
from typing import Any, cast

import numpy as np
from scipy.interpolate import PchipInterpolator

from spectra_sherpa.app.lib import sample_identity as sample_identity_authority
from spectra_sherpa.app.lib import sherpa_dataset as sherpa_dataset_contract
from spectra_sherpa.app.services.dag import io_contracts as dag_io_contracts
from spectra_sherpa.app.services.dag import meta_helpers as dag_meta_helpers
from spectra_sherpa.app.services.dag import supervision_binding
from spectra_sherpa.app.services.dag.node_base import NodePolicy
from spectra_sherpa.app.services.dag.population_display import RowLocalPopulationProjection
from spectra_sherpa.app.services.dag.stable_execution_contract import bind_stable_execution_contract
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)

from . import _shared
from ._shared import (
    Node,
    NodeMetadata,
    NodeParameter,
    NodeResult,
    PortMetadata,
    add_processing_step,
    build_dataset_like,
    coerce_to_sherpa,
    register_node,
    to_numpy_2d,
)

MAX_GRID_POINTS = 200_000
_GRID_TOLERANCE = 1e-9


def _canonical_resample_grid_parameters(parameters: dict[str, object]) -> dict[str, object]:
    """Return one exact grid definition and interpolation method."""

    if set(parameters) != {"start", "stop", "step", "method"}:
        raise ValueError("resample-grid parameters must contain exactly start, stop, step and method")
    values: dict[str, float] = {}
    for name in ("start", "stop", "step"):
        value = parameters[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"resample-grid {name} must be a finite number")
        values[name] = float(value)
    if values["step"] <= 0.0:
        raise ValueError("resample-grid step must be strictly positive")
    if values["start"] >= values["stop"]:
        raise ValueError("resample-grid start must be strictly less than stop")
    count = _grid_point_count(values["start"], values["stop"], values["step"])
    if count < 2:
        raise ValueError("resample-grid must define at least two grid points")
    if count > MAX_GRID_POINTS:
        raise ValueError(f"resample-grid defines {count} points; the maximum is {MAX_GRID_POINTS}")
    method = parameters["method"]
    if method not in {"linear", "pchip"}:
        raise ValueError("resample-grid method must be linear or pchip")
    return {**values, "method": str(method)}


def _grid_point_count(start: float, stop: float, step: float) -> int:
    return int(math.floor((stop - start) / step + _GRID_TOLERANCE)) + 1


def resample_grid_coordinates(start: float, stop: float, step: float) -> np.ndarray:
    """Return the exact evenly spaced grid start + k·step that stays within [start, stop]."""

    count = _grid_point_count(start, stop, step)
    return start + step * np.arange(count, dtype=np.float64)


def _validated_source_axis(coordinates: Any) -> tuple[np.ndarray, str]:
    axis = np.asarray(coordinates, dtype=np.float64)
    if axis.ndim != 1 or axis.size < 2:
        raise ValueError("resample-grid requires a source axis with at least two coordinates")
    if not np.isfinite(axis).all():
        raise ValueError("resample-grid source coordinates must be finite")
    differences = np.diff(axis)
    if np.all(differences > 0.0):
        return axis, "increasing"
    if np.all(differences < 0.0):
        return axis, "decreasing"
    raise ValueError("resample-grid source coordinates must be strictly monotonic")


def _resample_grid_dispatch(
    data: np.ndarray,
    source_coordinates: np.ndarray,
    *,
    start: float,
    stop: float,
    step: float,
    method: str,
) -> tuple[np.ndarray, np.ndarray, dict[str, object]]:
    """Interpolate finite spectra onto the requested in-range, evenly spaced grid."""

    parameters = _canonical_resample_grid_parameters({"start": start, "stop": stop, "step": step, "method": method})
    resolved_method = cast(str, parameters["method"])
    source_axis, direction = _validated_source_axis(source_coordinates)
    matrix = np.asarray(data, dtype=np.float64)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    if matrix.ndim != 2 or matrix.shape[0] < 1 or matrix.shape[1] != source_axis.size:
        raise ValueError("resample-grid data must be a non-empty spectra matrix matching the source axis")
    if not np.isfinite(matrix).all():
        raise ValueError("resample-grid input spectra must contain only finite values")

    grid = resample_grid_coordinates(
        cast(float, parameters["start"]), cast(float, parameters["stop"]), cast(float, parameters["step"])
    )
    lower, upper = float(source_axis.min()), float(source_axis.max())
    if float(grid[0]) < lower or float(grid[-1]) > upper:
        raise ValueError(
            f"resample-grid [{grid[0]:g}, {grid[-1]:g}] extends outside the measured axis "
            f"[{lower:g}, {upper:g}]; extrapolation is not performed"
        )

    source_ascending = source_axis if direction == "increasing" else source_axis[::-1]
    data_ascending = matrix if direction == "increasing" else matrix[:, ::-1]
    resampled = np.empty((matrix.shape[0], grid.size), dtype=np.float64)
    for index, spectrum in enumerate(data_ascending):
        if resolved_method == "linear":
            resampled[index] = np.interp(grid, source_ascending, spectrum)
        else:
            resampled[index] = PchipInterpolator(source_ascending, spectrum, extrapolate=False)(grid)
    if not np.isfinite(resampled).all():
        raise ValueError("resample-grid produced a non-finite result")

    spacings = np.abs(np.diff(source_axis))
    source_median = float(np.median(spacings))
    diagnostics: dict[str, object] = {
        "method": resolved_method,
        "extrapolation": "reject",
        "source_direction": direction,
        "output_direction": "increasing",
        "source_features": int(source_axis.size),
        "output_features": int(grid.size),
        "source_coordinate_minimum": lower,
        "source_coordinate_maximum": upper,
        "grid_start": float(grid[0]),
        "grid_stop": float(grid[-1]),
        "grid_step": cast(float, parameters["step"]),
        "source_spacing_minimum": float(spacings.min()),
        "source_spacing_median": source_median,
        "source_spacing_maximum": float(spacings.max()),
        "source_was_uniform": bool(np.allclose(spacings, source_median, rtol=1e-4, atol=0.0)),
        "upsampled": bool(cast(float, parameters["step"]) < source_median),
        "adds_measured_resolution": False,
        "resolution_note": "Interpolation onto an even grid does not add measured spectral resolution.",
        "grid_sha256": hashlib.sha256(np.asarray(grid, dtype="<f8").tobytes()).hexdigest(),
    }
    return resampled, grid, diagnostics


def _resample_grid_dataset_dispatch(
    source: Any,
    *,
    start: float,
    stop: float,
    step: float,
    method: str,
) -> tuple[np.ndarray, np.ndarray, dict[str, object]]:
    """Resolve the explicit scientific axis before resampling it."""

    axis = source.feature_axis
    if axis is None or axis.values is None:
        raise ValueError("resample-grid requires an explicit numeric feature axis")
    include_mask = getattr(axis, "include_mask", None)
    if include_mask is not None and not bool(np.all(np.asarray(include_mask, dtype=bool))):
        raise ValueError("resample-grid input has excluded features; materialize the active variables first")
    resampled, grid, diagnostics = _resample_grid_dispatch(
        to_numpy_2d(source, name="spectra", dtype=np.float64),
        np.asarray(axis.values, dtype=np.float64),
        start=start,
        stop=stop,
        step=step,
        method=method,
    )
    diagnostics["axis_units"] = str(axis.units) if axis.units else "unavailable"
    diagnostics["axis_title"] = str(axis.title) if axis.title else "unavailable"
    return resampled, grid, diagnostics


def _resampled_axis(source_axis: Any, grid: np.ndarray) -> Any:
    """Return an axis of the same class and physical meaning with the new coordinates."""

    payload = {
        "values": np.asarray(grid, dtype=np.float64),
        "units": source_axis.units,
        "display_units": getattr(source_axis, "display_units", None),
        "quantity": getattr(source_axis, "quantity", None),
        "title": source_axis.title,
    }
    for name in ("source_set_index",):
        if hasattr(source_axis, name):
            payload[name] = getattr(source_axis, name)
    return type(source_axis)(**{key: value for key, value in payload.items() if value is not None})


def _build_resample_grid_result(
    resampled: np.ndarray,
    grid: np.ndarray,
    source: Any,
    parameters: dict[str, object],
    diagnostics: dict[str, object],
    *,
    node_id: str | None = None,
):
    """Wrap resampled values with the source observations and the new even axis."""

    result = build_dataset_like(resampled, source, units=source.units)
    result.feature_axis = _resampled_axis(source.feature_axis, grid)
    impact = {"schema_version": "spectrasherpa-preprocess-resample-grid-impact/1", **diagnostics}
    add_processing_step(
        result,
        "preprocess.resample_grid",
        parameters,
        node_id=node_id,
        input_shape=source.shape,
        impact=impact,
    )
    result.meta["resample_grid_diagnostics"] = diagnostics
    supervision_binding.rebind_sample_preserving_supervision(source, result)
    return result


@register_node
class ResampleGridNode(RowLocalPopulationProjection, Node):
    """Interpolate each spectrum onto one explicit evenly spaced grid."""

    metadata = NodeMetadata(
        node_type="preprocess.resample_grid",
        category="preprocessing",
        label="Resample to Even Grid",
        description=(
            "Interpolate each spectrum onto the evenly spaced grid start, start + step, … ≤ stop, in the "
            "input feature-axis units (nm, cm-1, ppm, …). The grid must lie inside the measured axis; "
            "no extrapolation. Use it before derivatives or smoothing on instruments with uneven spacing. "
            "Interpolation does not add measured resolution."
        ),
        parameters=[
            NodeParameter(
                name="start",
                label="Grid start",
                param_type="number",
                default=1000.0,
                description="First grid coordinate, in the input feature-axis units.",
                required=True,
            ),
            NodeParameter(
                name="stop",
                label="Grid stop",
                param_type="number",
                default=2500.0,
                description="Last allowed grid coordinate (inclusive when start + k·step reaches it).",
                required=True,
            ),
            NodeParameter(
                name="step",
                label="Grid step",
                param_type="number",
                default=2.0,
                min_value=1e-9,
                description="Even spacing between grid coordinates, in the input feature-axis units.",
                required=True,
            ),
            NodeParameter(
                name="method",
                label="Interpolation",
                param_type="select",
                default="linear",
                options=[
                    {"label": "Linear", "value": "linear"},
                    {"label": "Shape-preserving cubic (PCHIP)", "value": "pchip"},
                ],
                description="Interpolant evaluated at each grid coordinate.",
                required=True,
            ),
        ],
        input_types=["SpectralDataset"],
        input_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="Input Spectra",
                description="Spectra with a finite, strictly monotonic numeric feature axis.",
                accepted_data_roles=["X_spectra"],
            )
        ],
        output_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="Resampled Spectra",
                description="Spectra on the requested evenly spaced grid, same axis units and quantity.",
                accepted_data_roles=["X_spectra"],
            )
        ],
        output_type="SpectralDataset",
        policy=NodePolicy(),
        canonical_parameter_validator=_canonical_resample_grid_parameters,
    )

    async def execute(self, input_data: Any = None, default: Any = None, **kwargs: Any) -> NodeResult:
        del kwargs
        source = coerce_to_sherpa(input_data if input_data is not None else default, input_name="input_data")
        parameters = self._resolve_params()
        resampled, grid, diagnostics = _resample_grid_dataset_dispatch(source, **parameters)
        result = _build_resample_grid_result(resampled, grid, source, parameters, diagnostics, node_id=self.node_id)
        return NodeResult(outputs={"default": result}, diagnostics=diagnostics)

    def supports_python_export(self) -> bool:
        return True

    def generate_python(self, inputs, indent="    ", use_scp=True):
        del use_scp
        source = next(iter(inputs.values())) if inputs else "input_data"
        parameters = self._resolve_params()
        return [
            f"{indent}# --- Resample to Even Grid ({self.node_id}) ---",
            f"{indent}from spectra_sherpa.app.services.dag.nodes.preprocessing.resample_grid_node "
            "import _build_resample_grid_result, _resample_grid_dataset_dispatch",
            f"{indent}_resampled, _grid, _resample_diagnostics = "
            f"_resample_grid_dataset_dispatch({source}, **{parameters!r})",
            f"{indent}results[{self.node_id!r}] = _build_resample_grid_result("
            f"_resampled, _grid, {source}, {parameters!r}, _resample_diagnostics, node_id={self.node_id!r})",
        ]


bind_stable_execution_contract(
    ResampleGridNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.STATELESS_TRANSFORM,
    implementation_id="spectrasherpa.preprocess.resample_grid",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(
        ManagedOptimizationEligibility.LOCAL,
        ManagedOptimizationEligibility.DEVELOPMENT,
        ManagedOptimizationEligibility.FULL_REFIT,
    ),
    managed_optimization_profiles=("first_party_pls",),
    sample_effect="preserves_samples",
    feature_effect="transforms_features",
    axis_effect="changes_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 60, "cpu_seconds": 60, "memory_bytes": 1_073_741_824},
    license_id="Apache-2.0",
    help_reference="docs/nodes/preprocessing.md",
    implementation_modules=(
        _shared,
        dag_io_contracts,
        dag_meta_helpers,
        sherpa_dataset_contract,
        supervision_binding,
        sample_identity_authority,
    ),
    implementation_distributions=("numpy", "scipy"),
    runtime_requirements=(("numpy", "1.26.4"), ("scipy", "1.17.1")),
    citations=(
        "NumPy 1.26, numpy.interp: one-dimensional piecewise linear interpolation, https://numpy.org/doc/1.26/reference/generated/numpy.interp.html",
        "Fritsch & Carlson (1980), Monotone piecewise cubic interpolation,"
        " SIAM J. Numer. Anal. 17(2):238-246, doi:10.1137/0717021",
    ),
)


__all__ = [
    "MAX_GRID_POINTS",
    "ResampleGridNode",
    "_build_resample_grid_result",
    "_canonical_resample_grid_parameters",
    "_resample_grid_dataset_dispatch",
    "_resample_grid_dispatch",
    "resample_grid_coordinates",
]
