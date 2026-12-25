"""Bounded, read-only row accounting from retained evidence. Never infer removals from a score."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.services.dag.proposal_contract import content_digest


def selection_identity(run_id, params, evidence):
    """Join the settings and results of this snapshot, not different runs with similar settings."""
    return content_digest({"run": run_id, "parameters": params, "inventory": evidence})


class BranchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    consumer: str = Field(max_length=256)
    source: str = Field(max_length=256)
    port: str = Field(max_length=256)
    rows: int | None
    included: int | None
    excluded_by_mask: int | None


class ModelPopulation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    fit_node: str
    inputs: list[BranchInput] = Field(max_length=32)
    coverage: Literal["complete", "partial"]


def _counts(value: Any) -> tuple[int | None, int | None]:
    if not isinstance(value, dict) or not isinstance(value.get("y_axis"), dict):
        return None, None
    rows = value.get("n_samples")
    if type(rows) is not int or rows < 0:
        return None, None
    axis = value["y_axis"]
    mask = axis.get("include_mask")
    if mask is None:
        return rows, None
    if not isinstance(mask, list) or len(mask) != rows or not all(type(v) is bool for v in mask):
        return None, None
    return rows, sum(mask)


def model_population(graph, model, exact):
    """Follow only unambiguous predictor edges. Never follow targets, reference or fitted-state ports."""
    if not graph or not model.node_id:
        return None
    inputs: list[BranchInput] = []
    current = model.node_id
    seen = set()
    while current not in seen and len(inputs) < 32:
        seen.add(current)
        incoming = [edge for edge in graph["edges"] if edge["to_node_id"] == current]
        if not incoming:
            break
        predictors = [e for e in incoming if e.get("to_input") in ("default", "X")]
        if len(predictors) != 1:
            return ModelPopulation(fit_node=model.node_id, inputs=inputs, coverage="partial")
        source = predictors[0]["from_node_id"]
        port = predictors[0].get("from_output") or "default"
        try:
            rows, included = _counts(exact(source, port))
        except (ValueError, TypeError, KeyError, OSError):
            rows = included = None
        inputs.append(
            BranchInput(
                consumer=current,
                source=source,
                port=port,
                rows=rows,
                included=included,
                excluded_by_mask=rows - included if rows is not None and included is not None else None,
            )
        )
        current = source
    else:
        return ModelPopulation(fit_node=model.node_id, inputs=inputs, coverage="partial")
    return ModelPopulation(
        fit_node=model.node_id,
        inputs=inputs,
        coverage="complete" if inputs and all(x.included is not None for x in inputs) else "partial",
    )


class PriorUse(BaseModel):
    """Recorded project history as of the Run. Never proof of an untouched external test."""

    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["unknown", "recycled", "previously_assessed", "no_prior_recorded_use"] = "unknown"
    held_out_specimens: int | None = None
    held_out_previously_developed: int | None = None
    held_out_previously_assessed: int | None = None


def prior_use(metadata):
    from spectra_sherpa.app.services.heldout_history import SCHEMA

    row = metadata.get("held_out_history") if isinstance(metadata, dict) else None
    if (
        not isinstance(row, dict)
        or row.get("schema") != SCHEMA
        or row.get("prior_history") != "recorded_runs_only"
        or row.get("unidentified_inputs")
    ):
        return PriorUse()
    total, developed, assessed = (
        row.get(k) for k in ("held_out_specimens", "held_out_previously_developed", "held_out_previously_assessed")
    )
    if (
        any(type(x) is not int or x < 0 for x in (total, developed, assessed))
        or not total
        or max(developed, assessed) > total
    ):
        return PriorUse()
    expected = "recycled" if developed else "previously_assessed" if assessed else "no_prior_recorded_use"
    if row.get("status") != expected:
        return PriorUse()
    return PriorUse(**{k: row[k] for k in PriorUse.model_fields})
