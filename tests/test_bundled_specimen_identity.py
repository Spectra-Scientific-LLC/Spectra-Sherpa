"""Curated specimen identity for bundled reference data (staging finding #13).

The curation is a lookup used only by hosted held-out preparation; imports
and local workflows keep the bundled bytes unchanged.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from spectra_sherpa.app.lib import local_example_pack as pack

EXAMPLES = json.loads(
    (Path(pack.__file__).resolve().parents[2] / "data" / "release_reference_datasets" / "examples.json").read_text(
        encoding="utf-8"
    )
)["examples"]
BY_ID = {item["id"]: item for item in EXAMPLES}
MANIFEST = json.loads(pack.SPECIMEN_IDENTITY_MANIFEST.read_text(encoding="utf-8"))


def _shas(example_id):
    return [file["sha256"] for file in BY_ID[example_id]["files"]]


def test_every_supervised_bundle_has_a_reviewed_entry_bound_to_its_exact_files():
    supervised = {item["id"] for item in EXAMPLES if item.get("target_fields")}
    assert set(MANIFEST["datasets"]) == supervised
    for example_id, entry in MANIFEST["datasets"].items():
        assert entry["file_sha256"] == _shas(example_id)
        assert entry["basis"].strip()
        assert ("columns" in entry) != (entry.get("status") == "unestablished")


def test_imports_keep_the_bundled_bytes_unchanged():
    for example_id in ("prepared-dryad-walnut-moisture-nir-manual", "prepared-locust-phase-hemolymph"):
        ((name, content),) = list(pack.materialized_example_files(example_id))
        assert name == BY_ID[example_id]["files"][0]["name"]
        import hashlib

        assert hashlib.sha256(content).hexdigest() == _shas(example_id)[0]


def test_lookup_is_bound_to_the_exact_curated_files():
    assert pack.curated_specimen_columns(_shas("prepared-dryad-walnut-moisture-nir-manual")) == ("analysis_group",)
    assert pack.curated_specimen_columns(_shas("prepared-adenine-solid-gold")) == (
        "laboratory",
        "source_batch",
        "source_sample",
    )
    assert pack.curated_specimen_columns(_shas("prepared-bioprocess-analytes-tec5")) is None
    assert pack.curated_specimen_columns(["0" * 64]) is None
    assert pack.curated_specimen_columns([]) is None
    mixed = _shas("prepared-dryad-walnut-moisture-nir-manual") + _shas("prepared-locust-phase-hemolymph")
    assert pack.curated_specimen_columns(mixed) is None


def test_identities_use_real_missing_values_and_one_form_per_number():
    table = {"lab": ["P01", "P01", "None"], "level": [1, 1.0, np.float64(2.0)]}
    assert pack.curated_specimen_ids(table, ("lab", "level"), 3) == ["P01|1", "P01|1", "None|2"]
    with pytest.raises(ValueError, match="incomplete"):
        pack.curated_specimen_ids({"lab": ["P01", None]}, ("lab",), 2)
    with pytest.raises(ValueError, match="incomplete"):
        pack.curated_specimen_ids({"lab": ["P01", math.nan]}, ("lab",), 2)
    with pytest.raises(ValueError, match="missing"):
        pack.curated_specimen_ids({"lab": ["P01"]}, ("other",), 1)


def test_local_splits_on_a_repeated_specimen_bundle_are_unchanged(tmp_path):
    from spectra_sherpa.app.lib.io import read_spectral_file
    from spectra_sherpa.app.services.dag.nodes.data.split_planner import (
        prepare_split_source,
        require_independent_classification_groups,
    )

    ((name, content),) = list(pack.materialized_example_files("prepared-locust-phase-hemolymph"))
    path = tmp_path / name
    path.write_bytes(content)
    dataset = read_spectral_file(path)
    assert "specimen_id" not in dataset.sample_axis.sample_table
    source, _matrix, _target, context, _indices = prepare_split_source(dataset, None)
    require_independent_classification_groups(source, None, context, split_method="stratified")
