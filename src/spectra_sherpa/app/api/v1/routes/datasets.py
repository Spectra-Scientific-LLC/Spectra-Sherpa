from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal, Mapping

import httpx
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.api.deps import demo_guard, get_current_user, get_session, require_project
from spectra_sherpa.app.contracts.project_access import uses_managed_project_access
from spectra_sherpa.app.contracts.scientific_access import require_scientific_access
from spectra_sherpa.app.core.config import app_config, settings
from spectra_sherpa.app.core.security import check_egress_permission, check_export_allowed
from spectra_sherpa.app.db.session import async_session
from spectra_sherpa.app.lib.collection_assembly import (
    MAX_COLLECTION_MEMBERS,
    MAX_COLLECTION_SOURCE_BYTES,
    canonical_collection_file_name,
    lossless_sample_table_scalar,
)
from spectra_sherpa.app.lib.collection_definition import (
    scientific_collection_identity_from_digest,
    scientific_dataset_projection,
    scientific_dataset_projection_sha256,
)
from spectra_sherpa.app.lib.registered_reference_storage import (
    RegisteredReferenceStorageError,
    read_registered_reference_sidecar,
)
from spectra_sherpa.app.lib.sherpa_dataset import axis_to_wire
from spectra_sherpa.app.lib.target_summary import target_summary
from spectra_sherpa.app.models.api_key import APIKey
from spectra_sherpa.app.models.background_job import BackgroundJob
from spectra_sherpa.app.models.data_egress import EgressDestination
from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.experiment_file import ExperimentFile
from spectra_sherpa.app.models.nist_library import NistLibrary
from spectra_sherpa.app.models.user import User
from spectra_sherpa.app.schemas.synthesis import SynthesisSpectrumResponse
from spectra_sherpa.app.services import synthesis as synthesis_service
from spectra_sherpa.app.services.audit import audit_excluded
from spectra_sherpa.app.services.dataset_registry import dataset_registry
from spectra_sherpa.app.services.encryption import decrypt_value
from spectra_sherpa.app.services.experiments import add_experiment_file, experiment_dir
from spectra_sherpa.app.services.file_storage import FileValidationError, sanitize_filename
from spectra_sherpa.app.services.job_manager import job_manager
from spectra_sherpa.app.services.prepared_data import (
    PreparedDataOverrides,
    apply_dataset_prepared_data_overrides,
    load_prepared_data_overrides,
    save_prepared_data_overrides,
    sidecar_path,
)
from spectra_sherpa.app.services.synthesis import SynthesisError


def _resolve_handle_or_raise(dataset_id: str, current_user: User):
    """Resolve a dataset handle with ownership checks."""
    user_id = current_user.id if current_user is not None else None
    try:
        return dataset_registry.get(dataset_id, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Dataset is not accessible for this user") from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Dataset handle not found: {dataset_id}") from exc


class ExperimentDataset(BaseModel):
    id: int
    name: str
    description: str | None
    project_id: int | None = None
    stages: dict[str, list[dict]]
    target_names: list[str] | None = None
    target_types: dict[str, str] | None = None
    target_mode: str | None = None
    selected_target: str | None = None
    target_complete_rows: int | None = None
    target_any_rows: int | None = None
    target_row_count: int | None = None


class LibraryDataset(BaseModel):
    id: int
    compound_name: str
    cas_number: str
    resolution: str | None
    file_path: str


class AvailableDatasetsResponse(BaseModel):
    experiments: list[ExperimentDataset]
    library: list[LibraryDataset]
    builder: list[dict]


class LibraryComponentSpec(BaseModel):
    component_id: str
    resolution_cm1: float | None = None
    wavenumber_min: float | None = None
    wavenumber_max: float | None = None
    temperature_k: float | None = None
    pressure_atm: float | None = None


class LoadedLibrarySpectrum(BaseModel):
    component_id: str
    name: str
    source: str
    wavenumber: list[float] = Field(min_length=2, max_length=50_000)
    intensity: list[float] = Field(min_length=2, max_length=50_000)
    y_quantity: str | None = None
    y_units: str | None = None
    resolution_cm1: float | None = None
    apodization: str | None = None


class LibraryImportRequest(BaseModel):
    experiment_id: int
    source: Literal["nist", "nist_quant_ir", "hitran", "hitran_xsec"] = "nist"
    library_ids: list[int] = []
    component_ids: list[str] = []
    component_specs: list[LibraryComponentSpec] = Field(default_factory=list)
    spectra: list[LoadedLibrarySpectrum] = Field(default_factory=list)
    range_mode: Literal["common", "widest"] = "widest"
    resolution_cm1: float | None = None
    apodization: str | None = None
    wavenumber_min: float | None = None
    wavenumber_max: float | None = None
    temperature_k: float = 293.0
    pressure_atm: float = 1.0


class LibraryImportResponse(BaseModel):
    imported: int
    files: list[int]
    job_id: int | None = None
    queued: bool = False
    message: str | None = None
    failures: list[str] = Field(default_factory=list)


router = APIRouter(prefix="/datasets")
_HITRAN_LIBRARY_SOURCES = {"hitran", "hitran_xsec"}
_COLLECTION_SAMPLE_TABLE_SCHEMA = "spectrasherpa-collection-sample-table/1"
_SOURCE_COLLECTION_SCHEMA = "spectrasherpa-source-collection/1"
_COLLECTION_SAMPLE_TABLE_MAX_ROWS = 10_000
_COLLECTION_SAMPLE_TABLE_MAX_COLUMNS = 64
_COLLECTION_SAMPLE_TABLE_MAX_CELL_CHARS = 4_096
_COLLECTION_SAMPLE_TABLE_MAX_JSON_BYTES = 4 * 1024 * 1024
_DATASET_AXIS_INVENTORY_SCHEMA = "spectrasherpa-dataset-axis-inventory/1"
_DATASET_AXIS_INVENTORY_MAX_VALUES = 200_000
_DATASET_AXIS_INVENTORY_MAX_JSON_BYTES = 4 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_COLLECTION_BASE_KEYS = frozenset({"schema_version", "file_count", "files", "manifest_digest"})
_SOURCE_COLLECTION_SCIENTIFIC_V1_KEYS = frozenset(
    {
        "scientific_collection_schema_version",
        "source_manifest_sha256",
        "collection_definition_sha256",
        "scientific_collection_sha256",
    }
)
_SOURCE_COLLECTION_SCIENTIFIC_V2_KEYS = _SOURCE_COLLECTION_SCIENTIFIC_V1_KEYS | frozenset(
    {"scientific_dataset_projection_sha256"}
)


def _canonical_json_sha256(value: object) -> str:
    """Hash bounded canonical JSON without first materializing aggregate bytes."""

    digest = hashlib.sha256()
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    for chunk in encoder.iterencode(value):
        digest.update(chunk.encode("utf-8"))
    return digest.hexdigest()


def _json_scalar_size(value: str | int | float | bool | None) -> int:
    """Return the exact UTF-8 JSON size of one already-qualified scalar."""

    if isinstance(value, str):
        return len(json.encoder.encode_basestring(value).encode("utf-8"))
    if value is None:
        return 4
    if isinstance(value, bool):
        return 4 if value else 5
    return len(str(value).encode("ascii"))


def _sample_table_scalar(value: object) -> str | int | float | bool | None:
    """Project one typed table cell without collapsing scientific identity."""

    return lossless_sample_table_scalar(value, max_text_chars=_COLLECTION_SAMPLE_TABLE_MAX_CELL_CHARS)


