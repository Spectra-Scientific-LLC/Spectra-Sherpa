"""Independent full covariance oracle for preprocess.y_gradient_glsw."""

import json

import numpy as np
import pytest
from scipy.signal import savgol_filter

from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis, TargetContext
from spectra_sherpa.app.services.dag.node_base import node_registry


def dataset(x, y=None):
    return SherpaDataset(X=x, feature_axis=SpectralAxis(values=np.arange(x.shape[1]) + 1100.0, units="nm"), target=y)


def node(alpha=0.01):
    return node_registry.create_node("preprocess.y_gradient_glsw", "weight", {"alpha": alpha})


@pytest.mark.asyncio
async def test_reference_oracle_state_and_export():
    rng = np.random.default_rng(70)
    x = rng.normal(size=(10, 13))
    y = np.array([2.0, 5.0, 9.0, 5.0, 1.0, 22.0, 4.0, 6.0, 12.0, 25.0])
    order = np.argsort(y, kind="stable")
    gradients = savgol_filter(np.column_stack((y, x))[order], 5, 1, deriv=1, axis=0)[2:-2]
    dy = gradients[:, 0]
    w = np.diag(2 ** (-dy / np.std(dy, ddof=1)))
    dx = gradients[:, 1:]
    values, vectors = np.linalg.eigh(dx.T @ w @ w @ dx)
    g = vectors @ np.diag(1 / np.sqrt(1 + values / 0.01)) @ vectors.T
    z = rng.normal(size=(3, 13))
    calibration = dataset(x.copy(), y)
    future = dataset(z.copy(), np.arange(3.0))
    op = node()
    state = json.loads(json.dumps(op.fit_fitted_state(calibration, y), allow_nan=False))
    live = (await op.run(default=future, reference=calibration)).outputs["default"]
    exported = {}
    exec(
        "\n".join(op.generate_python({"default": "z", "reference": "ref"}, indent="")),
        {"results": exported, "z": future, "ref": calibration},
    )
    for d in (live, exported["weight"], op.apply_fitted_state(future, state)):
        np.testing.assert_allclose(d.X, z @ g, atol=1e-10)
        np.testing.assert_array_equal(d.target, future.target)
        np.testing.assert_array_equal(d.feature_axis.values, future.feature_axis.values)
        assert d.provenance.to_list()[-1]["op_id"] == "preprocess.y_gradient_glsw"
    blind = (await op.run(default=dataset(z), reference=calibration)).outputs["default"]
    np.testing.assert_allclose(blind.X, live.X)
    np.testing.assert_array_equal(calibration.X, x)
    np.testing.assert_array_equal(future.X, z)
    with pytest.raises(ValueError, match="axis"):
        op.apply_fitted_state(future[:, ::-1], state)
    with pytest.raises(ValueError, match="alpha"):
        node(0.5).apply_fitted_state(future, state)
    state["basis"][0][0] = 10
    with pytest.raises(ValueError, match="attenuation"):
        op.apply_fitted_state(future, state)


@pytest.mark.parametrize("a", [True, 0, -1, np.nan, np.inf, 1e7])
def test_bad_alpha(a):
    with pytest.raises((TypeError, ValueError)):
        node(a).fit_fitted_state(dataset(np.eye(8)), np.arange(8.0) ** 2)


@pytest.mark.parametrize(
    "y", [np.ones(8), np.arange(8.0), np.ones((8, 2)), np.arange(7.0), [0, 1, 1, 2, 4, 5, 6, np.nan]]
)
def test_invalid_gradients(y):
    with pytest.raises(ValueError):
        node().fit_fitted_state(dataset(np.eye(8)), y)


def test_minimum_and_finite_inputs():
    with pytest.raises(ValueError):
        node().fit_fitted_state(dataset(np.eye(5)), np.arange(5.0) ** 2)
    x = np.eye(6)
    x[0, 1] = np.inf
    with pytest.raises(ValueError):
        node().fit_fitted_state(dataset(x), np.arange(6.0) ** 2)


@pytest.mark.asyncio
async def test_glsw_calibration_and_two_predictions(tmp_path):
    """Changing prediction labels must leave both sets of predictions untouched."""
    from tests.test_accessible_template_execution_matrix import _executor
    from tests.test_flagship_external import graph

    rng = np.random.default_rng(47)
    y = rng.uniform(0.0, 4.0, 40)
    x = rng.normal(scale=0.025, size=(40, 13)) + np.linspace(1, 2, 13) + y[:, None] * np.sin(np.arange(13)) * 0.05
    observed = []
    for i in range(2):
        executor = _executor(graph("tablet_glswcv_2", ["test", "subset"], alpha=1e-5), tmp_path / str(i))
        for key, rows in (("train", slice(0, 30)), ("test", slice(30, None)), ("subset", slice(30, 38))):
            values = y[rows].copy()
            if i and key != "train":
                values += 100
            d = dataset(x[rows].copy(), values)
            d.target_context = TargetContext(target_names=["response"], target_type="continuous")
            d.sample_axis = SampleAxis(labels=[f"specimen-{j}" for j in np.arange(40)[rows]])
            executor.inject_result(key, {"default": d, "target": d.target})
        out = await executor.execute()
        predictions = np.ravel(out["test_predict"]["default"])
        assert predictions.shape == (10,) and np.isfinite(predictions).all()
        np.testing.assert_allclose(predictions[:8], np.ravel(out["subset_predict"]["default"]))
        observed.append(predictions)
    np.testing.assert_allclose(*observed)


def test_default_uses_declared_cross_product_scale():
    """An omitted alpha must use the declared Sherpa default."""
    y = np.arange(8.0) ** 2
    calibration = dataset(np.random.default_rng(8).normal(size=(8, 5)), y)
    omitted = node_registry.create_node("preprocess.y_gradient_glsw", "weight", {})
    state = omitted.fit_fitted_state(calibration, y)
    assert state["alpha"] == pytest.approx(0.01**2)
    assert state["basis"] == node(alpha=state["alpha"]).fit_fitted_state(calibration, y)["basis"]


def test_glsw_uses_unnormalized_cross_product():
    """Four gradient rows distinguish the cross-product from division by m - 1."""
    y = np.arange(8.0) ** 2
    # The five-point linear derivative of i² is 2i at interior indices 2 through 5.
    gradients = np.array([4.0, 6.0, 8.0, 10.0])
    weighted = gradients * np.exp2(-gradients / np.std(gradients, ddof=1))
    alpha = 1e-4
    c = np.sqrt(alpha / (weighted @ weighted))
    calibration = dataset(np.column_stack((c * y, np.zeros_like(y))), y)
    op = node(alpha=alpha)
    state = op.fit_fitted_state(calibration, y)
    result = op.apply_fitted_state(dataset(np.eye(2)), state)
    np.testing.assert_allclose(result.X, np.diag([1 / np.sqrt(2), 1]), atol=1e-12)
    assert not np.isclose(result.X[0, 0], 1 / np.sqrt(1 + 1 / (gradients.size - 1)))
