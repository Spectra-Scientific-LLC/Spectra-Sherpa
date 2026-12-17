"""Bounded projections of the canonical gas-phase labels for My Dataset."""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from threading import RLock

import numpy as np

from spectra_sherpa.app.services.dag.nodes.bosch_phases import PHASE_LABELS, apply_phase_labels, phase_projection
from spectra_sherpa.io.bosch_netcdf import bosch_phase_observations
from spectra_sherpa.io.registry import builtin_registry


def _identity(path: Path) -> tuple:
    stat = path.stat()
    return str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino, stat.st_dev


_wafer_cache = OrderedDict()
_wafer_cache_lock = RLock()
_wafer_cache_bytes = 512 * 1024**2


@lru_cache(maxsize=32)
def _verified_process(identity, expected_sha256):
    if builtin_registry.inspect(Path(identity[0])).source_members[0].sha256 != expected_sha256:
        raise ValueError("Process companion changed; refresh the processing-step inventory")
    if _identity(Path(identity[0])) != identity:
        raise ValueError("Process companion changed during verification")


def _wafer_page(path, asset_id, expected_sha256, selected, *, cache_full=True):
    identity = _identity(path)
    dictionary = files("spectra_sherpa").joinpath("data", "bosch_netcdf", "Dictionary_OES.nc")
    dictionary_sha = hashlib.sha256(dictionary.read_bytes()).hexdigest()
    key = (identity, asset_id, expected_sha256, dictionary_sha)
    sparse_key = (*key, tuple(int(i) for i in selected))
    with _wafer_cache_lock:
        dataset = _wafer_cache.get(key)
        if dataset is None and sparse_key in _wafer_cache:
            _wafer_cache.move_to_end(sparse_key)
            page = _wafer_cache[sparse_key].copy()
            if _identity(path) != identity:
                raise ValueError("Daily source changed during preview")
            return page
        if dataset is None:
            result = builtin_registry.ingest(
                path, asset_id=asset_id, **({} if cache_full else {"rows": tuple(int(i) for i in selected)})
            )
            if result.source_members[0].sha256 != expected_sha256 or _identity(path) != identity:
                raise ValueError("Daily source changed during preview")
            dataset = result.assets[0].dataset
            if not cache_full:
                size = dataset.X.nbytes
                if size <= _wafer_cache_bytes:
                    while _wafer_cache and sum(d.X.nbytes for d in _wafer_cache.values()) + size > _wafer_cache_bytes:
                        _wafer_cache.popitem(last=False)
                    _wafer_cache[sparse_key] = dataset
                return dataset.copy()
            size = dataset.X.nbytes
            if size <= _wafer_cache_bytes:
                while _wafer_cache and sum(d.X.nbytes for d in _wafer_cache.values()) + size > _wafer_cache_bytes:
                    _wafer_cache.popitem(last=False)
                _wafer_cache[key] = dataset
        else:
            _wafer_cache.move_to_end(key)
        page = dataset[selected, :]
        page.set_extra("bosch.source_row_indices", [int(i) for i in selected])
        if _identity(path) != identity:
            raise ValueError("Daily source changed during preview")
        return page