def _complete_dataset_axis_inventory(dataset: Any) -> dict[str, object]:
    """Project every mode/set through one pre-allocation-bounded authority."""

    axes = [(0, dataset.sample_axis), *sorted(dataset.inner_axes.items()), (dataset.ndim - 1, dataset.feature_axis)]
    if len(axes) > 16 or len({dimension for dimension, _axis in axes}) != len(axes):
        raise ValueError("dataset axis inventory has an invalid dimension census")
    budget = {"values": 0, "estimated_bytes": 2_048}

    def account(value: object) -> None:
        if isinstance(value, np.ndarray):
            count = int(value.size)
            budget["values"] += count
            budget["estimated_bytes"] += 32 * count
        elif isinstance(value, Mapping):
            for key, nested in value.items():
                if not isinstance(key, str):
                    raise ValueError("dataset axis inventory contains a non-text field")
                budget["estimated_bytes"] += 2 * len(key.encode("utf-8")) + 8
                account(nested)
        elif isinstance(value, (list, tuple)):
            budget["estimated_bytes"] += 2 * len(value)
            for nested in value:
                account(nested)
        elif isinstance(value, str):
            budget["estimated_bytes"] += 2 * len(value.encode("utf-8")) + 4
        elif value is not None:
            budget["values"] += 1
            budget["estimated_bytes"] += 32
        if budget["values"] > _DATASET_AXIS_INVENTORY_MAX_VALUES:
            raise ValueError("dataset axis inventory exceeds the 200,000-value retrieval limit")
        if budget["estimated_bytes"] > _DATASET_AXIS_INVENTORY_MAX_JSON_BYTES:
            raise ValueError("dataset axis inventory exceeds the 4 MiB retrieval limit")

    for _dimension, axis in axes:
        if axis is None:
            continue
        account(axis.model_dump(mode="python", exclude={"sample_table"}))
    records = [
        {"dimension": dimension, "axis": axis_to_wire(axis, include_sample_table=False)}
        for dimension, axis in axes
        if axis is not None
    ]
    payload: dict[str, object] = {
        "schema_version": _DATASET_AXIS_INVENTORY_SCHEMA,
        "dataset_id": dataset.dataset_id,
        "scientific_projection_schema": dataset.manifest.scientific_projection_schema,
        "scientific_digest": dataset.scientific_digest,
        "shape": list(dataset.shape),
        "axes": records,
    }
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(encoded) > _DATASET_AXIS_INVENTORY_MAX_JSON_BYTES:
        raise ValueError("dataset axis inventory exceeds the 4 MiB retrieval limit")
    return payload


def _validated_collection_source_identity(source: object, dataset: object) -> tuple[int, str, dict[str, object]]:
    """Validate and recompute the closed source and optional scientific identity."""

    if not isinstance(source, dict):
        raise ValueError("dataset is not an exact project collection")
    source_keys = frozenset(source)
    if source_keys not in {
        _SOURCE_COLLECTION_BASE_KEYS,
        _SOURCE_COLLECTION_BASE_KEYS | _SOURCE_COLLECTION_SCIENTIFIC_V1_KEYS,
        _SOURCE_COLLECTION_BASE_KEYS | _SOURCE_COLLECTION_SCIENTIFIC_V2_KEYS,
    }:
        raise ValueError("dataset has a malformed source-collection identity")
    if source.get("schema_version") != _SOURCE_COLLECTION_SCHEMA:
        raise ValueError("dataset has an unsupported source-collection identity")
    file_count = source.get("file_count")
    files = source.get("files")
    manifest_digest = source.get("manifest_digest")
    if (
        not isinstance(file_count, int)
        or isinstance(file_count, bool)
        or file_count < 1
        or file_count > MAX_COLLECTION_MEMBERS
        or not isinstance(files, list)
        or len(files) != file_count
        or not isinstance(manifest_digest, str)
        or _SHA256_RE.fullmatch(manifest_digest) is None
    ):
        raise ValueError("dataset has a malformed source-collection identity")
    seen_file_names: set[str] = set()
    source_bytes = 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {
            "file_name",
            "size_bytes",
            "sha256",
            "prepared_data_sha256",
        }:
            raise ValueError("dataset has a malformed source-collection member")
        if (
            not isinstance(item["file_name"], str)
            or not item["file_name"]
            or not isinstance(item["size_bytes"], int)
            or isinstance(item["size_bytes"], bool)
            or item["size_bytes"] < 0
            or not isinstance(item["sha256"], str)
            or _SHA256_RE.fullmatch(item["sha256"]) is None
            or not isinstance(item["prepared_data_sha256"], str)
            or _SHA256_RE.fullmatch(item["prepared_data_sha256"]) is None
        ):
            raise ValueError("dataset has a malformed source-collection member")
        try:
            canonical_name = canonical_collection_file_name(item["file_name"])
        except ValueError as exc:
            raise ValueError("dataset has a malformed source-collection member") from exc
        folded_name = canonical_name.casefold()
        if folded_name in seen_file_names:
            raise ValueError("dataset has a malformed source-collection member")
        seen_file_names.add(folded_name)
        source_bytes += item["size_bytes"]
        if source_bytes > MAX_COLLECTION_SOURCE_BYTES:
            raise ValueError("dataset source collection exceeds the 512 MiB source limit")

    identity = {"schema_version": _SOURCE_COLLECTION_SCHEMA, "files": files}
    if _canonical_json_sha256(identity) != manifest_digest:
        raise ValueError("dataset source-collection digest does not match its members")
    scientific_identity: dict[str, object] = {}
    if _SOURCE_COLLECTION_SCIENTIFIC_V1_KEYS.issubset(source_keys):
        projection_digest = (
            scientific_dataset_projection_sha256(scientific_dataset_projection(dataset))
            if source.get("collection_definition_sha256") is not None
            else None
        )
        try:
            scientific_identity = scientific_collection_identity_from_digest(
                source,
                source.get("collection_definition_sha256"),
                projection_digest,
            )
        except ValueError as exc:
            raise ValueError("dataset has a malformed scientific-collection identity") from exc
        if any(source.get(key) != value for key, value in scientific_identity.items()):
            raise ValueError("dataset scientific-collection identity does not match its source manifest")
    return file_count, manifest_digest, scientific_identity


