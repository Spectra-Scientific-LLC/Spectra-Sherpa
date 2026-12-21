"""Which fitted PLS or PLS-DA projection produced a score matrix.

Score columns are named LV1, LV2, ... for every PLS model, so names alone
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
APPLIED_PLS_SCORES_STEP = "model.apply_fitted_pls.scores"
_APPLIED_STEPS = {APPLIED_SCORES_STEP, APPLIED_PLS_SCORES_STEP}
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
        if operation in _APPLIED_STEPS:
            parameters = step.get("parameters")
            digest = parameters.get("projection_sha256") if isinstance(parameters, Mapping) else None
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Applied PLS scores have no valid projection identity")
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
            "Train it on scores from Apply Fitted PLS-DA or Apply Fitted PLS, then apply it to scores from the "
            "same fitted model."
        )
    if recorded == actual:
        return
    if recorded is None:
        raise ValueError("This model was not trained on PLS scores. Apply it to the kind of data it was trained on.")
    raise ValueError(
        "These scores come from a different PLS projection than the one this model was trained on. "
        "Apply the same fitted PLS or PLS-DA before this model."
    )


def applied_scores(scores: Any, source: Any, *, operation: str, digest: str, title: str, node_id: str) -> Any:
    """Projected scores as a dataset that names their latent variables and records their projection."""
    from spectra_sherpa.app.lib.sherpa_dataset import AxisInfo
    from spectra_sherpa.app.services.dag import meta_helpers

    from .core_utils import create_spectral_dataset

    matrix = np.asarray(scores, dtype=np.float64)
    names = [f"LV{index + 1}" for index in range(matrix.shape[1])]
    projected = create_spectral_dataset(
        data=matrix,
        x_coord=AxisInfo(values=np.arange(len(names), dtype=float), labels=names, title="Latent Variable"),
        y_coord=getattr(source, "sample_axis", None),
        units="score",
        title=title,
        data_role="X_features",
    )
    meta_helpers.copy_processing_history(source, projected)
    meta_helpers.inherit_origin_flags(source, projected)
    meta_helpers.inherit_sample_flags(source, projected)
    meta_helpers.add_processing_step(
        projected, operation, {"components": matrix.shape[1], "projection_sha256": digest}, node_id=node_id
    )
    return projected


def require_saved_lda_input(manifest: Mapping[str, Any], dataset: Any) -> None:
    """A saved LDA model applies only to data whose features and score projection it can check."""
    if manifest.get("model_type") != "lda":
        return
    identity = manifest.get("input_identity")
    axis = identity.get("axis") if isinstance(identity, Mapping) else None
    if not isinstance(axis, list) or not any(digest is not None for digest in axis[:2]):
        raise ValueError(
            "This LDA model was trained on a matrix without a feature axis, so Sherpa cannot check which features "
            "new data carries. Train it on a dataset with a feature axis."
        )
    require_matching_basis(manifest.get("score_basis"), score_basis(dataset))
