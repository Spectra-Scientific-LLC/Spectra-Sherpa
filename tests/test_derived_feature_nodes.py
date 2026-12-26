"""selection.band_area, selection.weighted_band_summary and data.metadata_features."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.integrate import trapezoid

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
import spectra_sherpa.sdk.data as sd
from spectra_sherpa.app.lib.axes import SpectralAxis
from spectra_sherpa.app.services.dag.nodes.data.derived_features import (
    _band_area_parameters,
    _metadata_parameters,
    band_area,
    metadata_features,
    weighted_band_summary,
)
from spectra_sherpa.sdk.runtime import execute_operation

AXIS = np.arange(700.0, 761.0, 1.0)


def _spectra(rows, axis=AXIS, units="cm-1", y=None):
    feature_axis = SpectralAxis(values=axis, units=units, title="Raman shift", source_set_index=1)
    rows = np.asarray(rows, dtype=float)
    return sd.from_array(
        rows,
        feature_axis=feature_axis,
        samples=[f"s{i}" for i in range(rows.shape[0])],
        y=y,
        y_name="c" if y is not None else None,
    )


def test_band_area_matches_trapezoid_and_linear_baseline_removes_a_sloped_background():
    peak = np.exp(-((AXIS - 732.0) ** 2) / 18.0)
    background = 0.02 * (AXIS - 700.0) + 1.0
    dataset = _spectra([peak + background, 2 * peak + background])
    raw = band_area(dataset, windows=[[715, 750]], baseline="none")
    inside = (AXIS >= 715) & (AXIS <= 750)
    np.testing.assert_allclose(
        raw.X[:, 0], trapezoid((np.vstack([peak, 2 * peak]) + background)[:, inside], AXIS[inside])
    )
    corrected = band_area(dataset, windows=[[715, 750]], baseline="linear")
    # The linear background is removed exactly; the tiny peak tails at the window edges remain.
    expected_peak = trapezoid(peak[inside], AXIS[inside])
    np.testing.assert_allclose(corrected.X[:, 0], [expected_peak, 2 * expected_peak], rtol=2e-3)
    assert corrected.feature_axis.labels == ["area 715-750 cm-1"]
    assert corrected.data_role == "X_features"


def test_band_area_handles_decreasing_axes_and_several_windows():
    rows = np.vstack([np.ones_like(AXIS), AXIS])
    forward = band_area(_spectra(rows), windows=[[710, 720], [730, 760]])
    reverse = band_area(_spectra(rows[:, ::-1], axis=AXIS[::-1]), windows=[[710, 720], [730, 760]])
    np.testing.assert_allclose(forward.X, reverse.X)
    np.testing.assert_allclose(forward.X[0], [10.0, 30.0])


@pytest.mark.parametrize(
    "parameters",
    [
        {"windows": []},
        {"windows": [[750, 715]]},
        {"windows": [[715, 750, 1]]},
        {"windows": [[715, 750]], "baseline": "cubic"},
        {"windows": [[True, 750]]},
        {"windows": [[715, 750]], "extra": 1},
    ],
)
def test_band_area_parameter_refusals(parameters):
    with pytest.raises(ValueError):
        _band_area_parameters(parameters)


def test_band_area_refuses_windows_outside_the_axis():
    with pytest.raises(ValueError, match="outside the measured axis"):
        band_area(_spectra([np.ones_like(AXIS)]), windows=[[690, 720]])


def test_band_area_runs_as_a_dag_node_and_keeps_the_target():
    dataset = _spectra(np.vstack([np.ones_like(AXIS), 3 * np.ones_like(AXIS)]), y=np.array([1.0, 3.0]))
    output = execute_operation(
        "selection.band_area", parameters={"windows": [[715, 750]], "baseline": "none"}, inputs={"default": dataset}
    ).output()
    np.testing.assert_allclose(output.X[:, 0], [35.0, 105.0])
    np.testing.assert_allclose(np.asarray(output.target).ravel(), [1.0, 3.0])


def test_weighted_band_summary_computes_weighted_r_t_and_absorptivity():
    axis = np.arange(400.0, 1701.0, 10.0)
    reflectance = _spectra([np.full_like(axis, 0.3), np.where(axis < 700, 0.1, 0.5)], axis=axis, units="nm")
    transmittance = _spectra([np.full_like(axis, 0.2), np.full_like(axis, 0.1)], axis=axis, units="nm")
    weights = _spectra([np.where(axis < 700, 2.0, 1.0)], axis=axis, units="nm")
    for dataset in (reflectance, transmittance):
        dataset.sample_axis = dataset.sample_axis.model_copy(update={"sample_table": {"sample_id": ["a", "b"]}})
    out = weighted_band_summary(reflectance, weights, transmittance, windows=[[400, 700], [700, 1700]])
    assert out.feature_axis.labels[:3] == ["reflectivity 400-700", "transmissivity 400-700", "absorptivity 400-700"]
    np.testing.assert_allclose(out.X[0], [0.3, 0.2, 0.5, 0.3, 0.2, 0.5])
    np.testing.assert_allclose(out.X[1, 3:], [0.5, 0.1, 0.4], atol=1e-3)


def test_weighted_band_summary_refuses_negative_or_uncovering_weights():
    axis = np.arange(400.0, 1001.0, 10.0)
    reflectance = _spectra([np.full_like(axis, 0.3)], axis=axis, units="nm")
    with pytest.raises(ValueError, match="non-negative"):
        weighted_band_summary(reflectance, _spectra([-np.ones_like(axis)], axis=axis, units="nm"), windows=[[400, 700]])
    short = np.arange(400.0, 601.0, 10.0)
    with pytest.raises(ValueError, match="do not cover"):
        weighted_band_summary(
            reflectance, _spectra([np.ones_like(short)], axis=short, units="nm"), windows=[[400, 700]]
        )


def _with_table(table):
    dataset = _spectra(np.ones((len(next(iter(table.values()))), AXIS.size)))
    axis = dataset.sample_axis.model_copy(deep=True)
    axis.sample_table = table
    dataset.sample_axis = axis
    return dataset


def test_metadata_features_powers_and_interactions():
    dataset = _with_table({"time": [1.0, 2.0, 3.0], "temp": [10.0, 20.0, 30.0]})
    out = metadata_features(dataset, columns=["time", "temp"], degree=2, interactions=True)
    assert out.feature_axis.labels == ["time", "time^2", "temp", "temp^2", "time×temp"]
    np.testing.assert_allclose(out.X[:, 1], [1.0, 4.0, 9.0])
    np.testing.assert_allclose(out.X[:, 4], [10.0, 40.0, 90.0])


def test_metadata_features_refusals():
    dataset = _with_table({"time": [1.0, "x", 3.0], "ok": [1.0, 2.0, float("nan")]})
    with pytest.raises(ValueError, match="not numeric"):
        metadata_features(dataset, columns=["time"])
    with pytest.raises(ValueError, match="finite"):
        metadata_features(dataset, columns=["ok"])
    with pytest.raises(ValueError, match="not present"):
        metadata_features(dataset, columns=["missing"])
    with pytest.raises(ValueError):
        _metadata_parameters({"columns": ["a"], "degree": 4, "interactions": False})
    with pytest.raises(ValueError, match="at least one"):
        metadata_features(dataset, columns=[])


@pytest.mark.parametrize("ids", [None, ["b", "a"], ["a", "c"], ["a", "a"], [1, 2]])
def test_weighted_summary_requires_ordered_observation_ids(ids):
    reflectance = _spectra([AXIS, AXIS])
    transmittance = _spectra([AXIS, AXIS])
    reflectance.sample_axis = reflectance.sample_axis.model_copy(update={"sample_table": {"sample_id": ["a", "b"]}})
    transmittance.sample_axis = transmittance.sample_axis.model_copy(
        update={"sample_table": {"sample_id": ids} if ids is not None else None}
    )
    with pytest.raises(ValueError, match="sample"):
        weighted_band_summary(reflectance, _spectra([AXIS]), transmittance, windows=[[701, 750]])


@pytest.mark.parametrize(
    "column",
    [
        "c",
        "source_partition",
        "source_fold",
        "provider_phase",
        "Fold_ID",
        "train",
        "test",
        "validation",
        "holdout",
        "cv_fold",
        "evaluation_role",
    ],
)
def test_metadata_features_exclude_supervision_and_assignments(column):
    data = _spectra([AXIS, AXIS], y=np.array([1.0, 2.0]))
    data.sample_axis = data.sample_axis.model_copy(
        update={"sample_table": {column: [1.0, 2.0], "temperature": [24.0, 28.0]}}
    )
    with pytest.raises(ValueError, match="Response"):
        metadata_features(data, columns=["temperature", column], interactions=True)
    np.testing.assert_allclose(metadata_features(data, columns=["temperature"]).X.ravel(), [24.0, 28.0])


def test_unselected_response_is_also_protected():
    data = _spectra([AXIS, AXIS], y=np.array([1.0, 2.0]))
    data.target_context = data.target_context.model_copy(update={"target_names": ["c", "protein"]})
    data.sample_axis = data.sample_axis.model_copy(update={"sample_table": {"protein": [5.0, 6.0]}})
    with pytest.raises(ValueError, match="Response"):
        metadata_features(data, columns=["protein"])


@pytest.mark.parametrize("route", ["dataset_response", "file"])
def test_selected_response_keeps_sibling_responses_out_of_covariates_after_reload(route):
    from spectra_sherpa.app.lib.io import select_dataset_target
    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
    from spectra_sherpa.app.services.dag.nodes.data.sample_preparation import attach_target_dataset
    from spectra_sherpa.core.target_authority import TargetAuthority

    names = ["Moisture", "Oil", "Protein", "Starch"]
    values = np.arange(12.0).reshape(3, 4)
    data = sd.from_array(np.ones((3, 10)), samples=["a", "b", "c"], y=values, y_name=names, target_type="continuous")
    table = {name: values[:, i].tolist() for i, name in enumerate(names)}
    table["temperature"] = [20.0, 21.0, 23.0]
    data.sample_axis = data.sample_axis.model_copy(update={"sample_table": table})
    if route == "dataset_response":
        selected = attach_target_dataset(
            data,
            None,
            target_type="continuous",
            node_id="attach",
            target_source=route,
            target_column="Moisture",
            target_authority=TargetAuthority(column="Moisture", target_type="continuous", source_digest="0" * 64),
        )
    else:
        selected = select_dataset_target(data, selected_target="Moisture")
    for dataset in (selected, SherpaDataset.from_dict(selected.to_dict())):
        assert dataset.target_context.target_names == ["Moisture"]
        np.testing.assert_array_equal(dataset.target, values[:, 0])
        for column in names:
            with pytest.raises(ValueError, match="Response"):
                metadata_features(dataset, columns=[column])
        np.testing.assert_array_equal(
            metadata_features(dataset, columns=["temperature"]).X.ravel(), table["temperature"]
        )


def test_legacy_registered_profile_still_protects_unselected_response():
    data = _with_table({"Protein": [1.0, 2.0, 3.0]})
    data.extra["analysis.profile"] = {"target_fields": ["Moisture", "Protein"]}
    assert "source_response_names" not in data.target_context.model_dump()
    with pytest.raises(ValueError, match="Response"):
        metadata_features(data, columns=["Protein"])


def test_custom_assignment_is_protected_after_reload():
    from spectra_sherpa.core.prepared_data import bind_prepared_csv_assignment

    data = _with_table({"custom_cohort": [1, 1, 2], "temperature": [12, 15, 16]})
    bind_prepared_csv_assignment(data, "custom_cohort")
    restored = type(data).from_dict(data.to_dict())
    with pytest.raises(ValueError, match="assignment"):
        metadata_features(restored, columns=["temperature", "custom_cohort"], interactions=True)
    np.testing.assert_array_equal(metadata_features(restored, columns=["temperature"]).X.ravel(), [12, 15, 16])


def test_weighted_summary_csv_identity_survives_reload(tmp_path):
    from spectra_sherpa.app.lib.io import load_csv_as_sherpa

    def load(name, ids, header="sample_id"):
        path = tmp_path / f"{name}.csv"
        path.write_text(f"{header},700,710,720,730,740\n" + "".join(f"{i},0.2,0.2,0.2,0.2,0.2\n" for i in ids))
        dataset = load_csv_as_sherpa(path)
        return type(dataset).from_dict(dataset.to_dict())

    with pytest.raises(ValueError, match="NUL"):
        load("truncated", ["001\x00other", "002"])
    with pytest.raises(ValueError, match="NUL"):
        load("bad_header", ["001", "002"], "sample_id\x00notes")
    with pytest.raises(ValueError, match="ambiguous"):
        load("ambiguous", ["001,003", "002,004"], "sample_id,sample_id")
    r = load("reflectance", ["001", "002"])
    t = load("transmittance", ["001", "002"])
    weights = load("weight", ["W"])
    assert r.sample_axis.sample_table["sample_id"] == ["001", "002"]
    exact = load("opaque", ["NA", "NULL"])
    assert exact.sample_axis.sample_table["sample_id"] == ["NA", "NULL"]
    padded = load("padded", [" 001 ", "002"])
    assert "sample_id" not in (padded.sample_axis.sample_table or {})
    result = weighted_band_summary(r, weights, t, windows=[[700, 740]])
    np.testing.assert_allclose(result.X, [[0.2, 0.2, 0.6]] * 2)
    for other in (
        load("reverse", ["002", "001"]),
        load("different", ["1", "2"]),
        load("labels", ["001", "002"], "sample"),
        load("repeated", ["001", "001"]),
    ):
        with pytest.raises(ValueError, match="sample"):
            weighted_band_summary(r, weights, other, windows=[[700, 740]])
    with pytest.raises(ValueError, match="covariates"):
        metadata_features(r, columns=["sample_id"])