def _complete_collection_sample_table(dataset) -> dict[str, object]:
    """Return one closed, complete, size-bounded collection table projection."""

    source = dataset.meta.get("source_collection") if isinstance(dataset.meta, dict) else None
    file_count, manifest_digest, scientific_identity = _validated_collection_source_identity(source, dataset)

    axis = dataset.sample_axis
    if axis is None or axis.labels is None:
        raise ValueError("project collection has no complete typed sample identity")
    row_count = int(dataset.n_samples)
    if row_count > _COLLECTION_SAMPLE_TABLE_MAX_ROWS:
        raise ValueError(f"collection sample table exceeds the {_COLLECTION_SAMPLE_TABLE_MAX_ROWS}-row retrieval limit")
    if len(axis.labels) != row_count:
        raise ValueError("collection sample labels do not match its retained rows")
    labels = list(axis.labels)
    if (
        any(
            not isinstance(label, str) or not label or len(label) > _COLLECTION_SAMPLE_TABLE_MAX_CELL_CHARS
            for label in labels
        )
        or len(set(labels)) != row_count
    ):
        raise ValueError("collection sample labels must be unique non-empty strings")
    from spectra_sherpa.app.services.recorded_columns import recorded_columns

    retained_table = {**recorded_columns(dataset), **(axis.sample_table or {})}
    # The typed sample-axis labels are already the row-identity authority.  A
    # generic native collection need not duplicate those labels in a
    # scientific sample table merely so the Workbench can display them.
    # Project a synthetic sample_id column at this bounded API boundary while
    # leaving the retained dataset—and therefore its scientific digest—exact.
    table = {
        "sample_id": retained_table.get("sample_id", labels),
        **{key: values for key, values in retained_table.items() if key != "sample_id"},
    }
    # Native responses (e.g. synthetic concentrations) are already typed and
    # row-aligned on the retained dataset. Expose them in this read-only view,
    # not by modifying SampleAxis or the scientific digest used by saved grants.
    column_units: dict[str, str] = {}
    response_columns: set[str] = set()
    response_warnings: list[str] = []
    context = dataset.target_context
    if dataset.target is not None and context.target_type == "continuous":
        target = np.asarray(dataset.target)
        if target.ndim == 1:
            target = target[:, None]
        names = list(context.target_names or ([context.target_name] if context.target_name else []))
        if (
            target.ndim != 2
            or target.shape != (row_count, len(names))
            or not names
            or any(not isinstance(name, str) or not name or name == "sample_id" for name in names)
            or len(set(names)) != len(names)
        ):
            response_warnings.append("Native responses unavailable: rows and declared column names do not match.")
            names = []
        if len(set(table).union(names)) > _COLLECTION_SAMPLE_TABLE_MAX_COLUMNS:
            response_warnings.append(
                "Native responses unavailable: adding them would exceed the "
                f"{_COLLECTION_SAMPLE_TABLE_MAX_COLUMNS}-column inspection limit."
            )
            names = []
        for index, name in enumerate(names):
            values = target[:, index]
            if values.dtype.kind in "USO" and name in table and name not in (axis.sample_table or {}):
                # Mixed properties were stacked for legacy response transport.
                # The original typed column is already present above.
                continue
            if values.dtype.kind not in "fiu" or np.isinf(values).any():
                response_warnings.append(f"Native response {name!r} unavailable: invalid numeric values.")
                continue
            if name in table and not _response_annotation_matches(table[name], values):
                # A native target is optional inspection enrichment, not a
                # license to overwrite conflicting source annotations or hide
                # every other valid column in the original table.
                response_warnings.append(f"Native response {name!r} unavailable: sample-table values disagree.")
                continue
            # Keep a view until the bounded projection loop; do not materialize
            # all response cells before checking the aggregate response budget.
            table[name] = values
            response_columns.add(name)
            # With selected authority, target_units describes only that
            # response. Without it, the native matrix retains a shared unit.
            if context.target_units and (
                context.selected_authority is None or context.selected_authority.column == name
            ):
                column_units[name] = context.target_units
    columns = list(table)
    if len(columns) > _COLLECTION_SAMPLE_TABLE_MAX_COLUMNS:
        raise ValueError(f"collection sample table must contain 1-{_COLLECTION_SAMPLE_TABLE_MAX_COLUMNS} columns")

    # This running charge is checked before appending each projected cell, so
    # received tables cannot construct an oversized aggregate and only then
    # discover the 4 MiB response ceiling. The fixed reserve covers the closed
    # envelope, punctuation, counts, and source-collection projection.
    projected_json_bytes = 2_048
    for column in columns:
        if not isinstance(column, str) or not column or len(column) > 128:
            raise ValueError("collection sample table contains an invalid column identity")
        projected_json_bytes += 2 * _json_scalar_size(column) + 4
    for label in labels:
        projected_json_bytes += _json_scalar_size(label) + 1
        if projected_json_bytes > _COLLECTION_SAMPLE_TABLE_MAX_JSON_BYTES:
            raise ValueError("collection sample table exceeds the 4 MiB retrieval limit")

    projected: dict[str, list[str | int | float | bool | None]] = {}

    def response_cell(value):
        # Missing native responses are valid; infinity is still refused.
        if isinstance(value, (float, np.floating)) and np.isnan(value):
            return None
        return _sample_table_scalar(value)

    for column in columns:
        values = table[column]
        if len(values) != row_count:
            raise ValueError(f"collection sample-table column {column!r} does not match its retained rows")
        projected_values: list[str | int | float | bool | None] = []
        for index, value in enumerate(values):
            scalar = response_cell(value) if column in response_columns else _sample_table_scalar(value)
            if column == "sample_id" and (not isinstance(scalar, str) or scalar != labels[index]):
                raise ValueError(f"collection sample identity at row {index + 1} does not match its label")
            # Grouping columns are optional for a generic scientific
            # collection.  When present they must still be complete: an
            # apparently grouped table with missing group identities is more
            # dangerous than an explicitly ungrouped table.
            if column in {"specimen_id", "block"} and (scalar is None or scalar == ""):
                raise ValueError(f"collection grouping column {column!r} contains an empty identity")
            projected_json_bytes += _json_scalar_size(scalar) + 1
            if projected_json_bytes > _COLLECTION_SAMPLE_TABLE_MAX_JSON_BYTES:
                raise ValueError("collection sample table exceeds the 4 MiB retrieval limit")
            projected_values.append(scalar)
        projected[column] = projected_values

    payload: dict[str, object] = {
        "schema_version": _COLLECTION_SAMPLE_TABLE_SCHEMA,
        "complete": True,
        "row_count": row_count,
        "columns": columns,
        "labels": labels,
        "sample_table": projected,
        "source_collection": {
            "schema_version": _SOURCE_COLLECTION_SCHEMA,
            "file_count": file_count,
            "manifest_digest": manifest_digest,
            **scientific_identity,
        },
    }
    if column_units:
        payload["column_units"] = column_units
    if response_warnings:
        payload["response_projection_warnings"] = response_warnings
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > _COLLECTION_SAMPLE_TABLE_MAX_JSON_BYTES:
        raise ValueError("collection sample table exceeds the 4 MiB retrieval limit")
    return payload


def _response_annotation_matches(annotation, target: np.ndarray) -> bool:
    """Compare numeric encodings at the retained target's precision, not a tolerance.

    In particular CSV 0.1 and a float32 0.1 describe the same stored value.
    Do not coerce arbitrary text, booleans, infinities or fractional integers.
    Missing native responses may match null/NaN annotations.
    """
    if not isinstance(annotation, (list, tuple, np.ndarray)) or len(annotation) != len(target):
        return False
    for original, retained in zip(annotation, target):
        if original is None:
            if target.dtype.kind != "f" or not np.isnan(retained):
                return False
            continue
        if isinstance(original, (bool, np.bool_)):
            return False
        try:
            numeric = float(original)
            if np.isnan(numeric) and target.dtype.kind == "f" and np.isnan(retained):
                continue
            if not np.isfinite(numeric):
                return False
            if target.dtype.kind in "iu" and (not numeric.is_integer() or numeric != int(retained)):
                return False
            with np.errstate(over="ignore", invalid="ignore"):
                represented = np.asarray(original, dtype=target.dtype).item()
            if represented != retained:
                return False
        except (ValueError, TypeError, OverflowError):
            return False
    return True


MAX_NIST_LIBRARY_IMPORT_COUNT = 500


def _unique_destination_path(destination_dir: Path, filename: str) -> Path:
    destination = (destination_dir / filename).resolve()
    if not destination.is_relative_to(destination_dir.resolve()):
        raise FileValidationError("Invalid destination path")
    if not destination.exists():
        return destination

    stem = destination.stem
    suffix = destination.suffix
    for index in range(1, 1000):
        candidate = (destination_dir / f"{stem}_{index}{suffix}").resolve()
        if not candidate.is_relative_to(destination_dir.resolve()):
            raise FileValidationError("Invalid destination path")
        if not candidate.exists():
            return candidate
    raise FileValidationError(f"Could not create a unique filename for {filename}")


