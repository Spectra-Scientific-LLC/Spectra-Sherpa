"""Prepare one explicitly identified measurement step for ordinary dataset import.

This is an import adapter, not a splitter, target-selection authority or model.
It keeps reference responses out of X and emits the existing typed dataset.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from spectra_sherpa.app.lib.collection_assembly import lossless_sample_table_scalar
from spectra_sherpa.app.lib.sample_identity import sample_ids
from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis, TargetContext

MAX_MEASUREMENT_ROWS = 10_000
MAX_MEASUREMENT_COLUMNS = 64
MAX_MEASUREMENT_CSV_BYTES = 8 * 1024 * 1024


def read_measurement_table(path: str | Path) -> list[dict[str, str]]:
    """Read a bounded metadata/reference CSV without coercing lexical IDs."""
    return read_measurement_table_snapshot(path)[0]


def read_measurement_table_snapshot(path: str | Path) -> tuple[list[dict[str, str]], str]:
    """Return parsed rows and the SHA-256 of the exact same captured CSV bytes."""
    with Path(path).open("rb") as stream:
        content = stream.read(MAX_MEASUREMENT_CSV_BYTES + 1)
    if len(content) > MAX_MEASUREMENT_CSV_BYTES:
        raise ValueError("Measurement table exceeds the CSV byte limit")
    import io

    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""))
    names = reader.fieldnames or []
    if (
        not names
        or len(names) > MAX_MEASUREMENT_COLUMNS
        or len(set(names)) != len(names)
        or any(not name or name != name.strip() for name in names)
    ):
        raise ValueError("Measurement table requires unique, non-empty column names")
    rows = []
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Measurement table row width differs from its header")
        rows.append(row)
        if len(rows) > MAX_MEASUREMENT_ROWS:
            raise ValueError("Measurement table exceeds the row limit")
    return rows, hashlib.sha256(content).hexdigest()


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > 4096:
        raise ValueError(f"{name} must be exact, non-empty text")
    return value


def _index(rows: Sequence[Mapping[str, Any]], key: str, name: str) -> dict[str, Mapping[str, Any]]:
    if not rows or len(rows) > MAX_MEASUREMENT_ROWS:
        raise ValueError(f"{name} requires a bounded, non-empty table")
    result = {}
    for row in rows:
        if not isinstance(row, Mapping) or len(row) > MAX_MEASUREMENT_COLUMNS:
            raise ValueError(f"{name} has an invalid row")
        identity = _text(row.get(key), f"{name} {key}")
        if identity in result:
            raise ValueError(f"{name} contains duplicate measurement IDs")
        result[identity] = row
    return result


def prepare_measurement_import(
    source: SherpaDataset,
    measurements: Sequence[Mapping[str, Any]],
    references: Sequence[Mapping[str, Any]],
    *,
    measurement_column: str,
    specimen_column: str,
    step_column: str,
    selected_step: str,
    target_column: str,
    target_units: str,
    annotation_columns: Sequence[str] = (),
) -> SherpaDataset:
    """Join exact IDs, explicitly map specimen identity and declare one response.

    Inputs contain exactly one selected step and exactly the source observations;
    this function never silently filters, sorts or joins different datasets.
    Raw CSV sources need an explicit sample/sample_id column matching the chosen
    measurement IDs. Already governed or supervised sources must be rebound
    through their existing authorities instead of rewritten by this adapter.
    """
    for name, value in (
        ("measurement_column", measurement_column),
        ("specimen_column", specimen_column),
        ("step_column", step_column),
        ("selected_step", selected_step),
        ("target_column", target_column),
        ("target_units", target_units),
    ):
        _text(value, name)
    if len({measurement_column, specimen_column, step_column, target_column}) != 4:
        raise ValueError("Identity, specimen, step and response columns must be distinct")
    columns = list(annotation_columns)
    if len(set(columns)) != len(columns) or len(columns) > MAX_MEASUREMENT_COLUMNS - 4:
        raise ValueError("Annotation columns must be unique and bounded")
    for column in columns:
        _text(column, "annotation column")
    if target_column in {"sample_id", "specimen_id", *columns}:
        raise ValueError("The response cannot also be an identity or observation annotation")
    if not isinstance(source, SherpaDataset) or len(source.shape) != 2:
        raise ValueError("Import requires one two-dimensional SherpaDataset")
    axis = source.feature_axis
    if not isinstance(axis, SpectralAxis) or axis.values is None:
        raise ValueError("Import requires an explicit shared spectral axis")
    grid = np.asarray(axis.values)
    if grid.size < 2 or not np.isfinite(grid).all() or not (np.all(np.diff(grid) > 0) or np.all(np.diff(grid) < 0)):
        raise ValueError("The shared spectral axis must be finite and strictly monotonic")
    if not axis.units or not np.isfinite(source.X).all():
        raise ValueError("Import requires explicit spectral-axis units and finite spectra")
    if (
        source.target is not None
        or source.target_context != TargetContext()
        or source.meta.get("source_collection")
        or source.meta.get("supervision_binding")
        or source.get_extra("properties")
    ):
        raise ValueError("Import requires a target-free, unbound spectral source without response properties")
    source_axis = source.sample_axis
    if source_axis is None or source_axis.classes is not None:
        raise ValueError("Import requires explicit source observation identities without class labels")
    identities = sample_ids(source)
    if identities is None:
        identities = list(source_axis.labels or [])
    if len(identities) != source.n_samples or len(set(identities)) != source.n_samples:
        raise ValueError("Source observation identities must be unique and complete")
    for identity in identities:
        _text(identity, "source measurement ID")
    if list(source_axis.labels or []) != identities:
        raise ValueError("Source sample labels must match the explicit measurement IDs for grouped source binding")
    measured = _index(measurements, measurement_column, "Measurements")
    reference = _index(references, measurement_column, "References")
    if set(measured) != set(identities) or set(reference) != set(identities):
        raise ValueError("Measurements and references must match the exact source measurement IDs")
    if any(_text(row.get(step_column), step_column) != selected_step for row in measured.values()):
        raise ValueError("Measurements must contain exactly the selected step; select one step before import")
    specimen_values = [_text(measured[key].get(specimen_column), specimen_column) for key in identities]
    table: dict[str, list[Any]] = {
        "sample_id": identities,
        "specimen_id": specimen_values,
    }
    for column in dict.fromkeys([measurement_column, specimen_column, step_column, *columns]):
        values = [lossless_sample_table_scalar(measured[key].get(column), max_text_chars=4096) for key in identities]
        if column in table and table[column] != values:
            raise ValueError(f"Column {column!r} conflicts with canonical observation identity")
        if any(column not in measured[key] for key in identities):
            raise ValueError(f"Selected annotation column {column!r} is missing")
        table[column] = values
    responses = []
    for key in identities:
        response = reference[key].get(target_column)
        if isinstance(response, bool) or response is None or (isinstance(response, str) and not response.strip()):
            raise ValueError("Every measurement requires a finite continuous reference response")
        try:
            numeric = float(response)
        except (TypeError, ValueError) as exc:
            raise ValueError("Every measurement requires a finite continuous reference response") from exc
        if not np.isfinite(numeric):
            raise ValueError("Every measurement requires a finite continuous reference response")
        responses.append(numeric)
    for column, values in (source_axis.sample_table or {}).items():
        if column in table and list(values) != table[column]:
            raise ValueError(f"Import conflicts with existing sample column {column!r}")
        if column == target_column:
            raise ValueError("The source sample table already contains the reference response")
        table[column] = list(values)
    # The existing explicit target/group binder reads its selected response
    # from the typed sample table when groups are selected. Keep that exact
    # response alongside its native target projection; neither is part of X.
    table[target_column] = responses

    result = source.copy()
    if source.domain.expected_units is not None and source.domain.expected_units != axis.units:
        raise ValueError("Declared domain units conflict with the shared spectral axis")
    result.domain = source.domain.model_copy(update={"expected_units": axis.units})
    result.sample_axis = SampleAxis(**{**source_axis.model_dump(), "sample_table": table})
    result.target = np.asarray(responses, dtype=np.float64)
    result.target_context = TargetContext(
        target_type="continuous",
        target_name=target_column,
        target_names=[target_column],
        target_units=target_units,
        target_units_by_name={target_column: target_units},
    )
    # A normal provenance entry binds only admitted, joined inputs. Unselected
    # reference answers do not enter predictors, annotations or provenance.
    admitted = {
        "measurement_column": measurement_column,
        "specimen_column": specimen_column,
        "step_column": step_column,
        "selected_step": selected_step,
        "target_column": target_column,
        "target_units": target_units,
        "sample_table": table,
        "responses": responses,
    }
    digest = hashlib.sha256(
        json.dumps(admitted, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    result.provenance.append(
        op_id="import.measurements",
        parameters={
            "source_scientific_digest": source.scientific_digest,
            "joined_input_sha256": digest,
            "measurement_column": measurement_column,
            "specimen_column": specimen_column,
            "step_column": step_column,
            "selected_step": selected_step,
            "target_column": target_column,
            "target_units": target_units,
        },
        input_shape=tuple(source.shape),
        output_shape=tuple(result.shape),
    )
    return result
