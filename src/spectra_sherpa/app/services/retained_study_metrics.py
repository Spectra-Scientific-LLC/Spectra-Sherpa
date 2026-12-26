"""Bounded scientific summaries for reports and read-only inspection."""

from math import isfinite
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.run_output_retention import read_output


class StudyMetric(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    node_id: str = Field(min_length=1, max_length=256)
    metric: Literal["RMSECV", "Q²", "Normalized RMSEP (%)", "Pooled out-of-fold R²"]
    target: str | None = Field(default=None, min_length=1, max_length=256)
    units: str | None = Field(default=None, min_length=1, max_length=128)
    value: float
    count: int = Field(gt=0)
    population: Literal["calibration samples", "spectra", "laboratory-level cells"]


class StudyReadGap(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    node_id: str | None = Field(default=None, min_length=1, max_length=256)
    reason: Literal["Study evidence unavailable or unverified.", "Response units unavailable or ambiguous."]


def _cv_units(definition, key, observations, exact):
    """Use the evaluator's saved input, never another model or the spectral signal unit."""
    from spectra_sherpa.app.lib.sherpa_dataset import TargetContext
    from spectra_sherpa.core.target_units import resolve_target_units

    (edge,) = (e for e in definition.get("edges", []) if e["to_node_id"] == key and e["to_input"] == "default")
    # Historical evaluator projections recorded only the direct input edge.
    # Follow an additional edge only for a saved, typed PLS source.
    if any(
        node["node_id"] == edge["from_node_id"] and node["node_type"] == "model.fitted_pls"
        for node in definition.get("nodes", [])
    ):
        model = edge["from_node_id"]
        (edge,) = (e for e in definition["edges"] if e["to_node_id"] == model and e["to_input"] == "default")
    dataset = exact(edge["from_node_id"], edge["from_output"])
    targets = [v[0] if isinstance(v, list) and len(v) == 1 else v for v in dataset["target"]]
    if targets != observations or any(type(v) not in (int, float) for v in targets):
        return None
    context = TargetContext.model_validate(dataset["target_context"])
    names = set(context.target_names or ())
    names.update(v for v in (context.target_name, context.selected_target) if v)
    if len(names) > 1:
        return None
    declarations = [context.target_units] if context.target_units is not None else []
    if context.target_units_by_name:
        (name,) = names
        declarations.append(context.target_units_by_name.get(name))
    unit = resolve_target_units(declarations).value
    return unit if unit and len(unit) <= 128 else None


def _panel_rows(dataset, role):
    from spectra_sherpa.app.lib.sample_identity import sample_ids

    axis = dataset["y_axis"]
    table = axis["sample_table"]
    count = dataset["n_samples"]
    if type(count) is not int or count <= 0 or len(table["laboratory"]) != count:
        raise ValueError("Invalid laboratory row count")
    if "source_partition" in table and table["source_partition"] != [role] * count:
        raise ValueError("Unexpected source partition")
    for key in ("x_axis", "y_axis"):
        mask = (dataset.get(key) or {}).get("include_mask")
        if mask is not None and not all(flag is True for flag in mask):
            raise ValueError("Excluded rows or variables in the retained panel")
    context = SimpleNamespace(
        n_samples=count, sample_axis=SimpleNamespace(sample_table=table), target=dataset["target"]
    )
    ids = sample_ids(context)
    if not ids:
        raise ValueError("Missing laboratory sample IDs")
    return context, ids


def _check_panel(definition, node, data, exact):
    """Check the retained evaluator against its own inputs without refitting any model."""
    from spectra_sherpa.app.services.dag.nodes.modeling.group_normalized_rmsep_node import normalized_rmsep

    def source(dest, name):
        (edge,) = (edge for edge in definition["edges"] if edge["to_node_id"] == dest and edge["to_input"] == name)
        return edge["from_node_id"], edge["from_output"]

    key = node["node_id"]
    model, port = source(key, "default")
    application = source(key, "application")
    (producer,) = (n for n in definition["nodes"] if n["node_id"] == model)
    if (
        producer["node_type"] != "model.group_calibration"
        or port != "default"
        or source(key, "fits") != (model, "group_models")
        or source(model, "default") != application
    ):
        raise ValueError("Unmatched laboratory predictions and fits")
    test, test_ids = _panel_rows(exact(*application), "test")
    train, train_ids = _panel_rows(exact(*source(model, "calibration")), "train")
    if not set(train_ids).isdisjoint(test_ids):
        raise ValueError("Calibration and test samples overlap")
    fits = exact(model, "group_models")
    ranges = {}
    for lab, value in zip(train.sample_axis.sample_table["laboratory"], train.target, strict=True):
        if isinstance(value, list):
            (value,) = value
        if type(value) not in (int, float) or not isfinite(value):
            raise ValueError("Invalid calibration reference")
        ranges.setdefault(lab, []).append(value)
    for lab, fit in fits["groups"].items():
        values = ranges[lab]
        if fit["n_calibration"] != len(values) or fit["calibration_range"] != [min(values), max(values)]:
            raise ValueError("Calibration range differs from retained rows")
    replicates = node.get("parameters", {}).get("replicates", 3)
    if type(replicates) is not int or data["replicates"] != replicates:
        raise ValueError("Unexpected replicate design")
    table = test.sample_axis.sample_table
    if "source_batch" in table and "source_replica" in table:
        identities = zip(
            table["laboratory"], table["source_sample"], table["source_batch"], table["source_replica"], strict=True
        )
        if len(set(identities)) != len(test_ids):
            raise ValueError("Duplicate laboratory replicate")
    if any(fit["n_application"] != 5 * replicates for fit in fits["groups"].values()):
        raise ValueError("Application count differs from replicate design")
    checked = normalized_rmsep(exact(model, port), test, fits, replicates=replicates)
    if any(data[k] != v for k, v in checked.items()):
        raise ValueError("Laboratory cells differ from retained predictions")


def _check_cv(data):
    """Check a saved calibration curve without refitting a model or assigning historical folds."""
    import numpy as np

    from spectra_sherpa.app.services.dag.nodes.modeling.calibration_cv_node import _q2

    n, folds, repeats, selected = (data[k] for k in ("n_samples", "folds", "repeats", "selected_components"))
    if any(type(v) is not int or v < 1 for v in (n, folds, repeats, selected)) or not 2 <= folds <= n:
        raise ValueError("Invalid calibration design")
    row = data["selected"]
    if selected > len(data["curve"]) or row["components"] != selected or data["curve"][selected - 1] != row:
        raise ValueError("Selected score differs from the saved curve")

    def vector(key):
        values = data[key]
        if (
            not isinstance(values, list)
            or len(values) != n
            or any(type(v) not in (int, float) or not isfinite(v) for v in values)
        ):
            raise ValueError("Incomplete calibration observations or predictions")
        return np.asarray(values, dtype=float)

    y, predictions = vector("observations"), vector("out_of_fold_predictions")
    if repeats > 1:
        # The curve averages repeat scores, whereas the output vector averages predictions.
        if data["cv_method"] != "random" or "held_out_fold" in data:
            raise ValueError("Unexpected repeat design")
        return
    if "held_out_fold" in data:
        assignment = data["held_out_fold"]
        if (
            not isinstance(assignment, list)
            or len(assignment) != n
            or any(type(v) is not int or not 1 <= v <= folds for v in assignment)
            or len(set(assignment)) != folds
        ):
            raise ValueError("Invalid held-out fold membership")
        if data["cv_method"] == "venetian" and any(v != i % folds + 1 for i, v in enumerate(assignment)):
            raise ValueError("Unexpected Venetian fold order")
    rmsecv = float(np.sqrt(np.mean((predictions - y) ** 2)))
    q2 = _q2(y, predictions)
    if not np.isclose(row["rmsecv"], rmsecv, rtol=1e-12, atol=1e-12) or (
        (row["q2"] is None) != (q2 is None) or q2 is not None and not np.isclose(row["q2"], q2, rtol=1e-12, atol=1e-12)
    ):
        raise ValueError("Calibration metrics disagree with out-of-fold predictions")


def _facts(node, kind, data, *, response_units=None):
    def fact(metric, value, count, population, target=None):
        if type(value) not in (int, float) or not isfinite(value):
            raise ValueError("Invalid retained metric")
        return StudyMetric(
            node_id=node,
            metric=metric,
            target=target,
            value=value,
            count=count,
            population=population,
            units=response_units if metric == "RMSECV" else "%" if metric == "Normalized RMSEP (%)" else None,
        ).model_dump()

    if kind in {"diagnostics.calibration_cv", "diagnostics.regression_evaluator"}:
        _check_cv(data)
        row = data["selected"]
        return [
            fact(label, row[key], data["n_samples"], "calibration samples", (data.get("response_names") or [None])[0])
            for label, key in (("RMSECV", "rmsecv"), ("Q²", "q2"))
            if row.get(key) is not None
        ]
    if kind == "diagnostics.group_normalized_rmsep":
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


def retained_study_metrics(run, definition, *, publisher_folds=None, read_gaps=None):
    """Only accept an exact node output from the stored definition. Never use current canvas values."""
    if not isinstance(definition, dict) or getattr(run, "status", None) != "completed":
        return []
    kinds = {"diagnostics.calibration_cv", "diagnostics.group_normalized_rmsep", "selection.anton_publisher_replay"}
    nodes = [
        n
        for n in (definition.get("nodes") or [])
        if isinstance(n, dict)
        and isinstance(n.get("node_type"), str)
        and (
            n["node_type"] in kinds
            or (
                # Campaign sheets retain a fixed candidate comparison, not an LV selection curve.
                definition.get("fold_validation_plan") is None
                and n["node_type"] == "diagnostics.regression_evaluator"
                and n.get("parameters", {}).get("cv_method", "reference") != "reference"
            )
        )
    ]

    def gap(key=None, *, units=False):
        if read_gaps is not None:
            reason = (
                "Response units unavailable or ambiguous." if units else "Study evidence unavailable or unverified."
            )
            read_gaps.append(
                StudyReadGap(
                    node_id=key if isinstance(key, str) and 0 < len(key) <= 256 else None, reason=reason
                ).model_dump()
            )

    if not nodes:
        return []
    if len(nodes) > 16:
        gap()
        return []
    try:
        evidence = RunEvidence.model_validate(run.evidence_completeness or {})
    except (AttributeError, ValueError):
        for node in nodes:
            gap(node.get("node_id"))
        return []
    budget = 4 * 1024 * 1024

    def exact(key, port):
        nonlocal budget
        item = evidence.outputs[key][port]
        if item.state != "exact" or not item.byte_count or not 0 < item.byte_count <= budget:
            raise ValueError("Missing or oversized study evidence")
        budget -= item.byte_count
        return read_output(run.user_id, item)

    facts = []
    for node in nodes:
        key = node.get("node_id")
        if not isinstance(key, str) or not 0 < len(key) <= 256:
            gap()
            continue
        try:
            data = exact(key, "default")
            if node["node_type"] == "diagnostics.group_normalized_rmsep":
                _check_panel(definition, node, data, exact)
            kind = node["node_type"]
            if kind == "diagnostics.regression_evaluator" and node["parameters"].get("response_set") == "publisher":
                kind = "selection.anton_publisher_replay"
            units = None
            if kind in {"diagnostics.calibration_cv", "diagnostics.regression_evaluator"}:
                try:
                    units = _cv_units(definition, key, data["observations"], exact)
                except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
                    pass
            values = _facts(key, kind, data, response_units=units)
            if not values:
                raise ValueError("No verified metrics")
            if kind in {"diagnostics.calibration_cv", "diagnostics.regression_evaluator"} and units is None:
                gap(key, units=True)
            if values and kind == "selection.anton_publisher_replay" and publisher_folds is not None:
                publisher_folds[key] = len(data["fold_evidence"])
            facts.extend(values)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            gap(key)
    return facts