def _library_source_path(relative_path: str) -> Path:
    source = (settings.data_dir / relative_path).resolve()
    library_root = (settings.data_dir / "nist_library").resolve()
    if not source.is_relative_to(library_root):
        raise HTTPException(status_code=400, detail="Library path is outside the NIST library")
    if not source.exists() or not source.is_file():
        raise HTTPException(status_code=404, detail="Library file is missing from storage")
    return source


async def _stored_api_key(session: AsyncSession, current_user: User, service_name: str) -> str | None:
    return await _stored_api_key_for_user(session, current_user.id, service_name)


async def _stored_api_key_for_user(session: AsyncSession, user_id: int, service_name: str) -> str | None:
    record = (
        await session.execute(
            select(APIKey).where(APIKey.user_id == user_id, APIKey.service_name == service_name).limit(1)
        )
    ).scalar_one_or_none()
    if record is None:
        return None
    return decrypt_value(record.key_encrypted)


async def _check_library_egress(
    current_user: User,
    permission: str,
    destination: str,
    session: AsyncSession,
) -> bool:
    return await check_egress_permission(
        current_user,
        permission,
        destination=destination,
        session=session,
        skip_global_check=app_config.mode == "local",
    )


class _LibrarySpectrum(BaseModel):
    component_id: str
    name: str
    source: str
    x: list[float]
    y: list[float]
    x_title: str | None = None
    x_units: str | None = None
    y_title: str | None = None
    y_units: str | None = None
    metadata: dict[str, str | int | float | None] = Field(default_factory=dict)


def _axis_title_from_units(units: str | None, *, fallback: str | None = None) -> str | None:
    text = (units or "").lower()
    if "nm" in text or "micrometer" in text or "um" in text or "µm" in text:
        return "Wavelength"
    if "cm-1" in text or "cm^-1" in text or "cm⁻¹" in text or "1/cm" in text:
        return "Wavenumber"
    return fallback


def _load_nist_library_spectrum(entry: NistLibrary) -> _LibrarySpectrum:
    from spectra_sherpa.io import ingest

    source = _library_source_path(entry.file_path)
    result = ingest(source)
    if len(result.assets) != 1:
        raise ValueError("NIST JCAMP entry must contain exactly one spectrum")
    dataset = result.assets[0].dataset
    axis = dataset.feature_axis
    x = np.asarray(None if axis is None else axis.values, dtype=float).reshape(-1)
    values = np.asarray(dataset.X, dtype=float)
    if values.ndim != 2 or values.shape[0] != 1 or values.shape[1] != x.size:
        raise ValueError("NIST JCAMP entry is not one sample-aligned spectrum")
    y = values[0]
    yunits = dataset.units or None
    yunits_lower = yunits.lower() if yunits is not None else ""
    if yunits is None:
        y_title = None
    elif "transmit" in yunits_lower:
        y_title = "Transmittance"
    elif "absorb" in yunits_lower:
        y_title = "Absorbance"
    else:
        y_title = yunits
    axis_title = None if axis is None else axis.title
    return _LibrarySpectrum(
        component_id=f"nist:{entry.id}",
        name=entry.compound_name,
        source="nist",
        x=x.tolist(),
        y=y.tolist(),
        x_title=axis_title,
        x_units=None if axis is None else axis.units,
        y_title=y_title,
        y_units=yunits,
        metadata={
            "library_id": entry.id,
            "cas_number": entry.cas_number,
            "resolution": entry.resolution,
            "source_file": entry.file_path,
        },
    )


def _nist_import_failure(entry: NistLibrary, exc: Exception) -> str:
    detail = getattr(exc, "detail", None) or str(exc)
    return f"{entry.compound_name} ({entry.cas_number}): {type(exc).__name__}: {detail}"


def _load_nist_library_spectra(entries: list[NistLibrary]) -> tuple[list[_LibrarySpectrum], list[str]]:
    spectra: list[_LibrarySpectrum] = []
    failures: list[str] = []
    for entry in entries:
        try:
            spectra.append(_load_nist_library_spectrum(entry))
        except Exception as exc:
            failures.append(_nist_import_failure(entry, exc))
    return spectra, failures


