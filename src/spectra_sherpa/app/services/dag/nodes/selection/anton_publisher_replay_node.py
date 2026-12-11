"""Pinned reference benchmark for Lange et al., Table 2."""

from spectra_sherpa.app.lib import anton_publisher_replay
from spectra_sherpa.app.services.dag.node_base import (
    Node,
    NodeMetadata,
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


@register_node
class AntonPublisherReplayNode(Node):
    metadata = NodeMetadata(
        node_type="selection.anton_publisher_replay",
        label="Anton 532 publisher-fold PLS",
        category="selection",
        description="Evaluate the complete bundled Anton 532 benchmark on the five published well-disjoint folds.",
        input_types=[],
        input_ports=[],
        output_type="dict",
        output_ports=[
            PortMetadata("default", "spectrasherpa://types/ValidationResult/1.0", label="Pooled out-of-fold results")
        ],
        policy=NodePolicy(required_worker_capabilities=["read_dataset"]),
    )

    async def execute(self, **kwargs):
        if self.parameters:
            raise ValueError("The Anton 532 publication benchmark takes no configurable parameters")
        summary, receipt = anton_publisher_replay.replay_bundled_cohort()
        glucose = next(m for m in summary["metrics"] if m["target"] == "glucose")
        facts = {
            "glucose_oof_r2": glucose["sherpa_r2"],
            "published_glucose_r2": float(glucose["published_r2"]),
            "glucose_within_tolerance": glucose["within_tolerance"],
            "folds": len(receipt["runs"]),
            "evaluated_spectra": len(receipt["sample_folds"]),
            "specimens": summary["specimens"],
        }
        return NodeResult(
            outputs={
                "default": {**summary, **facts, "fold_evidence": receipt["runs"], "membership": receipt["sample_folds"]}
            },
            diagnostics=facts,
        )


bind_stable_execution_contract(
    AntonPublisherReplayNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.EVALUATOR,
    implementation_id="spectrasherpa.selection.anton_publisher_replay",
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
    implementation_modules=(anton_publisher_replay,),
    implementation_distributions=("numpy", "scipy", "scikit-learn"),
    runtime_requirements=(("numpy", "1.26.4"), ("scipy", "1.17.1"), ("scikit-learn", "1.9.0")),
    citations=("https://doi.org/10.1016/j.saa.2025.125861",),
    deterministic=True,
    target_access="required",
    group_access="required",
)
