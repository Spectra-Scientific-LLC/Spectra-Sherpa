"""Independent point-package admission fixtures; no generator or pyElli dependency."""

import hashlib
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from spectra_sherpa.app.lib.io import load_canonical_file_as_sherpa
from spectra_sherpa.app.services.file_storage import FileValidationError
from spectra_sherpa.app.services.process_selection import select_process_samples
from spectra_sherpa.app.services.scientific_upload_batch import _members_from_zip
from spectra_sherpa.ingestion_errors import FormatIdentityError, ParserLimitError, UnreadableSpectrumError
from spectra_sherpa.io.registry import builtin_registry
from spectra_sherpa.io.types import ParserLimits


def package(*, lots=2, wafers=2, late_type="Rs/Rp"):
    channels = {
        "Psi/Delta": ["psi_deg", "delta_deg"],
        "R": ["r"],
        "Rs/Rp": ["rs", "rp"],
        "Cos(Delta)/Tan(Psi)": ["cos_delta", "tan_psi"],
        "N/C/S": ["n", "c", "s"],
    }
    model = b"DATA:\n  - type: formula 5\n    coefficients: '1.5 0 2'\n"
    digest = hashlib.sha256(model).hexdigest()
    model_path = f"reproducibility/materials/{digest}.yml"
    source = {"book": "SiO2", "page": "fixture"}
    layers = [{"name": f"layer_{n}", "material": source, "nominal_thickness_nm": n * 10.0} for n in range(1, 4)]
    profiles = [
        {
            "measurement_step": 2,
            "data_type": "Psi/Delta",
            "wavelength": {"start_nm": 400.0, "end_nm": 410.0, "spacing_nm": 5.0},
            "aoi_deg": 70.0,
        },
        {
            "measurement_step": 6,
            "data_type": late_type,
            "wavelength": {"start_nm": 500.0, "end_nm": 510.0, "spacing_nm": 10.0},
            "aoi_deg": 0.0 if late_type == "R" else 65.0,
        },
    ]
    base = {
        "schema_version": "virtual-fab-scenario/1",
        "substrate": source,
        "layers": layers,
        "wafer_count": wafers,
        "scenario_start": "2026-01-01T00:00:00Z",
        "seed": 76,
        "tools": [{"name": "A", "delta_offset_deg": 0.0}, {"name": "B", "delta_offset_deg": 0.1}],
        "wafers": [
            {"chamber_name": f"chamber_{n}", "metrology_tool": "A" if n % 2 else "B"} for n in range(1, wafers + 1)
        ],
    }
    manifest = {
        "schema_version": "virtual-fab-point-spectra/1",
        "recipe": {
            "schema_version": "virtual-fab-metrology-plan/1",
            "experiment": {"base_scenario": base, "lot_count": lots, "measurement_steps": [2, 6]},
            "profiles": profiles,
        },
        "material_models": [{**source, "path": model_path, "sha256": digest}],
        "measurements": [],
    }
    files = {model_path: model}
    sites = [(float(x), float(y)) for y in range(60, -61, -20) for x in range(-70, 71, 10) if x * x + y * y <= 75 * 75]
    assert len(sites) == 89
    for profile in profiles:
        step = profile["measurement_step"]
        kind = profile["data_type"]
        grid = [400, 405, 410] if step == 2 else [500, 510]
        for lot in range(1, lots + 1):
            lot_id = f"{lot:07x}"
            for wafer in range(1, wafers + 1):
                wafer_id = f"{lot * 100 + wafer:011x}"
                timestamp = (
                    (
                        datetime(2026, 1, 1, tzinfo=timezone.utc)
                        + timedelta(minutes=((lot - 1) * wafers * 6 + (wafer - 1) * 6 + step - 1) * 10)
                    )
                    .isoformat()
                    .replace("+00:00", "Z")
                )
                for die, (x, y) in enumerate(sites, 1):
                    path = f"sherpa/spectra/{lot_id}/{wafer_id}/step_{step:03d}_die_{die:06d}.csv"
                    data = (
                        ",".join(["wavelength_nm", *channels[kind]])
                        + "\n"
                        + "\n".join(
                            ",".join(
                                map(
                                    str,
                                    [
                                        wavelength,
                                        *[
                                            lot + wafer / 10 + die / 1000 + i / 10 + j / 100
                                            for j in range(len(channels[kind]))
                                        ],
                                    ],
                                )
                            )
                            for i, wavelength in enumerate(grid)
                        )
                        + "\n"
                    ).encode()
                    files[path] = data
                    row = {
                        "material": "wafer",
                        "measurement_id": f"m_{lot_id}_{wafer_id}_{step:03d}_{die:06d}",
                        "lot_id": lot_id,
                        "wafer_id": wafer_id,
                        "wafer_sequence": str(wafer),
                        "chamber_name": f"chamber_{wafer}",
                        "metrology_tool": "A" if wafer % 2 else "B",
                        "timestamp_utc": timestamp,
                        "measurement_x_mm": str(x),
                        "measurement_y_mm": str(y),
                        "die_number": str(die),
                        "measurement_step": str(step),
                        "data_type": kind,
                        "spectrum_filename": path,
                    }
                    manifest["measurements"].append(
                        {
                            "path": path,
                            "sha256": hashlib.sha256(data).hexdigest(),
                            "metadata": row,
                            "thickness_targets_nm": {
                                f"layer_{n}_thickness_nm": n * 10.0 + die / 1000 for n in range(1, step // 2 + 1)
                            },
                        }
                    )
    return manifest, files


def write_package(path, manifest, files):
    profiles = [
        {
            **profile,
            "target_names": [f"layer_{n}_thickness_nm" for n in range(1, profile["measurement_step"] // 2 + 1)],
            "measurement_count": manifest["recipe"]["experiment"]["lot_count"]
            * manifest["recipe"]["experiment"]["base_scenario"]["wafer_count"]
            * 89,
        }
        for profile in manifest["recipe"]["profiles"]
    ]
    sections = {
        "sherpa/manifest.json": json.dumps(
            {
                "schema_version": "virtual-fab-sherpa-data/1",
                "profiles": profiles,
                "measurements": manifest["measurements"],
            }
        ).encode(),
        "reproducibility/manifest.json": json.dumps(
            {
                "schema_version": "virtual-fab-reproducibility/1",
                "recipe": manifest["recipe"],
                "material_models": manifest["material_models"],
            }
        ).encode(),
    }
    envelope = {
        "schema_version": "virtual-fab-point-spectra/1",
        **{
            key: {"path": name, "sha256": hashlib.sha256(sections[name]).hexdigest()}
            for key, name in (("sherpa", "sherpa/manifest.json"), ("reproducibility", "reproducibility/manifest.json"))
        },
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("virtual-fab.json", json.dumps(envelope))
        for name, raw in {**sections, **files}.items():
            archive.writestr(name, raw)
    return path


@pytest.fixture
def point_zip(tmp_path):
    manifest, files = package()
    return write_package(tmp_path / "points.zip", manifest, files)


def test_native_sdk_reads_all_712_locations_as_four_step_channel_assets(point_zip):
    result = builtin_registry.ingest(point_zip)
    assert result.format_id == "virtual-fab"
    assert [asset.asset_id for asset in result.assets] == [
        "step_002_psi_deg",
        "step_002_delta_deg",
        "step_006_rs",
        "step_006_rp",
    ]
    assert len(result.source_members) == 1
    assert result.source_members[0].sha256 == hashlib.sha256(point_zip.read_bytes()).hexdigest()
    for index, asset in enumerate(result.assets):
        data = asset.dataset
        assert data.shape == (356, 3 if index < 2 else 2)
        assert data.feature_axis.units == "nm"
        assert data.target.shape == (356, 1 if index < 2 else 3)
        assert data.target_context.target_units == "nm"
        table = data.sample_axis.sample_table
        assert len(set(table["specimen_id"])) == 4
        assert set(table["measurement_step"]) == {"2" if index < 2 else "6"}
        assert set(table["metrology_tool"]) == {"A", "B"}
        assert table["sample_id"] == table["measurement_id"]
        assert data.X[0, 0] == pytest.approx(1.101 + index % 2 / 100)
        assert data.target[0, 0] == 10.001
        assert "virtual_fab.material_models" not in data.extra
        assert "virtual_fab.recipe" not in data.extra
        assert "ingestion.authority" in data.extra
        # Recipe and model definitions are provenance; neither becomes X or Y.
        assert data.n_features in {2, 3}
        assert all(name.endswith("_thickness_nm") for name in data.target_context.target_names)


def test_browser_native_admission_keeps_targets_and_metadata_through_saved_wire(point_zip, tmp_path):
    result = _members_from_zip(point_zip.name, point_zip.read_bytes(), per_file_limit=16 * 1024 * 1024)
    assert not result.refusals and len(result.members) == 4
    for member in result.members:
        path = tmp_path / member.filename
        path.write_bytes(member.payload)
        dataset = load_canonical_file_as_sherpa(path)
        assert dataset.n_samples == 356
        assert dataset.extra["virtual_fab.archive"]["sha256"] == hashlib.sha256(point_zip.read_bytes()).hexdigest()
        assert "virtual_fab.material_models" not in dataset.extra
        assert "virtual_fab.recipe" not in dataset.extra
        table = dataset.sample_axis.sample_table
        requested = [identity for identity, tool in zip(table["sample_id"], table["metrology_tool"]) if tool == "B"]
        subset = select_process_samples(dataset, requested)
        assert subset.n_samples == 178
        assert set(subset.sample_axis.sample_table["metrology_tool"]) == {"B"}
        np.testing.assert_array_equal(
            subset.target, dataset.target[[i for i, tool in enumerate(table["metrology_tool"]) if tool == "B"]]
        )
        assert subset.extra["virtual_fab.measurement_profile"] == dataset.extra["virtual_fab.measurement_profile"]


@pytest.mark.parametrize("kind,channels", [("Cos(Delta)/Tan(Psi)", 2), ("N/C/S", 3)])
def test_other_channel_sets_keep_each_steps_grid(tmp_path, kind, channels):
    manifest, files = package(lots=1, wafers=1, late_type=kind)
    result = builtin_registry.ingest(write_package(tmp_path / "other.zip", manifest, files))
    assert len(result.assets) == 2 + channels
    assert result.assets[-1].dataset.feature_axis.values.tolist() == [500.0, 510.0]
    assert result.assets[-1].dataset.units == "1"


@pytest.mark.parametrize(
    "mutation",
    ["missing", "repeat", "digest", "grid", "channel", "target", "future", "extra", "path", "tool"],
)
def test_invalid_native_package_refuses_entire_upload(tmp_path, mutation):
    manifest, files = package(lots=1, wafers=1)
    record = manifest["measurements"][0]
    if mutation == "missing":
        manifest["measurements"].pop()
    elif mutation == "repeat":
        manifest["measurements"][1] = record
    elif mutation == "digest":
        record["sha256"] = "0" * 64
    elif mutation in {"grid", "channel"}:
        raw = (
            files[record["path"]].replace(b"400,", b"401,")
            if mutation == "grid"
            else files[record["path"]].replace(b"psi_deg", b"wrong")
        )
        files[record["path"]] = raw
        record["sha256"] = hashlib.sha256(raw).hexdigest()
    elif mutation == "target":
        record["thickness_targets_nm"]["layer_1_thickness_nm"] = False
    elif mutation == "future":
        record["thickness_targets_nm"]["layer_3_thickness_nm"] = 30.0
    elif mutation == "source":
        files[manifest["material_models"][0]["path"]] = b"changed"
    elif mutation == "extra":
        files["extra.csv"] = b"foreign"
    elif mutation == "path":
        record["path"] = "../escape.csv"
    else:
        manifest["measurements"][1]["metadata"]["metrology_tool"] = "changed"
    path = write_package(tmp_path / "invalid.zip", manifest, files)
    with pytest.raises(UnreadableSpectrumError):
        builtin_registry.ingest(path)
    with pytest.raises(FileValidationError):
        _members_from_zip(path.name, path.read_bytes(), per_file_limit=16 * 1024 * 1024)


def test_limits_apply_before_metadata_or_numeric_allocation(point_zip):
    for limits in [
        ParserLimits(max_metadata_bytes=100),
        ParserLimits(max_decoded_elements=100),
        ParserLimits(max_decoded_bytes=100),
        ParserLimits(max_blocks=10),
    ]:
        with pytest.raises(ParserLimitError):
            builtin_registry.ingest(point_zip, limits=limits)


def test_ordinary_archive_limit_and_renamed_npz_behavior_are_preserved(tmp_path):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for index in range(513):
            archive.writestr(f"{index}.csv", "x,y\n1,2\n")
    with pytest.raises(FileValidationError):
        _members_from_zip("ordinary.zip", stream.getvalue(), per_file_limit=16 * 1024 * 1024)
    npz = io.BytesIO()
    np.savez(npz, X=np.arange(6).reshape(2, 3))
    path = tmp_path / "renamed.zip"
    path.write_bytes(npz.getvalue())
    with pytest.raises(FormatIdentityError):
        builtin_registry.ingest(path)


def test_sherpa_does_not_parse_reproduction_definitions(tmp_path):
    manifest, files = package(lots=1, wafers=1)
    files[manifest["material_models"][0]["path"]] = b"inert, irrelevant to Sherpa"
    path = write_package(tmp_path / "separated.zip", manifest, files)
    result = builtin_registry.ingest(path)
    assert len(result.assets) == 4
    assert all("virtual_fab.recipe" not in asset.dataset.extra for asset in result.assets)
    assert all("virtual_fab.material_models" not in asset.dataset.extra for asset in result.assets)


def test_new_source_contracts_preserve_exact_inert_inspection_only():
    import spectra_sherpa.app.services.dag.nodes  # noqa: F401
    from spectra_sherpa.app.services.dag.node_base import node_registry
    from spectra_sherpa.core.contract_compatibility import (
        _CSV_STREAMING_INSPECTION_DIGESTS,
        _CSV_STREAMING_SOURCE_CONSUMERS,
        _PUBLISHER_FOLD_CSV_READERS,
        _csv_streaming_source_inspection_reader,
        _multipart_source_inspection_reader,
        _publisher_fold_csv_inspection_reader,
        _response_identity_inspection_reader,
        _sst_and_merge_inspection_reader,
        _v076_reflectance_bindings,
        _v077_typed_sample_id_bindings,
        _virtual_fab_target_inspection_reader,
        _wafer_identity_inspection_reader,
        previous_board_inspection_reader,
        saved_state_predecessor_is_compatible,
        stateless_application_predecessor_is_compatible,
    )
    from spectra_sherpa.execution_contract_vocabulary import NodeExecutionContract

    bindings = _v077_typed_sample_id_bindings()
    assert set(bindings) == {"data.file_load", "data.collection_load", "data.load_group"}
    for operation, record in bindings.items():
        # The newest v0.7.9 layers come first: the SST data role, then the target input.
        current = _virtual_fab_target_inspection_reader(
            _sst_and_merge_inspection_reader(
                _wafer_identity_inspection_reader(node_registry.get_metadata(operation).resolved_execution_contract())
            )
        )
        prior = _response_identity_inspection_reader(current)
        assert prior.digest == _PUBLISHER_FOLD_CSV_READERS[operation][0]
        assert _response_identity_inspection_reader(prior) is prior
        assert not stateless_application_predecessor_is_compatible(operation, prior.digest, current.digest)
        assert not stateless_application_predecessor_is_compatible(operation, current.digest, prior.digest)
        assert not saved_state_predecessor_is_compatible(
            prior.digest, current.digest, operation_id=operation, serializer="unknown"
        )
        pre_fold_csv = _publisher_fold_csv_inspection_reader(current)
        assert pre_fold_csv.digest == _CSV_STREAMING_SOURCE_CONSUMERS[operation]
        assert _publisher_fold_csv_inspection_reader(pre_fold_csv) is pre_fold_csv
        assert not stateless_application_predecessor_is_compatible(operation, pre_fold_csv.digest, current.digest)
        assert not stateless_application_predecessor_is_compatible(operation, current.digest, pre_fold_csv.digest)
        pre_csv = _csv_streaming_source_inspection_reader(pre_fold_csv)
        assert pre_csv.digest == _CSV_STREAMING_INSPECTION_DIGESTS[operation]
        assert _csv_streaming_source_inspection_reader(pre_csv) is pre_csv
        pre_multipart = _multipart_source_inspection_reader(pre_csv)
        assert pre_multipart.digest == record["consumer_digest"]
        assert _multipart_source_inspection_reader(pre_multipart) is pre_multipart
        assert not stateless_application_predecessor_is_compatible(operation, pre_multipart.digest, current.digest)
        assert not stateless_application_predecessor_is_compatible(operation, current.digest, pre_multipart.digest)
        previous = NodeExecutionContract.from_dict(record["previous"]["payload"])
        assert previous.digest == record["previous"]["digest"]
        assert previous.digest == _v076_reflectance_bindings()[operation]["consumer_digest"]
        ignored = {"implementation_components", "implementation_digest"}
        assert {k: v for k, v in current.as_dict().items() if k not in ignored} == {
            k: v for k, v in pre_multipart.as_dict().items() if k not in ignored
        }
        assert {k: v for k, v in current.as_dict().items() if k not in ignored} == {
            k: v for k, v in previous.as_dict().items() if k not in ignored
        }
        assert previous_board_inspection_reader(current).digest == previous_board_inspection_reader(previous).digest
        assert not saved_state_predecessor_is_compatible(
            previous.digest, current.digest, operation_id=operation, serializer="unknown"
        )


@pytest.mark.parametrize("field", ["target_name", "chamber_name", "wafer_sequence", "coordinates"])
def test_data_section_rejects_cross_step_identity_and_reference_contradictions(tmp_path, field):
    manifest, files = package(lots=1, wafers=2)
    if field == "target_name":
        # Change the data profile and every later reference consistently. It
        # still contradicts the earlier step's identity for the deposited film.
        path = write_package(tmp_path / "before.zip", manifest, files)
        with zipfile.ZipFile(path) as archive:
            all_files = {name: archive.read(name) for name in archive.namelist()}
        data = json.loads(all_files["sherpa/manifest.json"])
        data["profiles"][1]["target_names"][0] = "other_thickness_nm"
        for record in data["measurements"]:
            if record["metadata"]["measurement_step"] == "6":
                record["thickness_targets_nm"]["other_thickness_nm"] = record["thickness_targets_nm"].pop(
                    "layer_1_thickness_nm"
                )
        all_files["sherpa/manifest.json"] = json.dumps(data).encode()
        envelope = json.loads(all_files["virtual-fab.json"])
        envelope["sherpa"]["sha256"] = hashlib.sha256(all_files["sherpa/manifest.json"]).hexdigest()
        all_files["virtual-fab.json"] = json.dumps(envelope).encode()
        path = tmp_path / "contradiction.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name, raw in all_files.items():
                archive.writestr(name, raw)
    else:
        for record in manifest["measurements"]:
            row = record["metadata"]
            if row["measurement_step"] == "6" and row["wafer_sequence"] == "1":
                if field == "coordinates":
                    row["measurement_x_mm"] = "0.0"
                else:
                    row[field] = "changed" if field == "chamber_name" else "2"
        path = write_package(tmp_path / "contradiction.zip", manifest, files)
    with pytest.raises(UnreadableSpectrumError):
        builtin_registry.ingest(path)


def test_tools_can_change_between_steps_with_stable_wafer_lineage(tmp_path):
    manifest, files = package(lots=1, wafers=1)
    for record in manifest["measurements"]:
        if record["metadata"]["measurement_step"] == "6":
            record["metadata"]["metrology_tool"] = "B"
    result = builtin_registry.ingest(write_package(tmp_path / "step-tools.zip", manifest, files))
    assert set(result.assets[0].dataset.sample_axis.sample_table["metrology_tool"]) == {"A"}
    assert set(result.assets[-1].dataset.sample_axis.sample_table["metrology_tool"]) == {"B"}


def test_normal_reflectance_imports_one_quantity_with_targets_and_genealogy(tmp_path):
    manifest, files = package(late_type="R")
    path = write_package(tmp_path / "reflectance.zip", manifest, files)
    result = builtin_registry.ingest(path)
    assert [a.asset_id for a in result.assets] == ["step_002_psi_deg", "step_002_delta_deg", "step_006_r"]
    data = result.assets[-1].dataset
    assert data.shape == (356, 2)
    assert data.domain.technique == "reflectance" and data.domain.data_quantity == "r"
    assert data.units == "1" and data.feature_axis.units == "nm"
    assert data.target.shape == (356, 3) and data.target_context.target_units == "nm"
    assert len(set(data.sample_axis.sample_table["wafer_id"])) == 4
    assert data.extra["virtual_fab.measurement_profile"]["aoi_deg"] == 0.0
    imported = _members_from_zip(path.name, path.read_bytes(), per_file_limit=16 * 1024 * 1024)
    assert not imported.refusals and len(imported.members) == 3


@pytest.mark.parametrize("angle", [-1, 0.1, 70, 90, True, "0"])
def test_normal_reflectance_rejects_invalid_or_nonzero_angle(tmp_path, angle):
    manifest, files = package(late_type="R")
    manifest["recipe"]["profiles"][1]["aoi_deg"] = angle
    path = write_package(tmp_path / "invalid-angle.zip", manifest, files)
    with pytest.raises(UnreadableSpectrumError):
        builtin_registry.ingest(path)
