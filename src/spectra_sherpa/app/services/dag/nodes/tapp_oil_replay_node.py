"""Recompute the eight-factor Tapp et al. benchmark with oil-disjoint folds."""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.services.dag.io_contracts import require_active_input
from spectra_sherpa.app.services.dag.node_base import (
    Node,
    NodeMetadata,
    NodePolicy,
    NodeResult,
    PortMetadata,
    node_registry,
    register_node,
)
from spectra_sherpa.app.services.dag.nodes.classification import application_nodes, lda_node, plsda_nodes
from spectra_sherpa.app.services.dag.nodes.modeling import pls_core, pls_projection
from spectra_sherpa.app.services.dag.stable_execution_contract import bind_stable_execution_contract
from spectra_sherpa.core.axis_semantics import canonical_axis_unit
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)

_MATRIX = "34e235024877d47b6c59318d5e1a983463b1aebf1ff63c9d32892a2c523fddbc"
_AXIS = "675e01145f77657f4db8d9c9db9f74ed1e463a58bbad06784f58822e36541d5f"


def _digest(values: Any) -> str:
    return hashlib.sha256(np.asarray(values, dtype="<f8").tobytes()).hexdigest()


def _cohort(data: SherpaDataset) -> tuple[np.ndarray, np.ndarray, list[str]]:
    require_active_input(data, name="Tapp olive oils")
    if not isinstance(data, SherpaDataset) or data.shape != (120, 570) or _digest(data.X) != _MATRIX:
        raise ValueError("Tapp replay requires all 120 original spectra in source order")
    axis = data.feature_axis
    if (
        axis is None
        or _digest(axis.values) != _AXIS
        or canonical_axis_unit(axis.units) != "cm-1"
        or data.units != "absorbance"
    ):
        raise ValueError("Tapp replay requires the original absorbance and wavenumber axis")
    table = data.sample_axis.sample_table if data.sample_axis else None
    if not table:
        raise ValueError("Tapp replay requires source oil identifiers")
    oils = np.asarray(table.get("oil_id", []))
    samples = [f"column-{i:03d}" for i in range(2, 122)]
    if not np.array_equal(oils, np.repeat([f"oil-{i:02d}" for i in range(1, 61)], 2)) or not np.array_equal(
        table.get("sample_id"), samples
    ):
        raise ValueError("Tapp replay requires the original oil pairs and column identifiers")
    if "specimen_id" in table and not np.array_equal(table["specimen_id"], oils):
        raise ValueError("Specimen identity conflicts with oil identifiers")
    labels = np.asarray(data.target).reshape(-1)
    if not np.array_equal(labels, np.repeat(["Greece", "Italy", "Portugal", "Spain"], [20, 34, 16, 50])):
        raise ValueError("Tapp replay requires the original country labels")
    return oils, labels, samples


@register_node
class TappOilReplayNode(Node):
    metadata = NodeMetadata(
        node_type="selection.tapp_oil_replay",
        label="Tapp olive oil · paired validation",
        category="selection",
        description="Hold out each oil in turn. Refit eight-factor PLS and equal-prior LDA on the remaining oils.",
        input_types=["SherpaDataset"],
        input_ports=[
            PortMetadata(
                "default", "spectrasherpa://types/SpectralDataset/1.0", required=True, label="Tapp ATR-FTIR spectra"
            )
        ],
        output_type="dict",
        output_ports=[
            PortMetadata(
                "default", "spectrasherpa://types/Categorical/1.0", required=True, label="Out-of-fold countries"
            ),
            PortMetadata(
                "evidence", "spectrasherpa://types/ValidationResult/1.0", required=True, label="Paired fold evidence"
            ),
        ],
        policy=NodePolicy(required_worker_capabilities=["read_dataset"]),
    )

    async def execute(self, input_data: Any = None, **kwargs: Any) -> NodeResult:
        if self.parameters:
            raise ValueError("The Tapp protocol has no adjustable parameters")
        oils, y, samples = _cohort(input_data)
        predictions = np.full(120, None, dtype=object)
        rows = []
        membership = []
        for oil in np.unique(oils):
            held = oils == oil
            train = ~held
            training_oils = np.unique(oils[train])
            overlap = np.intersect1d(training_oils, oils[held])
            if overlap.size or len(training_oils) != 59 or held.sum() != 2:
                raise ValueError("Tapp requires 59 training oils and a separate held-out pair")
            membership.append(
                dict(
                    held_out_oil=str(oil),
                    held_out_samples=[samples[i] for i in np.flatnonzero(held)],
                    training_oils=training_oils.tolist(),
                    oil_overlap_count=int(overlap.size),
                )
            )

            # Neither branch receives embedded responses. Supervision is training-only.
            def spectra(mask: np.ndarray) -> SherpaDataset:
                return SherpaDataset(X=input_data.X[mask], feature_axis=input_data.feature_axis, units=input_data.units)

            fit = await node_registry.create_node(
                "classification.plsda", "pls", {"n_components": 8, "scale": False}
            ).execute(spectra(train), y[train])
            projected = await node_registry.create_node("classification.apply_plsda", "project", {}).execute(
                default=spectra(held), fitted_state=fit.outputs["fitted_state"]
            )
            model = await node_registry.create_node("classification.lda", "lda", {"priors": "equal"}).execute(
                fit.outputs["X_scores"], y[train]
            )
            applied = await node_registry.create_node("classification.apply_lda", "predict", {}).execute(
                default=projected.outputs["X_scores"], fitted_state=model.outputs["fitted_state"]
            )
            predictions[held] = applied.outputs["y_pred"]
            for i in np.flatnonzero(held):
                rows.append(
                    dict(sample_id=samples[i], held_out_oil=str(oil), observed=str(y[i]), predicted=str(predictions[i]))
                )
        facts = dict(
            folds=len(membership),
            max_oil_overlap=max(fold["oil_overlap_count"] for fold in membership),
            training_spectra_per_fold=118,
            components=8,
            correct=int((predictions == y).sum()),
            spectra=len(y),
            method="SIMPLS, mean-centered, unscaled, equal-prior LDA",
            matrix_sha256=_MATRIX,
        )
        return NodeResult(
            outputs={
                "default": predictions.tolist(),
                "evidence": {**facts, "rows": rows, "fold_membership": membership},
            },
            diagnostics=facts,
        )


bind_stable_execution_contract(
    TappOilReplayNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.EVALUATOR,
    implementation_id="spectrasherpa.selection.tapp_oil_replay",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 300, "cpu_seconds": 300, "memory_bytes": 1073741824},
    license_id="AGPL-3.0-only",
    help_reference="docs/nodes/selection-validation.md",
    implementation_modules=(
        pls_core,
        plsda_nodes,
        pls_projection,
        application_nodes,
        lda_node,
    ),
    implementation_distributions=("numpy", "scipy", "scikit-learn"),
    runtime_requirements=(("numpy", "1.26.4"), ("scipy", "1.17.1"), ("scikit-learn", "1.9.0")),
    citations=("https://doi.org/10.1021/jf030232s",),
    deterministic=True,
    target_access="required",
    group_access="required",
)
