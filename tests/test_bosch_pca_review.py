import numpy as np

from spectra_sherpa.app.services.bosch_pca_review import _propose


def test_plasma_proposals_abstain_on_background_and_uncertain_or_distant_frames():
    original = np.array(["transition", "etch", "break", "stabilization", "gas1_plasma", "passivation"], dtype=object)
    predicted = np.array(["etch", "passivation", "etch", "etch", "etch", "etch"], dtype=object)
    labels, changed, _ = _propose(
        original,
        predicted,
        np.array([1, 0.8, 1, 1, 1, 1]),
        np.array([1, 1, 1, 1, 99, 1]),
        np.array([1, 1, 1, 1, 1, 99]),
        5,
        5,
    )
    assert labels.tolist() == ["etch", "etch", "break", "stabilization", "gas1_plasma", "passivation"]
    assert changed.tolist() == [True, False, False, False, False, False]
    assert original[0] == "transition"


def test_background_like_prediction_never_becomes_a_relabeling_candidate():
    original = np.array(["transition", "mixed_plasma"], dtype=object)
    labels, changed, _ = _propose(
        original, np.array(["background", "background"]), np.ones(2), np.zeros(2), np.zeros(2), 5, 5
    )
    assert labels.tolist() == original.tolist()
    assert not changed.any()
