"""model.svd on spectra, score geometry and cohort-only reconstruction."""

import asyncio

import numpy as np
import pytest

import spectra_sherpa.sdk as ss
from spectra_sherpa.app.services.dag.nodes.modeling.svd_node import SVDNode


def run(x, **params):
    return asyncio.run(SVDNode("s", params).execute(x)).outputs


def test_threshold_is_strict_and_independent_of_truncation():
    out = run(np.diag([100.0, 3.0, 1.0]), n_components=1)
    assert out["metrics"]["threshold_rank"] == 2
    assert out["singular_values"] == [100.0, 3.0, 1.0]
    np.testing.assert_allclose(out["residual_fraction"], np.sqrt(np.array([10.0, 1.0, 0]) / 10010))
    np.testing.assert_allclose(out["default"].X, np.diag([100.0, 0.0, 0.0]))
    assert "_model_artifact" not in out


@pytest.mark.parametrize("center", [True, False])
@pytest.mark.parametrize("shape", [(4, 55), (19, 3), (4, 4)])
def test_geometry_and_export(shape, center):
    x = np.random.default_rng(91).normal(size=shape)
    src = ss.data.from_array(x, x=np.arange(shape[1]) + 400.0, units="cm-1")
    before = src.scientific_digest
    out = run(src, center=center)
    offset = x.mean(0) if center else np.zeros(x.shape[1])
    gram = (x - offset) @ (x - offset).T
    np.testing.assert_allclose(
        np.square(out["singular_values"]), np.linalg.eigvalsh(gram)[::-1][: min(shape)], atol=1e-10
    )
    np.testing.assert_allclose(np.asarray(out["scores"]) @ np.array(out["right_vectors"]).T + offset, out["default"].X)
    np.testing.assert_allclose(np.array(out["left_vectors"]) * out["singular_values"][:2], out["scores"])
    assert np.linalg.norm(x - out["default"].X) / np.linalg.norm(x - offset) == pytest.approx(
        out["residual_fraction"][1]
    )
    assert src.scientific_digest == before
    np.testing.assert_array_equal(src.feature_axis.values, out["default"].feature_axis.values)
    assert out["default"].feature_axis.units == src.feature_axis.units
    assert out["default"].provenance
    ns = {"X": src, "results": {}}
    exec("\n".join(SVDNode("s", {"center": center}).generate_python({"default": "X"}, indent="")), ns)
    np.testing.assert_array_equal(ns["results"]["s"]["default"].X, out["default"].X)


@pytest.mark.parametrize(
    "params",
    [
        {"n_components": 3},
        {"n_components": 1.5},
        {"n_components": True},
        {"center": 1},
        {"other": 1},
        {"relative_threshold": float("nan")},
        {"relative_threshold": 1},
        {"relative_threshold": -0.01},
    ],
)
def test_refuse(params):
    with pytest.raises(ValueError):
        run(np.eye(2), **params)


@pytest.mark.parametrize(
    "x", [np.zeros((3, 3)), np.ones((1, 3)), np.array([[1, np.inf], [0, 2]]), np.full((3, 4), np.nan)]
)
def test_bad_data(x):
    with pytest.raises(ValueError):
        run(x)


def test_tied_subspace_cannot_be_split():
    with pytest.raises(ValueError, match="tied subspace"):
        run(np.eye(3))
    np.testing.assert_allclose(run(np.eye(3), n_components=3)["default"].X, np.eye(3))


def test_absorbance_rank_and_reconstruction():
    axis = np.linspace(250, 800, 551)
    bands = np.exp(-(((axis[None, :] - np.array([[440], [600]])) / 40) ** 2))
    fraction = np.linspace(0, 1, 12)
    x = np.column_stack([fraction, 1 - fraction]) @ bands
    out = run(ss.data.from_array(x, x=axis, units="nm"))
    assert out["metrics"]["threshold_rank"] == 2
    np.testing.assert_allclose(out["default"].X, x, atol=1e-12)
