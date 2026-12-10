"""Keep bundled publisher metadata through the normal reference import and reopen path."""

from __future__ import annotations

import hashlib
from collections import Counter

import numpy as np
import pytest

from spectra_sherpa.app.lib import local_example_pack as pack
from spectra_sherpa.app.services.experiments import experiment_dir
from spectra_sherpa.io import ingest

ANTON = "prepared-bioprocess-analytes-anton-532"
OLAND = "prepared-dryad-grassland-hyspex-species-manual"


@pytest.mark.asyncio
async def test_anton_publisher_assignments_reopen(auth_client, monkeypatch):
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    response = await auth_client.get("/api/v1/builder/reference-datasets")
    assert response.status_code == 200, response.text
    cards = {card["name"]: card for card in response.json()["builtin"]}
    assert cards[OLAND]["technique"] == "VIS–SWIR reflectance"
    assert cards[OLAND]["source_version"] == "2023-05-17"
    assert cards[OLAND]["publisher_fold_status"] == "unavailable"
    card = cards[ANTON]
    assert card["source_version"] == "84761d16f33c086e7127f5162f5dcc9b72b3ad87"
    assert card["source_partition_column"] == "source_partition"
    assert card["publisher_fold_status"] == "verified"

    (file_info,) = pack.example_files(ANTON)
    filename, source, digest = file_info
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest, "Hydrate the Anton 532 Git LFS fixture"
    (reference,) = [row for row in pack.prepared_examples() if row.id == ANTON]
    publisher = reference.files[0].publisher_folds
    assert publisher is not None
    assert card["publisher_fold_sources"] == [
        {
            "column": "source_fold",
            "bundled_sha256": digest,
            "source_url": publisher.source_url,
            "source_sha256": "796adb3958da7c2c1457aaaa3525545b9b9dbe1b697bb60526df7e14eec59d80",
            "source_license": "MIT",
        }
    ]

    project = await auth_client.post("/api/v1/projects", json={"name": "Anton provenance"})
    assert project.status_code == 201, project.text
    experiment = await auth_client.post(
        "/api/v1/experiments", json={"name": "Anton 532", "project_id": project.json()["id"]}
    )
    assert experiment.status_code == 201, experiment.text
    experiment_id = experiment.json()["id"]
    imported = await auth_client.post(
        f"/api/v1/experiments/{experiment_id}/import-reference",
        json={"datasets": [{"source": "builtin", "name": ANTON}]},
    )
    assert imported.status_code == 201, imported.text
    (member,) = imported.json()["files"]
    assert member["file_path"].endswith("-publisher-folds.csv")
    (reopened,) = ingest(experiment_dir(experiment_id) / member["file_path"]).assets
    (original,) = ingest(source).assets
    assert reopened.dataset.shape == (270, 1601)
    np.testing.assert_array_equal(reopened.dataset.X, original.dataset.X)
    np.testing.assert_array_equal(reopened.dataset.target, original.dataset.target)
    np.testing.assert_array_equal(
        reopened.dataset.get_feature_axis().values, original.dataset.get_feature_axis().values
    )
    table = reopened.dataset.sample_axis.sample_table
    original_table = original.dataset.sample_axis.sample_table
    expected_folds = [publisher.by_sample_id[sample_id] for sample_id in original_table["sample_id"]]
    assert Counter(expected_folds) == {0: 50, 1: 55, 2: 55, 3: 55, 4: 55}
    assert table == {**original_table, "source_fold": expected_folds}
    assert Counter(table["source_partition"]) == {"train": 165, "val": 55, "test": 50}
    assert pack.prepared_example_view(ANTON).sample_axis.sample_table == table

    wrong_ids = dict(publisher.by_sample_id)
    wrong_ids.pop(next(iter(wrong_ids)))
    with pytest.raises(ValueError, match="exact bundled sample IDs"):
        pack._with_publisher_folds(
            filename, source.read_bytes(), publisher.model_copy(update={"by_sample_id": wrong_ids})
        )
