"""Read step-local PLS tuning and repeat-level nested CV without fitting."""

from math import isclose, isfinite
from statistics import fmean

import numpy as np

from spectra_sherpa.app.contracts.comparison_evidence import EvaluationEvidence
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.dag.out_of_fold_evidence import _normalized_split_plan, validate_out_of_fold_evidence
from spectra_sherpa.app.services.retained_regression_comparison import _BoundedOutputReader, _digest


def _component(curve, calibration):
    cv = curve["cross_validation"]
    n = len(calibration.observations)
    if (
        curve["schema_version"] != "spectrasherpa-pls-component-curve/1"
        or curve["response_names"] != [calibration.response]
        or curve["response_units"] != [calibration.units]
        or cv["status"] != "available"
        or cv["role"] != "development_tuning"
        or cv["n_samples"] != n
        or len(cv["folds"]) != cv["n_folds"]
    ):
        raise ValueError("PLS tuning identity differs")
    folds = [{k: f[k] for k in ("train", "test")} for f in cv["folds"]]
    _, plan = _normalized_split_plan(
        dict(schema_version="spectra-split-plan/1", method="kfold", n_samples=n, grouped=False, folds=folds),
        n_samples=n,
    )
    assignments = np.full(n, -1)
    for i, fold in enumerate(plan.folds):
        assignments[fold.test] = i
    grouped = cv["method"] == "group_kfold"
    if assignments.tolist() != cv["fold_assignments"] or (
        not grouped and (cv["method"] != "kfold" or plan.digest != cv["split_digest"])
    ):
        raise ValueError("PLS tuning partitions differ")
    (row,) = [r for r in cv["rows"] if r["components"] == curve["selected_components"] and r["status"] == "available"]
    (score,) = row["rmsecv"]
    selected = cv.get("selected_comparison")
    if selected:
        rows = selected["comparison"]["data"]
        if (
            selected["components"] != curve["selected_components"]
            or tuple(r["reference"] for r in rows) != calibration.observations
            or any(r["target"] != calibration.response for r in rows)
            or not isclose(
                score, float(np.sqrt(fmean((r["predicted"] - r["reference"]) ** 2 for r in rows))), abs_tol=1e-10
            )
        ):
            raise ValueError("PLS selected predictions differ")
    if grouped:
        return "PLS component-selection CV · group identities unavailable", None, score, len(folds)
    return "PLS component-selection CV", [plan.digest], score, len(folds)


def _repeated(value, node, calibration):
    from .dag.nodes.selection.nested_cv_node import _derive_seed

    repeats = value["repeats"]
    params = value["parameters"]
    if (
        value["root_seed"] != params["random_seed"]
        or value["n_repeats"] != params["n_repeats"]
        or value["seed_derivation"] != "spectra-nested-cv-seed/1"
    ):
        raise ValueError("Nested repeat settings differ")
    if (
        value["schema_version"] != "spectrasherpa.repeated-nested-validation/1"
        or len(repeats) != value["n_repeats"]
        or len(repeats) < 2
        or value["n_rows"] != len(calibration.observations)
    ):
        raise ValueError("Incomplete repeats")
    plans, scores = [], []
    for index, repeat in enumerate(repeats, 1):
        bound, y, pred, _ = validate_out_of_fold_evidence(repeat["outputs"]["oof_evidence"])
        if (
            repeat["repeat_id"] != index
            or bound["producer"]["node_id"] != node
            or bound["producer"]["operation_id"] != "selection.nested_cv"
            or not np.array_equal(y, calibration.observations)
        ):
            raise ValueError("Nested evaluation binding differs")
        metrics = repeat["outputs"]["cv_metrics"]
        plan = bound["split_plan"]
        if (
            repeat["seed"] != _derive_seed(value["root_seed"], purpose="repeat", fold_index=index - 1)
            or repeat["seed"] != metrics["random_seed"]
            or metrics["split_plan"]["root_seed"] != repeat["seed"]
            or metrics["split_plan_digest"] != bound["split_plan_digest"]
            or metrics["split_plan"]["digest"] != bound["split_plan_digest"]
            or any(metrics["split_plan"].get(k) != v for k, v in plan.items())
            or len(plan["folds"]) != params["cv_folds"]
            or metrics["n_folds"] != params["cv_folds"]
            or metrics["n_groups"] != value["n_groups"]
            or metrics["n_rows"] != value["n_rows"]
            or (len(set(plan["groups"])) if plan["grouped"] else None) != value["n_groups"]
            or (plans and plans[0][2].get("groups") != plan.get("groups"))
        ):
            raise ValueError("Nested repeat receipts differ")
        plans.append((index, repeat["seed"], plan))
        scores.append(float(np.sqrt(np.mean((y - pred) ** 2))))
        if not isclose(scores[-1], metrics["rmsecv"], rel_tol=1e-9, abs_tol=1e-12):
            raise ValueError("Nested repeat score differs")
    dist = value["distributions"]["rmsecv"]
    if (
        np.shape(dist["per_repeat"]) != (len(scores),)
        or not isclose(dist["mean"], fmean(scores), rel_tol=1e-9, abs_tol=1e-12)
        or not np.allclose(dist["per_repeat"], scores, rtol=1e-9, atol=1e-12)
    ):
        raise ValueError("Nested validation scores differ")
    return "Repeated nested CV (mean RMSECV)", plans, fmean(scores), len(plans[0][2]["folds"])


