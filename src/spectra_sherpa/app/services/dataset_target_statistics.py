"""Descriptive associations from included, row-aligned reference values."""

from collections.abc import Mapping
from itertools import combinations

import numpy as np

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset

_MAX_TARGETS = 24


def target_correlations(dataset: SherpaDataset) -> list[dict[str, str | int | float | None]]:
    if dataset.ndim != 2 or dataset.n_samples < 3:
        return []
    properties = dataset.get_extra("properties")
    declared = dataset.get_extra("prop_names")
    context = dataset.target_context
    if not isinstance(properties, Mapping) and context and context.target_type == "continuous":
        values = np.asarray(dataset.target)
        declared = context.target_names
        if values.ndim == 2 and declared and len(declared) == values.shape[1]:
            properties = dict(zip(declared, values.T, strict=True))
    if not isinstance(properties, Mapping) or not isinstance(declared, (list, tuple)):
        return []
    names = list(dict.fromkeys(name for name in declared if isinstance(name, str) and name))
    if not 2 <= len(names) <= _MAX_TARGETS:
        return []
    include = getattr(dataset.sample_axis, "include_mask", None)
    included = np.ones(dataset.n_samples, dtype=bool) if include is None else np.asarray(include, dtype=bool)
    if included.shape != (dataset.n_samples,):
        return []

    columns = {}
    for name in names:
        column = np.asarray(properties.get(name))
        if column.shape == (dataset.n_samples,) and column.dtype.kind in "fiu":
            columns[name] = column[included].astype(np.float64)

    pairs = []
    for (left, x), (right, y) in combinations(columns.items(), 2):
        complete = np.isfinite(x) & np.isfinite(y)
        n = int(complete.sum())
        r = None
        if n >= 3:
            x_pair, y_pair = x[complete], y[complete]
            x_scale, y_scale = np.max(np.abs(x_pair)), np.max(np.abs(y_pair))
            if x_scale > 0 and y_scale > 0 and np.any(x_pair != x_pair[0]) and np.any(y_pair != y_pair[0]):
                value = float(np.corrcoef(x_pair / x_scale, y_pair / y_scale)[0, 1])
                if np.isfinite(value):
                    r = value
        pairs.append({"left": left, "right": right, "n": n, "r": r})
    return pairs
