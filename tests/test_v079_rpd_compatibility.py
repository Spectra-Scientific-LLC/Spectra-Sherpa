"""The held-out statistic changes run evidence only."""

import json
from pathlib import Path

import numpy as np
import pytest

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.services.dag import node_registry
from spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node import verify_fitted_pls_state_envelope
from spectra_sherpa.core.contract_compatibility import (
    _RESPONSE_AXES_READERS,
    _RPD_READERS,
    _flat_channel_inspection_reader,
    _response_axes_inspection_reader,
    _rpd_inspection_reader,
    _study_inspection_reader,
    previous_board_inspection_reader,
    saved_state_predecessor_is_compatible,
    stateless_application_predecessor_is_compatible,
)


@pytest.mark.parametrize("operation", _RPD_READERS)
def test_only_pls_admits_saved_state(operation):
    live = node_registry.get_metadata(operation).resolved_execution_contract()
    assert _rpd_inspection_reader(_response_axes_inspection_reader(live)).digest == _RPD_READERS[operation][1]
    live = _response_axes_inspection_reader(_study_inspection_reader(_flat_channel_inspection_reader(live)))
    current, prior = _RPD_READERS[operation]
    assert live.digest == current
    assert _rpd_inspection_reader(live).digest == prior
    assert saved_state_predecessor_is_compatible(prior, current, operation_id=operation) == (
        operation == "model.fitted_pls"
    )
    assert not saved_state_predecessor_is_compatible(current, prior, operation_id=operation)


def test_published_multiresponse_model_without_refitting():
    # Unmodified public 3e67b59, seeded synthetic spectra. Only the seven application rows are included.
    fixture = json.loads((Path(__file__).parent / "fixtures/v078-predecessor-pls.json").read_text())
    envelope = fixture["fitted_state"]
    original = json.dumps(envelope, sort_keys=True)
    state = verify_fitted_pls_state_envelope(envelope)
    assert state["diagnostic_state"]["neighborhood_support"] == "unavailable_aggregate_state"
    node = node_registry.create_node("model.fitted_pls", "fit", {})
    actual = node.apply_fitted_state(SherpaDataset(X=np.asarray(fixture["application_input"])), state)
    np.testing.assert_allclose(actual, fixture["expected_predictions"], rtol=1e-12, atol=1e-12)
    assert json.dumps(envelope, sort_keys=True) == original
    with pytest.raises(ValueError, match="not compatible"):
        verify_fitted_pls_state_envelope({**envelope, "source_contract_digest": "f" * 64})
    with pytest.raises(ValueError, match="closed serializer"):
        verify_fitted_pls_state_envelope({**envelope, "state": {**state, "prediction_rpd": 2.4}})


@pytest.mark.parametrize("operation", _RESPONSE_AXES_READERS)
def test_response_axes_predecessors_are_exact_and_inspection_only(operation):
    live = node_registry.get_metadata(operation).resolved_execution_contract()
    current, prior = _RESPONSE_AXES_READERS[operation]
    assert live.digest == current
    previous = _response_axes_inspection_reader(live)
    assert previous.digest == prior
    assert _response_axes_inspection_reader(previous) is previous
    assert previous_board_inspection_reader(live).digest == previous_board_inspection_reader(previous).digest
    for source, destination in ((prior, current), (current, prior)):
        assert not saved_state_predecessor_is_compatible(source, destination, operation_id=operation)
        assert not stateless_application_predecessor_is_compatible(operation, source, destination)
