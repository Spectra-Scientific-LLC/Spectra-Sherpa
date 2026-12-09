"""Checksum-verified examples mounted by Workbench or a staging operator."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.core.config import app_config


class ExampleFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]+\.csv$", max_length=150)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReferenceCitation(BaseModel):
    paper_status: str | None = None
    paper_url: str | None = Field(default=None, pattern=r"^https://")
    companion_paper_url: str | None = Field(default=None, pattern=r"^https://")


class PreparedExample(ReferenceCitation):
    model_config = ConfigDict(extra="forbid")

    license_id: str | None = None
    license_url: str | None = Field(default=None, pattern=r"^https://")
    id: str = Field(pattern=r"^prepared-[a-z0-9-]+$", max_length=110)
    label: str = Field(min_length=1, max_length=160)
    technique: str
    provider: str
    attribution: str
    provider_page: str = Field(pattern=r"^https://")
    description: str
    target_type: Literal["categorical", "continuous"] | None = None
    target_fields: list[str] = Field(default_factory=list)
    files: list[ExampleFile] = Field(min_length=1, max_length=24)

    def catalog_card(self) -> dict[str, Any]:
        return {
            "name": self.id,
            "source": "builtin",
            "label": self.label,
            "technique": self.technique,
            "data_role": "X_spectra",
            "data_modality": "spectra",
            "description": self.description,
            "provider": self.provider,
            "attribution": self.attribution,
            "license_id": self.license_id,
            "license_url": self.license_url,
            "paper_status": self.paper_status,
            "paper_url": self.paper_url,
            "companion_paper_url": self.companion_paper_url,
            "provider_page": self.provider_page,
            "target_type": self.target_type,
            "target_fields": self.target_fields,
            "has_embedded_target": bool(self.target_fields),
            "files": [file.name for file in self.files],
            "file_count": len(self.files),
        }


BUNDLED_PACK = Path(__file__).resolve().parents[2] / "data" / "release_reference_datasets"


def _pack_source() -> tuple[Path | None, str | None]:
    """The pack root and, for a pinned staging mount, its expected manifest digest.

    A configured mount overrides the pack bundled with the installed package:
    ``SPECTRA_LOCAL_EXAMPLE_PACK`` for a local Workbench and the digest-pinned
    ``SPECTRA_STAGING_REFERENCE_PACK`` for Demo. Otherwise every profile (local,
    Demo and Pro) serves the bundled pack when the package carries it.
    """
    if app_config.mode == "local" and app_config.site_profile in (None, "local"):
        if location := os.environ.get("SPECTRA_LOCAL_EXAMPLE_PACK"):
            return Path(location).resolve(), None
    elif app_config.site_profile == "demo" and (
        expected := os.environ.get("SPECTRA_STAGING_REFERENCE_MANIFEST_SHA256")
    ):
        if location := os.environ.get("SPECTRA_STAGING_REFERENCE_PACK"):
            return Path(location).resolve(), expected
    return (BUNDLED_PACK, None) if BUNDLED_PACK.is_dir() else (None, None)


def _pack_root() -> Path | None:
    return _pack_source()[0]


def _read_manifest(pack_root: Path, expected: str | None) -> dict[str, Any] | None:
    manifest = pack_root / "examples.json"
    if not manifest.is_file():
        return None
    if manifest.stat().st_size > 512_000:
        raise ValueError("Local example manifest exceeds its size limit")
    manifest_bytes = manifest.read_bytes()
    if expected is not None and hashlib.sha256(manifest_bytes).hexdigest() != expected:
        raise ValueError("Staging reference manifest differs from its recorded SHA-256")
    return json.loads(manifest_bytes)


def expected_reproduction_datasets(*, bundled: bool = False) -> list[dict[str, Any]]:
    pack, expected = (BUNDLED_PACK, None) if bundled else _pack_source()
    if pack is None:
        return []
    manifest = _read_manifest(pack, expected)
    if manifest is None or "expected_results_sha256" not in manifest:
        return []
    path = pack / "expected-results.json"
    if path.resolve().parent != pack or path.stat().st_size > 256_000:
        raise ValueError("Invalid expected reproduction record")
    record = verified_example_bytes(path, manifest["expected_results_sha256"])
    payload = json.loads(record)
    if payload.get("schema") != "spectra-sherpa.expected-reproduction-results/v1":
        raise ValueError("Unsupported expected reproduction result schema")
    return payload["datasets"]


def prepared_examples() -> list[PreparedExample]:
    pack_root, expected = _pack_source()
    payload = _read_manifest(pack_root, expected) if pack_root is not None else None
    if payload is None or pack_root is None:
        return []
    if payload.get("schema") != "spectrasherpa-local-examples/1":
        raise ValueError("Local example manifest has an unsupported schema")
    rows = [PreparedExample.model_validate(row) for row in payload["examples"]]
    if len({row.id for row in rows}) != len(rows):
        raise ValueError("Local example IDs must be unique")
    for row in rows:
        names = {file.name for file in row.files}
        if len(names) != len(row.files):
            raise ValueError(f"Duplicate file names for local example {row.id}")
        if any((pack_root / name).resolve().parent != pack_root or not (pack_root / name).is_file() for name in names):
            raise ValueError(f"File missing or outside the local example pack for {row.id}")
    return rows


def is_prepared_example(name: str | None) -> bool:
    return bool(name and name.startswith("prepared-") and any(row.id == name for row in prepared_examples()))


def example_files(name: str) -> list[tuple[str, Path, str]]:
    pack_root = _pack_root()
    if pack_root is None:
        raise ValueError("Local example pack is unavailable")
    example = next((row for row in prepared_examples() if row.id == name), None)
    if example is None:
        raise ValueError(f"Unknown prepared example: {name}")
    return [(file.name, (pack_root / file.name).resolve(), file.sha256) for file in example.files]


def prepared_example_view(name: str, member: int = 1):
    """Load one exact spectral grid and its retained sample annotations."""
    from tempfile import TemporaryDirectory

    from spectra_sherpa.io import ingest

    files = example_files(name)
    if not 1 <= member <= len(files):
        raise ValueError("Prepared example member is outside the mounted catalog")
    filename, path, digest = files[member - 1]
    with TemporaryDirectory() as directory:
        verified = Path(directory) / filename
        verified.write_bytes(verified_example_bytes(path, digest))
        return ingest(verified).assets[0].dataset


def verified_example_bytes(path: Path, sha256: str) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(96 * 1024**2 + 1)
    if len(data) > 96 * 1024**2:
        raise ValueError(f"Local example {path.name} exceeds its size limit")
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"Local example {path.name} differs from its recorded SHA-256")
    return data


class ExternalReference(ReferenceCitation):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^external-[a-z0-9-]+$", max_length=110)
    label: str = Field(min_length=1, max_length=160)
    technique: str
    provider: str
    provider_page: str = Field(pattern=r"^https://")
    download_url: str | None = Field(default=None, pattern=r"^https://")
    download_page: str | None = Field(default=None, pattern=r"^https://")
    target_type: Literal["categorical", "continuous"] | None = None
    target_fields: list[str] = Field(default_factory=list)

    def catalog_card(self) -> dict[str, Any]:
        card = self.model_dump(exclude={"id"})
        return {"name": self.id, "source": "external", **card}


def local_external_reference_catalog() -> list[dict[str, Any]]:
    """List link-only provider references from the served pack, on every profile."""
    pack_root = _pack_root()
    manifest = pack_root / "external-references.json" if pack_root else None
    if manifest is None or not manifest.is_file():
        return []
    if manifest.stat().st_size > 512_000:
        raise ValueError("Local external reference manifest exceeds its size limit")
    payload = json.loads(manifest.read_bytes())
    if payload.get("schema") != "spectrasherpa-local-external-references/1":
        raise ValueError("Local external reference manifest has an unsupported schema")
    rows = [ExternalReference.model_validate(row) for row in payload["references"]]
    if len({row.id for row in rows}) != len(rows):
        raise ValueError("Local external reference IDs must be unique")
    return [row.catalog_card() for row in rows]
