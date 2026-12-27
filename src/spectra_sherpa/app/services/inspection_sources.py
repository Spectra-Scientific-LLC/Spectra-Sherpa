"""Saved datasets and Data Portfolios of one project, as an assistant may read them.

Datasets describe what was measured, where and how. Portfolios describe how data
was selected. Both are read from the saved records through the services that
My Dataset uses. Every attribute value passes through the call's disclosure;
raw spectral values and file contents never leave.
"""

from __future__ import annotations

import asyncio
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from spectra_sherpa.app.core.mode_policy import is_local
from spectra_sherpa.app.lib.dataset_compatibility import analysis_profile_from_dataset
from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.dataset_view import DatasetView
from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.experiment_file import ExperimentFile
from spectra_sherpa.app.services import inspection_disclosure
from spectra_sherpa.app.services.inspection_dataset_queries import aliases_protected, numeric, protected_keys, summary
from spectra_sherpa.app.services.inspection_navigation import PAGE_SIZE
from spectra_sherpa.app.services.inspection_readers import authorize_policy
from spectra_sherpa.core.recorded_columns import recorded_columns

MAX_ATTRIBUTES = 64
MAX_LISTED_VALUES = 20
FILE_ATTRIBUTE = "file_name"

# Recorded columns that describe one level of measurement identity, most specific last.
IDENTITY_LEVELS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("lot", ("lot_id", "lot")),
    ("wafer", ("wafer_id", "wafer")),
    ("die", ("die_number", "die_id", "die")),
    ("target", ("target_instance_id",)),
    ("target_name", ("target_name",)),
    ("site", ("site_index", "site_id", "site")),
    ("repeat", ("repeat_index", "repeat")),
    ("process_step", ("measurement_step", "process_step", "step")),
    ("acquisition", ("acquisition_id",)),
    ("measurement", ("measurement_id",)),
    ("specimen", ("specimen_id",)),
    ("sample", ("sample_id",)),
    ("instrument", ("metrology_tool", "instrument", "instrument_id")),
    ("time", ("timestamp_utc", "timestamp", "acquired_at")),
)
COORDINATES = {
    "measurement_position": ("measurement_x_mm", "measurement_y_mm", "wafer", "mm"),
    "site_position": ("site_x_um", "site_y_um", "target", "um"),
}


class DatasetListArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    offset: int = Field(default=0, ge=0, le=4096)
    limit: int = Field(default=PAGE_SIZE, ge=1, le=PAGE_SIZE)


class SavedDatasetArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    # An integer names a saved dataset. A string is a Workbench session handle, kept for the AI chat.
    dataset_id: int | str = Field(description="A dataset_id from list_datasets.")
    file_id: int | None = Field(
        default=None, gt=0, description="Describe one file's contents. Without it, the dataset's files are listed."
    )
    asset_id: str | None = Field(default=None, min_length=1, max_length=255)
    offset: int = Field(default=0, ge=0, le=4096, description="Page of the file list.")


class ExamineArguments(SavedDatasetArguments):
    dataset_id: int = Field(gt=0)
    file_id: int = Field(gt=0)
    offset: Literal[0] = 0


class QueryArguments(ExamineArguments):
    question: Literal["summary", "crosstab"]
    group_by: str = Field(min_length=1, max_length=255)
    column: str = Field(min_length=1, max_length=255)


class PortfolioListArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset_id: int | None = Field(default=None, gt=0, description="Only this dataset's portfolios.")
    offset: int = Field(default=0, ge=0, le=4096)
    limit: int = Field(default=PAGE_SIZE, ge=1, le=PAGE_SIZE)


class PortfolioArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    portfolio_id: int = Field(gt=0, description="A portfolio_id from list_portfolios.")


async def _admit(session, identity):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not identity.project_summaries:
        raise InspectionRefused("project_summary_consent_required")
    return await authorize_policy(session, identity, [DataType.METADATA, DataType.EXPERIMENTS])


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()
    return re.sub(r"[^a-z0-9]+", "", folded)


