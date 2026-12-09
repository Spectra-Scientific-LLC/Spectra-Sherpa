"""Exercise optional Workbench pack metadata without the release datasets."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from spectra_sherpa.app.lib import local_example_pack as pack
from spectra_sherpa.app.lib.reference_artifacts import registered_reference_catalog


@pytest.fixture
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(pack.app_config, "mode", "local")
    monkeypatch.setattr(pack.app_config, "site_profile", "local")
    monkeypatch.setenv("SPECTRA_LOCAL_EXAMPLE_PACK", str(tmp_path))
    return tmp_path


def _write_manifest(path: Path, schema: str, key: str, records: list[dict]) -> None:
    path.write_text(json.dumps({"schema": schema, key: records}), encoding="utf-8")


def test_prepared_pack_preserves_file_identity_and_exposes_citation(catalog: Path) -> None:
    filename = "synthetic-grid.csv"
    content = b"sample,1000,1001\n1,0.1,0.2\n"
    (catalog / filename).write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    _write_manifest(
        catalog / "examples.json",
        "spectrasherpa-local-examples/1",
        "examples",
        [
            {
                "id": "prepared-synthetic-grid",
                "label": "Synthetic grid",
                "technique": "Raman",
                "provider": "Example provider",
                "provider_page": "https://example.org/data",
                "attribution": "Example provider",
                "description": "Synthetic grid used for catalog validation.",
                "license_id": "CC0-1.0",
                "license_url": "https://example.org/license",
                "paper_status": "Method or companion paper only",
                "paper_url": "https://example.org/article",
                "files": [{"name": filename, "sha256": digest}],
            }
        ],
    )
    (example,) = pack.prepared_examples()
    assert example.catalog_card()["paper_status"] == "Method or companion paper only"
    assert example.catalog_card()["license_id"] == "CC0-1.0"
    assert pack.example_files(example.id) == [(filename, catalog / filename, digest)]
    assert pack.verified_example_bytes(catalog / filename, digest) == content


def test_provider_entries_are_link_only_and_local(catalog: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    record = {
        "id": "external-synthetic-grid",
        "label": "Synthetic grid",
        "technique": "NIR",
        "provider": "Example provider",
        "provider_page": "https://example.org/data",
        "download_page": "https://example.org/files",
        "paper_status": "Verified",
        "paper_url": "https://example.org/paper",
    }
    manifest = catalog / "external-references.json"
    schema = "spectrasherpa-local-external-references/1"
    _write_manifest(manifest, schema, "references", [record])
    (card,) = pack.local_external_reference_catalog()
    assert card["source"] == "external"
    assert card["download_page"] == record["download_page"]
    assert card["paper_url"] == record["paper_url"]
    assert "files" not in card and not pack.is_prepared_example(card["name"])

    _write_manifest(manifest, schema, "references", [{**record, "download_page": "http://example.org/files"}])
    with pytest.raises(ValidationError, match="download_page"):
        pack.local_external_reference_catalog()
    monkeypatch.setattr(pack.app_config, "site_profile", "demo")
    assert pack.local_external_reference_catalog() == []


def test_retired_nasa_transmittance_is_absent_from_registered_catalog() -> None:
    names = {card["name"] for card in registered_reference_catalog()}
    assert "public-ecosis-nasa-fft-transmittance-v1" not in names
    assert "public-corn-m5-moisture-v1" in names
