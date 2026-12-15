"""Group validation shared by fold planning and calibration routing."""

import numpy as np


def valid_group(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().casefold() not in {
            "",
            "none",
            "nan",
            "null",
            "<na>",
            "inf",
            "-inf",
            "+inf",
            "infinity",
            "-infinity",
            "+infinity",
        }
    if isinstance(value, (float, np.floating)):
        return bool(np.isfinite(value))
    return isinstance(value, (int, np.integer)) and not isinstance(value, bool)


def group_key(value: object) -> object:
    """Normalize validated group labels without coercing large integers to floats."""
    if isinstance(value, str):
        return value.strip()
    return value.item() if isinstance(value, np.generic) else value