def _dataset_label(disclosure, name: str, file_names: Iterable[str]) -> object:
    """A dataset or portfolio name, coded when it repeats the name of one of its files.

    My Dataset suggests the file name as the dataset name, and file names often
    hold a lot, wafer or sample ID. A name the scientist made up is sent as written.
    """
    plain = _plain(re.sub(r" \(\+\d+ more\)$", "", name))
    for file_name in file_names:
        stem = _plain(file_name.rsplit(".", 1)[0])
        # A longer name that still contains an ID such as LOT123_W05 also repeats it.
        if stem and (plain == stem or (len(stem) >= 4 and any(c.isdigit() for c in stem) and stem in plain)):
            return disclosure.value(FILE_ATTRIBUTE, name)
    return name


async def _file_names(session, dataset_ids: Iterable[int]) -> dict[int, set[str]]:
    names: dict[int, set[str]] = {key: set() for key in dataset_ids}
    if names:
        query = select(ExperimentFile.experiment_id, ExperimentFile.file_path)
        for key, path in (await session.execute(query.where(ExperimentFile.experiment_id.in_(names)))).all():
            names[key].add(_basename(path))
    return names


def _owned_datasets(identity):
    return select(Experiment).where(
        Experiment.project_id == identity.project_id, Experiment.user_id == identity.actor_id
    )


async def _dataset(session, identity, dataset_id: int) -> Experiment:
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    found = await session.scalar(_owned_datasets(identity).where(Experiment.id == dataset_id))
    if found is None:
        raise InspectionRefused("object_unavailable")
    return found


def _selection(experiment: Experiment) -> dict[str, Any] | None:
    """The dataset's default selection from My Dataset, or None when none is saved."""
    from spectra_sherpa.app.services.experiments import read_metadata, resolve_data_path

    try:
        saved = (read_metadata(resolve_data_path(experiment.metadata_path)) or {}).get("analysis_selection")
    except (OSError, ValueError):
        return {"availability": "unavailable"}
    if not isinstance(saved, dict) or not saved.get("selected_target"):
        return None
    return {
        "target": saved.get("selected_target"),
        "target_type": saved.get("target_type"),
        "group_column": saved.get("group_column"),
    }


async def list_datasets(session, identity, arguments: DatasetListArguments) -> dict[str, Any]:
    await _admit(session, identity)
    rows = (
        await session.scalars(
            _owned_datasets(identity).order_by(Experiment.id).offset(arguments.offset).limit(arguments.limit + 1)
        )
    ).all()
    page = list(rows[: arguments.limit])
    ids = [row.id for row in page]
    disclosure = inspection_disclosure.current()
    file_names = await _file_names(session, ids)
    files: dict[int, Counter] = {row: Counter() for row in ids}
    portfolios: dict[int, int] = {}
    if ids:
        for experiment_id, stage, count in (
            await session.execute(
                select(ExperimentFile.experiment_id, ExperimentFile.stage, func.count(ExperimentFile.id))
                .where(ExperimentFile.experiment_id.in_(ids))
                .group_by(ExperimentFile.experiment_id, ExperimentFile.stage)
            )
        ).all():
            files[experiment_id][stage] = count
        portfolios = dict(
            (
                await session.execute(
                    select(DatasetView.experiment_id, func.count(DatasetView.id))
                    .where(DatasetView.experiment_id.in_(ids), DatasetView.deleted_at.is_(None))
                    .group_by(DatasetView.experiment_id)
                )
            )
            .tuples()
            .all()
        )
    return {
        "project_id": identity.project_id,
        "datasets": [
            {
                "dataset_id": row.id,
                "name": _dataset_label(disclosure, row.name, file_names[row.id]),
                "created_at": _time(row.created_at),
                "file_count": sum(files[row.id].values()),
                "files_by_stage": dict(sorted(files[row.id].items())),
                "default_selection": _selection(row),
                "portfolio_count": portfolios.get(row.id, 0),
            }
            for row in page
        ],
        "next_offset": arguments.offset + arguments.limit if len(rows) > arguments.limit else None,
    }


def _time(value) -> str | None:
    from spectra_sherpa.app.schemas.timestamps import utc_timestamp

    return None if value is None else utc_timestamp(value)


