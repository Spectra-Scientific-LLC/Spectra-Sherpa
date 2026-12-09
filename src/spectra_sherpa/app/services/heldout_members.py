"""Shared specimen identity tokens for held-out history, without raw identifiers.

The token rule is the canonical independence authority: the trimmed,
case-sensitive string value of each declared independent identity column. Every
channel (Workbench, API, MCP, Demo, campaigns) derives tokens here so their
records of development and held-out use can be compared.
"""

from __future__ import annotations

from typing import Literal

import numpy as np

from spectra_sherpa.app.services.dag.proposal_contract import content_digest
from spectra_sherpa.core.specimen_independence import INDEPENDENT_IDENTITY_FIELDS

MemberDomain = Literal["specimen", "group"]
MAX_TOKEN_VALUE_LENGTH = 256


def member_digest(domain: MemberDomain, field: str, value: object) -> str | None:
    """Return the token digest for one identity value, or ``None`` if it is not usable."""
    if not isinstance(field, str) or not 1 <= len(field) <= 128:
        return None
    if (
        value is None
        or isinstance(value, (bool, np.bool_))
        or not isinstance(value, (str, int, float, np.integer, np.floating))
        or (isinstance(value, (float, np.floating)) and not np.isfinite(value))
    ):
        return None
    normalized = str(value).strip()
    if not normalized or len(normalized) > MAX_TOKEN_VALUE_LENGTH:
        return None
    return content_digest([domain, field, normalized])


def specimen_tokens(dataset: object) -> tuple[tuple[str, str, str], ...] | None:
    """Specimen tokens ``(domain, field, digest)`` for every row of ``dataset``.

    Returns ``None`` when the dataset declares no independent identity column or
    any row lacks a usable value: such a population cannot be compared across
    runs, and callers record it as not recorded rather than guessing.
    """
    axis = getattr(dataset, "sample_axis", None)
    table = getattr(axis, "sample_table", None) if axis is not None else None
    count = getattr(dataset, "n_samples", None)
    if not isinstance(table, dict) or not isinstance(count, int) or count < 1:
        return None
    fields = [field for field in INDEPENDENT_IDENTITY_FIELDS if field in table]
    if not fields:
        return None
    tokens: set[tuple[str, str, str]] = set()
    for field in fields:
        values = np.asarray(table[field], dtype=object)
        if values.ndim != 1 or len(values) != count:
            return None
        for value in values:
            digest = member_digest("specimen", field, value)
            if digest is None:
                return None
            tokens.add(("specimen", field, digest))
    return tuple(sorted(tokens))
