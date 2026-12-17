"""Observed full-spectrum checks around a reviewed boundary, retaining every frame."""

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from spectra_sherpa.app.lib.dataset_view_receipts import receipt_sha256
from spectra_sherpa.app.lib.pca import PCAExtract
from spectra_sherpa.app.services.bosch_label_corrections import apply_corrections, load_corrections
from spectra_sherpa.app.services.bosch_pca_review import _classifier, load_review
from spectra_sherpa.app.services.bosch_step_comparison import _wafer_page


def spectral_change_point(scores, minimum_side=5):
    """Single two-mean split; label-free descriptive evidence, not an RF timestamp."""
    n = len(scores)
    if n < 2 * minimum_side:
        raise ValueError("Not enough spectra on both sides")
    sums = np.cumsum(scores, axis=0)
    candidates = np.arange(minimum_side, n - minimum_side + 1)
    left = sums[candidates - 1] / candidates[:, None]
    right = (sums[-1] - sums[candidates - 1]) / (n - candidates)[:, None]
    improvement = candidates * (n - candidates) / n * np.sum((left - right) ** 2, axis=1)
    best = int(candidates[np.argmax(improvement)])
    total = float(np.sum((scores - scores.mean(axis=0)) ** 2))
    return best, float(np.max(improvement) / total) if total > 0 else 0.0


def verify_boundary(path, retained, root, file_id, asset_id, boundary):
    original = retained["_private"].get(asset_id)
    if original is None:
        raise ValueError("Select a retained wafer recording")
    corrections = load_corrections(root, file_id, retained["source_sha256"])
    reviewed = np.asarray(apply_corrections(original["labels"], corrections, asset_id), dtype=object)
    if not 2 <= boundary <= len(reviewed) or reviewed[boundary - 2] == reviewed[boundary - 1]:
        raise ValueError("Select a current phase boundary")
    review = load_review(root, file_id, retained["source_sha256"])
    with np.load(root / ".bosch-pca" / f"{file_id}-{review['review_id']}.npz", allow_pickle=False) as stored:
        arrays = {k: stored[k] for k in stored.files}
    fit = PCAExtract.from_artifact(review["model_metadata"], arrays)
    # Current wafer contributes no KNN training seeds to its own verification.
    train = np.asarray([a["wafer"] != asset_id for a in review["anchors"]])
    scores_train, labels_train = arrays["knn_scores"][train], arrays["knn_labels"][train]
    if len(scores_train) < 7:
        raise ValueError("Not enough anchors from other wafers")
    knn = _classifier(scores_train, labels_train)
    left = boundary - 2
    left_phase = reviewed[left]
    while left > 0 and reviewed[left - 1] == left_phase:
        left -= 1
    if left_phase == "transition" and left > 0:
        preceding = reviewed[left - 1]
        while left > 0 and reviewed[left - 1] == preceding:
            left -= 1
    right = boundary - 1
    right_phase = reviewed[right]
    while right + 1 < len(reviewed) and reviewed[right + 1] == right_phase:
        right += 1
    if right_phase == "transition" and right + 1 < len(reviewed):
        following = reviewed[right + 1]
        while right + 1 < len(reviewed) and reviewed[right + 1] == following:
            right += 1
    first, stop = max(left, boundary - 41), min(right + 1, boundary + 40)
    selected = np.arange(first, stop)
    dataset = _wafer_page(path, asset_id, retained["source_sha256"], selected, cache_full=False)
    x = np.asarray(dataset.X, dtype=float)
    times = np.asarray(dataset.sample_axis.values)
    if np.any(np.diff(times) > 1):
        raise ValueError("This window crosses an unrecorded time gap; verify the recorded sides separately")
    scores = fit.transform(x)
    probabilities = knn.predict_proba(scores)
    predicted = knn.classes_[probabilities.argmax(axis=1)]
    votes = probabilities.max(axis=1)
    split, explained = spectral_change_point(scores)
    rows = [
        dict(
            acquisition=int(i + 1),
            timestamp=float(times[j]),
            original_label=str(original["labels"][i]),
            reviewed_label=str(reviewed[i]),
            spectral_match=str(predicted[j]),
            vote_fraction=float(votes[j]),
            pc1=float(scores[j, 0]),
            pc2=float(scores[j, 1]),
        )
        for j, i in enumerate(selected)
    ]
    side_summary = []
    for phase in dict.fromkeys(reviewed[selected]):
        mask = reviewed[selected] == phase
        names, counts = np.unique(predicted[mask], return_counts=True)
        side_summary.append(
            dict(
                phase=str(phase),
                frames=int(mask.sum()),
                matches={str(k): int(v) for k, v in zip(names, counts)},
                unanimous=int((votes[mask] == 1).sum()),
            )
        )
    report = dict(
        source_sha256=retained["source_sha256"],
        review_id=review["review_id"],
        corrections_sha256=receipt_sha256(dict(corrections=corrections)),
        asset_id=asset_id,
        boundary=boundary,
        window_first=first + 1,
        window_last=stop,
        features=x.shape[1],
        components=fit.n_components,
        reference_wafer_excluded=asset_id,
        reference_frames=int(train.sum()),
        change_acquisition=int(selected[split] + 1),
        change_timestamp=float(times[split]),
        split_variance_fraction=explained,
        summary=side_summary,
        rows=rows,
        limitation=(
            "Spectral similarity to gas/time seeds, not independent recipe truth. "
            "The label-free split locates the strongest change in this local window; "
            "it does not prove RF switching time or constant intensity."
        ),
        verified_at=datetime.now(timezone.utc).isoformat(),
    )
    report["receipt_sha256"] = receipt_sha256(report)
    folder = root / ".bosch-boundary-checks"
    folder.mkdir(exist_ok=True)
    destination = folder / f"{file_id}-{asset_id}-{boundary}.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(report, allow_nan=False))
    os.replace(temporary, destination)
    return report
