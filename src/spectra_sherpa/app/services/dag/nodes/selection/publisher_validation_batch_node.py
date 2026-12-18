"""The separately reserved publisher batch for the Klaverdijk ethanol study."""

import hashlib

import numpy as np

from spectra_sherpa.app.lib import sample_identity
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

FILE = "prepared-yeast-bioreactor-fermentation-01-888af9747c5c.csv"
SHA256 = "888af9747c5c2977c636e7f9a58b1706e68b182b7630d06f3960161546571f29"


def validation_batch(active):
    """Only a verified reference replay can obtain these 13 reserved spectra."""
    from spectra_sherpa.app.lib.local_example_pack import BUNDLED_PACK
    from spectra_sherpa.sdk.data import read

    path = BUNDLED_PACK / FILE
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError("The yeast reference differs from the publisher replay fixture.")
    raw = read(path, y="Ethanol")
    axis = raw.sample_axis
    table = axis.sample_table
    mask = np.asarray(axis.include_mask, dtype=bool)
    batch = np.asarray(table["analysis_group"]) == "B4"
    if (
        batch.sum() != 13
        or mask.sum() != 52
        or np.any(mask & batch)
        or not np.array_equal(batch, np.asarray(table["source_partition"]) == "val")
        or set(np.asarray(axis.exclusion_reasons)[batch]) != {"Original validation reserved"}
    ):
        raise ValueError("The reserved B4 population has changed.")
    expected = raw[mask, :]
    if (
        sample_identity.sample_ids(active) != sample_identity.sample_ids(expected)
        or not np.array_equal(active.X, expected.X)
        or not np.array_equal(active.feature_axis.values, expected.feature_axis.values)
        or not np.array_equal(np.ravel(active.target), np.ravel(expected.target))
        or any(
            list(active.sample_axis.sample_table[key]) != list(expected.sample_axis.sample_table[key])
            for key in ("analysis_group", "source_partition")
        )
    ):
        raise ValueError("B4 prediction requires the original active yeast spectra and ethanol references.")
    b4 = raw[batch, :]
    b4.sample_axis = b4.sample_axis.model_copy(
        update={"include_mask": np.ones(13, dtype=bool), "exclusion_reasons": None}
    )
    return b4


@register_node
class PublisherValidationBatchNode(Node):
    metadata = NodeMetadata(
        node_type="selection.publisher_validation_batch",
        label="Klaverdijk B4 validation batch",
        category="selection",
        description="Check the active yeast source and read the 13 reserved B4 spectra.",
        input_types=["SherpaDataset"],
        input_ports=[PortMetadata("default", "spectrasherpa://types/SpectralDataset/1.0", label="Active yeast source")],
        output_type="dict",
        output_ports=[
            PortMetadata("default", "spectrasherpa://types/SpectralDataset/1.0", label="B4 spectra"),
            PortMetadata("target", "spectrasherpa://types/TargetMatrix/1.0", label="Ethanol (mM)"),
        ],
        policy=NodePolicy(required_worker_capabilities=["read_dataset"]),
    )

    async def execute(self, input_data=None, **kwargs):
        b4 = validation_batch(input_data)
        return NodeResult(outputs={"default": b4, "target": b4.target})


bind_stable_execution_contract(
    PublisherValidationBatchNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.STATELESS_TRANSFORM,
    implementation_id="spectrasherpa.selection.publisher_validation_batch",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="generates_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 300, "cpu_seconds": 300, "memory_bytes": 1073741824},
    license_id="AGPL-3.0-only",
    help_reference="docs/nodes/selection-validation.md",
    implementation_modules=(sample_identity,),
    implementation_distributions=("numpy", "scipy", "scikit-learn"),
    runtime_requirements=(("numpy", "1.26.4"), ("scipy", "1.17.1"), ("scikit-learn", "1.9.0")),
    citations=("https://doi.org/10.1007/s00216-025-05768-5",),
    deterministic=True,
    target_access="required",
    group_access="required",
)
