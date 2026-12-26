"""Checksum-verified examples mounted by Workbench or a staging operator."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.core.config import app_config
from spectra_sherpa.app.lib.portable_csv import PUBLISHER_FOLD_SOURCE_EXTRA_KEY, PublisherFoldSource


class PublisherFolds(BaseModel):
    """Fold labels recovered from one exact publisher file for a bundled member."""

    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(pattern=r"^https://", max_length=500)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_license: str = Field(min_length=1, max_length=80)
    source_license_url: str = Field(pattern=r"^https://", max_length=500)
    by_sample_id: dict[str, Annotated[int, Field(strict=True, ge=0)]] = Field(min_length=2, max_length=5000)


class ExampleFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]+\.csv$", max_length=150)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    publisher_folds: PublisherFolds | None = None

    def fold_source(self) -> PublisherFoldSource | None:
        if self.publisher_folds is None:
            return None
        return PublisherFoldSource(
            column="source_fold",
            bundled_sha256=self.sha256,
            **self.publisher_folds.model_dump(exclude={"by_sample_id"}),
        )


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
    source_version: str | None = Field(default=None, min_length=1, max_length=120)
    source_partition_column: Literal["source_partition"] | None = None
    publisher_fold_status: Literal["verified", "unavailable", "unverified"] = "unverified"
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
            "source_version": self.source_version,
            "source_partition_column": self.source_partition_column,
            "publisher_fold_status": self.publisher_fold_status,
            "publisher_fold_sources": [
                source.model_dump() for file in self.files if (source := file.fold_source()) is not None
            ],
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
    available = []
    for row in rows:
        names = {file.name for file in row.files}
        if len(names) != len(row.files):
            raise ValueError(f"Duplicate file names for local example {row.id}")
        any_folds = any(file.publisher_folds is not None for file in row.files)
        if any_folds != (row.publisher_fold_status == "verified"):
            raise ValueError(f"Publisher fold status and assignments disagree for {row.id}")
        # A missing or inaccessible member disables its whole dataset, not
        # every starter. Manifest errors and checksum failures remain fatal.
        try:
            paths = [pack_root / name for name in names]
            if any(path.resolve().parent != pack_root for path in paths):
                raise ValueError(f"File outside the local example pack for {row.id}")
            ready = all(path.is_file() for path in paths)
        except OSError:
            ready = False
        if ready:
            available.append(row)
        else:
            logging.getLogger(__name__).warning("Unavailable bundled dataset: %s", row.id)
    return available


def is_prepared_example(name: str | None) -> bool:
    return bool(name and name.startswith("prepared-") and any(row.id == name for row in prepared_examples()))


def _prepared_example(name: str) -> tuple[Path, PreparedExample]:
    pack_root = _pack_root()
    if pack_root is None:
        raise ValueError("Local example pack is unavailable")
    example = next((row for row in prepared_examples() if row.id == name), None)
    if example is None:
        raise ValueError(f"Unknown prepared example: {name}")
    return pack_root, example


def example_files(name: str) -> list[tuple[str, Path, str]]:
    pack_root, example = _prepared_example(name)
    return [(file.name, (pack_root / file.name).resolve(), file.sha256) for file in example.files]


def _with_publisher_folds(filename: str, content: bytes, file: ExampleFile) -> bytes:
    from tempfile import TemporaryDirectory

    from spectra_sherpa.app.lib.export_artifact import build_export_artifact
    from spectra_sherpa.io import ingest

    with TemporaryDirectory() as directory:
        verified = Path(directory) / filename
        verified.write_bytes(content)
        (asset,) = ingest(verified).assets

    dataset = asset.dataset
    axis = dataset.sample_axis
    table = axis.sample_table if axis is not None else None
    if table is None or "sample_id" not in table or "source_fold" in table:
        raise ValueError("Publisher folds require a sample ID column and an unused source_fold column")
    folds = file.publisher_folds
    fold_source = file.fold_source()
    assert folds is not None and fold_source is not None
    sample_ids = table["sample_id"]
    if (
        any(not isinstance(sample_id, str) for sample_id in sample_ids)
        or len(set(sample_ids)) != dataset.n_samples
        or set(sample_ids) != folds.by_sample_id.keys()
    ):
        raise ValueError("Publisher folds do not match the exact bundled sample IDs")
    table["source_fold"] = [folds.by_sample_id[sample_id] for sample_id in sample_ids]
    dataset.sample_axis = axis.model_copy(update={"sample_table": table})
    dataset.set_extra(PUBLISHER_FOLD_SOURCE_EXTRA_KEY, fold_source.model_dump())
    # The pinned five-fold benchmark uses the full publisher acquisition.
    # Only the original fixed validation partition may change its role here. This
    # happens on fresh materialization, before any project or user exclusions.
    from .anton_publisher_replay import _publisher_record, verified_responses

    if fold_source.model_dump() == _publisher_record()["source"]:
        verified_responses(dataset)
        if list(axis.include_mask) != [role != "val" for role in table["source_partition"]]:
            raise ValueError("Publisher cohort does not match the original source partition")
        dataset.sample_axis = dataset.sample_axis.model_copy(update={"include_mask": None})
    exported = build_export_artifact(dataset, filename=filename, format="portable_csv")
    return exported["content"].encode("utf-8")


SPECIMEN_IDENTITY_MANIFEST = (
    Path(__file__).resolve().parents[2] / "data" / "release_reference_datasets" / "specimen_identity.json"
)


@lru_cache(maxsize=1)
def _specimen_identity_manifest() -> dict[str, Any]:
    document = json.loads(SPECIMEN_IDENTITY_MANIFEST.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1 or document.get("column") != "specimen_id":
        raise ValueError("Unsupported specimen identity manifest")
    return document["datasets"]


def curated_specimen_columns(file_sha256s: list[str] | tuple[str, ...]) -> tuple[str, ...] | None:
    """Curated specimen columns for exactly these bundled files, or None.

    Every file must belong to the same curated dataset entry with established
    columns. Unlisted, unestablished or mixed files have no curated identity.
    This is a lookup only: imports are never rewritten, so local workflows see
    the bundled bytes unchanged.
    """
    if not file_sha256s:
        return None
    matches = {
        example_id
        for example_id, entry in _specimen_identity_manifest().items()
        if isinstance(entry, dict) and set(file_sha256s) <= set(entry.get("file_sha256", ()))
    }
    if len(matches) != 1:
        return None
    columns = _specimen_identity_manifest()[matches.pop()].get("columns")
    return tuple(columns) if isinstance(columns, list) and columns else None


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and value != value:  # NaN
        return True
    try:
        import numpy as np

        if isinstance(value, np.floating) and np.isnan(value):
            return True
    except ImportError:  # pragma: no cover - numpy is a runtime dependency
        pass
    return not str(value).strip()


def _identity_part(value: object) -> str:
    # 1 and 1.0 name the same specimen whichever way a member was parsed.
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    try:
        import numpy as np

        if isinstance(value, np.floating) and float(value).is_integer():
            return str(int(value))
        if isinstance(value, np.integer):
            return str(int(value))
    except ImportError:  # pragma: no cover
        pass
    return str(value).strip()


def curated_specimen_ids(table: dict[str, Any], columns: tuple[str, ...], n_rows: int) -> list[str]:
    """Join the curated columns of every row into one specimen identity."""
    if any(column not in table or len(table[column]) != n_rows for column in columns):
        raise ValueError("Curated specimen columns are missing from this source")
    identities = []
    for row in range(n_rows):
        values = [table[column][row] for column in columns]
        if any(_is_missing(value) for value in values):
            raise ValueError("Curated specimen identity is incomplete for this source")
        identities.append("|".join(_identity_part(value) for value in values))
    return identities


def materialized_example_files(name: str, *, member: int | None = None) -> Iterator[tuple[str, bytes]]:
    """Read the verified members and preserve declared publisher annotations."""
    pack_root, example = _prepared_example(name)
    files = example.files
    if member is not None:
        if not 1 <= member <= len(files):
            raise ValueError("Prepared example member is outside the mounted catalog")
        files = files[member - 1 : member]
    for file in files:
        content = verified_example_bytes(pack_root / file.name, file.sha256)
        filename = file.name
        if file.publisher_folds is not None:
            filename = filename.removesuffix(".csv") + "-publisher-folds.csv"
            content = _with_publisher_folds(filename, content, file)
        yield filename, content


def prepared_example_view(name: str, member: int = 1):
    """Load one exact spectral grid and its retained sample annotations."""
    from tempfile import TemporaryDirectory

    from spectra_sherpa.io import ingest

    ((filename, content),) = materialized_example_files(name, member=member)
    with TemporaryDirectory() as directory:
        verified = Path(directory) / filename
        verified.write_bytes(content)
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
