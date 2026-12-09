"""Native process subsets preserve typed sample/target authority and source bytes."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from fastapi import HTTPException

from spectra_sherpa.app.api.v1.routes import builder
from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.io import load_canonical_file_as_sherpa
from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis, TargetContext
from spectra_sherpa.app.services.process_selection import process_sample_axis, select_process_samples


@pytest.fixture
def dataset():
    return SherpaDataset(
        X=np.arange(12, dtype=float).reshape(4, 3),
        feature_axis=SpectralAxis(values=np.array([400.0, 405.0, 410.0]), units="nm"),
        sample_axis=SampleAxis(
            labels=["a", "b", "c", "d"],
            sample_table={
                "sample_id": ["a", "b", "c", "d"],
                "specimen_id": ["w1", "w1", "w2", "w2"],
                "wafer_id": ["w1", "w1", "w2", "w2"],
                "material": ["wafer"] * 4,
                "measurement_step": [2, 6, 2, 6],
                "metrology_tool": ["A", "B", "A", "B"],
                "timestamp_utc": ["2026-01-01T00:00:00Z"] * 4,
            },
        ),
        target=np.array([[10.0, 20.0], [11.0, 21.0], [12.0, 22.0], [13.0, 23.0]]),
        target_context=TargetContext(
            target_names=["oxide_nm", "nitride_nm"], target_type="continuous", target_units="nm"
        ),
        data_role="X_spectra",
        units="deg",
    )


def test_subset_keeps_source_order_targets_axes_and_genealogy(dataset):
    original = dataset.scientific_digest
    subset = select_process_samples(dataset, ["d", "b"])
    np.testing.assert_array_equal(subset.X, dataset.X[[1, 3]])
    np.testing.assert_array_equal(subset.target, dataset.target[[1, 3]])
    assert subset.sample_axis.sample_table["sample_id"] == ["b", "d"]
    assert subset.sample_axis.sample_table["specimen_id"] == ["w1", "w2"]
    assert subset.feature_axis.units == "nm" and subset.target_context.target_units == "nm"
    assert dataset.scientific_digest == original
    assert process_sample_axis(subset)["sample_table"]["measurement_step"] == [6, 6]


@pytest.mark.parametrize("ids", [[], ["b", "b"], ["foreign"], ["a", "foreign"]])
def test_refuse_empty_duplicate_or_foreign_membership(dataset, ids):
    with pytest.raises(ValueError):
        select_process_samples(dataset, ids)


def test_refuse_implicit_identity_or_restoring_excluded_rows(dataset):
    axis = dataset.sample_axis
    axis.include_mask = np.array([True, False, True, True])
    dataset.sample_axis = axis
    with pytest.raises(ValueError, match="restore"):
        select_process_samples(dataset, ["b"])
    axis = dataset.sample_axis
    axis.sample_table.pop("sample_id")
    dataset.sample_axis = axis
    assert process_sample_axis(dataset) is None
    with pytest.raises(ValueError):
        select_process_samples(dataset, ["a"])


def test_native_preview_and_data_view_project_the_same_subset(dataset):
    result = builder._matrix_response(dataset, builder.DataMatrixRequest(kind="staged", sample_ids=["d", "b"]))
    assert result["total_rows"] == 2
    assert result["matrix"] == dataset.X[[1, 3]].tolist()
    assert result["sample_axis"]["sample_table"]["sample_id"] == ["b", "d"]
    assert result["dataset_preview"]["n_samples"] == 2
    assert result["dataset_preview"]["target"] == dataset.target[[1, 3]].tolist()
    assert builder._matrix_response(dataset, builder.DataMatrixRequest(kind="staged", row_start=100))["matrix"] == []


@pytest.fixture
def commit_context(dataset, tmp_path, monkeypatch):
    sources = {}
    for key in ("first", "second"):
        path = tmp_path / key / "spectra.json"
        path.parent.mkdir()
        artifact = build_export_artifact(dataset, filename="spectra.json", format="json")
        path.write_bytes(str(artifact["content"]).encode("utf-8"))
        sources[key] = path
    session = SimpleNamespace(
        execute=AsyncMock(return_value=Mock(scalar_one_or_none=Mock(return_value=SimpleNamespace(project_id=1)))),
        commit=AsyncMock(),
        rollback=AsyncMock(),
        refresh=AsyncMock(),
    )
    monkeypatch.setattr(builder, "uses_managed_project_access", lambda: False)
    monkeypatch.setattr(builder, "experiment_dir", lambda _: tmp_path / "experiment")
    monkeypatch.setattr(builder, "_resolve_staged_upload", lambda key, _: sources[key])
    monkeypatch.setattr(builder, "add_experiment_file", AsyncMock(return_value=SimpleNamespace(id=10)))
    return sources, session, tmp_path / "experiment"


@pytest.mark.asyncio
async def test_upload_commit_saves_only_selected_rows_in_native_wire(commit_context, dataset, monkeypatch):
    _, session, destination = commit_context
    write_text = Path.write_text

    # Exercise the Windows text-mode default on every CI platform.
    def write_with_windows_default(path, data, encoding=None, errors=None, newline=None):
        return write_text(path, data, encoding, errors, "\r\n" if newline is None else newline)

    monkeypatch.setattr(Path, "write_text", write_with_windows_default)
    result = await builder.commit_staged_uploads(
        builder.StagedUploadCommitRequest(
            experiment_id=1, stage="raw", files=[{"staging_id": "first", "sample_ids": ["d", "b"]}]
        ),
        session=session,
        current_user=SimpleNamespace(id=1),
    )
    assert result["imported"] == 1
    paths = list((destination / "raw").glob("*.json"))
    assert len(paths) == 1
    assert b"\r\n" not in paths[0].read_bytes()
    reopened = load_canonical_file_as_sherpa(paths[0])
    np.testing.assert_array_equal(reopened.X, dataset.X[[1, 3]])
    np.testing.assert_array_equal(reopened.target, dataset.target[[1, 3]])
    assert reopened.sample_axis.sample_table["sample_id"] == ["b", "d"]
    assert reopened.target_context.target_units == "nm"


@pytest.mark.asyncio
async def test_invalid_second_selection_preserves_all_staged_sources(commit_context):
    sources, session, destination = commit_context
    before = {key: path.read_bytes() for key, path in sources.items()}
    with pytest.raises(HTTPException) as exc:
        await builder.commit_staged_uploads(
            builder.StagedUploadCommitRequest(
                experiment_id=1,
                stage="raw",
                files=[
                    {"staging_id": "first", "sample_ids": ["a"]},
                    {"staging_id": "second", "sample_ids": ["foreign"]},
                ],
            ),
            session=session,
            current_user=SimpleNamespace(id=1),
        )
    assert exc.value.status_code == 400
    assert all(path.read_bytes() == before[key] for key, path in sources.items())
    assert not list((destination / "raw").iterdir())


def test_process_spectrum_preview_keeps_full_wavelength_domain():
    wavelengths = np.arange(4096, dtype=float) + 400
    dataset = SherpaDataset(
        X=np.arange(4 * 4096, dtype=float).reshape(4, 4096),
        feature_axis=SpectralAxis(values=wavelengths, units="nm"),
        sample_axis=SampleAxis(sample_table={"sample_id": ["a", "b", "c", "d"]}),
        data_role="X_spectra",
    )
    result = builder._matrix_response(dataset, builder.DataMatrixRequest(kind="staged", sample_ids=["a", "c"]))
    assert result["cols_shown"] == 2000
    preview = result["dataset_preview"]
    assert preview["n_features"] == 4096
    assert len(preview["data"][0]) == 4096
    assert preview["data"][0][-1] == dataset.X[0, -1]
    assert preview["x_axis"]["data"][-1] == wavelengths[-1]
