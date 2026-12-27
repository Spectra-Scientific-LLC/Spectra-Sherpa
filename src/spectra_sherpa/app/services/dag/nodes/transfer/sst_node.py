"""Canonical Spectral Space Transformation (SST)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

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
from spectra_sherpa.app.services.dag.stable_execution_contract import bind_stable_execution_contract
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)

from . import _core, _fitted_state, ds_node

SST_STATE_SERIALIZER = "spectrasherpa.transfer.sst-state/1"
MAX_COMPONENTS = 30
_STATE_FIELDS = {
    "serializer",
    "method",
    "reference_samples",
    "primary_features",
    "secondary_features",
    "paired_sample_identity_sha256",
    "primary_axis",
    "secondary_axis",
    "primary_signal_units",
    "secondary_signal_units",
    "n_components",
    "secondary_scale",
    "primary_loadings",
    "secondary_loadings",
    "secondary_loadings_pinv",
}


def canonical_sst_parameters(parameters: dict[str, object]) -> dict[str, object]:
    """Return the closed SST choices without repairing invalid values."""

    unknown = set(parameters) - {"n_components", "scale_secondary"}
    if unknown:
        raise ValueError(f"SST does not accept {sorted(unknown)}")
    components = parameters.get("n_components", 2)
    if isinstance(components, bool) or not isinstance(components, int) or not 1 <= components <= MAX_COMPONENTS:
        raise ValueError(f"SST n_components must be a whole number from 1 to {MAX_COMPONENTS}")
    scale = parameters.get("scale_secondary", False)
    if not isinstance(scale, bool):
        raise ValueError("SST scale_secondary must be true or false")
    return {"n_components": components, "scale_secondary": scale}


@register_node
class SSTNode(_fitted_state.TransferFittedStateEnvelopeAuthority, Node):
    """Move secondary spectra into primary space through shared principal components."""

    fitted_state_serializer = SST_STATE_SERIALIZER

    metadata = NodeMetadata(
        node_type="transfer.sst",
        category="preprocessing",
        label="Spectral Space Transformation",
        description=(
            "Decompose the joined primary and secondary standards into a few shared principal components, then "
            "move each secondary spectrum by the difference between the two instruments' loadings. The part of a "
            "spectrum outside those components is kept unchanged. Both instruments need the same spectral grid. "
            "Apply the emitted state with transfer.apply_fitted."
        ),
        parameters=[
            NodeParameter(
                name="n_components",
                label="Principal components",
                param_type="number",
                default=2,
                min_value=1,
                max_value=MAX_COMPONENTS,
                max_value_reason="A transfer standard set rarely supports more shared components.",
                description="Shared components kept. Cannot exceed the number of paired standards.",
            ),
            NodeParameter(
                name="scale_secondary",
                label="Match overall signal size",
                param_type="boolean",
                default=False,
                description=(
                    "Multiply secondary spectra by one factor so both standard sets have the same overall size "
                    "(Frobenius norm). Use when the instruments differ strongly in throughput."
                ),
            ),
        ],
        canonical_parameter_validator=canonical_sst_parameters,
        input_ports=list(ds_node.DSNode.metadata.input_ports),
        output_ports=[
            PortMetadata(
                name="X_standardized",
                type_ref="spectrasherpa://types/SpectralDataset/1.0",
                required=True,
                label="Primary-Space Spectra",
                accepted_data_roles=["X_spectra"],
            ),
            PortMetadata(
                name="fitted_state",
                type_ref="spectrasherpa://types/SpectralTransferModel/1.0",
                required=True,
                label="Fitted SST State",
            ),
            PortMetadata(
                name="transfer_error",
                type_ref="spectrasherpa://types/ValidationResult/1.0",
                required=True,
                label="Paired-Standard Diagnostics",
            ),
        ],
        input_types=["SherpaDataset"],
        output_type="dict",
        diagnostics=["rmse_transfer", "max_error", "n_components", "secondary_scale"],
        policy=NodePolicy(
            safe_for_auto_apply=False,
            requires_human_review=True,
            data_egress_risk="none",
            offload_to_pool=True,
            required_worker_capabilities=[],
        ),
    )

    def fit_fitted_state(self, X_primary: Any, X_secondary: Any) -> dict[str, object]:
        parameters = canonical_sst_parameters(dict(self._resolve_params()))
        _, _, primary, secondary, binding = _core.admit_paired_spectra(X_primary, X_secondary, require_common_axis=True)
        components = int(parameters["n_components"])  # type: ignore[call-overload]
        if not np.any(primary) or not np.any(secondary):
            raise ValueError("SST requires non-zero transfer standards on both instruments")
        scale = float(np.linalg.norm(primary) / np.linalg.norm(secondary)) if parameters["scale_secondary"] else 1.0
        joined = np.hstack([primary, secondary * scale])
        rank = int(np.linalg.matrix_rank(joined))
        if components > rank:
            raise ValueError(f"SST needs {components} shared components, but the paired standards support only {rank}")
        loadings = np.linalg.svd(joined, full_matrices=False)[2][:components]
        primary_loadings, secondary_loadings = np.split(loadings, [primary.shape[1]], axis=1)
        if int(np.linalg.matrix_rank(secondary_loadings)) < components:
            raise ValueError("SST secondary loadings are not independent; use fewer components")
        return {
            "serializer": SST_STATE_SERIALIZER,
            "method": "sst",
            **binding,
            "n_components": components,
            "secondary_scale": scale,
            "primary_loadings": primary_loadings.tolist(),
            "secondary_loadings": secondary_loadings.tolist(),
            "secondary_loadings_pinv": np.linalg.pinv(secondary_loadings).tolist(),
        }

    def validate_fitted_state(self, state: object) -> dict[str, object]:
        if not isinstance(state, Mapping) or set(state) != _STATE_FIELDS or state["serializer"] != SST_STATE_SERIALIZER:
            raise ValueError("SST state does not use the closed serializer schema")
        common = _core.normalize_common_state(state, method="sst")
        primary_features = int(common["primary_features"])  # type: ignore[call-overload]
        secondary_features = int(common["secondary_features"])  # type: ignore[call-overload]
        components = _core.positive_int(state["n_components"], name="n_components")
        if components > min(int(common["reference_samples"]), MAX_COMPONENTS):  # type: ignore[call-overload]
            raise ValueError("SST state declares more components than its transfer standards support")
        scale = state["secondary_scale"]
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not np.isfinite(scale) or scale <= 0:
            raise ValueError("SST state has an invalid secondary_scale")
        if components > secondary_features:
            raise ValueError("SST state declares more components than secondary channels")
        if common["primary_axis"]["values"] != common["secondary_axis"]["values"]:  # type: ignore[index]
            raise ValueError("SST state requires one spectral grid for both instruments")
        primary_loadings = _core.finite_matrix(
            state["primary_loadings"], name="SST primary_loadings", rows=components, columns=primary_features
        )
        secondary_loadings = _core.finite_matrix(
            state["secondary_loadings"], name="SST secondary_loadings", rows=components, columns=secondary_features
        )
        inverse = _core.finite_matrix(
            state["secondary_loadings_pinv"],
            name="SST secondary_loadings_pinv",
            rows=secondary_features,
            columns=components,
        )
        if not np.allclose(secondary_loadings @ inverse, np.eye(components), atol=1e-6):
            raise ValueError("SST state inverse does not match its secondary loadings")
        return {
            "serializer": SST_STATE_SERIALIZER,
            **common,
            "n_components": components,
            "secondary_scale": float(scale),
            "primary_loadings": primary_loadings.tolist(),
            "secondary_loadings": secondary_loadings.tolist(),
            "secondary_loadings_pinv": inverse.tolist(),
        }

    def apply_fitted_state(self, input_data: Any, state: Mapping[str, object]):
        normalized = self.validate_fitted_state(state)
        source, matrix = _core.apply_input(input_data, normalized)
        primary_loadings, secondary_loadings, inverse = (
            np.asarray(normalized[name], dtype=np.float64)
            for name in ("primary_loadings", "secondary_loadings", "secondary_loadings_pinv")
        )
        scaled = matrix * float(normalized["secondary_scale"])  # type: ignore[arg-type]
        scores = scaled @ inverse
        moved = scaled + scores @ (primary_loadings - secondary_loadings)
        result = _core.build_primary_output(moved, source, normalized)
        add_processing_step(
            result,
            "transfer.sst",
            {
                "state_serializer": SST_STATE_SERIALIZER,
                "n_components": normalized["n_components"],
                "secondary_scale": normalized["secondary_scale"],
            },
            self.node_id,
        )
        return result

    def _execute_sync(self, X_primary: Any, X_secondary: Any) -> NodeResult:
        state = self.fit_fitted_state(X_primary, X_secondary)
        primary = _core.admit_paired_spectra(X_primary, X_secondary, require_common_axis=True)[2]
        standardized = self.apply_fitted_state(X_secondary, state)
        diagnostics = _core.transfer_diagnostics(primary, np.asarray(standardized.X, dtype=np.float64))
        diagnostics["n_components"] = state["n_components"]
        diagnostics["secondary_scale"] = state["secondary_scale"]
        return NodeResult(
            outputs={
                "X_standardized": standardized,
                "fitted_state": self.make_fitted_state_envelope(state),
                "transfer_error": diagnostics,
            },
            diagnostics=dict(diagnostics),
        )

    async def execute(self, X_primary: Any = None, X_secondary: Any = None, **kwargs: Any) -> NodeResult:
        del kwargs
        return self._execute_sync(X_primary, X_secondary)

    def generate_python(self, inputs: dict[str, str], indent: str = "    ", use_scp: bool = True) -> list[str]:
        del use_scp
        return [
            f"{indent}from spectra_sherpa.app.services.dag.nodes.transfer.sst_node import execute_sst",
            f"{indent}results[{self.node_id!r}] = execute_sst(",
            f"{indent}    {inputs.get('X_primary', 'X_primary')},",
            f"{indent}    {inputs.get('X_secondary', 'X_secondary')}, node_id={self.node_id!r},",
            f"{indent}    parameters={dict(self._resolve_params())!r},",
            f"{indent}).outputs",
        ]


def execute_sst(X_primary: Any, X_secondary: Any, *, node_id: str, parameters: dict[str, Any]) -> NodeResult:
    return SSTNode(node_id, parameters)._execute_sync(X_primary, X_secondary)


bind_stable_execution_contract(
    SSTNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.FITTED_TRANSFORM,
    implementation_id="spectrasherpa.transfer.sst",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="transforms_features",
    axis_effect="changes_axis",
    unit_effect="requires_compatible_units",
    resource_hints={"timeout_seconds": 30, "cpu_seconds": 30, "memory_bytes": 1_073_741_824},
    license_id="Apache-2.0",
    help_reference="docs/nodes/preprocessing.md",
    implementation_modules=(_core, _fitted_state, _core.supervision_binding),
    implementation_distributions=("numpy",),
    runtime_requirements=(("numpy", "1.26.4"),),
    citations=(
        "Du et al., Analytica Chimica Acta 690 (2011) 64-70, doi:10.1016/j.aca.2011.02.014",
        "Parrott et al., Analytical Methods 14 (2022) 1889-1896, doi:10.1039/D2AY00116K (scaling)",
    ),
    fitted_state_serializer=SST_STATE_SERIALIZER,
)


__all__ = ["SSTNode", "SST_STATE_SERIALIZER", "canonical_sst_parameters", "execute_sst"]
