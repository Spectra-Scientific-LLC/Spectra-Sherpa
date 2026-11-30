"""Single-step import joins and canonical specimen-custody regressions."""

from __future__ import annotations

import csv
import hashlib

import numpy as np
import pytest

from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.io import load_canonical_file_as_sherpa
from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.measurement_import import prepare_measurement_import, read_measurement_table
from spectra_sherpa.cli import main
from spectra_sherpa.core.specimen_independence import independence_violations


def inputs():
    ids = [f"m-{i:03d}" for i in range(12)]
    source = SherpaDataset(
        X=np.arange(48, dtype=float).reshape(12, 4),
        feature_axis=SpectralAxis(values=np.array([400.0, 500.0, 600.0, 700.0]), units="nm"),
        sample_axis=SampleAxis(labels=ids, sample_table={"sample_id": ids}),
        title="Labeled software example",
        units="a.u.",
    )
    measurements = [
        {"measurement_id": key, "wafer_id": f"{i // 3:04d}", "step": "002", "tool": "T1"} for i, key in enumerate(ids)
    ]
    references = [
        {"measurement_id": key, "thickness": str(10 + i / 10), "unselected_answer": "999"} for i, key in enumerate(ids)
    ]
    return source, measurements, references


def prepare(source, measurements, references, **overrides):
    options = dict(
        measurement_column="measurement_id",
        specimen_column="wafer_id",
        step_column="step",
        selected_step="002",
        target_column="thickness",
        target_units="nm",
        annotation_columns=["tool"],
    )
    return prepare_measurement_import(source, measurements, references, **{**options, **overrides})


def test_join_reorders_by_exact_source_identity_without_mutation_or_predictor_leakage(tmp_path):
    source, measurements, references = inputs()
    original = source.scientific_digest
    result = prepare(source, measurements[::-1], references[::-1])
    expected = prepare(source, measurements, references)
    np.testing.assert_array_equal(result.X, source.X)
    np.testing.assert_allclose(result.target, 10 + np.arange(12) / 10)
    assert result.sample_axis.sample_table["specimen_id"] == [f"{i // 3:04d}" for i in range(12)]
    assert result.sample_axis.sample_table["step"] == ["002"] * 12
    assert result.target_context.target_units == "nm"
    parameters = result.provenance.to_list()[-1]["parameters"]
    assert parameters == expected.provenance.to_list()[-1]["parameters"]
    # Inspect data-bearing parameters, not incidental digits in timestamps/hashes.
    # This closed projection also refuses extra raw reference values in provenance.
    assert parameters == {
        "source_scientific_digest": original,
        "joined_input_sha256": expected.provenance.to_list()[-1]["parameters"]["joined_input_sha256"],
        "measurement_column": "measurement_id",
        "specimen_column": "wafer_id",
        "step_column": "step",
        "selected_step": "002",
        "target_column": "thickness",
        "target_units": "nm",
    }
    assert "unselected_answer" not in result.sample_axis.sample_table
    assert source.scientific_digest == original
    assert source.target is None
    artifact = build_export_artifact(result, filename="prepared.json", format="json")
    path = tmp_path / "prepared.json"
    path.write_text(artifact["content"], encoding="utf-8", newline="\n")
    restored = load_canonical_file_as_sherpa(path)
    assert restored.scientific_digest == result.scientific_digest
    assert restored.target_context == result.target_context
    from spectra_sherpa.app.lib.collection_assembly import CollectionMember, assemble_collection
    from spectra_sherpa.app.lib.collection_definition import scientific_collection_identity
    from spectra_sherpa.app.lib.target_authority import issue_target_authority
    from spectra_sherpa.app.services.dag.nodes.data.sample_preparation import attach_selected_target_dataset
    from spectra_sherpa.app.services.dag.supervision_binding import admit_attached_sample_table_supervision

    admitted = assemble_collection(
        [CollectionMember(restored, path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())],
        title="Admitted prepared measurement dataset",
    )
    manifest = admitted.meta["source_collection"]
    manifest.update(scientific_collection_identity(manifest, None))
    authority = issue_target_authority(admitted, column="thickness", target_type="continuous")
    bound = attach_selected_target_dataset(
        admitted,
        target_type="continuous",
        target_column="thickness",
        group_column="specimen_id",
        node_id="test-source",
        target_authority=authority,
    )
    supervision = admit_attached_sample_table_supervision(bound)
    np.testing.assert_array_equal(supervision.groups, result.sample_axis.sample_table["specimen_id"])
    np.testing.assert_array_equal(supervision.target, result.target)
    # Missing and corrupted source custody must still refuse; explicit absence
    # of a separate definition is different from an absent identity record.
    for field in ("manifest_digest", "scientific_collection_sha256", "collection_definition_sha256"):
        broken = admitted.snapshot()
        broken_manifest = dict(manifest)
        broken_manifest.pop(field)
        broken.meta["source_collection"] = broken_manifest
        with pytest.raises(ValueError):
            attach_selected_target_dataset(
                broken,
                target_type="continuous",
                target_column="thickness",
                group_column="specimen_id",
                node_id="test-source",
                target_authority=authority,
            )


