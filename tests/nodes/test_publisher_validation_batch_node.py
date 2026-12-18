import numpy as np
import pytest

from spectra_sherpa.app.lib.local_example_pack import BUNDLED_PACK
from spectra_sherpa.app.lib.sample_identity import sample_ids
from spectra_sherpa.app.services.dag.nodes.selection import publisher_validation_batch_node as batch
from spectra_sherpa.sdk.data import read


def test_reserved_batch_keeps_calibration_unchanged(monkeypatch):
    raw = read(BUNDLED_PACK / batch.FILE, y="Ethanol")
    mask = np.array(raw.sample_axis.include_mask)
    active = raw[mask, :]
    b4 = batch.validation_batch(active)
    assert set(sample_ids(active)).isdisjoint(sample_ids(b4))
    assert b4.n_samples == 13 and b4.sample_axis.include_mask.all()
    assert set(b4.sample_axis.sample_table["analysis_group"]) == {"B4"}
    np.testing.assert_array_equal(raw.sample_axis.include_mask, mask)
    with pytest.raises(ValueError, match="original active"):
        batch.validation_batch(active[1:, :])
    monkeypatch.setattr(batch, "SHA256", "0" * 64)
    with pytest.raises(ValueError, match="differs"):
        batch.validation_batch(active)
