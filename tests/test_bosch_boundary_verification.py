"""A label-free edge is located from spectral scores, never from phase labels."""

import numpy as np
import pytest
from spectra_sherpa.app.services.bosch_boundary_verification import spectral_change_point


def test_spectral_split_finds_the_observed_edge_and_not_window_midpoint():
    rng = np.random.default_rng(2)
    scores = rng.normal(0, 0.1, (81, 8))
    scores[31:, 0] += 10
    split, fraction = spectral_change_point(scores)
    assert split == 31
    assert fraction > 0.99
    # Coordinates and additive score offsets cannot change the selected edge.
    rotated = scores[:, ::-1] + 100
    assert spectral_change_point(rotated)[0] == 31


def test_constant_spectra_do_not_claim_explained_change_and_short_windows_refuse():
    assert spectral_change_point(np.ones((12, 8)))[1] == 0
    with pytest.raises(ValueError, match="Not enough"):
        spectral_change_point(np.ones((8, 8)))
