import json

import numpy as np
import pytest

from spectra_sherpa.app.lib.dataset_view_receipts import receipt_sha256
from spectra_sherpa.app.services.bosch_label_corrections import apply_corrections, load_corrections


def test_reviewed_label_preserves_original_and_rejects_wrong_source_or_modified_receipt(tmp_path):
    source = "a" * 64
    original = np.array(["gas1_plasma", "gas1_plasma"], dtype=object)
    rows = [dict(asset_id="Wafer_04", acquisition=2, label="background_like")]
    receipt = dict(source_sha256=source, file_id=1, corrections=rows)
    receipt["receipt_sha256"] = receipt_sha256(receipt)
    folder = tmp_path / ".bosch-label-corrections"
    folder.mkdir()
    path = folder / "1.json"
    path.write_text(json.dumps(receipt))
    loaded = load_corrections(tmp_path, 1, source)
    assert apply_corrections(original, loaded, "Wafer_04") == ["gas1_plasma", "background_like"]
    assert original.tolist() == ["gas1_plasma", "gas1_plasma"]
    assert apply_corrections(original, loaded, "Wafer_03") == original.tolist()
    with pytest.raises(ValueError, match="integrity"):
        load_corrections(tmp_path, 1, "b" * 64)
    receipt["corrections"][0]["label"] = "etch"
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="integrity"):
        load_corrections(tmp_path, 1, source)


def test_all_acquisition_pages_preserve_exact_values_and_exclude_reviewed_background(tmp_path):
    import hashlib

    from spectra_sherpa.app.services.bosch_step_comparison import step_preview
    from spectra_sherpa.io.registry import builtin_registry
    from tests.test_bosch_netcdf import files

    raw = tmp_path / "raw"
    raw.mkdir()
    path, *_ = files(raw)
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    catalog = dict(
        _file_id=1,
        source_sha256=source_hash,
        process_sha256=source_hash,
        _private={"Wafer_01": {"labels": np.array(["gas1_plasma"] * 4, dtype=object)}},
        wafers=[dict(asset_id="Wafer_01", alignment={})],
    )
    corrections = [dict(asset_id="Wafer_01", acquisition=3, label="background_like")]
    receipt = dict(source_sha256=source_hash, file_id=1, corrections=corrections)
    receipt["receipt_sha256"] = receipt_sha256(receipt)
    folder = tmp_path / ".bosch-label-corrections"
    folder.mkdir()
    (folder / "1.json").write_text(json.dumps(receipt))
    pages = []
    for offset in [0, 2]:
        dataset, count = step_preview(
            path,
            path,
            asset_id="Wafer_01",
            step_id="gas1_plasma",
            source_sha256=source_hash,
            process_sha256=source_hash,
            max_rows=0,
            page_offset=offset,
            page_size=2,
            retained_catalog=catalog,
        )
        assert count == 3
        pages.append(dataset.X)
    full = builtin_registry.ingest(path, asset_id="Wafer_01").assets[0].dataset
    np.testing.assert_array_equal(np.vstack(pages), full.X[[0, 1, 3]])
    assert catalog["_private"]["Wafer_01"]["labels"].tolist() == ["gas1_plasma"] * 4


def test_wafer_cache_reuses_verified_data_and_rejects_changed_source(tmp_path, monkeypatch):
    import hashlib
    import os

    from spectra_sherpa.app.services.bosch_step_comparison import _wafer_cache, _wafer_page
    from spectra_sherpa.io.registry import builtin_registry
    from tests.test_bosch_netcdf import files

    path, *_ = files(tmp_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    _wafer_cache.clear()
    ingest = builtin_registry.ingest
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return ingest(*args, **kwargs)

    monkeypatch.setattr(builtin_registry, "ingest", counted)
    a = _wafer_page(path, "Wafer_01", digest, np.array([0, 2]))
    b = _wafer_page(path, "Wafer_01", digest, np.array([1, 3]))
    assert len(calls) == 1
    assert a.get_extra("bosch.source_row_indices") == [0, 2]
    assert b.get_extra("bosch.source_row_indices") == [1, 3]
    assert len(set(a.sample_axis.sample_table["sample_id"]) & set(b.sample_axis.sample_table["sample_id"])) == 0
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1))
    _wafer_page(path, "Wafer_01", digest, np.array([0]))
    assert len(calls) == 2
    with path.open("ab") as stream:
        stream.write(b"x")
    with pytest.raises(ValueError, match="Daily source changed"):
        _wafer_page(path, "Wafer_01", digest, np.array([0]))
    _wafer_cache.clear()


