"""The published workflows remain inspectable without reopening new fitting rights."""

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.core.contract_compatibility import (
    _flat_channel_inspection_reader,
    _study_bindings,
    _study_inspection_reader,
)
from spectra_sherpa.core.node_identity import node_contract_digest_is_compatible


def test_exact_study_contract_readers():
    for operation, record in _study_bindings().items():
        current = node_registry.get_metadata(operation).resolved_execution_contract()
        current = _flat_channel_inspection_reader(current)
        assert current.digest == record["consumer_digest"]
        previous = _study_inspection_reader(current)
        assert previous.digest == record["previous"]["digest"]
        assert previous.payload["operation_id"] == operation
        assert node_contract_digest_is_compatible(operation, previous.digest, current.digest) == (
            operation in {"preprocess.derivative", "preprocess.msc", "preprocess.apply_fitted_msc"}
        )
        assert not node_contract_digest_is_compatible(operation, current.digest, previous.digest)
        assert not node_contract_digest_is_compatible(operation, "0" * 64, current.digest)


def test_sealed_msc_derivative_application_rejoins_original_plan():
    # Synthetic 12 x 8 spectra (seed 17) exported with public 0c0d4e64.
    from pathlib import Path

    import pytest

    from spectra_sherpa.app.types import type_registry
    from spectra_sherpa.sdk.canonical_application import (
        CanonicalApplicationPlan,
        CanonicalApplicationPlanError,
        _digest,
    )
    from spectra_sherpa.sdk.canonical_project import CanonicalProjectPackage

    if not type_registry.is_loaded:
        type_registry.load(Path(__file__).parents[1] / "src/spectra_sherpa/app/types")
    archive = (Path(__file__).parent / "fixtures/v079-study-predecessor.sherpa").read_bytes()
    restored = CanonicalProjectPackage.from_archive(archive)
    assert restored.archive_sha256 == "3a84d09b9e8df0f6f54f0a95fb0d1c13fba6576e3364c08eff9a3e56495033ff"
    assert restored.archive == archive
    for field, value in (("application_contract_digest", "0" * 64), ("parameters", {"reference_method": "median"})):
        detached = restored.application_plan.as_dict()
        detached["nodes"][0][field] = value
        detached.pop("application_plan_digest")
        detached["application_plan_digest"] = _digest(detached)
        with pytest.raises(CanonicalApplicationPlanError):
            CanonicalApplicationPlan.from_dict(detached).require_matches(restored.capsule, restored.artifact)