def training_cv(run, regression):
    evidence = RunEvidence.model_validate(run.evidence_completeness)
    anchors = [entry for entry in regression if entry.role == "calibration"]
    if len(anchors) != 1 or evidence.qualification != "qualified":
        return None
    calibration = anchors[0]
    exact = _BoundedOutputReader(run, evidence)
    graph = exact("__workflow__", "definition")
    models = [n["node_id"] for n in graph["nodes"] if n["node_type"] == "model.fitted_pls"]
    if len(models) != 1 or "calibration_comparison" not in evidence.outputs.get(models[0], {}):
        return None
    model = models[0]
    if calibration.producer != (model, "calibration_comparison"):
        return None
    comparison = exact(model, "calibration_comparison")
    if tuple(r["reference"] for r in comparison["data"]) != calibration.observations:
        return None
    nested = [n["node_id"] for n in graph["nodes"] if n["node_type"] == "selection.nested_cv"]
    if nested:
        (node,) = nested

        def source(key, ports):
            (edge,) = [e for e in graph["edges"] if e["to_node_id"] == key and e.get("to_input") in ports]
            return edge["from_node_id"], edge.get("from_output") or "default"

        split, port = source(node, {"X"})
        if (
            port != "X_train"
            or source(model, {"default", None}) != (split, port)
            or source(node, {"y"}) != (split, "y_train")
            or any(
                e["to_node_id"] == model and e.get("to_input") == "y" and source(model, {"y"}) != (split, "y_train")
                for e in graph["edges"]
            )
        ):
            raise ValueError("Nested branch differs from fitted development inputs")
        packet = exact(node, "repeated_evidence")
        params = next(n for n in graph["nodes"] if n["node_id"] == node).get("parameters") or {}
        if any(
            params[key] != packet["parameters"][key]
            for key in ("n_repeats", "cv_folds", "random_seed")
            if key in params
        ):
            raise ValueError("Saved nested CV settings differ from the repeated evidence")
        title, plans, score, count = _repeated(packet, node, calibration)
    else:
        title, plans, score, count = _component(exact(model, "component_curve"), calibration)
    if not isfinite(score) or score < 0:
        return None
    protocol = _digest([title, plans]) if plans else None
    return EvaluationEvidence(
        role="training_cv",
        sample_ids=(),
        observations=(),
        predictions=(),
        feature_receipt=_digest([calibration.feature_receipt, calibration.sample_ids, calibration.observations]),
        response_identity=calibration.response_identity,
        response=calibration.response,
        units=calibration.units,
        population=calibration.population.model_copy(update=dict(fold_count=count, partition_digest=protocol)),
        aggregate_metrics={"rmse": score},
        aggregate_protocol=protocol,
        limitation=title,
    )
