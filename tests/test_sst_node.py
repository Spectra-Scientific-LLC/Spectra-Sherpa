"""transfer.sst against the published equation, on hand-checkable and random standards."""

from __future__ import annotations

import copy

import numpy as np
import pytest

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.dag.nodes.transfer import ApplySpectralTransferNode, SSTNode


def _dataset(matrix, *, prefix="standard", axis=None):
    matrix = np.asarray(matrix, dtype=float)
    values = np.linspace(600.0, 1800.0, matrix.shape[1]) if axis is None else axis
    return SherpaDataset(
        X=matrix,
        feature_axis=SpectralAxis(values=values, units="cm-1", quantity="wavenumber"),
        sample_axis=SampleAxis(labels=[f"{prefix}-{i}" for i in range(len(matrix))]),
        units="absorbance",
    )


def _instruments(seed=11, standards=6, channels=20):
    rng = np.random.default_rng(seed)
    scores = rng.normal(size=(standards + 5, 3))
    primary, secondary = scores @ rng.normal(size=(3, channels)), scores @ rng.normal(size=(3, channels))
    return primary, secondary, standards


def _fit_apply(node, primary, secondary, new):
    envelope = node._execute_sync(_dataset(primary), _dataset(secondary)).outputs["fitted_state"]
    return (
        ApplySpectralTransferNode("apply", {})._execute_sync(_dataset(new, prefix="new"), envelope).outputs["default"]
    )


def test_one_component_by_hand():
    # Both sets lie on one shared component: primary [1, 0], secondary [0, 1].
    primary, secondary = [[1.0, 0.0], [2.0, 0.0]], [[0.0, 1.0], [0.0, 2.0]]
    moved = _fit_apply(SSTNode("sst", {"n_components": 1}), primary, secondary, [[0.0, 3.0], [5.0, 3.0]])
    # The secondary part 3 moves to the first channel. The 5 lies outside the component and stays.
    np.testing.assert_allclose(moved.X, [[3.0, 0.0], [8.0, 0.0]], atol=1e-12)


@pytest.mark.parametrize("scale", [False, True])
def test_matches_the_published_equation(scale):
    primary, secondary, n = _instruments()
    noise = np.random.default_rng(3).normal(scale=0.05, size=secondary.shape)
    secondary = 0.2 * secondary + noise
    result = _fit_apply(
        SSTNode("sst", {"n_components": 2, "scale_secondary": scale}), primary[:n], secondary[:n], secondary[n:]
    )
    factor = np.sqrt((primary[:n] ** 2).sum() / (secondary[:n] ** 2).sum()) if scale else 1.0
    values, vectors = np.linalg.eigh(
        np.hstack([primary[:n], factor * secondary[:n]]).T @ np.hstack([primary[:n], factor * secondary[:n]])
    )
    loadings = vectors[:, np.argsort(values)[::-1][:2]].T
    p, s = loadings[:, : primary.shape[1]], loadings[:, primary.shape[1] :]
    new = factor * secondary[n:]
    expected = new + new @ s.T @ np.linalg.inv(s @ s.T) @ (p - s)
    np.testing.assert_allclose(result.X, expected, atol=1e-9)


def test_exact_shared_subspace_is_recovered():
    primary, secondary, n = _instruments()
    moved = _fit_apply(SSTNode("sst", {"n_components": 3}), primary[:n], secondary[:n], secondary[n:])
    np.testing.assert_allclose(moved.X, primary[n:], atol=1e-9)
    assert moved.sample_axis.labels == [f"new-{i}" for i in range(5)]
    assert "transfer.sst" in str(moved.provenance.to_list()[-1])


def test_refuses_unsupported_requests():
    primary, secondary, n = _instruments()
    with pytest.raises(ValueError, match="support only 3"):
        SSTNode("sst", {"n_components": 4})._execute_sync(_dataset(primary[:n]), _dataset(secondary[:n]))
    with pytest.raises(ValueError, match="identical spectral grid"):
        SSTNode("sst", {})._execute_sync(
            _dataset(primary[:n]), _dataset(secondary[:n], axis=np.linspace(601.0, 1801.0, secondary.shape[1]))
        )
    with pytest.raises(ValueError, match="identical ordered sample identities"):
        SSTNode("sst", {})._execute_sync(_dataset(primary[:n]), _dataset(secondary[:n], prefix="other"))
    for bad in ({"n_components": 0}, {"n_components": True}, {"scale_secondary": 1}, {"window": 3}):
        with pytest.raises(ValueError):
            SSTNode("sst", bad)._execute_sync(_dataset(primary[:n]), _dataset(secondary[:n]))


def test_application_refuses_a_changed_state():
    primary, secondary, n = _instruments()
    envelope = SSTNode("sst", {})._execute_sync(_dataset(primary[:n]), _dataset(secondary[:n])).outputs["fitted_state"]
    changed = copy.deepcopy(envelope)
    changed["state"]["primary_loadings"][0][0] += 0.1
    with pytest.raises(ValueError, match="content digest"):
        ApplySpectralTransferNode("apply", {})._execute_sync(_dataset(secondary[n:]), changed)
    changed["state"]["secondary_loadings_pinv"][0][0] += 1.0
    with pytest.raises(ValueError, match="inverse"):
        ApplySpectralTransferNode("apply", {})._execute_sync(_dataset(secondary[n:]), changed)