@pytest.mark.parametrize("which", ["measurements", "references"])
@pytest.mark.parametrize("fault", ["duplicate", "missing", "foreign"])
def test_ambiguous_or_incomplete_joins_refuse(which, fault):
    source, measurements, references = inputs()
    rows = measurements if which == "measurements" else references
    if fault == "duplicate":
        rows.append(dict(rows[0]))
    elif fault == "missing":
        rows.pop()
    else:
        rows[-1]["measurement_id"] = "foreign"
    with pytest.raises(ValueError, match="duplicate|exact source"):
        prepare(source, measurements, references)


@pytest.mark.parametrize("value", [None, "", "NaN", "inf", "abc", True])
def test_invalid_continuous_reference_refuses(value):
    source, measurements, references = inputs()
    references[0]["thickness"] = value
    with pytest.raises(ValueError, match="finite continuous"):
        prepare(source, measurements, references)


@pytest.mark.parametrize("value", [None, "", " 0000"])
def test_missing_or_noncanonical_specimen_identity_refuses(value):
    source, measurements, references = inputs()
    measurements[0]["wafer_id"] = value
    with pytest.raises(ValueError, match="exact, non-empty"):
        prepare(source, measurements, references)


def test_mixed_steps_cannot_be_silently_filtered():
    source, measurements, references = inputs()
    measurements[0]["step"] = "004"
    with pytest.raises(ValueError, match="exactly the selected step"):
        prepare(source, measurements, references)


def test_display_labels_cannot_silently_substitute_for_explicit_measurement_ids():
    source, measurements, references = inputs()
    source.sample_axis = source.sample_axis.model_copy(update={"labels": [f"display-{i}" for i in range(12)]})
    with pytest.raises(ValueError, match="sample labels must match"):
        prepare(source, measurements, references)


def test_imported_specimen_mapping_activates_existing_split_guards():
    source, measurements, references = inputs()
    result = prepare(source, measurements, references)
    table = result.sample_axis.sample_table
    options = dict(n_samples=12, target_type="continuous", target_names=["thickness"])
    assert independence_violations(table, **options)[0].code == "groups_required"
    assert independence_violations(table, groups=table["specimen_id"], **options) == ()
    assert independence_violations(table, groups=table["sample_id"], **options)[0].code == "divided_specimen"
    for row in measurements:
        row["wafer_id"] = "only-wafer"
    one_wafer = prepare(source, measurements, references)
    assert independence_violations(one_wafer.sample_axis.sample_table, **options)[0].code == "one_specimen"
    assert one_wafer.n_samples == 12  # exploration remains available


def test_coarser_specimen_mapping_and_conflicting_existing_identity():
    source, measurements, references = inputs()
    for i, row in enumerate(measurements):
        row["lot_id"] = f"lot-{i // 6}"
    result = prepare(source, measurements, references, specimen_column="lot_id", annotation_columns=["wafer_id"])
    assert result.sample_axis.sample_table["specimen_id"] == [f"lot-{i // 6}" for i in range(12)]
    source.sample_axis = source.sample_axis.model_copy(
        update={"sample_table": {**source.sample_axis.sample_table, "specimen_id": ["existing"] * 12}}
    )
    with pytest.raises(ValueError, match="conflicts with existing"):
        prepare(source, measurements, references)


def test_csv_preserves_lexical_identity_and_refuses_duplicate_headers(tmp_path):
    path = tmp_path / "metadata.csv"
    path.write_text("measurement_id,wafer_id,step\n0001,00ab,002\n")
    assert read_measurement_table(path) == [{"measurement_id": "0001", "wafer_id": "00ab", "step": "002"}]
    path.write_text("measurement_id,measurement_id\na,b\n")
    with pytest.raises(ValueError, match="unique"):
        read_measurement_table(path)


def test_cli_prepares_portable_dataset_and_never_overwrites_inputs(tmp_path, capsys):
    source, measurements, references = inputs()
    source_path = tmp_path / "spectra.json"
    source_path.write_text(
        build_export_artifact(source, filename="spectra.json", format="json")["content"],
        encoding="utf-8",
        newline="\n",
    )
    for name, rows in (("measurements", measurements[::-1]), ("references", references[::-1])):
        with (tmp_path / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    output = tmp_path / "prepared.json"
    args = [
        "prepare-measurements",
        "--spectra",
        str(source_path),
        "--measurements",
        str(tmp_path / "measurements.csv"),
        "--references",
        str(tmp_path / "references.csv"),
        "--measurement-column",
        "measurement_id",
        "--specimen-column",
        "wafer_id",
        "--step-column",
        "step",
        "--step",
        "002",
        "--target",
        "thickness",
        "--target-units",
        "nm",
        "--annotation",
        "tool",
        "--output",
        str(output),
    ]
    main(args)
    assert "Prepared 12 measurements" in capsys.readouterr().out
    restored = load_canonical_file_as_sherpa(output)
    assert restored.sample_axis.sample_table["specimen_id"][0] == "0000"
    assert restored.provenance.to_list()[-1]["parameters"] == {
        "measurements_file_sha256": hashlib.sha256((tmp_path / "measurements.csv").read_bytes()).hexdigest(),
        "references_file_sha256": hashlib.sha256((tmp_path / "references.csv").read_bytes()).hexdigest(),
    }
    original = output.read_bytes()
    assert b"\r\n" not in original
    with pytest.raises(SystemExit, match="Measurement import refused"):
        main(args)
    assert output.read_bytes() == original
