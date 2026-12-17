"""Source-bound, reviewed spectral labels; original phase receipts stay intact."""

import json
import os
import tempfile
import threading
from functools import wraps
from pathlib import Path

from spectra_sherpa.app.lib.dataset_view_receipts import receipt_sha256
from spectra_sherpa.app.services.dag.nodes.bosch_phases import PHASE_LABELS
from spectra_sherpa.io.bosch_netcdf import bosch_oes_arrays

LABELS = {**PHASE_LABELS, "background_like": "Reviewed background-like spectrum"}


def load_corrections(root: Path, file_id: int, source_sha256: str):
    path = root / ".bosch-label-corrections" / f"{file_id}.json"
    if not path.exists():
        return []
    receipt = json.loads(path.read_text())
    checksum = receipt.pop("receipt_sha256", None)
    if checksum != receipt_sha256(receipt) or receipt["source_sha256"] != source_sha256:
        raise ValueError("Reviewed label source or integrity changed")
    return receipt["corrections"]


def apply_corrections(labels, corrections, asset_id):
    result = list(labels)
    for row in corrections:
        if row["asset_id"] == asset_id:
            first = row["acquisition"] - 1
            last = row.get("last_acquisition", row["acquisition"])
            result[first:last] = [row["label"]] * (last - first)
    return result


_review_lock = threading.RLock()


def _serialized_review(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with _review_lock:
            return function(*args, **kwargs)

    return wrapped


@_serialized_review
def save_correction(path, retained, root, file_id, asset_id, acquisition, label, reason, user_id):
    if label not in LABELS or not reason.strip():
        raise ValueError("Select a spectral label and give a review reason")
    if asset_id not in retained["_private"] or not 1 <= acquisition <= len(retained["_private"][asset_id]["labels"]):
        raise ValueError("Acquisition is outside this recording")
    with bosch_oes_arrays(path) as (source, inventory, nc, decoder, dictionary_hash):
        if source.member().sha256 != retained["source_sha256"]:
            raise ValueError("Daily source changed")
        timestamp = float(nc[asset_id]["times"][acquisition - 1])
    corrections = load_corrections(root, file_id, retained["source_sha256"])
    from datetime import datetime, timezone

    corrections.append(
        dict(
            asset_id=asset_id,
            acquisition=acquisition,
            timestamp=timestamp,
            original_label=str(retained["_private"][asset_id]["labels"][acquisition - 1]),
            label=label,
            reason=reason.strip(),
            reviewer_user_id=user_id,
            reviewed_at=datetime.now(timezone.utc).isoformat(),
        )
    )
    receipt = dict(source_sha256=retained["source_sha256"], file_id=file_id, corrections=corrections)
    receipt["receipt_sha256"] = receipt_sha256(receipt)
    folder = root / ".bosch-label-corrections"
    folder.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(receipt, allow_nan=False))
    os.replace(temporary, folder / f"{file_id}.json")
    return corrections


def shifted_boundary(labels, boundary, shift):
    """Move the start of the right-hand interval, without consuming a neighbor."""
    if not isinstance(shift, int) or shift == 0:
        raise ValueError("Frame shift must be a nonzero integer")
    n = len(labels)
    if not 2 <= boundary <= n or labels[boundary - 2] == labels[boundary - 1]:
        raise ValueError("Selected acquisition is no longer a phase boundary; refresh the intervals")
    left, right = labels[boundary - 2], labels[boundary - 1]
    start = boundary - 2
    while start > 0 and labels[start - 1] == left:
        start -= 1
    end = boundary - 1
    while end + 1 < n and labels[end + 1] == right:
        end += 1
    target = boundary + shift
    if not start + 2 <= target <= end + 1:
        raise ValueError("Shift would remove or cross a neighboring interval")
    first, last = sorted((boundary, target))
    return first, last - 1, str(right if shift < 0 else left)


@_serialized_review
def save_boundary(path, retained, root, file_id, asset_id, boundary, shift, reason, user_id):
    from datetime import datetime, timezone

    if not reason.strip() or asset_id not in retained["_private"]:
        raise ValueError("Select a recording and give an evidence-based review reason")
    corrections = load_corrections(root, file_id, retained["source_sha256"])
    labels = apply_corrections(retained["_private"][asset_id]["labels"], corrections, asset_id)
    first, last, label = shifted_boundary(labels, boundary, shift)
    with bosch_oes_arrays(path) as (source, inventory, nc, decoder, dictionary_hash):
        if source.member().sha256 != retained["source_sha256"]:
            raise ValueError("Daily source changed")
        times = nc[asset_id]["times"]
        # A frame shift must not bridge a gap in optical acquisition.
        import numpy as np

        if np.any(np.diff(times[max(0, first - 2) : min(len(times), last + 1)]) > 1):
            raise ValueError("Boundary shift crosses an unrecorded time gap")
        timestamp = float(times[first - 1])
    corrections.append(
        dict(
            kind="boundary_shift",
            asset_id=asset_id,
            acquisition=first,
            last_acquisition=last,
            timestamp=timestamp,
            original_label=str(labels[first - 1]),
            label=label,
            boundary_before=boundary,
            boundary_after=boundary + shift,
            frame_shift=shift,
            reason=reason.strip(),
            reviewer_user_id=user_id,
            reviewed_at=datetime.now(timezone.utc).isoformat(),
        )
    )
    receipt = dict(source_sha256=retained["source_sha256"], file_id=file_id, corrections=corrections)
    receipt["receipt_sha256"] = receipt_sha256(receipt)
    folder = root / ".bosch-label-corrections"
    folder.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(receipt, allow_nan=False))
    os.replace(temporary, folder / f"{file_id}.json")
    return corrections


def reviewed_catalog(catalog, root, file_id, daily_path=None):
    """Rebuild public interval counts from the same overlay used by both plots."""
    import copy

    import numpy as np

    corrections = load_corrections(root, file_id, catalog["source_sha256"])
    result = copy.deepcopy(catalog)
    affected = {r["asset_id"] for r in corrections}
    recorded_times = {}
    if any("times" not in catalog["_private"][asset] for asset in affected):
        if daily_path is None:
            raise ValueError("Daily source is required to timestamp reviewed boundaries")
        with bosch_oes_arrays(daily_path) as (source, inventory, nc, decoder, dictionary_hash):
            if source.member().sha256 != catalog["source_sha256"]:
                raise ValueError("Daily source changed")
            recorded_times = {asset: nc[asset]["times"][:] for asset in affected}
    for wafer in result["wafers"]:
        group = catalog["_private"].get(wafer["asset_id"])
        if group is None or wafer["asset_id"] not in affected:
            continue
        labels = np.asarray(apply_corrections(group["labels"], corrections, wafer["asset_id"]), dtype=object)
        times = np.asarray(group.get("times", recorded_times.get(wafer["asset_id"])))
        steps = []
        for phase, name in LABELS.items():
            selected = np.flatnonzero(labels == phase)
            if not len(selected):
                continue
            cuts = np.flatnonzero((np.diff(selected) != 1) | (np.diff(times[selected]) > 1)) + 1
            intervals = [
                dict(
                    first_acquisition=int(run[0]) + 1,
                    last_acquisition=int(run[-1]) + 1,
                    start_time=float(times[run[0]]),
                    end_time=float(times[run[-1]]),
                    acquisition_count=len(run),
                )
                for run in np.split(selected, cuts)
            ]
            steps.append(dict(step_id=phase, label=name, acquisition_count=len(selected), intervals=intervals))
        wafer["steps"] = sorted(steps, key=lambda s: s["intervals"][0]["first_acquisition"])
    return result
