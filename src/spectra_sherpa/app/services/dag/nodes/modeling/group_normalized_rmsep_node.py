"""Evaluate replicate predictions with equal weight per laboratory and concentration."""

from __future__ import annotations

from typing import Any

import numpy as np

from spectra_sherpa.app.lib import sample_identity
from spectra_sherpa.app.services.dag.io_contracts import require_active_input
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


def normalized_rmsep(predictions, context, fits, *, replicates: int) -> dict:
    """Score only a complete five-lab by five-level Fornasaro panel."""
    require_active_input(context, name="application rows")
    ids = sample_identity.sample_ids(context)
    if not ids or not isinstance(fits, dict) or not isinstance(fits.get("groups"), dict):
        raise ValueError("Expected sample IDs and per-laboratory fits.")
    if (
        fits.get("group_column") != "laboratory"
        or ids != fits.get("application_sample_ids")
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Expected the exact application sample IDs in prediction order.")
    table = context.sample_axis.sample_table
    y = np.asarray(context.target, dtype=float)
    pred = np.asarray(predictions, dtype=float)
    for values in (y, pred):
        if values.shape not in ((len(ids),), (len(ids), 1)) or not np.isfinite(values).all():
            raise ValueError("One finite observation and prediction are required for every row.")
    if replicates not in (3, 9) or len(fits["groups"]) != 5:
        raise ValueError("Expected five laboratory fits and three or nine replicates.")
    if not table or "laboratory" not in table or "source_sample" not in table:
        raise ValueError("Missing laboratory or source_sample column.")
    groups = table["laboratory"]
    levels = table["source_sample"]
    if len(groups) != len(ids) or len(levels) != len(ids) or not all(isinstance(v, str) and v.strip() for v in groups):
        raise ValueError("A laboratory and level are required for each test sample.")
    if set(groups) != set(fits["groups"]) or set(levels) != {"X1", "X2", "X3", "X4", "X5"}:
        raise ValueError("Expected test levels X1–X5 and all fitted laboratories.")
    cells = []
    for lab, fit in sorted(fits["groups"].items()):
        low, high = fit["calibration_range"]
        if not np.isfinite([low, high]).all() or high <= low:
            raise ValueError("Every calibration range must be finite and positive.")
        for level in sorted(set(levels)):
            mask = (np.asarray(groups) == lab) & (np.asarray(levels) == level)
            if mask.sum() != replicates or np.ptp(y[mask]) != 0:
                raise ValueError("Missing replicates or inconsistent references in a laboratory level.")
            observed = float(y[mask].mean())
            predicted = float(pred[mask].mean())
            cells.append(
                dict(
                    laboratory=lab,
                    level=level,
                    observed=observed,
                    predicted=predicted,
                    normalized_error=(predicted - observed) / (high - low),
                )
            )
    return {
        "cells": cells,
        "replicates": replicates,
        "normalized_rmsep_percent": float(100 * np.sqrt(np.mean([cell["normalized_error"] ** 2 for cell in cells]))),
    }


@register_node
class GroupNormalizedRmsepNode(Node):
    metadata = NodeMetadata(
        node_type="diagnostics.group_normalized_rmsep",
        category="regression",
        label="Fornasaro normalized RMSEP",
        description="Average replicate predictions in 25 laboratory and concentration cells. "
        "Divide each error by its laboratory calibration range before pooling.",
        policy=NodePolicy(),
        input_types=["array", "SherpaDataset", "dict"],
        output_type="dict",
        input_ports=[
            PortMetadata("default", "spectrasherpa://types/TargetMatrix/1.0", label="Predictions"),
            PortMetadata("application", "spectrasherpa://types/SpectralDataset/1.0", label="Test rows"),
            PortMetadata("fits", "spectrasherpa://types/ValidationResult/1.0", label="Laboratory fits"),
        ],
        output_ports=[
            PortMetadata("default", "spectrasherpa://types/ValidationResult/1.0", label="Normalized RMSEP (%)")
        ],
        parameters=[
            NodeParameter(
                name="replicates",
                label="Replicates per cell",
                param_type="number",
                default=3,
                min_value=3,
                max_value=9,
                max_value_reason="The solid gold protocol uses nine replicates.",
            )
        ],
    )

    def supports_python_export(self) -> bool:
        return True

    def generate_python(self, inputs, indent="    ", use_scp=True):
        return [
            f"{indent}from spectra_sherpa.app.services.dag.nodes.modeling.group_normalized_rmsep_node "
            "import normalized_rmsep",
            f"{indent}results[{self.node_id!r}] = normalized_rmsep({inputs['default']}, {inputs['application']}, "
            f"{inputs['fits']}, replicates={self.parameters.get('replicates',3)!r})",
        ]

    async def execute(self, input_data: Any = None, application: Any = None, fits: Any = None, **kwargs: Any):
        result = normalized_rmsep(input_data, application, fits, replicates=self.parameters.get("replicates", 3))
        return NodeResult(outputs={"default": result})


bind_stable_execution_contract(
    GroupNormalizedRmsepNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.EVALUATOR,
    implementation_id="spectrasherpa.diagnostics.group_normalized_rmsep",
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
    implementation_modules=(sample_identity,),
    implementation_distributions=("numpy",),
    runtime_requirements=(("numpy", "1.26.4"),),
    citations=(
        "Fornasaro et al., Surface Enhanced Raman Spectroscopy for Quantitative Analysis: Results of a "
        "Large-Scale European Multi-Instrument Interlaboratory Study, Anal. Chem. 92 (2020) 4053-4064, "
        "doi:10.1021/acs.analchem.9b05658",
    ),
    deterministic=True,
    target_access="required",
    group_access="required",
)