@lru_cache(maxsize=6)
def _catalog(daily_identity, process_identity):
    daily_path, process_path = Path(daily_identity[0]), Path(process_identity[0])
    observations = bosch_phase_observations(daily_path)
    date_prefix = "Day_" + observations["date"].replace("-", "_") + "_"
    wafers, private, process_sha = [], {}, None
    for group in observations["groups"]:
        name = group["asset_id"]
        process_group = date_prefix + name
        result = builtin_registry.ingest(process_path, asset_id=process_group)
        if result.format_id != "bosch-netcdf" or result.assets[0].dataset.data_role != "X_features":
            raise ValueError("The required companion must contain BOSCH process gas-flow groups")
        current_sha = result.source_members[0].sha256
        if process_sha is not None and current_sha != process_sha:
            raise ValueError("Process companion changed while phase labels were being built")
        process_sha = current_sha
        times = group["times"]
        try:
            labels, alignment = phase_projection(times, group["signal"], result.assets[0].dataset)
        except ValueError as exc:
            wafers.append({"asset_id": name, "steps": [], "refusal": str(exc), "alignment": None})
            continue
        steps = []
        for key, label in PHASE_LABELS.items():
            mask = labels == key
            if not mask.any():
                continue
            # Split at missing optical samples; a range never hides an optical
            # recording gap larger than one second.
            intervals = []
            selected = np.flatnonzero(mask)
            cuts = np.flatnonzero((np.diff(selected) != 1) | (np.diff(times[selected]) > 1)) + 1
            for run in np.split(selected, cuts):
                intervals.append(
                    {
                        "first_acquisition": int(run[0]) + 1,
                        "last_acquisition": int(run[-1]) + 1,
                        "start_time": float(times[run[0]]),
                        "end_time": float(times[run[-1]]),
                        "acquisition_count": len(run),
                    }
                )
            steps.append({"step_id": key, "label": label, "acquisition_count": int(mask.sum()), "intervals": intervals})
        wafers.append({"asset_id": name, "steps": steps, "alignment": alignment, "refusal": None})
        private[name] = {"times": times, "labels": labels}
    return {
        "source_sha256": observations["source_sha256"],
        "process_sha256": process_sha,
        "date": observations["date"],
        "lot": observations["lot"],
        "wafers": wafers,
        "unrecorded_protocol_steps": [
            "Initial chamber preparation (2-minute plasmas, dummy BOSCH, EPD clean, 30-minute break)",
            "Conditioning repetitions (O₂, O₂/SF₆, 4-minute breaks)",
        ],
        "warnings": [
            "Phase clocks are estimated from gas/OES correlation, not a shared declared epoch.",
            "Transition edges within one process sampling interval are excluded from etch/passivation.",
            (
                "Gas1 identity is unconfirmed; do not treat the tentative O2 mapping as a verified assignment. "
                "EPD control is not established."
            ),
        ],
        "_private": private,
    }


def phase_catalog(daily_path: Path, process_path: Path) -> dict:
    return _catalog(_identity(daily_path), _identity(process_path))


def matched_transition_range(labels, before, after, occurrence):
    """Select the nth recorded transition with exactly these neighboring phases."""
    if before not in PHASE_LABELS or after not in PHASE_LABELS or not isinstance(occurrence, int) or occurrence < 1:
        raise ValueError("Choose neighboring phases and a positive transition occurrence")
    labels = np.asarray(labels, dtype=object)
    edges = np.flatnonzero(np.r_[True, labels[1:] != labels[:-1], True])
    runs = [(int(a), int(b), str(labels[a])) for a, b in zip(edges[:-1], edges[1:])]
    matches = [
        (a, b)
        for i, (a, b, phase) in enumerate(runs)
        if phase == "transition"
        and i > 0
        and i + 1 < len(runs)
        and runs[i - 1][2] == before
        and runs[i + 1][2] == after
    ]
    if occurrence > len(matches):
        raise ValueError(f"Transition {before} → {after} #{occurrence} is not recorded ({len(matches)} available)")
    return matches[occurrence - 1]


