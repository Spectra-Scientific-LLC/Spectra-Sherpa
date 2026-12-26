"""Bounded descriptive screens on the included rows of one local source."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import numpy as np

from spectra_sherpa.app.lib.sample_identity import sample_ids
from spectra_sherpa.app.services.inspection_disclosure import Disclosure
from spectra_sherpa.core.specimen_independence import INDEPENDENT_IDENTITY_FIELDS, independence_preview

_MAX_ROWS = 50_000
_MAX_CELLS = 5_000_000
_MAX_CODES = 8
_FOLD_FIELDS = ("fold", "fold_id", "cv_fold", "source_fold")


def _label(value: Any) -> str:
    if value is None or isinstance(value, (float, np.floating)) and not np.isfinite(value):
        return ""
    return str(value).strip()


def _structure(table, group, target, target_type, n):
    preview = independence_preview(
        table, n_samples=n, target_type=target_type, target_names=[target], group_column=group
    )
    structure, splits = [], []
    for field in INDEPENDENT_IDENTITY_FIELDS:
        if field not in table:
            continue
        labels = [_label(value) for value in table[field]]
        counts = Counter(filter(None, labels))
        structure.append(
            {
                "identity": field,
                "distinct": len(counts),
                "missing": labels.count(""),
                "repeated": sum(count > 1 for count in counts.values()),
                "min_scans": min(counts.values(), default=None),
                "max_scans": max(counts.values(), default=None),
            }
        )
        for column in dict.fromkeys((*_FOLD_FIELDS, group)):
            if column not in table or column == field:
                continue
            assignments = defaultdict(set)
            for label, value in zip(labels, table[column], strict=True):
                if label and (block := _label(value)):
                    assignments[label].add(block)
            splits.append(
                {
                    "identity": field,
                    "column": column if column in _FOLD_FIELDS else "selected_group",
                    "identities_assessed": len(assignments),
                    "identities_in_multiple_groups": sum(len(blocks) > 1 for blocks in assignments.values()),
                    "missing_group_rows": sum(not _label(value) for value in table[column]),
                }
            )
    return {
        "structure": structure,
        "splits": splits,
        "suggested_groups": preview["suggested_groups"],
        "grouping_checks": [item["code"] for item in preview["violations"]],
    }


def _spectra(x, observations):
    if x.ndim != 2 or not x.size or x.dtype.kind not in "iuf":
        return {"status": "requires_numeric_matrix"}
    finite = np.isfinite(x).all(axis=1)
    rows = x[finite]
    result = {"status": "checked", "nonfinite_rows": int((~finite).sum())}
    if not len(rows):
        return {**result, "status": "no_finite_rows"}
    # Compare exact rows before converting to float. No pairwise distance matrix.
    rows[rows == 0] = 0  # normalize signed zero on the private copy
    keys = np.ascontiguousarray(rows).view(np.dtype((np.void, rows.itemsize * rows.shape[1]))).ravel()
    _, inverse, counts = np.unique(keys, return_inverse=True, return_counts=True)
    duplicate = finite.copy()
    duplicate[finite] = counts[inverse.ravel()] > 1
    result["duplicate_sets"] = int((counts > 1).sum())
    result["duplicate_rows"] = observations(duplicate)
    if len(rows) < 8:
        return {**result, "scale_status": "requires_eight_finite_rows"}
    # Global normalization leaves ratios unchanged and prevents overflow when squaring.
    values = rows.astype(float, copy=False)
    values /= np.max(np.abs(values)) or 1.0
    np.square(values, out=values)
    rms = np.sqrt(np.mean(values, axis=1))
    median = np.median(rms)
    if not median:
        return {**result, "scale_status": "zero_median_rms"}
    scale = finite.copy()
    scale[finite] = (rms >= median * 4) | (rms <= median / 4)
    result.update(scale_status="checked", unusual_scale_rows=observations(scale))
    if np.any(rms <= median / 4):
        result["min_rms_over_median"] = round(float(rms.min() / median), 2)
    if np.any(rms >= median * 4):
        result["max_rms_over_median"] = round(float(rms.max() / median), 2)
    return result


def _target(values, batches, observations):
    present = [value for value in values if _label(value)]
    if any(
        isinstance(value, (bool, np.bool_)) or not isinstance(value, (float, int, np.integer, np.floating))
        for value in present
    ):
        return {"status": "non_numeric"}, {"status": "requires_numeric_target"}
    y = np.array([value if _label(value) else np.nan for value in values], dtype=float)
    finite = np.isfinite(y)
    result = {"missing": int((~finite).sum())}
    if finite.sum() < 8:
        return {**result, "status": "requires_eight_values"}, {"status": "insufficient_data"}
    y /= np.max(np.abs(y[finite])) or 1.0
    q1, q3 = np.percentile(y[finite], [25, 75])
    margin = 3 * (q3 - q1)
    if not margin:
        return {**result, "status": "zero_iqr"}, {"status": "zero_iqr"}
    extreme = (y < q1 - margin) | (y > q3 + margin)
    result.update(status="checked", extreme_rows=observations(extreme))
    if batches is None:
        return result, {"status": "no_batch_column"}
    # A single transcription error can dominate total variance. Disclose exactly
    # which population the descriptive variance fraction covers.
    groups = defaultdict(list)
    for i in np.flatnonzero(finite & ~extreme):
        if label := _label(batches[i]):
            groups[label].append(y[i])
    if len(groups) < 2 or min(map(len, groups.values())) < 3:
        return result, {"status": "requires_multiple_batches_with_three_rows_each"}
    pooled = np.concatenate(list(groups.values()))
    total = np.sum((pooled - pooled.mean()) ** 2)
    if not total:
        return result, {"status": "constant_target"}
    within = sum(np.sum((group - np.mean(group)) ** 2) for group in groups.values())
    fraction = np.clip(1 - within / total, 0, 1)
    return result, {
        "status": "checked",
        "batches": len(groups),
        "rows_after_removing_missing_and_extreme": len(pooled),
        "between_batch_fraction_of_target_variance": round(float(fraction), 4),
        "strong_association": bool(fraction >= 0.8),
    }


def examine(dataset, table: dict[str, list], selection: dict | None, disclosure: Disclosure) -> dict[str, Any]:
    """Return counts and bounded coded examples. Never return measurements or recorded labels."""
    n = int(dataset.n_samples)
    x = np.asarray(dataset.X)
    if n > _MAX_ROWS or x.size > _MAX_CELLS:
        return {"status": "size_limit", "max_rows": _MAX_ROWS, "max_cells": _MAX_CELLS}
    mask = getattr(dataset.sample_axis, "include_mask", None)
    included = np.ones(n, dtype=bool) if mask is None else np.asarray(mask, dtype=bool)
    if included.shape != (n,) or not x.ndim or len(x) != n:
        return {"status": "unaligned_source"}
    selection = selection or {}
    target, group = selection.get("target"), selection.get("group_column")
    target_type = selection.get("target_type")
    if not isinstance(target, str):
        target = None
    if not isinstance(group, str):
        group = None
    elif group:
        disclosure.grouping.add(group)
    fields = (*INDEPENDENT_IDENTITY_FIELDS, *_FOLD_FIELDS, "batch", "batch_id", group, target)
    indices = np.flatnonzero(included)
    columns = {
        name: [table[name][i] for i in indices] for name in fields if name and name in table and len(table[name]) == n
    }
    try:
        ids = sample_ids(dataset) if disclosure.kind("sample_id") == "coded" else None
    except ValueError:
        ids = None

    def observations(flagged):
        hits = np.flatnonzero(flagged)
        result = {"count": len(hits)}
        if ids and len(hits):
            result["example_codes"] = disclosure.values("sample_id", (ids[indices[i]] for i in hits[:_MAX_CODES]))
        return result

    target_result = {"status": "no_selected_target" if not target else "target_unavailable"}
    relationship = {"status": "requires_continuous_target"}
    if target in columns:
        if target_type == "continuous":
            batches = next((columns[key] for key in ("batch", "batch_id") if key in columns and key != target), None)
            target_result, relationship = _target(columns[target], batches, observations)
        else:
            target_result = {"status": "requires_continuous_target"}
    return {
        "status": "examined",
        "included": len(indices),
        "excluded": n - len(indices),
        **_structure(columns, group, target, target_type, len(indices)),
        "target": target_result,
        "batch_relationship": relationship,
        "spectra": (
            _spectra(x[included], observations) if dataset.data_role == "X_spectra" else {"status": "not_spectra"}
        ),
        "readiness": {
            "axis_units_missing": not bool(_label(getattr(dataset.feature_axis, "units", None))),
            "technique_missing": _label(dataset.domain.technique).lower() in {"", "unknown", "generic"},
        },
        "limitations": [
            "For unseen specimens, keep repeated identities together. Recorded groups are not executed splits. "
            "Preserve published folds when reproducing a study and report any overlap.",
            "Finite spectra only. Exact duplicates and RMS at least four times or at most a quarter of the median.",
            "Extreme continuous targets lie beyond the quartiles by more than three interquartile ranges.",
            "Batch association uses complete non-extreme rows. At least 80% between-batch variance is flagged. "
            "Repeated rows contribute separately. Association does not establish causation.",
        ],
    }
