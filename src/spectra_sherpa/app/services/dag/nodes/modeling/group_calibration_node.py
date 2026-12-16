"""One calibration per group (laboratory, instrument, batch) with group-routed prediction.

Interlaboratory and multi-instrument studies often calibrate each participant
separately and then predict that participant's own test samples. This node
fits one model per value of a sample-table column on the calibration rows and
predicts every application row with the model of its own group. It never pools
groups, never uses application targets, and refuses an application group that
has no calibration.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from spectra_sherpa.app.lib import sample_identity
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

MODELS = ("linear", "pls", "pcr")
MAX_COMPONENTS = 30


def canonical_group_calibration_parameters(parameters: dict[str, object]) -> dict[str, object]:
    unknown = set(parameters) - {"group_column", "model", "n_components"}
    if unknown:
        raise ValueError(f"group calibration does not accept {sorted(unknown)}")
    column = parameters.get("group_column", "")
    if not isinstance(column, str) or not column:
        raise ValueError("group_column must name a sample-table column")
    model = parameters.get("model", "linear")
    if model not in MODELS:
        raise ValueError(f"model must be one of {list(MODELS)}")
    components = parameters.get("n_components", 1)
    if isinstance(components, bool) or not isinstance(components, (int, float)) or not float(components).is_integer():
        raise ValueError("n_components must be an integer")
    components = int(components)
    if not 1 <= components <= MAX_COMPONENTS:
        raise ValueError(f"n_components must be between 1 and {MAX_COMPONENTS}")
    return {"group_column": column, "model": model, "n_components": components}


def _groups(dataset: Any, column: str, *, role: str) -> np.ndarray:
    table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else None
    if not table or column not in table:
        raise ValueError(f"{role} data has no sample-table column {column!r}")
    values = [value for value in table[column]]
    if len(values) != dataset.n_samples or any(not group_identity.valid_group(value) for value in values):
        raise ValueError(f"{role} column {column!r} must give one non-empty group per sample")
    # Preserve numeric equality and avoid silently merging 1 and "1".
    return np.asarray([group_identity.group_key(value) for value in values], dtype=object)


def _response(dataset: Any) -> np.ndarray:
    if dataset.target is None:
        raise ValueError("calibration data must carry one continuous response")
    y = np.asarray(dataset.target, dtype=np.float64)
    if y.ndim == 2:
        if y.shape[1] != 1:
            raise ValueError("group calibration requires exactly one response column")
        y = y[:, 0]
    if not np.isfinite(y).all():
        raise ValueError("calibration response values must be finite")
    return y


def _fit_predict(
    model: str, components: int, X: np.ndarray, y: np.ndarray, X_new: np.ndarray
) -> tuple[np.ndarray, dict]:
    if model == "linear":
        design = np.column_stack([np.ones(X.shape[0]), X])
        if np.linalg.matrix_rank(design) < design.shape[1]:
            raise ValueError("linear group calibration is rank deficient; use PLS or PCR, or fewer features")
        coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
        fitted = design @ coefficients
        predicted = np.column_stack([np.ones(X_new.shape[0]), X_new]) @ coefficients
        detail = {"intercept": float(coefficients[0]), "coefficients": coefficients[1:].tolist()}
    elif model == "pls":
        if components > min(X.shape[0] - 1, X.shape[1]):
            raise ValueError("n_components exceeds the rank bound of a group's calibration rows")
        fit = fit_simpls_exact(X, y.reshape(-1, 1), n_components=components, scale=False)
        fitted = np.asarray(fit.predict(X), dtype=np.float64)[:, 0]
        predicted = np.asarray(fit.predict(X_new), dtype=np.float64)[:, 0]
        detail = {"n_components": int(fit.n_components)}
    else:
        if components > min(X.shape[0] - 1, X.shape[1]):
            raise ValueError("n_components exceeds the rank bound of a group's calibration rows")
        mean = X.mean(axis=0)
        _, _, vt = np.linalg.svd(X - mean, full_matrices=False)
        loadings = vt[:components].T
        scores = (X - mean) @ loadings
        design = np.column_stack([np.ones(X.shape[0]), scores])
        coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
        fitted = design @ coefficients
        predicted = np.column_stack([np.ones(X_new.shape[0]), (X_new - mean) @ loadings]) @ coefficients
        detail = {"n_components": components}
    total = float(np.sum((y - y.mean()) ** 2))
    detail["n_calibration"] = int(y.size)
    detail["r2_calibration"] = None if total <= 0 else float(1.0 - np.sum((fitted - y) ** 2) / total)
    detail["rmsec"] = float(np.sqrt(np.mean((fitted - y) ** 2)))
    detail["calibration_range"] = [float(y.min()), float(y.max())]
    return predicted, detail


def _feature_identity(dataset: Any) -> tuple[object, ...] | None:
    """Axis values (or labels) and units that identify each feature column."""

    axis = getattr(dataset, "feature_axis", None)
    if axis is None:
        return None
    values = getattr(axis, "values", None)
    labels = getattr(axis, "labels", None)
    coordinates: object
    if values is not None:
        coordinates = tuple(np.round(np.asarray(values, dtype=np.float64), 9).tolist())
    elif labels is not None:
        coordinates = tuple(str(label) for label in labels)
    else:
        return None
    return (coordinates, getattr(axis, "units", None))


def group_calibration(calibration: Any, application: Any, **parameters: Any) -> tuple[np.ndarray, dict[str, Any]]:
    resolved = canonical_group_calibration_parameters(parameters)
    column = str(resolved["group_column"])
    # Explicitly excluded samples or variables are never calibrated on or predicted.
    require_active_input(calibration, name="calibration data")
    require_active_input(application, name="application data")
    X = np.asarray(calibration.X, dtype=np.float64)
    X_new = np.asarray(application.X, dtype=np.float64)
    if X.ndim != 2 or X_new.ndim != 2 or X.shape[1] != X_new.shape[1]:
        raise ValueError("calibration and application data must have the same features")
    calibration_features = _feature_identity(calibration)
    application_features = _feature_identity(application)
    if (
        calibration_features is not None
        and application_features is not None
        and (calibration_features != application_features)
    ):
        raise ValueError(
            "calibration and application data must share the same feature axis (values and units); "
            "a model calibrated on one axis is not applied to another"
        )
    if not (np.isfinite(X).all() and np.isfinite(X_new).all()):
        raise ValueError("group calibration inputs must be finite")
    y = _response(calibration)
    calibration_groups = _groups(calibration, column, role="calibration")
    application_groups = _groups(application, column, role="application")
    text = {isinstance(value, str) for values in (calibration_groups, application_groups) for value in values}
    if len(text) > 1:
        raise ValueError("Group calibration cannot mix text and numeric group identities")
    unseen = sorted(set(application_groups) - set(calibration_groups))
    if unseen:
        raise ValueError(f"application groups {unseen} have no calibration rows")
    predictions = np.full(X_new.shape[0], np.nan)
    per_group: dict[str, Any] = {}
    for group in sorted(set(application_groups)):
        rows = calibration_groups == group
        if int(rows.sum()) < 2:
            raise ValueError(f"group {group!r} has fewer than two calibration rows")
        target_rows = application_groups == group
        predicted, detail = _fit_predict(
            str(resolved["model"]), int(resolved["n_components"]), X[rows], y[rows], X_new[target_rows]
        )
        predictions[target_rows] = predicted
        per_group[str(group)] = {**detail, "n_application": int(target_rows.sum())}
    summary = {
        "schema_version": "spectrasherpa-group-calibration/1",
        "group_column": column,
        "model": resolved["model"],
        "n_components": resolved["n_components"] if resolved["model"] != "linear" else None,
        "groups": per_group,
        "scope": "each application row predicted by the model fitted on its own group's calibration rows",
    }
    return predictions.reshape(-1, 1), summary


@register_node
class GroupCalibrationNode(Node):
    metadata = NodeMetadata(
        node_type="model.group_calibration",
        category="regression",
        label="Calibrate per Group",
        description=(
            "Fit one regression per group (laboratory, instrument, batch) on the calibration rows and predict "
            "each application row with its own group's model. Models: straight-line/multiple linear, PLS or "
            "PCR. Groups come from a sample-table column; an application group without calibration is refused."
        ),
        policy=NodePolicy(),
        input_types=["SherpaDataset", "SherpaDataset"],
        output_type="array",
        input_ports=[
            PortMetadata(
                "calibration",
                "spectrasherpa://types/SpectralDataset/1.0",
                label="Calibration data",
                description="Features, one response and the group column.",
            ),
            PortMetadata(
                "default",
                "spectrasherpa://types/SpectralDataset/1.0",
                label="Application data",
                description="Same features and group column; its targets are never read.",
            ),
        ],
        output_ports=[
            PortMetadata("default", "spectrasherpa://types/TargetMatrix/1.0", label="Predicted Targets"),
            PortMetadata(
                "group_models",
                "spectrasherpa://types/ValidationResult/1.0",
                label="Per-group fits",
                description="Calibration size, range, RMSEC, R² and coefficients for every group.",
            ),
        ],
        parameters=[
            NodeParameter(
                name="group_column",
                label="Group column",
                param_type="text",
                default="laboratory",
                description="Sample-table column that names each row's group.",
                required=True,
            ),
            NodeParameter(
                name="model",
                label="Model",
                param_type="select",
                default="linear",
                options=[
                    {"label": "Linear (least squares)", "value": "linear"},
                    {"label": "PLS", "value": "pls"},
                    {"label": "PCR", "value": "pcr"},
                ],
                description="Model fitted separately within each group.",
            ),
            NodeParameter(
                name="n_components",
                label="Components",
                param_type="number",
                default=1,
                min_value=1,
                max_value=MAX_COMPONENTS,
                max_value_reason="Per-group calibration sets are small; thirty components exceed their rank.",
                description="Latent variables or principal components for PLS/PCR.",
                visible_when={"model": ["pls", "pcr"]},
            ),
        ],
        canonical_parameter_validator=canonical_group_calibration_parameters,
    )

    async def execute(self, default: Any = None, calibration: Any = None, input_data: Any = None, **kwargs: Any):
        del kwargs
        application = coerce_to_sherpa(input_data if input_data is not None else default, input_name="application")
        calibration_ds = coerce_to_sherpa(calibration, input_name="calibration")
        predictions, summary = group_calibration(calibration_ds, application, **dict(self.parameters))
        summary["application_sample_ids"] = sample_identity.sample_ids(application)
        return NodeResult(
            outputs={"default": predictions, "group_models": summary},
            diagnostics={"groups": len(summary["groups"]), "model": summary["model"]},
        )


bind_stable_execution_contract(
    GroupCalibrationNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.EVALUATOR,
    implementation_id="spectrasherpa.model.group_calibration",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="generates_features",
    axis_effect="changes_axis",
    unit_effect="changes_units",
    resource_hints={"timeout_seconds": 120, "cpu_seconds": 120, "memory_bytes": 1_073_741_824},
    license_id="Apache-2.0",
    help_reference="docs/nodes/regression.md",
    implementation_modules=(pls_core, sample_identity, group_identity),
    implementation_distributions=("numpy",),
    runtime_requirements=(("numpy", "1.26.4"),),
    citations=(
        pls_core.CITATION,
        "Fornasaro et al., Surface Enhanced Raman Spectroscopy for Quantitative Analysis: Results of a "
        "Large-Scale European Multi-Instrument Interlaboratory Study, Anal. Chem. 92 (2020) 4053-4064, "
        "doi:10.1021/acs.analchem.9b05658",
    ),
    deterministic=True,
    target_access="required",
    group_access="required",
)


__all__ = ["GroupCalibrationNode", "canonical_group_calibration_parameters", "group_calibration"]