def test_sparse_preview_cache_does_not_repeat_ingestion_or_share_mutable_values(tmp_path, monkeypatch):
    import hashlib

    from spectra_sherpa.app.services.bosch_step_comparison import _wafer_cache, _wafer_page
    from spectra_sherpa.io.registry import builtin_registry
    from tests.test_bosch_netcdf import files

    path, *_ = files(tmp_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    _wafer_cache.clear()
    ingest = builtin_registry.ingest
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return ingest(*args, **kwargs)

    monkeypatch.setattr(builtin_registry, "ingest", counted)
    first = _wafer_page(path, "Wafer_01", digest, np.array([0, 3]), cache_full=False)
    expected = first.X.copy()
    first.X[:] = -999
    second = _wafer_page(path, "Wafer_01", digest, np.array([0, 3]), cache_full=False)
    assert len(calls) == 1
    np.testing.assert_array_equal(second.X, expected)
    _wafer_cache.clear()


def test_relative_boundary_shift_preserves_neighbors_and_supports_reversal():
    from spectra_sherpa.app.services.bosch_label_corrections import shifted_boundary

    original = ["break"] * 4 + ["transition"] * 2 + ["gas1_plasma"] * 5
    first, last, label = shifted_boundary(original, 5, -2)
    rows = [dict(asset_id="Wafer_10", acquisition=first, last_acquisition=last, label=label)]
    reviewed = apply_corrections(original, rows, "Wafer_10")
    assert reviewed == ["break"] * 2 + ["transition"] * 4 + ["gas1_plasma"] * 5
    first, last, label = shifted_boundary(reviewed, 3, 2)
    rows.append(dict(asset_id="Wafer_10", acquisition=first, last_acquisition=last, label=label))
    assert apply_corrections(original, rows, "Wafer_10") == original
    assert original == ["break"] * 4 + ["transition"] * 2 + ["gas1_plasma"] * 5
    for boundary, shift in [(5, -4), (5, 2), (4, 1), (5, 0), (1, 1)]:
        with pytest.raises(ValueError):
            shifted_boundary(original, boundary, shift)


def test_reviewed_catalog_matches_range_overlay_without_changing_retained_receipt(tmp_path):
    from spectra_sherpa.app.services.bosch_label_corrections import reviewed_catalog

    labels = ["stabilization"] * 5 + ["transition"] * 2 + ["gas1_plasma"] * 5
    catalog = dict(
        source_sha256="a" * 64,
        wafers=[dict(asset_id="Wafer_10", steps=[])],
        _private={"Wafer_10": dict(labels=labels, times=list(range(12)))},
    )
    rows = [
        dict(asset_id="Wafer_10", acquisition=4, last_acquisition=5, label="transition"),
        dict(asset_id="Wafer_10", acquisition=6, last_acquisition=7, label="gas1_plasma"),
    ]
    receipt = dict(source_sha256="a" * 64, file_id=4, corrections=rows)
    receipt["receipt_sha256"] = receipt_sha256(receipt)
    folder = tmp_path / ".bosch-label-corrections"
    folder.mkdir()
    (folder / "4.json").write_text(json.dumps(receipt))
    reviewed = reviewed_catalog(catalog, tmp_path, 4)
    steps = reviewed["wafers"][0]["steps"]
    assert [s["step_id"] for s in steps] == ["stabilization", "transition", "gas1_plasma"]
    assert [s["acquisition_count"] for s in steps] == [3, 2, 7]
    assert steps[2]["intervals"][0]["first_acquisition"] == 6
    assert catalog["_private"]["Wafer_10"]["labels"] == labels
    assert catalog["wafers"][0]["steps"] == []


def test_saved_boundary_audit_uses_real_times_and_refuses_source_changes_or_gaps(tmp_path):
    import hashlib
    import h5py
    from spectra_sherpa.app.services.bosch_label_corrections import save_boundary, reviewed_catalog
    from tests.test_bosch_netcdf import files

    path, _, _, _, times = files(tmp_path)
    source = hashlib.sha256(path.read_bytes()).hexdigest()
    labels = ['stabilization'] * 2 + ['gas1_plasma'] * 2
    retained = dict(source_sha256=source, _private={'Wafer_01':dict(labels=labels)},
                    wafers=[dict(asset_id='Wafer_01',steps=[])])
    rows = save_boundary(path, retained, tmp_path, 1, 'Wafer_01', 3, -1, 'Observed optical onset', 1)
    assert rows[-1]['boundary_before'] == 3
    assert rows[-1]['boundary_after'] == 2
    assert rows[-1]['frame_shift'] == -1
    assert rows[-1]['timestamp'] == times[1]
    assert load_corrections(tmp_path,1,source) == rows
    catalog = reviewed_catalog(retained,tmp_path,1,path)
    assert [s['acquisition_count'] for s in catalog['wafers'][0]['steps']] == [1,3]
    with h5py.File(path,'a') as f:
        f['Wafer_01/times'][2:] += 3
    with pytest.raises(ValueError,match='Daily source changed'):
        save_boundary(path,retained,tmp_path,1,'Wafer_01',2,1,'Reverse',1)
    retained['source_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='gap'):
        save_boundary(path,retained,tmp_path,2,'Wafer_01',3,-1,'Shift across gap',1)