def step_preview(
    daily_path: Path,
    process_path: Path,
    *,
    asset_id: str,
    step_id: str,
    source_sha256: str,
    process_sha256: str,
    max_rows: int = 4,
    page_offset: int = 0,
    page_size: int = 128,
    retained_catalog: dict | None = None,
    transition_before: str | None = None,
    transition_after: str | None = None,
    transition_occurrence: int | None = None,
    acquisition_numbers: list[int] | None = None,
):
    if not 0 <= max_rows <= 100_000:
        raise ValueError("Select zero for all acquisitions, or a positive acquisition limit")
    catalog = retained_catalog if retained_catalog is not None else phase_catalog(daily_path, process_path)
    if catalog["source_sha256"] != source_sha256 or catalog["process_sha256"] != process_sha256:
        raise ValueError("Sources changed; refresh the processing-step inventory")
    _verified_process(_identity(process_path), process_sha256)
    group = catalog["_private"].get(asset_id)
    if group is None or step_id not in PHASE_LABELS:
        raise ValueError("Select an aligned wafer and recorded processing step")
    from spectra_sherpa.app.services.bosch_label_corrections import apply_corrections, load_corrections

    corrections = load_corrections(daily_path.parent.parent, int(catalog.get("_file_id", 0)), source_sha256)
    reviewed_labels = np.asarray(apply_corrections(group["labels"], corrections, asset_id), dtype=object)
    rows = np.flatnonzero(reviewed_labels == step_id)
    if any(v is not None for v in (transition_before, transition_after, transition_occurrence)):
        if step_id != "transition" or any(
            v is None for v in (transition_before, transition_after, transition_occurrence)
        ):
            raise ValueError("A matched transition needs both neighboring phases and its occurrence number")
        start, stop = matched_transition_range(
            reviewed_labels, transition_before, transition_after, transition_occurrence
        )
        rows = np.arange(start, stop)
    if acquisition_numbers is not None:
        requested = np.asarray(acquisition_numbers, dtype=int) - 1
        if len(set(acquisition_numbers)) != len(acquisition_numbers) or not np.isin(requested, rows).all():
            raise ValueError("Snapshot acquisitions are outside the selected reviewed step")
        rows = np.sort(requested)
    if not len(rows):
        raise ValueError("The selected wafer has no acquisitions for this processing step")
    selected = (
        rows[page_offset : page_offset + page_size]
        if max_rows == 0
        else rows[np.unique(np.linspace(0, len(rows) - 1, min(max_rows, len(rows))).astype(int))]
    )
    source_dataset = _wafer_page(
        daily_path, asset_id, source_sha256, selected, cache_full=max_rows == 0 and len(rows) > 16
    )
    alignment = next(wafer["alignment"] for wafer in catalog["wafers"] if wafer["asset_id"] == asset_id)
    dataset = apply_phase_labels(source_dataset, reviewed_labels[selected], alignment, node_id="upload-phase-preview")
    if transition_occurrence is not None and max_rows == 3:
        # Display labels name the sample position; immutable sample_id values remain intact.
        positions = ["Beginning", "Middle", "End"] if len(selected) == 3 else [f"Frame {int(i) + 1}" for i in selected]
        from spectra_sherpa.app.lib.axes import SampleAxis

        axis = dataset.sample_axis.model_dump()
        axis["labels"] = [f"{position} · {label}" for position, label in zip(positions, axis["labels"])]
        dataset.sample_axis = SampleAxis(**axis)
    dataset.set_extra(
        "bosch.phase_selection",
        {
            "step_id": step_id,
            "process_sha256": process_sha256,
            "selected_acquisition_count": len(rows),
            "preview_acquisitions": len(selected),
            "method": (
                "All selected acquisitions; no averaging"
                if max_rows == 0
                else "Evenly spaced original acquisitions; no averaging"
            ),
        },
    )
    return dataset, len(rows)


def save_phase_catalog(experiment_root: Path, file_id: int, process_file_id: int, catalog: dict) -> Path:
    """Retain the upload-time labels; My Dataset never estimates new boundaries."""
    import hashlib
    import json

    from spectra_sherpa.app.services.dag.nodes import bosch_phases

    directory = experiment_root / ".bosch-phases"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{file_id}.json"
    retained = {key: value for key, value in catalog.items() if key != "_private"}
    retained["process_file_id"] = process_file_id
    retained["_private"] = {name: {"labels": group["labels"].tolist()} for name, group in catalog["_private"].items()}
    receipt = {
        "schema_version": 1,
        "file_id": file_id,
        "algorithm_sha256": hashlib.sha256(Path(bosch_phases.__file__).read_bytes()).hexdigest(),
        "catalog": retained,
    }
    from spectra_sherpa.app.lib.dataset_view_receipts import receipt_sha256

    receipt["receipt_sha256"] = receipt_sha256(receipt)
    encoded = json.dumps(receipt, allow_nan=False)
    created = False
    try:
        with destination.open("x", encoding="utf-8") as stream:
            created = True
            stream.write(encoded)
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
    return destination


def load_phase_catalog(experiment_root: Path, file_id: int) -> dict:
    import json

    path = experiment_root / ".bosch-phases" / f"{file_id}.json"
    if not path.is_file():
        raise ValueError("No saved processing steps. Prepare this daily file with Process_data.nc in Upload first.")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if receipt.get("schema_version") != 1 or receipt.get("file_id") != file_id:
        raise ValueError("Saved processing-step receipt is invalid")
    from spectra_sherpa.app.lib.dataset_view_receipts import receipt_sha256

    digest = receipt.pop("receipt_sha256", None)
    if digest != receipt_sha256(receipt):
        raise ValueError("Saved processing-step receipt changed")
    catalog = receipt["catalog"]
    catalog["_file_id"] = file_id
    for group in catalog["_private"].values():
        group["labels"] = np.asarray(group["labels"], dtype=object)
    return catalog
