"""A read-only projection of scalar observations already present in the dataset."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np


def recorded_columns(dataset: Any) -> dict[str, list[Any]]:
    """Return detached, row-aligned columns. Only the typed axis supplies identity.

    Properties survive selection of a single response. Unlike the sample table,
    they can also survive slicing *unsliced*. Use captured source row identities
    when present, never a positional guess for a filtered or reordered cohort.
    """
    axis = getattr(dataset, "sample_axis", None)
    table = getattr(axis, "sample_table", None) or {}
    count = getattr(dataset, "n_samples", None)
    columns: dict[str, list[Any]] = {}
    if not isinstance(table, Mapping):
        return columns
    for name, values in table.items():
        column = _column(name, values, count)
        if column is not None:
            columns[name] = column
    get_extra = getattr(dataset, "get_extra", None)
    properties = get_extra("properties") if callable(get_extra) else None
    if not isinstance(properties, Mapping) or not properties or count is None:
        return columns

    rows = get_extra("source_observations")
    indices = None
    if rows is not None and "sample_id" in table:
        ids = columns.get("sample_id")
        if ids is None or not isinstance(rows, list):
            return columns
        positions = {
            row["sample_id"]: i
            for i, row in enumerate(rows)
            if isinstance(row, Mapping) and isinstance(row.get("sample_id"), str) and row.get("source_row") == i
        }
        if len(positions) != len(rows) or any(sample not in positions for sample in ids):
            return columns
        indices = [positions[sample] for sample in ids]
        count = len(rows)
    for name, values in properties.items():
        if name in table or name == "sample_id":
            continue
        column = _column(name, values, count)
        if column is not None:
            columns[name] = column if indices is None else [column[i] for i in indices]
    return columns


def _column(name: object, values: Any, count: int | None) -> list[Any] | None:
    if not isinstance(name, str) or not name.strip():
        return None
    if isinstance(values, np.ndarray):
        if values.ndim != 1:
            return None
        values = values.tolist()
    if not isinstance(values, (list, tuple)) or (count is not None and len(values) != count):
        return None
    if any(
        value is not None and not isinstance(value, (str, int, float, np.integer, np.floating, np.bool_))
        for value in values
    ):
        return None
    return list(values)


def numeric_column(values: list[Any]) -> bool:
    """Require numeric observations without parsing text identifiers as numbers."""
    return any(v is not None for v in values) and all(
        v is None or (isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool)) for v in values
    )
