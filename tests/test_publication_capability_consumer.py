"""Consumer proof: the publication-reproduction capabilities work together in realistic DAG workflows."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
import spectra_sherpa.sdk.data as sd
from spectra_sherpa.app.lib.axes import SpectralAxis
from spectra_sherpa.app.types import type_registry
from spectra_sherpa.sdk.runtime import execute_operation


@pytest.fixture(autouse=True)
def loaded_types():
    if not type_registry.is_loaded:
        type_registry.load(Path(__file__).resolve().parents[1] / "src" / "spectra_sherpa" / "app" / "types")


def _spectra(X, axis, units, y=None, samples=None):
    return sd.from_array(
        np.asarray(X, dtype=float),
        feature_axis=SpectralAxis(values=np.asarray(axis, dtype=float), units=units, title="axis", source_set_index=1),
        samples=samples or [f"s{i}" for i in range(len(X))],
        y=y,
        y_name="c" if y is not None else None,
    )


def test_uneven_nir_axis_is_resampled_then_cross_validated_with_fold_local_msc():
    rng = np.random.default_rng(2)
    axis = np.cumsum(rng.uniform(2.9, 5.2, 200)) + 900.0  # uneven nm spacing, as on a DLP NIRscan
    concentration = rng.uniform(0, 8, 50)
    baseline = 1.0 + 0.5 * np.exp(-((axis - 1100.0) ** 2) / 20000.0)
    band = np.exp(-((axis - 1450.0) ** 2) / 60.0)  # narrow analyte band: MSC's working assumption
    scatter = rng.uniform(0.8, 1.2, (50, 1))
    offset = rng.uniform(-0.05, 0.05, (50, 1))
    X = scatter * (baseline + 0.01 * concentration[:, None] * band) + offset + rng.normal(0, 0.0003, (50, 200))
    dataset = _spectra(X, axis, "nm", y=concentration)
    grid = execute_operation(
        "preprocess.resample_grid",
        parameters={
            "start": float(np.ceil(axis[0])),
            "stop": float(np.floor(axis[-1])),
            "step": 4.0,
            "method": "linear",
        },
        inputs={"default": dataset},
    ).output()
    common = {"cv_method": "venetian", "folds": 5, "max_components": 6, "selection_rule": "one_standard_error"}
    result = execute_operation(
        "diagnostics.calibration_cv",
        parameters={
            **common,
            "preprocessing": [
                {"node_type": "preprocess.msc", "parameters": {"reference_method": "mean"}},
                {
                    "node_type": "preprocess.derivative",
                    "parameters": {"method": "savitzky_golay", "size": 11, "order": 2, "deriv": "1"},
                },
            ],
        },
        inputs={"default": grid},
    ).output()
    raw = execute_operation(
        "diagnostics.calibration_cv", parameters={**common, "preprocessing": []}, inputs={"default": grid}
    ).output()
    # Fold-local MSC + derivative removes the scatter that raw PLS has to spend latent variables on.
    assert result["selected"]["rmsecv"] < raw["selected"]["rmsecv"]
    assert result["selected_components"] <= raw["selected_components"]
    assert result["selected"]["q2"] > 0.9
    assert result["validation_graph_digest"]


def test_band_area_feeds_per_laboratory_straight_line_calibration():
    axis = np.arange(700.0, 761.0, 1.0)
    peak = np.exp(-((axis - 732.0) ** 2) / 18.0)
    rows, conc, labs = [], [], []
    for lab, gain, slope in (("P01", 1.0, 0.01), ("P02", 3.0, -0.02)):
        for c in (0.0, 0.2, 0.4, 0.6, 0.8):
            rows.append(gain * c * peak + slope * (axis - 700.0) + 1.0)
            conc.append(c)
            labs.append(lab)
    dataset = _spectra(rows, axis, "cm-1", y=np.asarray(conc))
    areas = execute_operation(
        "selection.band_area",
        parameters={"windows": [[715.0, 750.0]], "baseline": "linear"},
        inputs={"default": dataset},
    ).output()
    table = areas.sample_axis.model_copy(deep=True)
    table.sample_table = {"lab": labs}
    areas.sample_axis = table
    from spectra_sherpa.app.services.dag.nodes.modeling.group_calibration_node import group_calibration

    predictions, summary = group_calibration(areas, areas, group_column="lab", model="linear")
    np.testing.assert_allclose(predictions.ravel(), conc, atol=1e-2)
    assert set(summary["groups"]) == {"P01", "P02"}


def test_weighted_band_summary_and_metadata_covariates_build_one_feature_table():
    from spectra_sherpa.app.services.dag.nodes.data.derived_features import (
        metadata_features,
        weighted_band_summary,
    )
    from spectra_sherpa.app.services.dag.nodes.data.feature_engineering import merge_features

    axis = np.arange(400.0, 1701.0, 10.0)
    reflectance = _spectra(np.full((3, axis.size), 0.3), axis, "nm")
    weights = _spectra(np.ones((1, axis.size)), axis, "nm", samples=["solar"])
    summary = weighted_band_summary(reflectance, weights, windows=[[700.0, 1700.0]])
    table = summary.sample_axis.model_copy(deep=True)
    table.sample_table = {"time": [1.0, 2.0, 3.0]}
    summary.sample_axis = table
    covariates = metadata_features(summary, columns=["time"], degree=2)
    merged = merge_features(summary, covariates, "sample_labels")
    assert merged.X.shape == (3, 3)
    np.testing.assert_allclose(merged.X[:, 0], 0.3)
    np.testing.assert_allclose(merged.X[:, 2], [1.0, 4.0, 9.0])
