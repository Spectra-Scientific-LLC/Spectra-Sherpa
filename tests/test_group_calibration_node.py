"""model.group_calibration: one calibration per group, group-routed prediction."""

from __future__ import annotations

import asyncio

import numpy as np
import pytest

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
import spectra_sherpa.sdk.data as sd
from spectra_sherpa.app.services.dag.nodes.modeling.group_calibration_node import (
    GroupCalibrationNode,
    canonical_group_calibration_parameters,
    group_calibration,
)


def _dataset(X, y, groups):
    dataset = sd.from_array(np.asarray(X, dtype=float), samples=[f"s{i}" for i in range(len(groups))], y=y, y_name="c")
    axis = dataset.sample_axis.model_copy(deep=True)
    axis.sample_table = {"lab": list(groups)}
    dataset.sample_axis = axis
    return dataset


def test_each_group_gets_its_own_straight_line():
    area = np.array([[1.0], [2.0], [3.0], [10.0], [20.0], [30.0]])
    conc = np.array([1.0, 2.0, 3.0, 1.0, 2.0, 3.0])
    calibration = _dataset(area, conc, ["A", "A", "A", "B", "B", "B"])
    application = _dataset(np.array([[2.5], [25.0]]), None, ["A", "B"])
    predictions, summary = group_calibration(calibration, application, group_column="lab", model="linear")
    np.testing.assert_allclose(predictions.ravel(), [2.5, 2.5])
    np.testing.assert_allclose(summary["groups"]["B"]["coefficients"], [0.1])
    assert summary["groups"]["A"]["n_calibration"] == 3


def test_pooled_model_would_differ_so_routing_matters():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(40, 6))
    y = X[:, 0] + np.where(np.arange(40) < 20, 0.0, 5.0)
    groups = ["A"] * 20 + ["B"] * 20
    calibration = _dataset(X, y, groups)
    predictions, _ = group_calibration(calibration, calibration, group_column="lab", model="pls", n_components=2)
    assert np.sqrt(np.mean((predictions.ravel() - y) ** 2)) < 0.5


def test_unseen_application_group_is_refused():
    calibration = _dataset(np.ones((3, 1)) * [[1], [2], [3]], [1.0, 2.0, 3.0], ["A"] * 3)
    application = _dataset(np.ones((1, 1)), None, ["Z"])
    with pytest.raises(ValueError, match="no calibration rows"):
        group_calibration(calibration, application, group_column="lab")


@pytest.mark.parametrize(
    "parameters",
    [{}, {"group_column": ""}, {"group_column": "lab", "model": "svr"}, {"group_column": "lab", "n_components": 0}],
)
def test_parameter_refusals(parameters):
    with pytest.raises(ValueError):
        canonical_group_calibration_parameters(parameters)


def test_node_outputs_predictions_and_per_group_fits():
    area = np.array([[1.0], [2.0], [3.0], [10.0], [20.0], [30.0]])
    calibration = _dataset(area, [1.0, 2.0, 3.0, 1.0, 2.0, 3.0], ["A", "A", "A", "B", "B", "B"])
    node = GroupCalibrationNode("g", {"group_column": "lab", "model": "linear", "n_components": 1})
    result = asyncio.run(node.execute(default=calibration, calibration=calibration))
    np.testing.assert_allclose(np.asarray(result.outputs["default"]).ravel(), [1, 2, 3, 1, 2, 3])
    assert set(result.outputs["group_models"]["groups"]) == {"A", "B"}


def _with_mask(dataset, mask):
    axis = dataset.sample_axis.model_copy(deep=True)
    axis.include_mask = np.asarray(mask, dtype=bool)
    dataset.sample_axis = axis
    return dataset


def test_excluded_samples_are_refused_on_both_inputs():
    area = np.array([[1.0], [2.0], [3.0], [4.0]])
    calibration = _dataset(area, [1.0, 2.0, 3.0, 4.0], ["A"] * 4)
    application = _dataset(np.array([[2.5]]), None, ["A"])
    with pytest.raises(ValueError, match="excluded samples"):
        group_calibration(_with_mask(calibration, [True, True, False, True]), application, group_column="lab")
    calibration = _dataset(area, [1.0, 2.0, 3.0, 4.0], ["A"] * 4)
    with pytest.raises(ValueError, match="excluded samples"):
        group_calibration(calibration, _with_mask(application, [False]), group_column="lab")


def test_calibration_and_application_must_share_the_feature_axis():
    from spectra_sherpa.app.lib.axes import FeatureAxis

    calibration = _dataset(np.array([[1.0], [2.0], [3.0]]), [1.0, 2.0, 3.0], ["A"] * 3)
    application = _dataset(np.array([[2.5]]), None, ["A"])
    calibration.feature_axis = FeatureAxis(labels=["area 715-750"], title="Band")
    application.feature_axis = FeatureAxis(labels=["area 1000-1080"], title="Band")
    with pytest.raises(ValueError, match="same feature axis"):
        group_calibration(calibration, application, group_column="lab")
    application.feature_axis = FeatureAxis(labels=["area 715-750"], title="Band")
    predictions, _ = group_calibration(calibration, application, group_column="lab")
    np.testing.assert_allclose(predictions.ravel(), [2.5])


@pytest.mark.parametrize("invalid", [None, "", "  ", np.nan, np.inf, -np.inf, "NaN", "null", True])
@pytest.mark.parametrize("role", ["calibration", "application"])
def test_invalid_groups_are_refused_before_routing(invalid, role):
    calibration = _dataset([[1], [2], [3]], [1.0, 2.0, 3.0], [0, 0, invalid if role == "calibration" else 0])
    application = _dataset([[1.5]], None, [invalid if role == "application" else 0])
    with pytest.raises(ValueError, match=f"{role} column"):
        group_calibration(calibration, application, group_column="lab")


def test_group_zero_is_valid():
    training = _dataset([[1], [2], [3]], [1.0, 2.0, 3.0], [0, 0.0, -0.0])
    prediction, _ = group_calibration(training, _dataset([[1.5]], None, [0]), group_column="lab")
    np.testing.assert_allclose(prediction.ravel(), [1.5])


def test_numeric_group_is_not_a_text_group():
    training = _dataset([[1], [2], [3]], [1.0, 2.0, 3.0], [1, 1, 1])
    with pytest.raises(ValueError, match="mix text and numeric"):
        group_calibration(training, _dataset([[1.5]], None, ["1"]), group_column="lab")
