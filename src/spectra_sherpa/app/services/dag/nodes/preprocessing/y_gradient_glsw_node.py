"""Supervised Y-gradient generalized least squares weighting of spectra."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from spectra_sherpa.app.lib import sample_identity as sample_identity_authority
from spectra_sherpa.app.lib.axes import SpectralAxis
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.services.dag import io_contracts as dag_io_contracts
from spectra_sherpa.app.services.dag import meta_helpers as dag_meta_helpers
from spectra_sherpa.app.services.dag import supervision_binding
from spectra_sherpa.app.services.dag.export_helpers import header_line
from spectra_sherpa.app.services.dag.io_contracts import (
    bind_y,
    build_dataset_like,
    coerce_to_sherpa,
    to_numpy_2d,
)
from spectra_sherpa.app.services.dag.meta_helpers import add_processing_step
from spectra_sherpa.app.services.dag.node_base import (
    Node,
    NodeMetadata,
    NodeParameter,
    NodePolicy,
    NodeResult,
    PortMetadata,
    register_node,
)
from spectra_sherpa.app.services.dag.population_display import RetainedTransformPopulationProjection
from spectra_sherpa.app.services.dag.stable_execution_contract import bind_stable_execution_contract
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)

from . import _shared

_STATE_SERIALIZER = "spectra.y-gradient-glsw-json.v1"
_MAX_ELEMENTS = 2_000_000


def _parameters(parameters):
    if set(parameters) != {"alpha"}:
        raise ValueError("GLSW requires only alpha")
    a = parameters["alpha"]
    if type(a) not in (int, float) or not 1e-10 <= a <= 1e4:
        raise ValueError("GLSW alpha must be finite and between 1e-10 and 10000")
    return {"alpha": float(a)}


def _view(source):
    ds = coerce_to_sherpa(source, input_name="spectra")
    x = to_numpy_2d(ds, name="spectra", dtype=np.float64)
    if not x.size or not np.isfinite(x).all():
        raise ValueError("GLSW requires finite spectra")
    axis = ds.get_feature_axis()
    if not isinstance(axis, SpectralAxis):
        raise ValueError("GLSW requires spectral coordinates")
    values = np.asarray(axis.values, dtype=float)
    if (
        values.shape != (x.shape[1],)
        or not np.isfinite(values).all()
        or not (np.all(np.diff(values) > 0) or np.all(np.diff(values) < 0))
    ):
        raise ValueError("GLSW requires ordered finite spectral coordinates")
    return ds, x, values.tolist(), axis.units


def _resolve_target(dataset, y):
    target = bind_y(
        y,
        X=dataset,
        required=True,
        infer_from_X=True,
        dataset_as_data=True,
        target_type="continuous",
        missing_message="GLSW requires a continuous calibration target",
    )
    return target.X if isinstance(target, SherpaDataset) else target


def _filter(x, target, alpha):
    # Equations 5–10. Only complete five-sample windows enter the covariance.
    y = np.asarray(target)
    if y.ndim == 2 and y.shape[1] == 1:
        y = y[:, 0]
    if y.shape != (len(x),) or y.dtype.kind not in "iuf" or not np.isfinite(y).all():
        raise ValueError("GLSW requires one finite numeric target per spectrum")
    if len(x) < 6 or x.size > _MAX_ELEMENTS:
        raise ValueError("GLSW requires at least six samples and at most two million calibration values")
    order = np.argsort(y, kind="stable")

    def gradient(values):
        z = values[order]
        return (2 * (z[4:] - z[:-4]) + (z[3:-1] - z[1:-3])) / 10

    dy = gradient(y.astype(float))
    sd = dy.std(ddof=1)
    if not np.isfinite(sd) or sd <= 1e-12 * np.max(np.abs(dy)):
        raise ValueError("GLSW requires variation in the sorted target gradients")
    differences = gradient(x) * np.exp2(-dy / sd)[:, None]
    if not np.isfinite(differences).all() or not np.any(differences):
        raise ValueError("GLSW has no finite weighted spectral differences")
    _, sigma, vt = np.linalg.svd(differences, full_matrices=False)
    # G = I - B.T @ B preserves directions outside the difference row space.
    shrink = 1 - 1 / np.hypot(1, sigma / np.sqrt(alpha))
    return np.sqrt(shrink)[:, None] * vt


@register_node
class YGradientGLSWNode(RetainedTransformPopulationProjection, Node):
    """Fit a filter on sorted calibration differences and apply in original sample order."""

    metadata = NodeMetadata(
        node_type="preprocess.y_gradient_glsw",
        category="preprocessing",
        label="Y-gradient GLS weighting",
        description=(
            "Downweight spectral variation among calibration samples with similar targets. Apply the frozen "
            "projection without target access."
        ),
        parameters=[
            NodeParameter(
                name="alpha",
                label="Filter strength (alpha)",
                param_type="number",
                default=1e-4,  # Denominator for the unnormalized weighted gradient cross-product.
                min_value=1e-10,
                max_value=1e4,
                max_value_reason="Larger values approach the identity filter at typical absorbance scales.",
                description="Smaller positive values attenuate more variation. Select on calibration folds only.",
                required=True,
                category="basic",
            )
        ],
        input_types=["SherpaDataset", "array"],
        output_type="SherpaDataset",
        input_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="Input Spectra",
                description="Spectra used for fitting and correction.",
                accepted_data_roles=["X_spectra"],
            ),
            PortMetadata(
                name="reference",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=False,
                label="Training Reference",
                description="Fit GLSW on these training spectra and their targets; apply to Input Spectra.",
                accepted_data_roles=["X_spectra"],
            ),
            PortMetadata(
                name="y",
                type_ref="spectrasherpa://types/TargetMatrix/1.0",
                required=False,
                label="Continuous Target",
                description="Training targets; optional only when the input dataset carries them.",
                accepted_data_roles=["y_continuous"],
            ),
        ],
        output_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="GLSW spectra",
                description="Spectra weighted with the calibration filter.",
                accepted_data_roles=["X_spectra"],
            )
        ],
        policy=NodePolicy(),
        canonical_parameter_validator=_parameters,
    )

    def fit_fitted_state(self, input_data, target):
        _, x, axis, units = _view(input_data)
        alpha = _parameters(self._resolve_params())["alpha"]
        basis = _filter(x, target, alpha)
        return {
            "serializer": _STATE_SERIALIZER,
            "alpha": alpha,
            "axis": axis,
            "units": units,
            "n_train": len(x),
            "basis": basis.tolist(),
        }

    def apply_fitted_state(self, input_data, state):
        ds, x, axis, units = _view(input_data)
        if (
            not isinstance(state, Mapping)
            or set(state) != {"serializer", "alpha", "axis", "units", "n_train", "basis"}
            or state["serializer"] != _STATE_SERIALIZER
        ):
            raise ValueError("Invalid GLSW fitted state")
        if _parameters({"alpha": state["alpha"]}) != _parameters(self._resolve_params()):
            raise ValueError("GLSW alpha differs from fit")
        if state["axis"] != axis or state["units"] != units:
            raise ValueError("GLSW requires the original spectral axis and units")
        n = state["n_train"]
        if type(n) is not int or n < 6 or n * len(axis) > _MAX_ELEMENTS:
            raise ValueError("Invalid GLSW calibration size")
        basis = np.asarray(state["basis"], dtype=float)
        if basis.shape != (min(n - 4, len(axis)), len(axis)) or not np.isfinite(basis).all():
            raise ValueError("Invalid GLSW basis")
        gram = basis @ basis.T
        if np.any(np.diag(gram) > 1 + 1e-10) or not np.allclose(gram, np.diag(np.diag(gram)), rtol=0, atol=1e-10):
            raise ValueError("Invalid GLSW attenuation")
        corrected = x - (x @ basis.T) @ basis
        if not np.isfinite(corrected).all():
            raise ValueError("GLSW produced non-finite spectra")
        result = build_dataset_like(corrected, ds)
        add_processing_step(
            result,
            "preprocess.y_gradient_glsw",
            {"alpha": state["alpha"], "state_serializer": _STATE_SERIALIZER, "transform_state": dict(state)},
            node_id=self.node_id,
            state_effects=[],
        )
        supervision_binding.rebind_sample_preserving_supervision(ds, result)
        return result

    async def execute(self, default=None, input_data=None, y=None, reference=None, **kwargs):
        source = input_data if input_data is not None else default
        calibration = _view(source if reference is None else reference)[0]
        state = self.fit_fitted_state(calibration, _resolve_target(calibration, y))
        return NodeResult(
            outputs={"default": self.apply_fitted_state(source, state)},
            diagnostics={"alpha": state["alpha"], "n_calibration": state["n_train"], "gradient_window": 5},
        )

    def supports_python_export(self) -> bool:
        return True

    def generate_python(
        self,
        inputs: Mapping[str, str],
        indent: str = "    ",
        use_scp: bool = True,
    ) -> list[str]:
        source = inputs.get("default") if inputs else None
        if source is None:
            source = next(iter(inputs.values())) if inputs else "input_data"
        target = inputs.get("y") if inputs else None
        reference = inputs.get("reference", source) if inputs else source
        parameters = self._resolve_params()
        return [
            header_line("Canonical fitted Y-gradient GLSW", self.node_id, indent),
            f"{indent}from spectra_sherpa.app.services.dag.nodes.preprocessing.y_gradient_glsw_node "
            "import YGradientGLSWNode, _resolve_target",
            f"{indent}_transform = YGradientGLSWNode({self.node_id!r}, {parameters!r})",
            f"{indent}_target = _resolve_target({reference}, {target or 'None'})",
            f"{indent}_state = _transform.fit_fitted_state({reference}, _target)",
            f"{indent}results[{self.node_id!r}] = _transform.apply_fitted_state({source}, _state)",
        ]


bind_stable_execution_contract(
    YGradientGLSWNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.FITTED_TRANSFORM,
    implementation_id="spectrasherpa.preprocess.y_gradient_glsw",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 30, "cpu_seconds": 30, "memory_bytes": 1_073_741_824},
    license_id="Apache-2.0",
    help_reference="docs/nodes/preprocessing.md",
    implementation_modules=(
        _shared,
        dag_io_contracts,
        dag_meta_helpers,
        supervision_binding,
        sample_identity_authority,
    ),
    implementation_distributions=("numpy",),
    runtime_requirements=(("numpy", "1.26.4"),),
    citations=(
        "Eigenvector Research, Advanced Preprocessing: Multivariate Filtering, Y-Gradient GLSW, equations 5–10",
    ),
    fitted_state_serializer=_STATE_SERIALIZER,
    target_access="fit_only",
)


__all__ = ["YGradientGLSWNode"]
