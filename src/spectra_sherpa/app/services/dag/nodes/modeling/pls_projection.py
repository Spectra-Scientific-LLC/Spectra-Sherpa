"""Project new rows using the validated SIMPLS screening frame, without refitting."""

from typing import Any, Mapping

import numpy as np


def project_scores(matrix: Any, offset: Any, screening: Mapping[str, Any]) -> np.ndarray:
    """SIMPLS stores direct rotations, not loadings. Use calibration scales only."""
    z = (np.asarray(matrix, dtype=float) - np.asarray(offset).reshape(-1)) / np.asarray(screening["x_scale"])
    scores = z @ np.asarray(screening["projection"])
    if not np.isfinite(scores).all():
        raise ValueError("Projected PLS scores exceed finite numerical range")
    return scores
