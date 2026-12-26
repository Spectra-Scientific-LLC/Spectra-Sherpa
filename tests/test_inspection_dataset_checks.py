"""Local descriptive checks and disclosure boundaries for examine_dataset."""

import json

import numpy as np
import pytest

from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.inspection_dataset_checks import examine
from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy, Disclosure, new_policy

SELECTION = {"target": "moisture", "target_type": "continuous", "group_column": "fold"}


def _fixture(planted=True, excluded=()):
    rng = np.random.default_rng(1)
    wl = np.arange(1100, 1500, 4)
    spec = np.repeat(np.arange(20), 3)
    y = np.where(spec < 10, 10, 20) + rng.normal(0, 0.5, 20)[spec]
    band = np.exp(-(((wl - 1300) / 40.0) ** 2))
    x = 0.5 + np.outer(y / 50, band) + rng.normal(0, 0.002, (60, len(wl)))
    if planted:
        x[7] = x[6]
        x[30] *= 8
        y[45] = 200
    ids = [f"private-row-{i}" for i in range(60)]
    columns = {
        "sample_id": ids,
        "specimen_id": [f"private-specimen-{i}" for i in spec],
        "batch": np.where(spec < 10 if planted else spec % 2, "private-batch-a", "private-batch-b").tolist(),
        "fold": ((np.arange(60) if planted else spec) % 5).tolist(),
        "moisture": y.round(3).tolist(),
    }
    dataset = SherpaDataset(
        X=x.round(6),
        sample_axis=SampleAxis(
            labels=ids, include_mask=~np.isin(np.arange(60), excluded), sample_table={"sample_id": ids}
        ),
        feature_axis=SpectralAxis(values=wl.astype(float), units=None if planted else "nm"),
        data_role="X_spectra",
    )
    return dataset, columns


@pytest.mark.parametrize("mode", ["coded", "legacy", "open"])
def test_planted_issues_and_coding(mode):
    dataset, columns = _fixture()
    policy = AttributePolicy.from_stored(None if mode == "legacy" else new_policy({"sample_id": mode}))
    disclosure = Disclosure(policy)
    before = dataset.X.copy()
    result = disclosure.release(examine(dataset, columns, SELECTION, disclosure))
    np.testing.assert_array_equal(before, dataset.X)
    text = json.dumps(result, allow_nan=False)
    assert "private-" not in text and "200.0" not in text
    assert result["structure"] == [
        {"identity": "specimen_id", "distinct": 20, "repeated": 20, "missing": 0, "min_scans": 3, "max_scans": 3}
    ]
    assert result["suggested_groups"] == ["specimen_id"]
    assert result["grouping_checks"] == ["divided_specimen"]
    assert result["splits"][0]["identities_in_multiple_groups"] == 20
    assert result["target"]["extreme_rows"]["count"] == 1
    assert result["batch_relationship"]["strong_association"]
    assert result["batch_relationship"]["rows_after_removing_missing_and_extreme"] == 59
    spectra = result["spectra"]
    assert spectra["duplicate_sets"] == 1 and spectra["duplicate_rows"]["count"] == 2
    assert spectra["unusual_scale_rows"]["count"] == 1
    assert spectra["max_rms_over_median"] == pytest.approx(8, rel=0.1)
    assert result["readiness"] == {"axis_units_missing": True, "technique_missing": True}
    if mode == "coded":
        for i in (6, 7, 30, 45):
            assert policy.code("sample_id", columns["sample_id"][i]) in text
    else:
        assert "example_codes" not in text


def test_clean_control():
    dataset, table = _fixture(False)
    dataset.domain.technique = "NIR"
    result = examine(dataset, table, SELECTION, Disclosure(AttributePolicy(None)))
    assert result["grouping_checks"] == []
    assert result["splits"][0]["identities_in_multiple_groups"] == 0
    assert result["target"]["extreme_rows"]["count"] == 0
    assert result["batch_relationship"]["strong_association"] is False
    assert result["spectra"]["duplicate_rows"]["count"] == 0
    assert result["spectra"]["unusual_scale_rows"]["count"] == 0
    assert not any(result["readiness"].values())


