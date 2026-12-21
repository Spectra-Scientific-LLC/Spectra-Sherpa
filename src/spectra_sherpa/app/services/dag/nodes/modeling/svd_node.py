"""Direct thin SVD of a sample-by-feature matrix with explicit truncation diagnostics."""

from __future__ import annotations

from typing import Any

import numpy as np

from spectra_sherpa.app.lib import sherpa_dataset as sherpa_dataset_contract
from spectra_sherpa.app.services.dag import io_contracts as dag_io_contracts
from spectra_sherpa.app.services.dag import meta_helpers as dag_meta_helpers
from spectra_sherpa.app.services.dag import supervision_binding
from spectra_sherpa.app.services.dag.io_contracts import build_dataset_like, coerce_to_sherpa, to_numpy_2d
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

from ...presentation_contract import NodePresentationContract, ScientificPresentation


def _canonical_svd_parameters(parameters: dict[str, object]) -> dict[str, Any]:
    if set(parameters) != {"n_components", "center", "relative_threshold"}:
        raise ValueError("SVD requires n_components, center and relative_threshold")
    k = parameters["n_components"]
    if type(k) is not int or not 1 <= k <= 500:
        raise ValueError("SVD n_components must be an integer from 1 through 500")
    if type(parameters["center"]) is not bool:
        raise ValueError("SVD center must be boolean")
    threshold = parameters["relative_threshold"]
    if type(threshold) not in (int, float) or not 0 <= threshold < 1:
        raise ValueError("SVD relative_threshold must be finite in [0, 1)")
    return dict(parameters)


def svd_outputs(input_data: Any, *, parameters: dict[str, Any], node_id: str) -> dict[str, Any]:
    """Report the full spectrum even when retaining only k components."""
    params = _canonical_svd_parameters(parameters)
    source = coerce_to_sherpa(input_data, input_name="input_data", allow_array=True)
    if len(source.shape) != 2 or min(source.shape) < 2:
        raise ValueError("SVD requires a two-dimensional matrix with at least two rows and columns")
    axis = source.sample_axis
    if axis is not None and axis.include_mask is not None and not np.all(axis.include_mask):
        raise ValueError("SVD requires materializing the active samples before analysis")
    x = to_numpy_2d(source, name="input_data", dtype=np.float64)
    k = params["n_components"]
    if k > min(x.shape) or not np.isfinite(x).all():
        raise ValueError("SVD needs finite data and n_components no larger than the smaller dimension")
    offset = x.mean(0) if params["center"] else np.zeros(x.shape[1])
    analyzed = x - offset
    if not np.isfinite(analyzed).all():
        raise ValueError("SVD centering produced nonfinite input")
    u, s, vt = np.linalg.svd(analyzed, full_matrices=False)
    if not np.isfinite(s).all() or s[0] <= 0:
        raise ValueError("SVD needs a finite nonzero leading singular value")
    resolution = np.finfo(float).eps * max(x.shape) * s[0]
    if k < len(s) and s[k - 1] > resolution and s[k - 1] - s[k] <= resolution:
        raise ValueError("SVD truncation divides a tied subspace. Retain the complete group.")
    # Anchor signs on the largest absolute spectral coefficient. Tied singular
    # values still define a subspace, not uniquely identifiable directions.
    signs = np.where(vt[np.arange(k), np.argmax(np.abs(vt[:k]), axis=1)] < 0, -1.0, 1.0)
    basis = vt[:k] * signs[:, None]
    left = u[:, :k] * signs
    scores = left * s[:k]
    reconstruction = scores @ basis + offset
    if not np.isfinite(reconstruction).all():
        raise ValueError("SVD reconstruction is nonfinite")
    relative = s / s[0]
    energy = relative**2
    energy /= energy.sum()
    # Sum the tail directly to retain precision for near-exact reconstructions.
    residual = np.sqrt(np.r_[np.cumsum(energy[::-1])[::-1][1:], 0.0])
    rank = int(np.count_nonzero(relative > params["relative_threshold"]))
    stats = {
        "retained_components": k,
        "threshold_rank": rank,
        "relative_threshold": params["relative_threshold"],
        "centered": params["center"],
        "samples": x.shape[0],
        "features": x.shape[1],
        "retained_energy_fraction": float(energy[:k].sum()),
        "relative_residual": float(residual[k - 1]),
        "scope": "cohort_only",
        "rank_rule": "sigma_i / sigma_1 > relative_threshold",
    }
    result = build_dataset_like(reconstruction, source, units=source.units, title="SVD reconstruction")
    add_processing_step(
        result,
        "model.svd",
        params,
        node_id=node_id,
        input_shape=source.shape,
        impact={"schema_version": "spectrasherpa-svd-impact/1", **stats},
    )
    supervision_binding.rebind_sample_preserving_supervision(source, result)
    return {
        "default": result,
        "singular_values": s.tolist(),
        "relative_values": relative.tolist(),
        "energy_fraction": energy.tolist(),
        "residual_fraction": residual.tolist(),
        "scores": scores.tolist(),
        "left_vectors": left.tolist(),
        "right_vectors": basis.T.tolist(),
        "offset": offset.tolist(),
        "metrics": stats,
    }