@router.get(
    "/library/{library_id}/spectrum",
    dependencies=[Depends(demo_guard("reference_data_import"))],
)
async def get_nist_library_spectrum(
    library_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> _LibrarySpectrum:
    """Return a stored NIST library spectrum for source-side preview."""
    result = await session.execute(select(NistLibrary).where(NistLibrary.id == library_id))
    entry = result.scalar_one_or_none()
    if entry is None:
        raise HTTPException(status_code=404, detail="NIST library entry not found")
    return _load_nist_library_spectrum(entry)


def _monotonic_xy(spectrum: _LibrarySpectrum) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(spectrum.x, dtype=float)
    y = np.asarray(spectrum.y, dtype=float)
    if x.shape != y.shape or x.size < 2:
        raise HTTPException(status_code=400, detail=f"Library spectrum '{spectrum.name}' is not a 1D spectrum")
    finite = np.isfinite(x) & np.isfinite(y)
    x = x[finite]
    y = y[finite]
    if x.size < 2:
        raise HTTPException(status_code=400, detail=f"Library spectrum '{spectrum.name}' has no finite points")
    if x[0] > x[-1]:
        x = x[::-1]
        y = y[::-1]
    order = np.argsort(x)
    x = x[order]
    y = y[order]
    unique_x, unique_indices = np.unique(x, return_index=True)
    return unique_x, y[unique_indices]


def _library_common_grid(
    spectra: list[_LibrarySpectrum],
    *,
    range_mode: str,
) -> tuple[np.ndarray, list[np.ndarray]]:
    arrays = [_monotonic_xy(spectrum) for spectrum in spectra]
    spacings = [
        float(np.nanmedian(np.abs(np.diff(x))))
        for x, _ in arrays
        if x.size > 1 and np.nanmedian(np.abs(np.diff(x))) > 0
    ]
    if not spacings:
        raise HTTPException(status_code=400, detail="Selected library spectra do not define an x-axis spacing")
    step = min(spacings)
    if range_mode == "common":
        x_min = max(float(x[0]) for x, _ in arrays)
        x_max = min(float(x[-1]) for x, _ in arrays)
        if not x_min < x_max:
            raise HTTPException(status_code=400, detail="Selected library spectra have no common x-axis overlap")
    else:
        x_min = min(float(x[0]) for x, _ in arrays)
        x_max = max(float(x[-1]) for x, _ in arrays)

    n_points = int(np.floor((x_max - x_min) / step)) + 1
    if n_points < 2:
        raise HTTPException(status_code=400, detail="Library x-axis grid has fewer than two points")
    if n_points > 50_000:
        raise HTTPException(
            status_code=400,
            detail="Library x-axis grid would exceed 50,000 points. Use a wider resolution or narrower range.",
        )
    grid = x_min + np.arange(n_points, dtype=float) * step

    aligned = [np.interp(grid, x, y, left=np.nan, right=np.nan) for x, y in arrays]
    return grid, aligned


def _library_spectrum_spacing(spectrum: _LibrarySpectrum) -> float:
    try:
        x, _ = _monotonic_xy(spectrum)
    except HTTPException:
        return float("inf")
    if x.size < 2:
        return float("inf")
    spacing = float(np.nanmedian(np.abs(np.diff(x))))
    return spacing if np.isfinite(spacing) and spacing > 0 else float("inf")


def _write_library_csv(
    destination: Path,
    *,
    x: np.ndarray,
    y: np.ndarray,
    spectrum: _LibrarySpectrum,
) -> None:
    is_index_axis = bool(x.size and np.allclose(x, np.arange(x.size, dtype=float), equal_nan=False))
    axis_header = spectrum.x_title or ("Index" if is_index_axis else "x")
    if spectrum.x_units:
        axis_header = f"{axis_header} ({spectrum.x_units})"
    label = spectrum.name
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([axis_header, label])
        for x_value, y_value in zip(x, y, strict=True):
            writer.writerow([f"{float(x_value):.12g}", "" if not np.isfinite(y_value) else f"{float(y_value):.12g}"])


def _library_spectrum_for_saved_file(
    spectrum: _LibrarySpectrum,
    y_values: np.ndarray,
) -> tuple[_LibrarySpectrum, np.ndarray]:
    if spectrum.source not in _HITRAN_LIBRARY_SOURCES:
        return spectrum, y_values

    if spectrum.y_units and not synthesis_service.is_hitran_cross_section_units(spectrum.y_units):
        return spectrum, y_values

    converted = synthesis_service.hitran_cross_section_to_molar_absorptivity(y_values)
    metadata = dict(spectrum.metadata)
    metadata["saved_y_quantity"] = "Molar absorption coefficient"
    metadata["saved_y_units"] = synthesis_service.MOLAR_ABSORPTION_COEFFICIENT_UNITS
    if spectrum.y_units:
        metadata["source_y_units"] = spectrum.y_units
    return (
        spectrum.model_copy(
            update={
                "y_title": "Molar absorption coefficient",
                "y_units": synthesis_service.MOLAR_ABSORPTION_COEFFICIENT_UNITS,
                "metadata": metadata,
            }
        ),
        converted,
    )


async def stage_library_spectra(
    *,
    session: AsyncSession,
    experiment_id: int,
    spectra: list[_LibrarySpectrum],
    range_mode: str,
    written_paths: list[Path],
) -> list[ExperimentFile]:
    """Stage canonical library files for a caller-owned publication transaction."""
    if not spectra:
        raise HTTPException(status_code=400, detail="No library spectra selected")
    x_grid, aligned = _library_common_grid(spectra, range_mode=range_mode)

    raw_dir = experiment_dir(experiment_id) / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    created: list[ExperimentFile] = []

    for spectrum, y_values in zip(spectra, aligned, strict=True):
        spectrum, y_values = _library_spectrum_for_saved_file(spectrum, y_values)
        base_name = sanitize_filename(f"library_{spectrum.source}_{spectrum.name}.csv")
        destination = _unique_destination_path(raw_dir, base_name)
        written_paths.append(destination)
        _write_library_csv(destination, x=x_grid, y=y_values, spectrum=spectrum)
        written_paths.append(sidecar_path(file_path=str(destination.resolve()), source=None, name=None))
        save_prepared_data_overrides(
            PreparedDataOverrides(
                title=spectrum.name,
                x_title=spectrum.x_title,
                x_units=spectrum.x_units,
                y_title=spectrum.y_title,
                y_units=spectrum.y_units,
                data_role="X_spectra",
            ),
            file_path=str(destination.resolve()),
        )

        rel_path = destination.relative_to(experiment_dir(experiment_id)).as_posix()
        created.append(
            await add_experiment_file(
                session=session,
                experiment_id=experiment_id,
                stage="raw",
                file_path=rel_path,
                file_size_bytes=destination.stat().st_size,
                file_type="csv",
                flush_only=True,
            )
        )

    return created


async def _write_library_spectra_to_experiment(
    *,
    session: AsyncSession,
    experiment_id: int,
    spectra: list[_LibrarySpectrum],
    range_mode: str,
) -> list[ExperimentFile]:
    copied: list[Path] = []
    try:
        created = await stage_library_spectra(
            session=session,
            experiment_id=experiment_id,
            spectra=spectra,
            range_mode=range_mode,
            written_paths=copied,
        )
        await session.commit()
    except FileValidationError as exc:
        await session.rollback()
        for path in copied:
            if path.exists():
                path.unlink()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except BaseException:
        await session.rollback()
        for path in copied:
            if path.exists():
                path.unlink()
        raise

    for file_record in created:
        await session.refresh(file_record)

    return created


async def _write_nist_library_spectra_to_experiment(
    *,
    session: AsyncSession,
    experiment_id: int,
    spectra: list[_LibrarySpectrum],
    range_mode: str,
) -> tuple[list[ExperimentFile], list[str]]:
    remaining = list(spectra)
    skipped: list[str] = []

    while remaining:
        try:
            return (
                await _write_library_spectra_to_experiment(
                    session=session,
                    experiment_id=experiment_id,
                    spectra=remaining,
                    range_mode=range_mode,
                ),
                skipped,
            )
        except HTTPException as exc:
            detail = str(exc.detail)
            if exc.status_code != 400 or "50,000" not in detail or len(remaining) <= 1:
                raise
            spacings = [_library_spectrum_spacing(spectrum) for spectrum in remaining]
            drop_index = int(np.nanargmin(spacings))
            dropped = remaining.pop(drop_index)
            skipped.append(f"{dropped.name}: skipped because the combined library grid would exceed 50,000 points")

    detail = "; ".join(skipped[:3]) if skipped else "No NIST spectra were loaded"
    raise HTTPException(status_code=400, detail=f"NIST library import failed: {detail}")


def _hitran_spectrum_from_response(
    response: SynthesisSpectrumResponse,
    *,
    temperature_k: float,
    pressure_atm: float,
) -> _LibrarySpectrum:
    return _LibrarySpectrum(
        component_id=response.component_id,
        name=response.name,
        source=response.source,
        x=response.wavenumber,
        y=response.intensity,
        x_title="Wavenumber",
        x_units="cm-1",
        y_title=response.y_quantity,
        y_units=response.y_units,
        metadata={
            "component_id": response.component_id,
            "resolution_cm1": response.resolution_cm1,
            "temperature_k": temperature_k,
            "pressure_atm": pressure_atm,
            **response.metadata,
        },
    )


def _library_spectrum_from_loaded_payload(payload: LoadedLibrarySpectrum) -> _LibrarySpectrum:
    x = np.asarray(payload.wavenumber, dtype=float)
    y = np.asarray(payload.intensity, dtype=float)
    if x.size != y.size:
        raise HTTPException(
            status_code=400,
            detail=f"Loaded spectrum {payload.name!r} has mismatched wavenumber/intensity lengths",
        )
    if x.size < 2:
        raise HTTPException(status_code=400, detail=f"Loaded spectrum {payload.name!r} has fewer than two points")
    if not np.all(np.isfinite(x)):
        raise HTTPException(status_code=400, detail=f"Loaded spectrum {payload.name!r} has invalid wavenumbers")
    if not np.any(np.isfinite(y)):
        raise HTTPException(status_code=400, detail=f"Loaded spectrum {payload.name!r} has no finite intensity values")
    return _LibrarySpectrum(
        component_id=payload.component_id,
        name=payload.name,
        source=payload.source,
        x=x.tolist(),
        y=y.tolist(),
        x_title="Wavenumber",
        x_units="cm-1",
        y_title=payload.y_quantity,
        y_units=payload.y_units,
        metadata={
            "component_id": payload.component_id,
            "source": payload.source,
            "resolution_cm1": payload.resolution_cm1,
            "apodization": payload.apodization,
            "payload": "loaded_spectrum",
        },
    )


def _library_component_specs_from_payload(payload: LibraryImportRequest) -> list[LibraryComponentSpec]:
    raw_specs = payload.component_specs or [
        LibraryComponentSpec(component_id=component_id) for component_id in payload.component_ids
    ]
    specs: list[LibraryComponentSpec] = []
    seen: set[tuple[object, ...]] = set()
    for raw in raw_specs:
        component_id = raw.component_id.strip()
        if not component_id:
            continue
        spec = LibraryComponentSpec(
            component_id=component_id,
            resolution_cm1=raw.resolution_cm1 if raw.resolution_cm1 is not None else payload.resolution_cm1,
            wavenumber_min=raw.wavenumber_min if raw.wavenumber_min is not None else payload.wavenumber_min,
            wavenumber_max=raw.wavenumber_max if raw.wavenumber_max is not None else payload.wavenumber_max,
            temperature_k=raw.temperature_k if raw.temperature_k is not None else payload.temperature_k,
            pressure_atm=raw.pressure_atm if raw.pressure_atm is not None else payload.pressure_atm,
        )
        key = (
            spec.component_id,
            spec.resolution_cm1,
            spec.wavenumber_min,
            spec.wavenumber_max,
            spec.temperature_k,
            spec.pressure_atm,
        )
        if key in seen:
            continue
        seen.add(key)
        specs.append(spec)
    return specs


async def _run_hitran_library_import_job(
    *,
    job_id: int,
    user_id: int,
    experiment_id: int,
    source: str,
    component_specs: list[LibraryComponentSpec],
    loaded_spectra: list[_LibrarySpectrum] | None = None,
    range_mode: str,
) -> None:
    async with async_session() as session:
        experiment = (
            await session.execute(
                select(Experiment).where(Experiment.id == experiment_id, Experiment.user_id == user_id)
            )
        ).scalar_one_or_none()
        if experiment is None:
            raise SynthesisError("Experiment was deleted before HITRAN import could run")

        api_key = await _stored_api_key_for_user(session, user_id, "hitran")
        if not api_key:
            raise SynthesisError("HITRAN library import requires a HITRAN API key. Add it in Settings > API Keys.")

    spectra: list[_LibrarySpectrum] = list(loaded_spectra or [])
    failures: list[str] = []
    total = len(component_specs)

    for index, spec in enumerate(component_specs, start=1):
        try:
            summary = synthesis_service.get_component_summary(source, spec.component_id)
            label = summary.name
        except SynthesisError:
            label = spec.component_id
        async with async_session() as progress_session:
            await job_manager.update_progress(
                progress_session,
                job_id,
                max(1, int(((index - 1) / max(total, 1)) * 85)),
                f"Loading {index}/{total}: {label}",
            )
        try:
            response = await synthesis_service.get_component_spectrum(
                source,
                spec.component_id,
                resolution_cm1=spec.resolution_cm1,
                wavenumber_min=spec.wavenumber_min,
                wavenumber_max=spec.wavenumber_max,
                temperature_k=spec.temperature_k or 293.0,
                pressure_atm=spec.pressure_atm or 1.0,
                hitran_api_key=api_key,
            )
            spectra.append(
                _hitran_spectrum_from_response(
                    response,
                    temperature_k=spec.temperature_k or 293.0,
                    pressure_atm=spec.pressure_atm or 1.0,
                )
            )
        except (httpx.HTTPStatusError, SynthesisError) as exc:
            failures.append(f"{label}: {exc}")

    if not spectra:
        detail = "; ".join(failures[:3]) if failures else "No HITRAN spectra were generated"
        raise SynthesisError(f"HITRAN library import failed: {detail}")

    async with async_session() as write_session:
        await job_manager.update_progress(write_session, job_id, 90, "Writing imported HITRAN spectra")
        created = await _write_library_spectra_to_experiment(
            session=write_session,
            experiment_id=experiment_id,
            spectra=spectra,
            range_mode=range_mode,
        )

    if failures:
        message = f"Imported {len(created)} of {total} HITRAN spectra; failed {len(failures)}."
    else:
        message = f"Imported {len(created)} HITRAN spectra."
    async with async_session() as done_session:
        await job_manager.update_progress(done_session, job_id, 99, message)


def _experiment_file_payload(file_record: ExperimentFile) -> dict:
    payload = {
        "id": file_record.id,
        "file_path": file_record.file_path,
        "file_type": file_record.file_type,
        "file_size_bytes": file_record.file_size_bytes,
    }

    try:
        from spectra_sherpa.app.services.dag.nodes.data.sample_table import (
            inspect_portable_sample_table,
        )

        target_definitions = inspect_portable_sample_table(
            experiment_dir(file_record.experiment_id) / file_record.file_path
        )
        if target_definitions is not None:
            payload["target_names"] = list(target_definitions)
            payload["target_types"] = target_definitions

        from spectra_sherpa.app.lib.io import load_canonical_file_as_sherpa

        source_path = experiment_dir(file_record.experiment_id) / file_record.file_path
        prepared = load_prepared_data_overrides(file_path=str(source_path))
        dataset = load_canonical_file_as_sherpa(
            source_path,
            prepared_overrides=prepared.to_sidecar_dict(),
        )
        dataset = apply_dataset_prepared_data_overrides(dataset, prepared.to_sidecar_dict())
        feature_axis = getattr(dataset, "feature_axis", None)
        target_context = getattr(dataset, "target_context", None)
        target_names = list(getattr(target_context, "target_names", None) or [])
        target_name = getattr(target_context, "target_name", None)
        target_type = getattr(target_context, "target_type", None)
        if not target_names and target_name:
            target_names = [str(target_name)]
        payload.update(
            {
                "shape": list(dataset.shape),
                "n_samples": dataset.n_samples,
                "n_features": dataset.n_features,
                "data_role": dataset.data_role,
                "x_title": getattr(feature_axis, "title", None),
                "x_units": getattr(feature_axis, "units", None),
                "is_spectra": dataset.data_role == "X_spectra",
            }
        )
        if target_names and "target_names" not in payload:
            payload["target_names"] = [str(name) for name in target_names]
        if target_name and target_type and "target_types" not in payload:
            payload["target_types"] = {str(target_name): str(target_type)}
        # A portable table declares all of its typed targets, even when the
        # admitted dataset projects only one. For other formats, the admitted
        # dataset's target summary is authoritative: its target_names can be
        # more specific than the generic target_name in target_context.
        for key, value in target_summary(dataset).items():
            if value is not None and (target_definitions is None or key not in {"target_names", "target_types"}):
                payload[key] = value
    except Exception:
        pass

    return payload


def _experiment_target_summary(exp: Experiment, stage_payloads: dict[str, list[dict]]) -> dict:
    all_payloads = [
        payload for stage in ("preprocessed", "raw", "synthetic") for payload in (stage_payloads.get(stage) or [])
    ]
    target_payload = next((payload for payload in all_payloads if payload.get("target_names")), None)
    if target_payload is None:
        return {}

    overrides = load_prepared_data_overrides(file_path=str(experiment_dir(exp.id) / target_payload["file_path"]))
    target_names = [str(name) for name in target_payload.get("target_names") or []]
    selected = overrides.selected_target if overrides.selected_target in target_names else None
    if selected is None and target_names:
        selected = target_names[0]
    return {
        "target_names": target_names or None,
        "target_types": target_payload.get("target_types"),
        "target_mode": overrides.target_mode,
        "selected_target": selected,
        "target_complete_rows": target_payload.get("target_complete_rows"),
        "target_any_rows": target_payload.get("target_any_rows"),
        "target_row_count": target_payload.get("target_row_count"),
    }


@router.get("/available", response_model=AvailableDatasetsResponse)
async def list_available_datasets(
    project_id: int | None = Query(None),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> AvailableDatasetsResponse:
    """
    Return all available datasets grouped by source for the workflow builder.

    Structure:
    - experiments: List of experiments with files grouped by stage (raw/preprocessed/synthetic)
    - library: List of NIST library entries (user-owned only)
    - builder: Placeholder for saved builder outputs (future feature)
    """
    if uses_managed_project_access():
        await require_scientific_access(session, current_user.id, project_id, "read")
        experiments_query = select(Experiment).where(Experiment.project_id == project_id)
    else:
        if project_id is not None:
            await require_project(project_id, current_user.id, session)
        experiments_query = select(Experiment).where(Experiment.user_id == current_user.id)
    if project_id is not None:
        experiments_query = experiments_query.where(Experiment.project_id == project_id)
    experiments_result = await session.execute(experiments_query.order_by(Experiment.created_at.desc()))
    experiments = list(experiments_result.scalars())

    experiment_datasets: list[ExperimentDataset] = []
    for exp in experiments:
        if app_config.site_profile == "demo":
            from spectra_sherpa.app.contracts.demo_policy import require_trial_dataset_access

            try:
                await require_trial_dataset_access(
                    session=session,
                    user_id=current_user.id,
                    workflow_project_id=exp.project_id,
                    experiment_id=exp.id,
                    stage="raw",
                    file_id=None,
                    asset_id=None,
                )
            except (HTTPException, ValueError):
                continue
        # Get files grouped by stage for this experiment
        files_result = await session.execute(
            select(ExperimentFile)
            .where(ExperimentFile.experiment_id == exp.id)
            .order_by(ExperimentFile.stage, ExperimentFile.file_path)
        )
        files = list(files_result.scalars())

        # Group files by stage
        stages: dict[str, list[dict]] = {"raw": [], "preprocessed": [], "synthetic": []}
        stage_files = [file for file in files if file.stage in stages]
        if app_config.site_profile == "demo":
            payloads = [
                {
                    "id": file.id,
                    "file_path": file.file_path,
                    "file_type": file.file_type,
                    "file_size_bytes": file.file_size_bytes,
                }
                for file in stage_files
            ]
        else:
            payloads = await asyncio.gather(
                *(asyncio.to_thread(_experiment_file_payload, file) for file in stage_files)
            )
        for file, payload in zip(stage_files, payloads):
            stages[file.stage].append(payload)

        experiment_datasets.append(
            ExperimentDataset(
                id=exp.id,
                name=exp.name,
                description=exp.description,
                project_id=exp.project_id,
                stages=stages,
                **_experiment_target_summary(exp, stages),
            )
        )

    # Get all library entries (NIST library is shared, not per-user)
    library_entries: list[NistLibrary] = []
    if app_config.site_profile != "demo" and not uses_managed_project_access():
        library_result = await session.execute(select(NistLibrary).order_by(NistLibrary.compound_name))
        library_entries = list(library_result.scalars())

    library_datasets = [
        LibraryDataset(
            id=entry.id,
            compound_name=entry.compound_name,
            cas_number=entry.cas_number,
            resolution=entry.resolution,
            file_path=entry.file_path,
        )
        for entry in library_entries
    ]

    return AvailableDatasetsResponse(
        experiments=experiment_datasets,
        library=library_datasets,
        builder=[],  # Placeholder for future builder outputs
    )


@router.post(
    "/library/import",
    response_model=LibraryImportResponse,
    dependencies=[Depends(demo_guard("reference_data_import"))],
)
async def import_library_datasets(
    payload: LibraryImportRequest,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> LibraryImportResponse:
    """Copy shared library spectra into a user's My Dataset experiment."""
    experiment_result = await session.execute(
        select(Experiment).where(Experiment.id == payload.experiment_id, Experiment.user_id == current_user.id)
    )
    experiment = experiment_result.scalar_one_or_none()
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")

    source = "nist" if payload.source == "nist_quant_ir" else payload.source
    spectra: list[_LibrarySpectrum] = []
    failures: list[str] = []

    if source == "nist":
        if not payload.library_ids:
            raise HTTPException(status_code=400, detail="At least one NIST library entry is required")
        unique_ids = list(dict.fromkeys(payload.library_ids))
        if len(unique_ids) > MAX_NIST_LIBRARY_IMPORT_COUNT:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"NIST library import supports at most {MAX_NIST_LIBRARY_IMPORT_COUNT} spectra per request. "
                    "Import a smaller basket or split the selection."
                ),
            )
        library_result = await session.execute(select(NistLibrary).where(NistLibrary.id.in_(unique_ids)))
        entries = list(library_result.scalars())
        if len(entries) != len(unique_ids):
            found = {entry.id for entry in entries}
            missing = [entry_id for entry_id in unique_ids if entry_id not in found]
            raise HTTPException(status_code=404, detail=f"Library entries not found: {missing}")
        entry_by_id = {entry.id: entry for entry in entries}
        ordered_entries = [entry_by_id[entry_id] for entry_id in unique_ids]
        spectra, failures = await asyncio.to_thread(_load_nist_library_spectra, ordered_entries)
        if not spectra:
            detail = "; ".join(failures[:3]) if failures else "No NIST spectra were loaded"
            raise HTTPException(status_code=400, detail=f"NIST library import failed: {detail}")
    elif source in _HITRAN_LIBRARY_SOURCES:
        component_specs = _library_component_specs_from_payload(payload)
        spectra.extend(_library_spectrum_from_loaded_payload(item) for item in payload.spectra)
        supplied_component_ids = {item.component_id for item in payload.spectra}
        component_specs = [spec for spec in component_specs if spec.component_id not in supplied_component_ids]
        if not component_specs and not spectra:
            raise HTTPException(status_code=400, detail="At least one HITRAN species is required")
        cached_checks: list[bool] = []
        for spec in component_specs:
            try:
                cached_checks.append(
                    synthesis_service.is_component_spectrum_cached(
                        source,
                        spec.component_id,
                        resolution_cm1=spec.resolution_cm1,
                        wavenumber_min=spec.wavenumber_min,
                        wavenumber_max=spec.wavenumber_max,
                        temperature_k=spec.temperature_k or payload.temperature_k,
                        pressure_atm=spec.pressure_atm or payload.pressure_atm,
                    )
                )
            except SynthesisError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        hitran_api_key: str | None = None
        if component_specs and not all(cached_checks):
            allowed = await _check_library_egress(
                current_user,
                "allow_hitran_queries",
                destination=EgressDestination.HITRAN,
                session=session,
            )
            if not allowed:
                raise HTTPException(status_code=403, detail="HITRAN library import requires HITRAN egress permission")
            hitran_api_key = await _stored_api_key(session, current_user, "hitran")
            if not hitran_api_key:
                raise HTTPException(
                    status_code=400,
                    detail="HITRAN library import requires a HITRAN API key. Add it in Settings > API Keys.",
                )
            job = BackgroundJob(
                user_id=current_user.id,
                job_type="library_import_hitran",
                status="pending",
                progress_message=f"{len(component_specs)} HITRAN spectra queued",
            )
            session.add(job)
            await session.commit()
            await session.refresh(job)
            job_id = job.id
            user_id = current_user.id

            async def _work() -> None:
                await _run_hitran_library_import_job(
                    job_id=job_id,
                    user_id=user_id,
                    experiment_id=payload.experiment_id,
                    source=source,
                    component_specs=component_specs,
                    loaded_spectra=spectra,
                    range_mode=payload.range_mode,
                )

            asyncio.create_task(job_manager.run_job(job_id, _work))
            return LibraryImportResponse(
                imported=0,
                files=[],
                job_id=job_id,
                queued=True,
                message=f"{len(component_specs)} HITRAN spectra queued for import",
            )

        for spec in component_specs:
            try:
                response = await synthesis_service.get_component_spectrum(
                    source,
                    spec.component_id,
                    resolution_cm1=spec.resolution_cm1,
                    wavenumber_min=spec.wavenumber_min,
                    wavenumber_max=spec.wavenumber_max,
                    temperature_k=spec.temperature_k or payload.temperature_k,
                    pressure_atm=spec.pressure_atm or payload.pressure_atm,
                    hitran_api_key=hitran_api_key,
                )
            except httpx.HTTPStatusError as exc:
                raise HTTPException(status_code=502, detail="HITRAN spectrum download failed") from exc
            except SynthesisError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            spectra.append(
                _hitran_spectrum_from_response(
                    response,
                    temperature_k=spec.temperature_k or payload.temperature_k,
                    pressure_atm=spec.pressure_atm or payload.pressure_atm,
                )
            )
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported library source: {payload.source}")

    if source == "nist":
        created, skipped = await _write_nist_library_spectra_to_experiment(
            session=session,
            experiment_id=payload.experiment_id,
            spectra=spectra,
            range_mode=payload.range_mode,
        )
        failures.extend(skipped)
    else:
        created = await _write_library_spectra_to_experiment(
            session=session,
            experiment_id=payload.experiment_id,
            spectra=spectra,
            range_mode=payload.range_mode,
        )

    message = None
    if source == "nist" and failures:
        message = f"Imported {len(created)} of {len(unique_ids)} NIST spectra; failed {len(failures)}."
    return LibraryImportResponse(
        imported=len(created),
        files=[file_record.id for file_record in created],
        message=message,
        failures=failures if source == "nist" else [],
    )


@router.get(
    "/download/{file_id}",
    dependencies=[Depends(demo_guard("raw_data_export"))],
)
async def download_dataset(
    file_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Download a specific dataset file by its ID.
    Looks up the file path from the database and streams it to the client.
    Only allows downloading files from experiments owned by the current user.
    """
    if not await check_export_allowed(current_user):
        raise HTTPException(status_code=403, detail="Export not permitted for this user")

    # 1. Query Metadata with ownership check via experiment
    result = await session.execute(
        select(ExperimentFile)
        .join(Experiment, ExperimentFile.experiment_id == Experiment.id)
        .where(ExperimentFile.id == file_id)
        .where(Experiment.user_id == current_user.id)
    )
    file_record = result.scalar_one_or_none()

    if not file_record:
        raise HTTPException(status_code=404, detail="File not found")

    # 2. Resolve path: file_path is relative to experiment directory
    exp_dir = experiment_dir(file_record.experiment_id)
    file_path = (exp_dir / file_record.file_path).resolve()

    # 3. Validate resolved path is within experiment directory (prevent traversal)
    if not file_path.is_relative_to(exp_dir):
        raise HTTPException(status_code=400, detail="Invalid file path")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File missing from storage")

    # A registered-reference member is admitted for user-directed analysis,
    # not republished as a Sherpa download.  Ordinary scientist uploads have
    # no registered-reference sidecar and retain the normal download path in
    # paid cloud, local, desktop, and hybrid deployments.
    try:
        registered_reference = read_registered_reference_sidecar(file_path)
    except RegisteredReferenceStorageError as exc:
        raise HTTPException(
            status_code=409,
            detail="Registered reference identity is invalid; the source cannot be downloaded.",
        ) from exc
    if registered_reference is not None:
        raise HTTPException(
            status_code=403,
            detail=(
                "Registered provider source bytes are not redistributed by Spectra Sherpa. "
                "Download the source from its provider; project and workflow exports retain "
                "the external reference needed to rebind it."
            ),
        )

    # 4. Stream File
    return FileResponse(path=file_path, filename=file_path.name, media_type="application/octet-stream")


@router.get("/{dataset_id}/manifest")
async def dataset_manifest(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
):
    ds = _resolve_handle_or_raise(dataset_id, current_user)
    return ds.manifest.model_dump(mode="json")


@router.get("/{dataset_id}/preview", dependencies=[Depends(demo_guard("raw_data_export"))])
async def dataset_preview(
    dataset_id: str,
    n_rows: int = Query(5, ge=1, le=100),
    current_user: User = Depends(get_current_user),
):
    from spectra_sherpa.app.lib.dataset_summarizer import DatasetSummarizer

    ds = _resolve_handle_or_raise(dataset_id, current_user)
    resource = DatasetSummarizer().to_mcp_resource(ds)
    preview = resource.get("preview", {})
    preview["n_rows"] = min(n_rows, ds.shape[0])
    preview["data"] = ds.X[: preview["n_rows"]].tolist()
    return preview


@router.get("/{dataset_id}/axes", dependencies=[Depends(demo_guard("raw_data_export"))])
async def dataset_axes(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
):
    """Return complete owner-scoped axis/set metadata within closed bounds."""

    ds = _resolve_handle_or_raise(dataset_id, current_user)
    try:
        return _complete_dataset_axis_inventory(ds)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/{dataset_id}/sample-table", dependencies=[Depends(demo_guard("raw_data_export"))])
async def dataset_sample_table(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
):
    """Return one complete owner-scoped collection table within closed bounds."""

    ds = _resolve_handle_or_raise(dataset_id, current_user)
    try:
        return _complete_collection_sample_table(ds)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/{dataset_id}/provenance", dependencies=[Depends(demo_guard("raw_data_export"))])
async def dataset_provenance(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
):
    ds = _resolve_handle_or_raise(dataset_id, current_user)
    return ds.provenance.to_list()


@router.get("/{dataset_id}/quality", dependencies=[Depends(demo_guard("raw_data_export"))])
async def dataset_quality(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
):
    ds = _resolve_handle_or_raise(dataset_id, current_user)
    return ds.quality.model_dump(exclude_none=True)


@router.get("/{dataset_id}/summary", dependencies=[Depends(demo_guard("raw_data_export"))])
async def dataset_summary(
    dataset_id: str,
    tier: int = Query(1, ge=0, le=3),
    current_user: User = Depends(get_current_user),
):
    from spectra_sherpa.app.lib.dataset_summarizer import DatasetSummarizer

    ds = _resolve_handle_or_raise(dataset_id, current_user)
    summarizer = DatasetSummarizer()
    return {
        "dataset_id": ds.dataset_id,
        "summary": summarizer.summarize(ds, tier=tier),
        "structured": summarizer.to_structured(ds, tier=tier),
    }


class BranchRequest(BaseModel):
    label: str


@router.post("/{dataset_id}/branch", dependencies=[Depends(demo_guard("raw_data_export"))])
@audit_excluded("process-local dataset handle; persistent DatasetVersion ledger required before audit coverage")
async def dataset_branch(
    dataset_id: str,
    payload: BranchRequest,
    current_user: User = Depends(get_current_user),
):
    user_id = current_user.id if current_user is not None else None
    try:
        branched = dataset_registry.branch(dataset_id, label=payload.label, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Dataset is not accessible for this user") from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Dataset handle not found: {dataset_id}") from exc
    return branched.manifest.model_dump(mode="json")
