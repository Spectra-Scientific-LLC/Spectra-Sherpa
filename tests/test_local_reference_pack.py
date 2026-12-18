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


def test_provider_entries_are_link_only_on_every_profile(catalog: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    _write_manifest(manifest, schema, "references", [record])
    # Provider links carry no data, so every profile lists them from the served pack.
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK")
    monkeypatch.setattr(pack, "BUNDLED_PACK", catalog)
    for mode, profile in (("local", None), ("enterprise", "demo"), ("enterprise", "pro")):
        monkeypatch.setattr(pack.app_config, "mode", mode)
        monkeypatch.setattr(pack.app_config, "site_profile", profile)
        assert [card["name"] for card in pack.local_external_reference_catalog()] == [record["id"]]


def test_retired_nasa_transmittance_is_absent_from_registered_catalog() -> None:
    names = {card["name"] for card in registered_reference_catalog()}
    assert "public-ecosis-nasa-fft-transmittance-v1" not in names
    assert "public-corn-m5-moisture-v1" in names


@pytest.mark.parametrize(
    ("mode", "profile"), [("local", None), ("local", "local"), ("enterprise", "demo"), ("enterprise", "pro")]
)
def test_bundled_pack_is_served_on_every_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode, profile
) -> None:
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "a.csv").write_bytes(b"sample_id,1,2\ns1,0.1,0.2\n")
    digest = hashlib.sha256((bundled / "a.csv").read_bytes()).hexdigest()
    example = {
        "id": "prepared-bundled-check",
        "label": "Bundled check",
        "technique": "NIR",
        "provider": "Example provider",
        "attribution": "Example attribution",
        "provider_page": "https://example.org/data",
        "description": "Bundled example",
        "files": [{"name": "a.csv", "sha256": digest}],
    }
    _write_manifest(bundled / "examples.json", "spectrasherpa-local-examples/1", "examples", [example])
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.delenv("SPECTRA_STAGING_REFERENCE_MANIFEST_SHA256", raising=False)
    monkeypatch.setattr(pack, "BUNDLED_PACK", bundled)
    monkeypatch.setattr(pack.app_config, "mode", mode)
    monkeypatch.setattr(pack.app_config, "site_profile", profile)
    assert [row.id for row in pack.prepared_examples()] == ["prepared-bundled-check"]
    assert pack.is_prepared_example("prepared-bundled-check")


def test_pinned_staging_mount_overrides_the_bundled_pack_and_checks_its_digest(
    catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pack, "BUNDLED_PACK", tmp_path / "absent")
    monkeypatch.setattr(pack.app_config, "mode", "enterprise")
    monkeypatch.setattr(pack.app_config, "site_profile", "demo")
    monkeypatch.setenv("SPECTRA_STAGING_REFERENCE_PACK", str(catalog))
    _write_manifest(catalog / "examples.json", "spectrasherpa-local-examples/1", "examples", [])
    monkeypatch.setenv("SPECTRA_STAGING_REFERENCE_MANIFEST_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="differs from its recorded SHA-256"):
        pack.prepared_examples()
    good = hashlib.sha256((catalog / "examples.json").read_bytes()).hexdigest()
    monkeypatch.setenv("SPECTRA_STAGING_REFERENCE_MANIFEST_SHA256", good)
    assert pack.prepared_examples() == []


def test_missing_unrelated_file_does_not_block_a_valid_starter(catalog):
    content = b"sample,1000,1001\n1,0.1,0.2\n"
    (catalog / "valid.csv").write_bytes(content)
    rows = [
        dict(
            id=f"prepared-{key}",
            label=key,
            technique="Raman",
            provider="Example",
            provider_page="https://example.org/data",
            attribution="Example",
            description="Example",
            files=[dict(name=f"{key}.csv", sha256=hashlib.sha256(content).hexdigest())],
        )
        for key in ("missing", "valid")
    ]
    _write_manifest(catalog / "examples.json", "spectrasherpa-local-examples/1", "examples", rows)
    assert [row.id for row in pack.prepared_examples()] == ["prepared-valid"]
    assert list(pack.materialized_example_files("prepared-valid")) == [("valid.csv", content)]
    assert not pack.is_prepared_example("prepared-missing")
    with pytest.raises(ValueError):
        list(pack.materialized_example_files("prepared-missing"))
    (catalog / "valid.csv").write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        list(pack.materialized_example_files("prepared-valid"))


def test_store_path_limit_does_not_break_kaiser(monkeypatch):
    # Simulate a standard WindowsApps install on a host without extended paths.
    prefix = (
        "C:/Program Files/WindowsApps/SpectraScientificLLC.SpectraSherpa_1.7.8.0_x64__j8cmsa4w1nr4y/"
        "app/resources/backend/_internal/spectra_sherpa/data/release_reference_datasets/"
    )
    manifest = json.loads((pack.BUNDLED_PACK / "examples.json").read_bytes())
    names = [file["name"] for row in manifest["examples"] for file in row["files"]]
    assert all(len(prefix + name) < 260 for name in names)
    original = Path.is_file

    def unavailable(path):
        if path.name.startswith("prepared-ecosis-"):
            raise OSError("path unavailable")
        return original(path)

    monkeypatch.setattr(Path, "is_file", unavailable)
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(pack.app_config, "mode", "local")
    monkeypatch.setattr(pack.app_config, "site_profile", "local")
    assert pack.is_prepared_example("prepared-bioprocess-analytes-kaiser")
    assert not any(row.id.startswith("prepared-ecosis-") for row in pack.prepared_examples())
