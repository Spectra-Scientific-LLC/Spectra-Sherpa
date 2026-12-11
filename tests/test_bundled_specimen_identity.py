"""Curated specimen identity for bundled reference data (staging finding #13)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spectra_sherpa.app.lib import local_example_pack as pack
from spectra_sherpa.io import ingest

EXAMPLES = json.loads(
    (Path(pack.__file__).resolve().parents[2] / "data" / "release_reference_datasets" / "examples.json").read_text()
)["examples"]
MANIFEST = json.loads(pack.SPECIMEN_IDENTITY_MANIFEST.read_text())


def _table(example_id, tmp_path):
    ((name, content),) = list(pack.materialized_example_files(example_id))
    path = tmp_path / name
    path.write_bytes(content)
    return name, ingest(path).assets[0].dataset.sample_axis.sample_table


def test_every_supervised_bundle_has_a_reviewed_entry_bound_to_its_exact_files():
    supervised = {item["id"]: item for item in EXAMPLES if item.get("target_fields")}
    assert set(MANIFEST["datasets"]) == set(supervised)
    for example_id, entry in MANIFEST["datasets"].items():
        assert entry["file_sha256"] == [file["sha256"] for file in supervised[example_id]["files"]]
        assert entry["basis"].strip()
        assert ("columns" in entry) != (entry.get("status") == "unestablished")


def test_one_spectrum_per_item_bundle_gets_one_specimen_per_row(tmp_path):
    name, table = _table("prepared-dryad-walnut-moisture-nir-manual", tmp_path)
    assert name.endswith("-specimens.csv")
    assert len(set(table["specimen_id"])) == len(table["specimen_id"]) == 136


def test_repeated_spectra_share_their_specimen(tmp_path):
    _, table = _table("prepared-locust-phase-hemolymph", tmp_path)
    assert len(table["specimen_id"]) == 600 and len(set(table["specimen_id"])) == 200


def test_composite_identity_joins_the_curated_columns(tmp_path):
    _, table = _table("prepared-adenine-solid-gold", tmp_path)
    row = 0
    assert table["specimen_id"][row] == "|".join(
        str(table[column][row]) for column in ("laboratory", "source_batch", "source_sample")
    )


def test_unestablished_bundle_gets_no_specimen_identity(tmp_path):
    name, table = _table("prepared-bioprocess-analytes-tec5", tmp_path)
    assert "specimen_id" not in table and not name.endswith("-specimens.csv")


def test_a_different_file_than_the_one_curated_gets_no_identity():
    entry = MANIFEST["datasets"]["prepared-dryad-walnut-moisture-nir-manual"]
    assert pack.specimen_identity_columns("prepared-dryad-walnut-moisture-nir-manual", "0" * 64) is None
    assert pack.specimen_identity_columns("prepared-dryad-walnut-moisture-nir-manual", entry["file_sha256"][0]) == (
        "analysis_group",
    )


def test_missing_curated_columns_are_refused():
    with pytest.raises(ValueError, match="curated columns"):
        pack._with_specimen_identity(
            "x.csv",
            next(iter(pack.materialized_example_files("prepared-bioprocess-analytes-tec5")))[1],
            ("not_a_column",),
        )
