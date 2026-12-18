"""Canonical Sherpa-native endpoint baseline correction."""

from __future__ import annotations

from typing import Any

import numpy as np

from spectra_sherpa.app.lib import sample_identity as sample_identity_authority
from spectra_sherpa.app.lib import sherpa_dataset as sherpa_dataset_contract
from spectra_sherpa.app.lib.axes import SpectralAxis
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
    EFFECT_BASELINE_CORRECTED,
    Node,
    NodeMetadata,
    NodeResult,
    PortMetadata,
    SherpaDataset,
    add_processing_step,
    build_dataset_like,
    coerce_to_sherpa,
    register_node,
    to_numpy_2d,
)


def _execute_endpoint(source: SherpaDataset, *, node_id: str) -> tuple[SherpaDataset, dict[str, Any]]:
    """Use the first and last measured coordinates of the selected interval."""
    if not isinstance(source.feature_axis, SpectralAxis):
        raise ValueError("Endpoint correction requires a spectral axis.")
    x = np.asarray(source.feature_axis.values, dtype=np.float64)
    matrix = to_numpy_2d(source, name="input_data", dtype=np.float64)
    if x.shape != (matrix.shape[1],) or x.size < 3 or not np.isfinite(x).all():
        raise ValueError("Endpoint correction requires at least three finite spectral coordinates.")
    if not (np.all(np.diff(x) > 0) or np.all(np.diff(x) < 0)):
        raise ValueError("Endpoint correction requires strictly ordered spectral coordinates.")
    if not np.isfinite(matrix).all():
        raise ValueError("Clip blank regions before endpoint correction.")
    fraction = (x - x[0]) / (x[-1] - x[0])
    baseline = matrix[:, :1] * (1 - fraction) + matrix[:, -1:] * fraction
    result = build_dataset_like(matrix - baseline, source)
    anchors = {"first_coordinate": float(x[0]), "last_coordinate": float(x[-1])}
    add_processing_step(
        result,
        "baseline.endpoint",
        anchors,
        node_id=node_id,
        state_effects=[EFFECT_BASELINE_CORRECTED],
    )
    supervision_binding.rebind_sample_preserving_supervision(source, result)
    return result, anchors


@register_node
class EndpointBaselineNode(RowLocalPopulationProjection, Node):
    """Subtract each spectrum's straight endpoint baseline."""

    metadata = NodeMetadata(
        node_type="baseline.endpoint",
        category="preprocessing",
        label="Baseline (Endpoints)",
        description=(
            "Subtract the line joining the first and last points of every spectrum. "
            "Select a fitting interval explicitly with Clip Range upstream."
        ),
        parameters=[],
        input_types=["SpectralDataset"],
        input_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="Input Spectra",
                description="Spectral data to process",
            ),
        ],
        output_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="Baseline-corrected Spectra",
                description="Spectra after subtraction of the straight endpoint baseline",
            ),
        ],
        output_type="SpectralDataset",
        policy=NodePolicy(),
        help_url="docs/nodes/preprocessing.md#endpoint-baseline",
    )

    async def execute(self, input_data: Any = None, **kwargs: Any) -> NodeResult:
        del kwargs
        input_ds = coerce_to_sherpa(input_data, input_name="input_data")
        result, diagnostics = _execute_endpoint(input_ds, node_id=self.node_id)
        return NodeResult(outputs={"default": result}, diagnostics=diagnostics)

    def supports_python_export(self) -> bool:
        return True

    def generate_python(self, inputs, indent="    ", use_scp=True):
        del use_scp
        source = next(iter(inputs.values())) if inputs else "input_data"
        return [
            f"{indent}# --- Endpoint Baseline ({self.node_id}) ---",
            f"{indent}from spectra_sherpa.app.services.dag.nodes.preprocessing.endpoint_baseline_node "
            "import _execute_endpoint",
            f"{indent}results[{self.node_id!r}], _endpoint_diagnostics = "
            f"_execute_endpoint({source}, node_id={self.node_id!r})",
        ]


bind_stable_execution_contract(
    EndpointBaselineNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.STATELESS_TRANSFORM,
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    implementation_id="spectrasherpa.baseline.endpoint",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    sample_effect="preserves_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 30, "cpu_seconds": 30, "memory_bytes": 1_073_741_824},
    license_id="Apache-2.0",
    help_reference="docs/nodes/preprocessing.md",
    implementation_modules=(
        supervision_binding,
        _shared,
        dag_meta_helpers,
        sherpa_dataset_contract,
        sample_identity_authority,
    ),
    implementation_distributions=("numpy",),
    runtime_requirements=(("numpy", "1.26.4"),),
    citations=("Straight line through measured spectral endpoints, docs/nodes/preprocessing.md#endpoint-baseline",),
)


__all__ = ["EndpointBaselineNode"]
