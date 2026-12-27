"""Saved plans and Runs from before projected PLS scores keep their exact application contracts."""

import json
from importlib.resources import files

import pytest

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.core import contract_compatibility as authority
from spectra_sherpa.core.node_identity import node_contract_digest_is_compatible

_READERS = json.loads(files("spectra_sherpa.core").joinpath("contract_readers_v079_projection.json").read_bytes())[
    "readers"
]
_OPERATIONS = sorted(_READERS)


def test_reader_covers_exactly_the_six_application_operations():
    assert _OPERATIONS == [
        "classification.apply_knn",
        "classification.apply_plsda",
        "classification.apply_simca",
        "model.apply_fitted_pls",
        "model.load_apply",
        "model.predict_regression",
    ]


@pytest.mark.parametrize("operation", _OPERATIONS)
def test_live_contract_reads_through_to_its_exact_predecessor(operation):
    live = node_registry.get_metadata(operation).resolved_execution_contract()
    live = authority._numerical_inspection_reader(authority._study_inspection_reader(live))
    record = _READERS[operation]
    assert live.digest == record["consumer_digest"]
    previous = authority._projection_inspection_reader(live)
    assert previous.digest == record["previous"]["digest"] != live.digest
    assert authority.projection_application_predecessor(operation, live.digest) == previous.digest
    # Application reads the predecessor, never the reverse.
    assert node_contract_digest_is_compatible(operation, previous.digest, live.digest)
    assert not authority.stateless_application_predecessor_is_compatible(operation, live.digest, previous.digest)
    # Scientific declarations are unchanged; outputs only gain projected scores.
    added = [port for port in live.payload["semantic_outputs"] if port not in previous.payload["semantic_outputs"]]
    assert {port["name"] for port in added} <= {"x_scores", "X_scores"}


def test_unknown_or_foreign_digests_are_not_read():
    live = node_registry.get_metadata("model.apply_fitted_pls").resolved_execution_contract()
    other = _READERS["classification.apply_plsda"]["previous"]["digest"]
    assert authority.projection_application_predecessor("model.apply_fitted_pls", "0" * 64) is None
    assert not node_contract_digest_is_compatible("model.apply_fitted_pls", other, live.digest)


def test_load_apply_still_reaches_its_contract_before_variable_selection_binding():
    live = node_registry.get_metadata("model.load_apply").resolved_execution_contract()
    _, before_binding = authority._VARIABLE_SELECT_BINDING_READERS["model.load_apply"]
    assert authority._rpd_inspection_reader(live).digest == before_binding


def test_numerical_readers_preserve_only_exact_predecessors():
    for op, (live, old, *_) in authority._NUMERICAL_READERS.items():
        current = node_registry.get_metadata(op).resolved_execution_contract()
        current = authority._study_inspection_reader(current)
        assert current.digest == live
        assert authority._numerical_inspection_reader(current).digest == old
        if op == "classification.apply_knn":
            assert node_contract_digest_is_compatible(op, old, live)
            assert node_contract_digest_is_compatible(op, _READERS[op]["previous"]["digest"], live)
            assert not authority.stateless_application_predecessor_is_compatible(op, live, old)
    for entry in authority._KNN_LABEL_PREDECESSORS:
        check = authority.saved_state_predecessor_is_compatible
        assert check(entry.predecessor_digest, entry.consumer_digest, serializer=entry.serializer)
        assert not check(entry.consumer_digest, entry.predecessor_digest, serializer=entry.serializer)
        assert not check(entry.predecessor_digest, entry.consumer_digest, serializer="wrong")


def test_flat_channel_readers_preserve_exact_predecessors_and_custody():
    assert set(authority._FLAT_CHANNEL_READERS) == {
        "classification.plsda",
        "diagnostics.calibration_cv",
        "model.fitted_pls",
        "model.group_calibration",
        "selection.cars",
        "selection.ipls",
        "selection.mcuve",
        "selection.nested_cv",
        "selection.stability",
        "transfer.pds",
    }
    for op, (live, old, *_) in authority._FLAT_CHANNEL_READERS.items():
        current = node_registry.get_metadata(op).resolved_execution_contract()
        assert current.digest == live
        prior = authority._flat_channel_inspection_reader(current)
        assert prior.digest == old
        assert authority._flat_channel_inspection_reader(prior) is prior
        assert authority.saved_state_predecessor_is_compatible(old, live, operation_id=op) == (
            op in {"model.fitted_pls", "classification.plsda"}
        )
        assert not authority.saved_state_predecessor_is_compatible(live, old, operation_id=op)
        assert not authority.saved_state_predecessor_is_compatible(old, live, operation_id=op, serializer="wrong")