@register_node
class SVDNode(Node):
    """Cohort decomposition. No deployable prediction model is fitted."""

    metadata = NodeMetadata(
        node_type="model.svd",
        category="exploratory",
        label="Singular Value Decomposition (SVD)",
        description="Decompose samples by features. Threshold rank cannot identify chemical species.",
        parameters=[
            NodeParameter(
                name="n_components",
                label="Retained Components",
                param_type="number",
                default=2,
                min_value=1,
                max_value=500,
                max_value_reason="Bound the returned vector matrices.",
                step=1,
                description="Components used in reconstruction. Rank uses all singular values.",
            ),
            NodeParameter(
                name="center",
                label="Mean Center",
                param_type="boolean",
                default=False,
                description="Subtract feature means before SVD and restore them in the reconstruction.",
            ),
            NodeParameter(
                name="relative_threshold",
                label="Relative Rank Threshold",
                param_type="number",
                default=0.01,
                min_value=0,
                max_value=1,
                max_value_reason="Ratios cannot exceed one. The threshold must be below one.",
                description="Count ratios strictly above this fraction of the leading singular value.",
            ),
        ],
        input_types=["SherpaDataset"],
        output_type="SpectralDataset",
        input_ports=[
            PortMetadata(
                name="default",
                label="Input Matrix",
                type_ref="spectrasherpa://types/Array2D/1.0",
                required=True,
                accepted_data_roles=["X_spectra", "X_features"],
            )
        ],
        output_ports=[
            PortMetadata(
                name=name,
                type_ref=f"spectrasherpa://types/{kind}/1.0",
                label=label,
                required=True,
                description=description,
            )
            for name, kind, label, description in [
                (
                    "default",
                    "SpectralDataset",
                    "Reconstruction",
                    "Retained components on the input axes with any offset restored",
                ),
                ("singular_values", "Array1D", "Singular Values", "Descending, all components"),
                ("relative_values", "Array1D", "Relative Singular Values", "Singular values divided by the largest"),
                ("energy_fraction", "Array1D", "Energy Fractions", "Fraction of squared Frobenius norm per component"),
                (
                    "residual_fraction",
                    "Array1D",
                    "Relative Residuals",
                    "Relative Frobenius error after each successive component",
                ),
                ("scores", "ScoreMatrix", "Sample Scores", "Samples by retained components, U times singular values"),
                ("left_vectors", "Array2D", "Left Singular Vectors", "Samples by retained components"),
                ("right_vectors", "Array2D", "Right Singular Vectors", "Features by retained components"),
                ("offset", "Array1D", "Feature Offset", "Subtracted mean or zeros"),
                (
                    "metrics",
                    "StatisticsSummary",
                    "SVD Diagnostics",
                    "Cohort rank estimate, energy and relative residual",
                ),
            ]
        ],
        canonical_parameter_validator=_canonical_svd_parameters,
        presentation_contract=NodePresentationContract(
            default_presentation="relative_values",
            presentations=(
                ScientificPresentation(
                    "relative_values",
                    "Relative singular values",
                    "numeric_vector",
                    ("relative_values",),
                    ("plot", "table"),
                    "Each singular value divided by the first.",
                ),
                ScientificPresentation(
                    "singular_values",
                    "Singular values",
                    "numeric_vector",
                    ("singular_values",),
                    ("plot", "table"),
                    "Full singular spectrum in descending order.",
                ),
                ScientificPresentation(
                    "residual_fraction",
                    "Relative residual by rank",
                    "numeric_vector",
                    ("residual_fraction",),
                    ("plot", "table"),
                    "Frobenius residual divided by the analyzed matrix norm.",
                ),
                ScientificPresentation(
                    "energy_fraction",
                    "Energy by component",
                    "numeric_vector",
                    ("energy_fraction",),
                    ("plot", "table"),
                    "Squared singular values divided by total squared singular values.",
                ),
                ScientificPresentation(
                    "metrics",
                    "Rank diagnostics",
                    "metric_record",
                    ("metrics",),
                    ("table",),
                    "Rank counts ratios strictly greater than the selected threshold.",
                ),
                ScientificPresentation(
                    "default",
                    "Reconstructed spectra",
                    "spectral_dataset",
                    ("default",),
                    ("plot", "table"),
                    "Reconstruction on the input axes.",
                ),
                ScientificPresentation(
                    "scores", "Sample scores", "score_matrix", ("scores",), ("table",), "One row per sample."
                ),
                ScientificPresentation(
                    "left_vectors",
                    "Left singular vectors",
                    "numeric_matrix",
                    ("left_vectors",),
                    ("table",),
                    "One row per sample.",
                ),
                ScientificPresentation(
                    "right_vectors",
                    "Right singular vectors",
                    "numeric_matrix",
                    ("right_vectors",),
                    ("table",),
                    "One row per feature.",
                ),
                ScientificPresentation(
                    "offset",
                    "Feature offset",
                    "numeric_vector",
                    ("offset",),
                    ("table",),
                    "Mean subtracted before SVD or zeros.",
                ),
            ),
        ),
        policy=NodePolicy(),
    )

    async def execute(self, input_data: Any = None, default: Any = None, **kwargs: Any) -> NodeResult:
        outputs = svd_outputs(
            input_data if input_data is not None else default,
            parameters={**self._resolve_params(), **self.parameters},
            node_id=self.node_id,
        )
        return NodeResult(outputs=outputs, diagnostics=outputs["metrics"])

    def generate_python(self, inputs: dict[str, str], indent: str = "    ", use_scp: bool = True) -> list[str]:
        source = inputs.get("default", inputs.get("input_data", "input_data"))
        params = _canonical_svd_parameters({**self._resolve_params(), **self.parameters})
        return [
            f"{indent}from spectra_sherpa.app.services.dag.nodes.modeling.svd_node import svd_outputs",
            f"{indent}results[{self.node_id!r}] = svd_outputs({source}, "
            f"parameters={params!r}, node_id={self.node_id!r})",
        ]


bind_stable_execution_contract(
    SVDNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.STATELESS_TRANSFORM,
    implementation_id="spectrasherpa.model.svd",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 30, "cpu_seconds": 30, "memory_bytes": 1_073_741_824},
    license_id="Apache-2.0",
    help_reference="docs/nodes/exploratory.md",
    implementation_modules=(dag_io_contracts, dag_meta_helpers, sherpa_dataset_contract, supervision_binding),
    implementation_distributions=("numpy",),
    runtime_requirements=(("numpy", "1.26.4"),),
    citations=(
        "Golub and Van Loan, Matrix Computations, 4th ed., section 2.4",
        "Tanaka et al., DOI 10.1016/j.saa.2026.128908, Supplementary Methods S1",
    ),
    target_access="none",
    group_access="none",
)