def test_exclusions_nonfinite_and_unselected():
    dataset, table = _fixture(excluded=(7, 30, 45))
    dataset.X[0, 0] = np.nan
    disclosure = Disclosure(AttributePolicy(None))
    result = examine(dataset, table, SELECTION, disclosure)
    assert result["included"] == 57
    assert result["spectra"]["nonfinite_rows"] == 1
    assert result["spectra"]["duplicate_rows"]["count"] == 0
    assert result["spectra"]["unusual_scale_rows"]["count"] == 0
    assert result["target"]["extreme_rows"]["count"] == 0
    assert examine(dataset, table, None, disclosure)["target"]["status"] == "no_selected_target"
    table["moisture"][0] = "private-label"
    assert examine(dataset, table, SELECTION, disclosure)["target"]["status"] == "non_numeric"


def test_bounded_examples_and_resource_limit(monkeypatch):
    from spectra_sherpa.app.services import inspection_dataset_checks as checks

    dataset, table = _fixture()
    dataset.X[:] = 0
    disclosure = Disclosure(AttributePolicy.from_stored(new_policy()))
    spectra = examine(dataset, table, SELECTION, disclosure)["spectra"]
    assert spectra["scale_status"] == "zero_median_rms"
    assert spectra["duplicate_rows"]["count"] == 60
    assert len(spectra["duplicate_rows"]["example_codes"]) == 8
    monkeypatch.setattr(checks, "_MAX_CELLS", 5)
    assert examine(dataset, table, SELECTION, disclosure)["status"] == "size_limit"


def test_coded_alias_and_legacy_refused(monkeypatch):
    from spectra_sherpa.app.services import inspection_sources as sources
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    dataset, table = _fixture()
    monkeypatch.setattr(sources, "is_local", lambda: True)
    monkeypatch.setattr(sources, "recorded_columns", lambda dataset: {**table, "alias": table["batch"]})
    args = sources.QueryArguments(dataset_id=1, file_id=1, question="summary", group_by="alias", column="moisture")
    for policy in (AttributePolicy(None), AttributePolicy.from_stored(new_policy())):
        with pytest.raises(InspectionRefused):
            sources._local_analysis(dataset, Disclosure(policy), SELECTION, args)
    monkeypatch.setattr(sources, "is_local", lambda: False)
    with pytest.raises(InspectionRefused):
        sources._local_analysis(
            dataset,
            Disclosure(AttributePolicy.from_stored(new_policy())),
            SELECTION,
            sources.ExamineArguments(dataset_id=1, file_id=1),
        )


def test_exact_text_alias_before_specimen_column_uses_specimen_codes(monkeypatch):
    from spectra_sherpa.app.services import inspection_sources as sources

    monkeypatch.setattr(sources, "is_local", lambda: True)
    privacy = Disclosure(AttributePolicy.from_stored(new_policy()))
    ids = ["S-101", "S-102"]
    rows = sources._attributes({"alias": ids, "specimen_id": ids}, privacy)
    alias, specimen = privacy.release(rows)
    assert alias["values"] == specimen["values"]
    assert all(row["value"].startswith("SPC-") for row in alias["values"])


def test_open_numeric_alias_of_coded_column_never_releases_extrema(monkeypatch):
    from spectra_sherpa.app.services import inspection_sources as sources

    monkeypatch.setattr(sources, "is_local", lambda: True)
    privacy = Disclosure(AttributePolicy.from_stored(new_policy()))
    rows = sources._attributes({"specimen_id": [101, 102, 103], "alias": [101.0, 102.0, 103.0]}, privacy)
    alias = next(row for row in rows if row["name"] == "alias")
    assert alias["kind"] == "withheld" and "values" not in alias and "range" not in alias


@pytest.mark.parametrize("name", ["cv_fold", "source_fold", "fold_id"])
def test_recorded_folds_are_checked_even_when_specimen_is_bound(name):
    dataset, columns = _fixture()
    columns[name] = columns.pop("fold")
    result = examine(dataset, columns, {**SELECTION, "group_column": "specimen_id"}, Disclosure(AttributePolicy(None)))
    assert any(s["column"] == name and s["identities_in_multiple_groups"] == 20 for s in result["splits"])


def test_numeric_coordinate_alias_is_withheld_in_file_description(monkeypatch):
    from spectra_sherpa.app.services import inspection_sources as sources

    dataset, table = _fixture()
    table["specimen_id"] = list(range(101, 161))
    table["site_x_um"] = [float(v) for v in table["specimen_id"]]
    table["site_y_um"] = list(range(60))
    monkeypatch.setattr(sources, "is_local", lambda: True)
    monkeypatch.setattr(sources, "recorded_columns", lambda dataset: table)
    disclosure = Disclosure(AttributePolicy.from_stored(new_policy()))
    report = sources.describe_contents(dataset, disclosure)
    assert report["coordinates"]["site_position"] == {"availability": "withheld"}
