"""Bounded process exploration derived from typed axes, not inferred genealogy."""

from __future__ import annotations

from spectra_sherpa.app.lib.sample_identity import sample_ids
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, axis_to_wire

MAX_PROCESS_ROWS = 10_000


def select_process_samples(dataset: SherpaDataset, selected_ids: list[str] | None) -> SherpaDataset:
    """Select explicit identities in source order through canonical dataset slicing."""
    if selected_ids is None:
        return dataset
    ids = sample_ids(dataset)
    if ids is None or not selected_ids or len(selected_ids) != len(set(selected_ids)):
        raise ValueError("Process selection needs unique, nonempty typed sample IDs")
    requested = set(selected_ids)
    if not requested.issubset(ids):
        raise ValueError("Process selection includes unknown sample IDs")
    indices = [i for i, identity in enumerate(ids) if identity in requested]
    axis = dataset.sample_axis
    if axis is not None and axis.include_mask is not None and any(not axis.include_mask[i] for i in indices):
        raise ValueError("Process selection cannot restore excluded source observations")
    return dataset[indices, :]


def process_sample_axis(dataset: SherpaDataset) -> dict | None:
    """Only complete, bounded metadata with exact identities enables selection."""
    if dataset.data.ndim != 2 or dataset.n_samples > MAX_PROCESS_ROWS or sample_ids(dataset) is None:
        return None
    return axis_to_wire(dataset.sample_axis, include_sample_table=True)