async def describe_saved_dataset(session, identity, arguments: SavedDatasetArguments) -> dict[str, Any]:
    await _admit(session, identity)
    experiment = await _dataset(session, identity, arguments.dataset_id)
    disclosure = inspection_disclosure.current()
    files_query = select(ExperimentFile).where(ExperimentFile.experiment_id == experiment.id)
    file_names = await _file_names(session, [experiment.id])
    name = _dataset_label(disclosure, experiment.name, file_names[experiment.id])
    if arguments.file_id is None:
        rows = (
            await session.scalars(files_query.order_by(ExperimentFile.id).offset(arguments.offset).limit(PAGE_SIZE + 1))
        ).all()
        return {
            "dataset_id": experiment.id,
            "name": name,
            "default_selection": _selection(experiment),
            "files": [
                {
                    "file_id": row.id,
                    FILE_ATTRIBUTE: disclosure.value(FILE_ATTRIBUTE, _basename(row.file_path)),
                    "stage": row.stage,
                    "file_type": row.file_type,
                    "size_bytes": row.file_size_bytes,
                }
                for row in rows[:PAGE_SIZE]
            ],
            "next_offset": arguments.offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None,
            "limitations": ["Pass file_id to describe one file's contents. File locations are never shared."],
        }
    file = await session.scalar(files_query.where(ExperimentFile.id == arguments.file_id))
    if file is None:
        from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

        raise InspectionRefused("object_unavailable")
    loaded = await _load(session, identity, experiment, file, arguments.asset_id)
    if isinstance(arguments, ExamineArguments):
        return await asyncio.to_thread(_local_analysis, loaded.dataset, disclosure, _selection(experiment), arguments)
    return {
        "dataset_id": experiment.id,
        "name": name,
        "file_id": file.id,
        FILE_ATTRIBUTE: disclosure.value(FILE_ATTRIBUTE, _basename(file.file_path)),
        "stage": file.stage,
        **await asyncio.to_thread(describe_contents, loaded.dataset, disclosure, _selection(experiment)),
    }


def _basename(path: str) -> str:
    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


