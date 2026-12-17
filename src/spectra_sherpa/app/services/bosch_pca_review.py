"""PCA-score label proposals for recorded plasma frames; recipe labels stay immutable.

Fits use the canonical Sherpa PCA and KNN authorities. Gas/time labels are
training seeds, not ground truth. Background seeds serve rejection only.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np

from spectra_sherpa.app.lib.pca import fit_pca
from spectra_sherpa.app.services.dag.nodes.classification.knn_core import build_knn_estimator
from spectra_sherpa.io.bosch_netcdf import bosch_oes_arrays

PLASMA = ("etch", "passivation", "gas1_plasma")
IGNORE = ("break", "stabilization", "unmapped")
PARAMETERS = {
    "components": 8,
    "neighbors": 7,
    "anchors_per_class_per_wafer": 40,
    "minimum_vote": 1.0,
    "distance_quantile": 0.99,
    "residual_quantile": 0.995,
}


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _classifier(scores, labels):
    return build_knn_estimator(n_neighbors=7, weights="uniform", metric="euclidean", scale=False).fit(scores, labels)


def _anchor_rows(labels):
    result = {}
    for phase in (*PLASMA, "background"):
        rows = np.flatnonzero(labels == phase)
        if len(rows) >= 10:
            result[phase] = rows[np.unique(np.linspace(0, len(rows) - 1, min(40, len(rows))).astype(int))]
    return result


def _propose(original, predicted, vote, distance, residual, distance_limit, residual_limit):
    # Do not reassign RF-off/background-like or process-uncovered frames to a gas.
    eligible = ~np.isin(original, IGNORE) & np.isin(predicted, PLASMA)
    accepted = eligible & (vote >= PARAMETERS["minimum_vote"]) & (distance <= distance_limit)
    accepted &= residual <= residual_limit
    labels = original.copy()
    labels[accepted] = predicted[accepted]
    return labels, accepted & (labels != original), eligible & ~accepted


def compute_review(path: Path, retained: dict, root: Path, file_id: int):
    xs, ys, wafer_ids, identities = [], [], [], []
    with bosch_oes_arrays(path) as (source, inventory, nc, decoder, dictionary_hash):
        if source.member().sha256 != retained["source_sha256"]:
            raise ValueError("Daily source changed since import")
        wavelengths = None
        for wi, asset in enumerate(inventory.assets):
            name = asset["asset_id"]
            grid = np.asarray(nc[name]["wavelengths"][:])
            if wavelengths is not None and not np.array_equal(grid, wavelengths):
                raise ValueError("PCA review requires the same wavelength grid in every recording group")
            wavelengths = grid
            labels = np.asarray(retained["_private"][name]["labels"], dtype=object).copy()
            if len(labels) != asset["shape"][0]:
                raise ValueError("Saved labels do not match the acquisition count")
            labels[np.isin(labels, ["break", "stabilization"])] = "background"
            for phase, rows in _anchor_rows(labels).items():
                codes = np.asarray(nc[name]["data"][rows, :])
                if codes.max() >= len(decoder):
                    raise ValueError("Spectral code exceeds the decoding dictionary")
                xs.extend(decoder[codes])
                ys.extend([phase] * len(rows))
                wafer_ids.extend([wi] * len(rows))
                identities.extend((name, int(row) + 1) for row in rows)
        x, y, wafers = np.asarray(xs, dtype=float), np.asarray(ys), np.asarray(wafer_ids)
        if len(x) < 100 or not all(np.sum(y == phase) >= 10 for phase in PLASMA):
            raise ValueError("Stable etch, passivation and Gas1 seeds are required for this review")
        train = wafers % 2 == 0
        if not all(np.sum(y[train] == phase) >= 7 for phase in (*PLASMA, "background")):
            raise ValueError("Not enough independent recording groups for a held-out wafer check")
        check_pca = fit_pca(x[train], n_components=8, standardized=False, scaled=False)
        check_knn = _classifier(check_pca.scores, y[train])
        held = ~train & np.isin(y, PLASMA)
        held_prediction = check_knn.predict(check_pca.transform(x[held]))
        agreement = float(np.mean(held_prediction == y[held])) if held.any() else None
        fit = fit_pca(x, n_components=8, standardized=False, scaled=False)
        knn = _classifier(fit.scores, y)
        anchor_distances = knn.kneighbors(fit.scores, n_neighbors=8)[0][:, -1]
        distance_limit = float(np.quantile(anchor_distances, PARAMETERS["distance_quantile"]))
        reconstructed = fit.scores @ fit.loadings + fit.mean
        anchor_residuals = np.mean((x - reconstructed) ** 2, axis=1)
        residual_limit = float(np.quantile(anchor_residuals, PARAMETERS["residual_quantile"]))
        groups, changes, candidates = {}, Counter(), []
        counts = Counter(total_acquisitions=0, eligible_plasma_frames=0, proposed_changes=0, uncertain_frames=0)
        for asset in inventory.assets:
            name = asset["asset_id"]
            group = nc[name]
            original = np.asarray(retained["_private"][name]["labels"], dtype=object)
            updated = original.copy()
            for start in range(0, len(original), 512):
                stop = min(len(original), start + 512)
                codes = np.asarray(group["data"][start:stop, :])
                if codes.max() >= len(decoder):
                    raise ValueError("Spectral code exceeds the decoding dictionary")
                block = np.asarray(decoder[codes], dtype=float)
                scores = fit.transform(block)
                probabilities = knn.predict_proba(scores)
                predicted = knn.classes_[probabilities.argmax(axis=1)]
                vote = probabilities.max(axis=1)
                distance = knn.kneighbors(scores)[0][:, -1]
                residual = np.mean((block - (scores @ fit.loadings + fit.mean)) ** 2, axis=1)
                labels, changed, uncertain = _propose(
                    original[start:stop], predicted, vote, distance, residual, distance_limit, residual_limit
                )
                updated[start:stop] = labels
                counts["total_acquisitions"] += stop - start
                counts["eligible_plasma_frames"] += int((~np.isin(original[start:stop], IGNORE)).sum())
                counts["proposed_changes"] += int(changed.sum())
                counts["uncertain_frames"] += int(uncertain.sum())
                for i in np.flatnonzero(changed):
                    changes[(str(original[start + i]), str(labels[i]))] += 1
                    if len(candidates) < 120:
                        candidates.append(
                            dict(
                                wafer=name,
                                acquisition=int(start + i + 1),
                                timestamp=float(group["times"][start + i]),
                                original_label=str(original[start + i]),
                                proposed_label=str(labels[i]),
                                vote_fraction=float(vote[i]),
                            )
                        )
            groups[name] = updated.tolist()
        scatter = [
            dict(
                pc1=float(fit.scores[i, 0]),
                pc2=float(fit.scores[i, 1]),
                label=str(y[i]),
                wafer=identities[i][0],
                acquisition=identities[i][1],
            )
            for i in range(len(x))
            if y[i] in PLASMA
        ]
        summary = dict(
            date=retained["date"],
            source_sha256=source.member().sha256,
            parameters=PARAMETERS,
            anchor_count=len(x),
            plasma_anchor_count=len(scatter),
            heldout_seed_agreement=agreement,
            heldout_count=int(held.sum()),
            explained_variance=fit.explained_variance_ratio.tolist(),
            counts=dict(counts),
            changes=[dict(original_label=a, proposed_label=b, count=n) for (a, b), n in sorted(changes.items())],
            candidates=candidates,
            scores=scatter,
        )
        model_metadata, model_arrays = fit.to_artifact()
        evidence = dict(
            summary=summary,
            groups=groups,
            dictionary_sha256=dictionary_hash,
            gas_labels_sha256=_digest({k: v["labels"].tolist() for k, v in retained["_private"].items()}),
            algorithm_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            model_metadata=model_metadata,
            anchors=[dict(wafer=a, acquisition=b) for a, b in identities],
        )
        review_id = _digest(evidence)
        evidence["review_id"] = review_id
        summary["review_id"] = review_id
        folder = root / ".bosch-pca"
        folder.mkdir(exist_ok=True)
        # Keep every fitted review and its exact PCA/KNN training state.
        model_path = folder / f"{file_id}-{review_id}.npz"
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".npz", delete=False) as model_stream:
            temporary_model = Path(model_stream.name)
            np.savez_compressed(model_stream, **model_arrays, knn_scores=fit.scores, knn_labels=y)
        os.replace(temporary_model, model_path)
        evidence["model_sha256"] = hashlib.sha256(model_path.read_bytes()).hexdigest()
        evidence["receipt_sha256"] = _digest(evidence)
        destination = folder / f"{file_id}.json"
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(evidence, allow_nan=False))
        os.replace(temporary, destination)
        return summary


def load_review(root: Path, file_id: int, source_sha256: str):
    path = root / ".bosch-pca" / f"{file_id}.json"
    if not path.is_file():
        raise ValueError("Run PCA label review for this daily source first")
    value = json.loads(path.read_text())
    checksum = value.pop("receipt_sha256", None)
    if checksum != _digest(value) or value["summary"]["source_sha256"] != source_sha256:
        raise ValueError("PCA review integrity or source identity changed; run the review again")
    if value["algorithm_sha256"] != hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise ValueError("PCA review implementation changed; run the review again")
    model = root / ".bosch-pca" / f"{file_id}-{value['review_id']}.npz"
    if not model.is_file() or hashlib.sha256(model.read_bytes()).hexdigest() != value["model_sha256"]:
        raise ValueError("Saved PCA review model is unavailable or changed")
    return value
