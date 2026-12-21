"""Which fitted PLS-DA projection produced a score matrix.

Score columns are named LV1, LV2, ... for every PLS-DA model, so names alone
cannot show that two score matrices share one coordinate system. Applied
scores record a digest of the exact projection (offset, scale and rotation).
A model trained on scores keeps that digest and refuses scores from any other
projection.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

import numpy as np

SCHEMA = "spectrasherpa.pls-score-basis/1"
# Applied scores carry the digest of their projection.
APPLIED_SCORES_STEP = "classification.apply_plsda.scores"
# Training scores from the PLS-DA fit record no projection digest.
TRAINING_SCORES_STEP = "classification.plsda.scores"
UNVERIFIED = "unverified_training_scores"


def projection_digest(offset: Any, screening: Mapping[str, Any]) -> str:
    """Digest the exact float64 projection that maps spectra to scores."""

    arrays = [
        np.ascontiguousarray(np.asarray(value, dtype="<f8"))
        for value in (offset, screening["x_scale"], screening["projection"])
    ]
    header = json.dumps(
        {"schema": SCHEMA, "shapes": [list(array.shape) for array in arrays]}, separators=(",", ":")
    ).encode()
    digest = hashlib.sha256(header)
    for array in arrays:
        digest.update(array.tobytes(order="C"))
    return digest.hexdigest()


def score_basis(dataset: Any) -> str | None:
    """The projection of the most recent PLS-DA score step, or None for other data."""

    provenance = getattr(dataset, "provenance", None)
    steps = provenance.to_list() if provenance is not None and hasattr(provenance, "to_list") else []
    for step in reversed(steps):
        operation = step.get("op_id") if isinstance(step, Mapping) else None
        if operation == APPLIED_SCORES_STEP:
            parameters = step.get("parameters")
            digest = parameters.get("projection_sha256") if isinstance(parameters, Mapping) else None
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Applied PLS-DA scores have no valid projection identity")
            return digest
        if operation == TRAINING_SCORES_STEP:
            return UNVERIFIED
    return None


def validate_recorded_basis(value: object) -> str | None:
    if value is None or value == UNVERIFIED:
        return value  # type: ignore[return-value]
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("Recorded score projection identity is malformed")
    return value


def require_matching_basis(recorded: object, actual: str | None) -> None:
    """Refuse scores from a projection other than the one a model was trained on."""

    recorded = validate_recorded_basis(recorded)
    if recorded == UNVERIFIED:
        raise ValueError(
            "This model was trained on PLS-DA training scores, which do not identify their projection. "
            "Train it on scores from Apply Fitted PLS-DA, then apply it to scores from the same fitted PLS-DA."
        )
    if recorded == actual:
        return
    if recorded is None:
        raise ValueError("This model was not trained on PLS-DA scores. Apply it to the kind of data it was trained on.")
    raise ValueError(
        "These scores come from a different PLS-DA projection than the one this model was trained on. "
        "Apply the same fitted PLS-DA before this model."
    )