async def _load(session, identity, experiment, file, asset_id):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused
    from spectra_sherpa.app.services.model_application import load_project_dataset

    try:
        return await load_project_dataset(
            session,
            user_id=identity.actor_id,
            experiment_id=experiment.id,
            stage=file.stage,
            file_ids=[file.id],
            asset_id=asset_id,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise InspectionRefused("inspection_failed") from exc


def _local_analysis(dataset, disclosure, selection, arguments):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused
    from spectra_sherpa.app.services.inspection_dataset_checks import examine

    if not is_local() or disclosure.policy.legacy:
        raise InspectionRefused("disclosure_denied")
    if dataset.n_samples > 50000 or np.size(dataset.X) > 5_000_000:
        raise InspectionRefused("catalog_limit")
    table = recorded_columns(dataset)
    if len(table) > MAX_ATTRIBUTES:
        raise InspectionRefused("catalog_limit")
    group = (selection or {}).get("group_column")
    if group:
        disclosure.grouping.add(group)
    # Only release coded labels actually returned. Summaries have no free-text
    # source excerpts or sample rows, including when a coded column is numeric.
    details = (
        summary(table, arguments, disclosure, _missing)
        if isinstance(arguments, QueryArguments)
        else examine(dataset, table, selection, disclosure)
    )
    return {"dataset_id": arguments.dataset_id, "file_id": arguments.file_id, **details}


def describe_contents(dataset, disclosure, selection: dict | None = None) -> dict[str, Any]:
    """What was measured, where and how, from one loaded dataset. No spectral values."""
    table = dataset.sample_axis.sample_table if dataset.sample_axis is not None else None
    table = recorded_columns(dataset) if is_local() else (table if isinstance(table, dict) else {})
    group = (selection or {}).get("group_column")
    if isinstance(group, str) and group:
        disclosure.grouping.add(group)
    authority = dataset.meta.get("ingestion.authority") or {}
    axis = dataset.feature_axis
    values = np.asarray(dataset.X, dtype=float) if dataset.X is not None else np.empty((0, 0))
    context = dataset.target_context
    names = list(
        getattr(context, "target_names", None) or ([context.target_name] if context and context.target_name else [])
    )
    admitted = set(names)
    if is_local() and dataset.get_extra("properties"):
        admitted.intersection_update(analysis_profile_from_dataset(dataset)["target_fields"])
    # Class labels are text: never coerce a response to numbers to count what is missing.
    target = None if dataset.target is None else np.asarray(dataset.target, dtype=object).reshape(dataset.n_samples, -1)
    mask = getattr(dataset.sample_axis, "include_mask", None) if dataset.sample_axis is not None else None
    included = int(np.asarray(mask, dtype=bool).sum()) if mask is not None else dataset.n_samples
    limitations = [
        "Spectral values, file contents and file locations are never shared.",
        "Coded attributes appear as codes that are fresh for each connection. My Dataset shows the code next to "
        "each value.",
    ]
    return {
        "parsing": {
            "format_id": authority.get("format_id"),
            "variant": authority.get("variant"),
            "parser_id": authority.get("parser_id"),
            "parser_version": authority.get("parser_version"),
            "package_schema": dataset.get_extra("virtual_fab.schema"),
            "warnings": list(authority.get("warnings") or []),
        },
        "dimensions": {"shape": [int(n) for n in dataset.shape], "n_samples": int(dataset.n_samples)},
        "feature_axis": (
            None
            if axis is None
            else {
                "title": axis.title,
                "units": axis.units,
                "type": getattr(axis, "axis_type", None),
                "n_points": int(axis.length),
                "range": [float(v) for v in axis.range] if getattr(axis, "range", None) else None,
            }
        ),
        "signal": {
            "technique": dataset.domain.technique,
            "quantity": getattr(dataset.domain, "data_quantity", None),
            "units": dataset.units,
            "data_role": str(dataset.data_role),
        },
        "responses": [
            {
                "name": name,
                "units": (getattr(context, "target_units_by_name", None) or {}).get(name)
                or getattr(context, "target_units", None),
                "type": getattr(context, "target_type", None) or _response_type(target, index),
                "missing": (
                    sum(_missing_response(value) for value in target[:, index])
                    if target is not None and index < target.shape[1]
                    else None
                ),
            }
            for index, name in enumerate(names)
            if name in admitted
        ],
        "default_selection": selection,
        "attributes": _attributes(table, disclosure),
        "measurement_identity": _identity(table),
        "coordinates": _coordinates(table, dataset, disclosure),
        "missing_values": {
            "nonfinite_spectral_values": int((~np.isfinite(values)).sum()) if values.size else 0,
            "samples_with_nonfinite_values": (
                int((~np.isfinite(values)).any(axis=tuple(range(1, values.ndim))).sum()) if values.size else 0
            ),
        },
        "source_exclusions": {"included": included, "excluded": int(dataset.n_samples) - included},
        "limitations": limitations,
    }


_MISSING_LABELS = {"", "na", "n/a", "nan", "null", "none"}


def _missing_response(value) -> bool:
    """A missing response: no value, a non-finite number, or an empty or missing-value label."""
    if value is None:
        return True
    if isinstance(value, (bool, np.bool_)):
        return False
    if isinstance(value, (int, float, np.integer, np.floating)):
        return not math.isfinite(float(value))
    return isinstance(value, str) and value.strip().casefold() in _MISSING_LABELS


def _response_type(target, index: int) -> str | None:
    if target is None or index >= target.shape[1]:
        return None
    present = [value for value in target[:, index] if not _missing_response(value)]
    numeric = all(
        isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, (bool, np.bool_))
        for value in present
    )
    return "continuous" if present and numeric else "categorical" if present else None


def _missing(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) or (isinstance(value, str) and not value)


