"""Bounded scientific summaries for reports and read-only inspection."""

from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.run_output_retention import read_output


class StudyMetric(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    node_id: str = Field(min_length=1, max_length=256)
    metric: Literal["RMSECV", "Q²", "Normalized RMSEP (%)", "Pooled out-of-fold R²"]
    target: Literal["glucose", "Na_acetate", "Mg_SO4"] | None = None
    value: float
    count: int = Field(gt=0)
    population: Literal["calibration samples", "spectra", "laboratory-level cells"]


def _facts(node, kind, data):
    def fact(metric, value, count, population, target=None):
        if type(value) not in (int, float) or not isfinite(value):
            raise ValueError("Invalid retained metric")
        return StudyMetric(
            node_id=node, metric=metric, target=target, value=value, count=count, population=population
        ).model_dump()

    if kind == "diagnostics.calibration_cv":
        row = data["selected"]
        return [
            fact(label, row[key], data["n_samples"], "calibration samples")
            for label, key in (("RMSECV", "rmsecv"), ("Q²", "q2"))
            if row.get(key) is not None
        ]
    if kind == "diagnostics.group_normalized_rmsep":
        if len(data["cells"]) != 25:
            return []
        return [fact("Normalized RMSEP (%)", data["normalized_rmsep_percent"], 25, "laboratory-level cells")]
    if (
        len(data["metrics"]) != 3
        or {m["target"] for m in data["metrics"]} != {"glucose", "Na_acetate", "Mg_SO4"}
        or data["evaluated_spectra"] != 270
        or data["fold_sizes"] != [50, 55, 55, 55, 55]
    ):
        return []
    from spectra_sherpa.app.lib.anton_publisher_replay import verify_fold_evidence

    verify_fold_evidence({"runs": data["fold_evidence"], "sample_folds": data["membership"]})
    return [fact("Pooled out-of-fold R²", m["sherpa_r2"], 270, "spectra", m["target"]) for m in data["metrics"]]


def retained_study_metrics(run, definition, *, publisher_folds=None):
    """Only accept an exact node output from the stored definition. Never use current canvas values."""
    if not isinstance(definition, dict) or getattr(run, "status", None) != "completed":
        return []
    kinds = {"diagnostics.calibration_cv", "diagnostics.group_normalized_rmsep", "selection.anton_publisher_replay"}
    nodes = [
        n
        for n in (definition.get("nodes") or [])
        if isinstance(n, dict) and isinstance(n.get("node_type"), str) and n["node_type"] in kinds
    ]
    if not nodes or len(nodes) > 16:
        return []
    try:
        evidence = RunEvidence.model_validate(run.evidence_completeness or {})
    except (AttributeError, ValueError):
        return []
    budget = 4 * 1024 * 1024
    facts = []
    for node in nodes:
        try:
            key = node["node_id"]
            item = evidence.outputs[key]["default"]
            if item.state != "exact" or not item.byte_count or not 0 < item.byte_count <= budget:
                continue
            budget -= item.byte_count
            data = read_output(run.user_id, item)
            if node["node_type"] == "selection.anton_publisher_replay" and "study_binding" in definition:
                from spectra_sherpa.app.services.study_identity import confirmed_anton_binding

                if confirmed_anton_binding(definition, data) is None:
                    continue
            values = _facts(key, node["node_type"], data)
            if values and node["node_type"] == "selection.anton_publisher_replay" and publisher_folds is not None:
                publisher_folds[key] = len(data["fold_evidence"])
            facts.extend(values)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
    return facts
