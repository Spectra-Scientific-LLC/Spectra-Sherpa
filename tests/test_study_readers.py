"""The published workflows remain inspectable without reopening new fitting rights."""

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.core.contract_compatibility import _study_bindings, _study_inspection_reader
from spectra_sherpa.core.node_identity import node_contract_digest_is_compatible


def test_exact_study_contract_readers():
    for operation, record in _study_bindings().items():
        current = node_registry.get_metadata(operation).resolved_execution_contract()
        assert current.digest == record["consumer_digest"]
        previous = _study_inspection_reader(current)
        assert previous.digest == record["previous"]["digest"]
        assert previous.payload["operation_id"] == operation
        assert node_contract_digest_is_compatible(operation, previous.digest, current.digest) == (
            operation in {"preprocess.derivative", "preprocess.msc", "preprocess.apply_fitted_msc"}
        )
        assert not node_contract_digest_is_compatible(operation, current.digest, previous.digest)
        assert not node_contract_digest_is_compatible(operation, "0" * 64, current.digest)