def _attributes(table: dict, disclosure) -> list[dict[str, Any]]:
    result = []
    protected = protected_keys(table, disclosure, _missing) if is_local() else set()
    names = sorted(table)[:MAX_ATTRIBUTES]
    # Register protected spellings before an open alias, regardless of column order.
    if protected:
        for name in names:
            if disclosure.kind(name) == "coded":
                disclosure.values(name, {str(v) for v in table[name] if not _missing(v)})
    for name in names:
        column = list(table[name])
        present = [value for value in column if not _missing(value)]
        counts = Counter(str(value) for value in present)
        row: dict[str, Any] = {
            "name": name,
            "kind": disclosure.kind(name),
            "distinct": len(counts),
            "missing": len(column) - len(present),
        }
        if is_local():
            is_numeric = bool(present) and all(numeric(v) for v in present)
            row["type"] = "numeric" if is_numeric else "text" if present else "unknown"
            # Exact text aliases are replaced by their registered codes at release.
            # Numeric ranges and alternate spellings cannot rely on text redaction.
            coded_text = all(isinstance(v, str) and v in disclosure.released for v in present)
            if row["kind"] == "open" and not coded_text and aliases_protected(present, protected):
                row["kind"] = "withheld"
                result.append(row)
                continue
            if is_numeric and row["kind"] == "open":
                row["range"] = [float(min(present)), float(max(present))]
        if row["kind"] != "withheld" and len(counts) <= MAX_LISTED_VALUES:
            row["values"] = [
                {"value": disclosure.value(name, value), "count": count} for value, count in sorted(counts.items())
            ]
        elif row["kind"] == "withheld":
            disclosure.values(name, counts)
        else:
            # Too many to list. Still register them, so the release check can replace any that leak.
            disclosure.values(name, counts)
        result.append(row)
    if len(table) > MAX_ATTRIBUTES:
        result.append({"name": None, "omitted_attributes": len(table) - MAX_ATTRIBUTES})
    return result


def _identity(table: dict) -> dict[str, Any]:
    levels, absent = [], []
    for level, columns in IDENTITY_LEVELS:
        column = next((name for name in columns if name in table), None)
        if column is None:
            absent.append(level)
            continue
        values = list(table[column])
        present = [value for value in values if not _missing(value)]
        levels.append(
            {
                "level": level,
                "attribute": column,
                "distinct": len(set(map(str, present))),
                "missing": len(values) - len(present),
            }
        )
    return {
        "levels": levels,
        "not_recorded": absent,
        "note": "Identity is taken only from recorded attributes, never from row order. A target is lot, wafer, die "
        "and name together.",
    }


def _numbers(values) -> list[float]:
    numbers = []
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            numbers.append(number)
    return numbers


def _coordinates(table: dict, dataset, disclosure) -> dict[str, Any]:
    result: dict[str, Any] = {}
    protected = protected_keys(table, disclosure, _missing) if is_local() else set()

    def visible(key: str) -> bool:
        return disclosure.kind(key) == "open" and not aliases_protected(table.get(key, ()), protected)

    for label, (x_name, y_name, frame, units) in COORDINATES.items():
        if x_name not in table or y_name not in table:
            result[label] = {"availability": "not_recorded"}
            continue
        if not all(visible(key) for key in (x_name, y_name)):
            result[label] = {"availability": "withheld"}
            continue
        pairs = [pair for x, y in zip(table[x_name], table[y_name]) if len(pair := _numbers((x, y))) == 2]
        xs = [pair[0] for pair in pairs]
        ys = [pair[1] for pair in pairs]
        result[label] = {
            "frame": frame,
            "units": units,
            "count": len(pairs),
            "missing": len(table[x_name]) - len(pairs),
            "x_range": [min(xs), max(xs)] if xs else None,
            "y_range": [min(ys), max(ys)] if ys else None,
            "distinct_positions": len(set(zip(xs, ys))),
        }
    targets = dataset.get_extra("virtual_fab.targets")
    if isinstance(targets, dict) and targets:
        result["target_designs"] = [
            {
                "target": disclosure.value("target_name", design.get("name", name)),
                # A scoped definition applies only on that lot, wafer or die.
                "scope": {key: disclosure.value(key, value) for key, value in (design.get("scope") or {}).items()},
                "geometry_kind": design.get("kind") if disclosure.kind("target_geometry_kind") == "open" else None,
                "geometry": design.get("parameters") if disclosure.kind("target_geometry") == "open" else None,
                "geometry_units": design.get("units") if disclosure.kind("target_geometry") == "open" else None,
                "location": {
                    "x": design.get("x") if disclosure.kind("target_x") == "open" else None,
                    "y": design.get("y") if disclosure.kind("target_y") == "open" else None,
                    "units": (
                        design.get("location_units") if disclosure.kind("target_location_units") == "open" else None
                    ),
                    "frame": "die",
                },
            }
            for name, design in sorted(targets.items())
        ]
    else:
        result["target_designs"] = {"availability": "not_recorded"}
    wafer = {
        key: sorted({str(v) for v in table[key] if not _missing(v)})
        for key in ("wafer_diameter_mm", "wafer_diameter_source", "wafer_notch_deg")
        if key in table
    }

    def wafer_value(key: str):
        return _single(wafer.get(key)) if visible(key) else None

    notch = wafer_value("wafer_notch_deg")
    result["wafer"] = (
        {
            "diameter_mm": wafer_value("wafer_diameter_mm"),
            "diameter_source": wafer_value("wafer_diameter_source"),
            "notch_deg": notch if notch is not None else "not_recorded",
        }
        if wafer
        else {"availability": "not_recorded"}
    )
    # Target locations are die-relative and measurement positions are on the wafer. Sherpa does not compare them.
    result["alignment"] = "unevaluated"
    return result


def _single(values):
    if not values:
        return None
    return float(values[0]) if len(values) == 1 and _numbers(values) else values[0] if len(values) == 1 else values


# Data Portfolios -----------------------------------------------------------------------------


async def list_portfolios(session, identity, arguments: PortfolioListArguments) -> dict[str, Any]:
    await _admit(session, identity)
    query = (
        select(DatasetView)
        .join(Experiment, Experiment.id == DatasetView.experiment_id)
        .where(
            DatasetView.project_id == identity.project_id,
            DatasetView.deleted_at.is_(None),
            Experiment.project_id == identity.project_id,
            Experiment.user_id == identity.actor_id,
        )
    )
    if arguments.dataset_id is not None:
        query = query.where(DatasetView.experiment_id == arguments.dataset_id)
    rows = (
        await session.scalars(query.order_by(DatasetView.id).offset(arguments.offset).limit(arguments.limit + 1))
    ).all()
    page = rows[: arguments.limit]
    names = await _file_names(session, {row.experiment_id for row in page})
    disclosure = inspection_disclosure.current()
    return {
        "project_id": identity.project_id,
        "portfolios": [_portfolio_summary(row, disclosure, names[row.experiment_id]) for row in page],
        "next_offset": arguments.offset + arguments.limit if len(rows) > arguments.limit else None,
    }


def _portfolio_summary(view: DatasetView, disclosure, file_names: Iterable[str]) -> dict[str, Any]:
    receipt = view.selection if isinstance(view.selection, dict) else {}
    authority = receipt.get("target_authority") or {}
    curated = receipt.get("schema_version") == "spectrasherpa-dataset-view/2"
    base = receipt.get("source_selection", receipt) if curated else receipt
    return {
        "portfolio_id": view.id,
        "name": _dataset_label(disclosure, view.name, file_names),
        "dataset_id": view.experiment_id,
        "fingerprint": view.selection_sha256,
        "created_at": _time(view.created_at),
        "kind": "curated" if curated else "selection",
        "n_samples": receipt.get("n_samples"),
        "included": receipt.get("included_count"),
        "excluded_at_source": _count_excluded(base),
        "target": authority.get("column"),
        "target_type": authority.get("target_type"),
        "target_units": authority.get("units"),
        "group_column": receipt.get("group_column"),
    }


def _count_excluded(receipt: dict) -> int | None:
    if not isinstance(receipt.get("n_samples"), int) or not isinstance(receipt.get("included_count"), int):
        return None
    return receipt["n_samples"] - receipt["included_count"]


async def get_portfolio(session, identity, arguments: PortfolioArguments) -> dict[str, Any]:
    from spectra_sherpa.app.lib.dataset_view_receipts import receipt_sha256, verify_selection_receipt
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused
    from spectra_sherpa.app.services.model_application import load_project_dataset

    await _admit(session, identity)
    view = await session.scalar(
        select(DatasetView)
        .join(Experiment, Experiment.id == DatasetView.experiment_id)
        .where(
            DatasetView.id == arguments.portfolio_id,
            DatasetView.project_id == identity.project_id,
            DatasetView.deleted_at.is_(None),
            Experiment.user_id == identity.actor_id,
        )
    )
    if view is None:
        raise InspectionRefused("object_unavailable")
    disclosure = inspection_disclosure.current()
    receipt = view.selection
    curated = receipt.get("schema_version") == "spectrasherpa-dataset-view/2"
    base = receipt.get("source_selection", receipt) if curated else receipt
    group = receipt.get("group_column")
    if group:
        disclosure.grouping.add(group)
    # Does the saved definition still match its source? The same check that Workflow applies.
    verification = "unverified"
    if receipt_sha256(receipt) != view.selection_sha256:
        verification = "changed"
    else:
        try:
            loaded = await load_project_dataset(
                session,
                user_id=identity.actor_id,
                experiment_id=view.experiment_id,
                stage=base["stage"],
                file_ids=base["selected_file_ids"],
                asset_id=base.get("asset_id"),
            )
            await asyncio.to_thread(verify_selection_receipt, loaded, receipt)
            verification = "matches_source"
        except (KeyError, ValueError, FileNotFoundError):
            verification = "changed"
    files = {
        row.id: row
        for row in (
            await session.scalars(select(ExperimentFile).where(ExperimentFile.experiment_id == view.experiment_id))
        ).all()
    }
    selected = base.get("selected_file_ids") or base.get("file_ids") or []
    decision = receipt.get("decision") if curated else None
    excluded = receipt.get("excluded_ids") if curated else []
    return {
        **_portfolio_summary(view, disclosure, {_basename(row.file_path) for row in files.values()}),
        "verification": verification,
        "stage": base.get("stage"),
        "asset_id": base.get("asset_id"),
        "all_files": base.get("selected_file_ids") is None,
        "files": [
            {
                "file_id": file_id,
                FILE_ATTRIBUTE: (
                    disclosure.value(FILE_ATTRIBUTE, _basename(files[file_id].file_path)) if file_id in files else None
                ),
            }
            for file_id in selected[:PAGE_SIZE]
        ],
        "omitted_files": max(len(selected) - PAGE_SIZE, 0),
        "curation": (
            None
            if decision is None
            else {
                "action": decision.get("action"),
                "reason": decision.get("reason"),
                "samples_in_decision": len(decision.get("sample_ids") or []),
                "excluded": len(excluded or []),
                "excluded_samples": disclosure.values("sample_id", (excluded or [])[:PAGE_SIZE]),
                "based_on_portfolio": decision.get("parent_view_id"),
                "after_diagnostic_review": bool((receipt.get("review_context") or {}).get("post_review")),
                "held_out_samples_were_inspected": bool((receipt.get("review_context") or {}).get("heldout_inspected")),
            }
        ),
        "limitations": [
            "A portfolio is a selection. The split a worksheet configures and the assignments a Run executed are "
            "separate records; use inspect_workflow and get_run_settings for them.",
            "verification compares the saved definition with the current source files and included samples.",
        ],
    }


async def read_sources(sessions, identity, operation, arguments):
    async with sessions() as session:
        if isinstance(arguments, DatasetListArguments):
            return await list_datasets(session, identity, arguments)
        if isinstance(arguments, PortfolioListArguments):
            return await list_portfolios(session, identity, arguments)
        if isinstance(arguments, PortfolioArguments):
            return await get_portfolio(session, identity, arguments)
        return await describe_saved_dataset(session, identity, arguments)


async def authorize_sources(session, identity, operation, arguments, result) -> None:
    """Reread the light pages before release. Contents and portfolios recheck consent and binding."""
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    await _admit(session, identity)
    if isinstance(arguments, (DatasetListArguments, PortfolioListArguments)):
        reread = await (list_datasets if isinstance(arguments, DatasetListArguments) else list_portfolios)(
            session, identity, arguments
        )
        if reread != result:
            raise InspectionRefused("object_unavailable")
    elif isinstance(arguments, SavedDatasetArguments):
        await _dataset(session, identity, arguments.dataset_id)
    else:
        view = await session.scalar(
            select(DatasetView.selection_sha256).where(
                DatasetView.id == arguments.portfolio_id,
                DatasetView.project_id == identity.project_id,
                DatasetView.deleted_at.is_(None),
            )
        )
        if view is None or view != result.get("fingerprint"):
            raise InspectionRefused("object_unavailable")


SOURCE_ARGUMENTS = {
    "describe_dataset": SavedDatasetArguments,
    "list_datasets": DatasetListArguments,
    "list_portfolios": PortfolioListArguments,
    "get_portfolio": PortfolioArguments,
}


LOCAL_ANALYSIS = {"examine_dataset": ExamineArguments, "query_dataset": QueryArguments}


def register_source_catalog(registry, *, local=False) -> None:
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    descriptions = {
        "examine_dataset": (
            "Check one local file for repeated specimens, fold overlap, target extremes, batch "
            "association, duplicates, spectral scale and axis readiness. Counts and coded examples only. "
            "Use the saved target. These screens do not establish independence or justify excluding rows."
        ),
        "query_dataset": (
            "For one local file, summarize an open numeric column by group or cross-tabulate two "
            "attributes. Use column names from describe_dataset. All complete pairs before workflow "
            "selection. At most 32 groups of at least three rows and 128 cells. No spectra."
        ),
        "describe_dataset": (
            "Describe a saved dataset. Without file_id it lists the files. With file_id it reports parsing, axes "
            "and units, responses, attributes, measurement identity, coordinates, missing values and source "
            "exclusions. No spectral values."
        ),
        "list_datasets": (
            "List the saved datasets of the granted project with their files, default selection and number of "
            "portfolios. Pass a dataset_id to describe_dataset."
        ),
        "list_portfolios": (
            "List the saved Data Portfolios, the named selections within a dataset, with target, grouping and "
            "counts. Pass a portfolio_id to get_portfolio."
        ),
        "get_portfolio": (
            "Read one Data Portfolio: selected files, target and units, grouping, included and excluded counts, "
            "curation decisions and whether it still matches its source."
        ),
    }
    for name, arguments in (SOURCE_ARGUMENTS | (LOCAL_ANALYSIS if local else {})).items():
        registry.register(
            ToolDefinition(
                name=name,
                description=descriptions[name],
                category=ToolCategory.data,
                requires_user=True,
                requires_session=True,
                version="1.0",
                mutation="read",
                distribution="oss",
                # Contents and portfolios also report counts and distributions.
                disclosure=(
                    ["metadata", "statistics"]
                    if name in {"describe_dataset", "get_portfolio", *LOCAL_ANALYSIS}
                    else ["metadata"]
                ),
                mcp_name=name,
                parameters=arguments.model_json_schema(),
                output_schema={"type": "object"},
            ),
            read_sources,
        )


async def project_grouping(session, project_id: int, user_id: int) -> set[str]:
    """Every column the project uses as a validation group: portfolios, selections, worksheets and Runs.

    Their values are coded by default in every read of the call, whatever their names.
    """
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.workflow import Workflow
    from spectra_sherpa.app.models.workflow_node import WorkflowNode

    found: set[str] = set()
    found.update(
        value
        for value in (
            await session.scalars(
                select(DatasetView.selection).where(
                    DatasetView.project_id == project_id, DatasetView.deleted_at.is_(None)
                )
            )
        ).all()
        for value in [value.get("group_column") if isinstance(value, dict) else None]
        if value
    )
    for experiment in (
        await session.scalars(
            select(Experiment).where(Experiment.project_id == project_id, Experiment.user_id == user_id).limit(200)
        )
    ).all():
        selection = _selection(experiment) or {}
        if isinstance(selection.get("group_column"), str) and selection["group_column"]:
            found.add(selection["group_column"])
    for parameters in (
        await session.scalars(
            select(WorkflowNode.parameters)
            .join(Workflow, Workflow.id == WorkflowNode.workflow_id)
            .where(Workflow.project_id == project_id, Workflow.user_id == user_id)
            .limit(5000)
        )
    ).all():
        if (
            isinstance(parameters, dict)
            and isinstance(parameters.get("group_column"), str)
            and parameters["group_column"]
        ):
            found.add(parameters["group_column"])
    for snapshot in (
        await session.scalars(
            select(ExecutionRun.params_snapshot)
            .where(ExecutionRun.project_id == project_id, ExecutionRun.user_id == user_id)
            .limit(2000)
        )
    ).all():
        for values in (snapshot or {}).values() if isinstance(snapshot, dict) else ():
            if isinstance(values, dict) and isinstance(values.get("group_column"), str) and values["group_column"]:
                found.add(values["group_column"])
    return found
