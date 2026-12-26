"""Bind a visible PLS chain to its evaluator's design, before the full-data fit."""

from __future__ import annotations

from typing import Any

import numpy as np

from .node_base import NodeResult
from .regression_comparison import build_regression_comparison
from .sheet_fold_validation import fold_validation_chain, study_split_plan


def is_study(node):
    return (
        node.metadata.node_type == "diagnostics.regression_evaluator"
        and node.parameters.get("cv_method", "reference") != "reference"
    )


def study_evaluator(nodes, edges, model_id):
    evaluators = [nodes[e.to_node] for e in edges if e.from_node == model_id and is_study(nodes[e.to_node])]
    if len(evaluators) > 1:
        raise ValueError("Use a separate PLS fit for each validation design")
    return evaluators[0] if evaluators else None


def study_inputs(nodes, edges, results, evaluator):
    types = {key: node.metadata.node_type for key, node in nodes.items()}
    chain = fold_validation_chain(types, edges, evaluator.node_id)
    if not chain or len(chain[1]) < 2 or types[chain[1][-2]] != "model.fitted_pls":
        raise ValueError("Cross-validation needs a PLS fit with an embedded target and no external reference edge")
    boundary, ids = chain
    if any(e.to_node in ids and (e.from_output != "default" or e.to_input != "default") for e in edges):
        raise ValueError("Cross-validation requires a single chain of default ports")
    raw = results[boundary]
    steps = [(key, types[key], nodes[key].parameters) for key in ids[:-2]]
    return raw["default"] if isinstance(raw, dict) else raw, steps, evaluator._resolve_params()


def require_independent_study(raw, groups, *, published_folds=None):
    """Check each authority before any projection can discard specimen identities."""
    from types import SimpleNamespace

    from spectra_sherpa.core.specimen_independence import independence_violations

    from .nodes.modeling.component_validation import cv_unavailable_reason

    def training_partition(entry):
        p = entry.parameters
        return (
            entry.op_id == "data.filter_samples"
            and p.get("field") == "sample_table"
            and p.get("sample_table_column") == "source_partition"
            and p.get("pattern") == "train"
            and p.get("match_mode") == "equals"
            and p.get("case_sensitive") is True
            and p.get("invert") is False
        )

    # Reuse the component admission check at the raw boundary. A recorded
    # source train partition is also safe and learns nothing from the cohort.
    reason = cv_unavailable_reason(
        SimpleNamespace(provenance=[entry for entry in raw.provenance if not training_partition(entry)])
    )
    if reason:
        raise ValueError(reason)

    # A published partition may itself keep specimens together. Check the
    # supplied assignment as-is, independently of any attached grouping.
    assignments = [groups] if groups is not None or published_folds is None else []
    if published_folds is not None:
        assignments.append(published_folds)
    for assignment in assignments:
        violations = independence_violations(
            raw.sample_axis.sample_table if raw.sample_axis is not None else None,
            n_samples=raw.n_samples,
            target_type="continuous",
            target_names=raw.target_context.target_names or (),
            groups=assignment,
        )
        if violations:
            raise ValueError(violations[0].message)


async def fit_study(model, transformed, raw, steps, design):
    from .executor import execute_study_step
    from .nodes.modeling.calibration_cv_node import calibration_cv
    from .sheet_fold_validation import _supervised_inputs

    params = model._resolve_params()
    if params["component_fit_mode"] != "manual":
        raise ValueError("Choose LV selection on the evaluator only")
    method = design["cv_method"]
    _, bound_groups, _ = _supervised_inputs(raw)
    table = raw.sample_axis.sample_table if raw.sample_axis is not None else {}
    group_column = design.get("group_column") or ""
    fold_column = design.pop("fold_column", "") or ""
    labels = design.pop("target_names", None)
    response_set = design.pop("response_set")
    if labels and raw.target_context.target_names and labels != raw.target_context.target_names:
        raise ValueError("Evaluator response labels differ from the selected target")
    if method == "published":
        if not fold_column or fold_column not in table:
            raise ValueError("Choose a published fold column from the sample table")
        design["group_column"] = fold_column
    if group_column:
        if group_column not in table:
            raise ValueError("Choose a grouping column from the sample table")
        groups = table[group_column]
        if bound_groups is not None and not np.array_equal(groups, bound_groups):
            raise ValueError("Group column differs from the attached sample groups")
        bound_groups = groups
    require_independent_study(raw, bound_groups, published_folds=table[fold_column] if method == "published" else None)
    if bound_groups is not None or method == "published":
        from .nodes.modeling.calibration_cv_node import canonical_calibration_cv_parameters

        canonical_calibration_cv_parameters({**design, "n_components": params["n_components"]})
        for repeat in range(int(design["repeats"])):
            study_split_plan(
                raw.n_samples,
                method=method,
                folds=design["folds"],
                repeat=repeat,
                random_seed=design["random_seed"],
                groups=bound_groups,
                published_folds=table[fold_column] if method == "published" else None,
            )
    preprocessing = [{"node_type": kind, "parameters": dict(values)} for _, kind, values in steps]
    if response_set == "publisher":
        return await fit_publisher(model, transformed, raw, steps, design, preprocessing, params)
    result = await calibration_cv(
        raw, preprocessing=preprocessing, scale=params["scale"], n_components=params["n_components"], **design
    )
    result.update(group_column=group_column or None, fold_column=fold_column or None)
    selected = result["selected_components"]
    # Selection is a supervised upstream step. Record it on a private copy
    # so automatic component CV cannot silently reuse this selected population.
    calibration = transformed.copy()
    calibration.provenance.append("diagnostics.regression_evaluator", {**design, "selected_components": selected})
    output = await execute_study_step(
        "model.fitted_pls",
        model.node_id,
        {**model.parameters, "n_components": selected, "component_curve_max": min(design["max_components"], 20)},
        calibration,
    )
    if output.diagnostics["effective_n_components"] != selected:
        raise ValueError("The selected latent-variable count exceeds the calibration rank")
    names = output.diagnostics["response_identity"]["names"]
    units = output.diagnostics["response_identity"]["units"]
    comparison = build_regression_comparison(
        np.asarray(result["observations"])[:, None],
        np.asarray(result["out_of_fold_predictions"])[:, None],
        role="cross_validation",
        target_names=names,
        sample_dataset=raw,
    )
    scope = {
        "scope": "cross_validation",
        "method": method,
        "n_folds": result["folds"],
        "repeats": result["repeats"],
        "refitted_node_ids": [key for key, _, _ in steps] + [model.node_id],
    }
    result.update(
        task_type="regression",
        response_names=names,
        response_units=units,
        fold_validation=scope,
        rmse=result["selected"]["rmsecv"],
        r2=result["selected"]["q2"],
    )
    curve = output.outputs["component_curve"]
    rows = []
    for i, row in enumerate(result["curve"]):
        rows.append(
            {
                "status": "available",
                "components": i + 1,
                **{key: [row[key]] for key in ("rmsecv", "q2", "fold_rmse_mean", "fold_rmse_standard_error")},
                "fold_rmse": [[values[i]] for values in result["fold_rmse"]],
            }
        )
    curve.update(
        selection_rule=result["selection_rule"],
        selection_rule_status="manual" if result["selection_rule"] == "fixed" else "matches_curve",
        selection_note=result["caution"],
        cross_validation={
            **scope,
            "status": "available",
            "role": "development_tuning",
            "rows": rows,
            "n_samples": raw.n_samples,
            "selected_comparison": {"components": selected, "comparison": comparison},
            "fold_assignments": [k - 1 for k in result.get("held_out_fold", [])],
            "study": result,
        },
    )
    return output


def study_result(outputs: dict[str, Any]) -> NodeResult:
    cv = outputs["component_curve"]["cross_validation"]
    data = cv["study"]
    receipt = {
        "schema_version": "spectrasherpa-population-authority/1",
        "role": "cross_validation",
        "population": None,
        "fitted_populations": [],
        "qualification": "fold_executor_verified",
    }
    return NodeResult(
        outputs={
            "default": {**data, "population_authority": receipt},
            "comparison": cv["selected_comparison"]["comparison"],
        },
        diagnostics={"fold_validation": data["fold_validation"], "population_authority": receipt},
    )


async def fit_publisher(model, transformed, raw, steps, design, preprocessing, params):
    """Recover all verified response columns and apply the visible PLS2 fold chain."""
    from spectra_sherpa.app.lib import anton_publisher_replay as publisher
    from spectra_sherpa.app.lib.sherpa_dataset import TargetContext

    from .nodes.modeling.calibration_cv_node import _capability, _fold_matrices, _validation_graph

    actual, specimens, record = publisher.verified_responses(raw)
    expected = record["expected"]
    from .node_base import node_registry

    def normalized(steps):
        return [
            (
                s["node_type"],
                node_registry.get_metadata(s["node_type"]).canonicalize_managed_parameters(s["parameters"]),
            )
            for s in steps
        ]

    if (
        design["cv_method"] != "published"
        or design["group_column"] != "source_fold"
        or design["selection_rule"] != "fixed"
        or params["n_components"] != expected["pls_components"]
        or params["scale"] != expected["pls_scale"]
        or design["folds"] != len(expected["fold_sizes"])
        or normalized(preprocessing)
        != normalized(
            [
                {"node_type": "preprocess.msc", "parameters": {"reference_method": "publisher"}},
                {
                    "node_type": "preprocess.derivative",
                    "parameters": {"method": "savitzky_golay_channel", "size": 25, "order": 1, "deriv": "1"},
                },
            ]
        )
    ):
        raise ValueError("Choose Selected response to change the publisher PLS2 protocol")
    plan = study_split_plan(
        raw.n_samples,
        method="published",
        folds=design["folds"],
        groups=specimens,
        published_folds=raw.sample_axis.sample_table["source_fold"],
    )
    # SciPy computes the float32 polynomial edge fits in batches. Preserve
    # the publisher's batch size and acquisition order for this row-local
    # derivative only, after the training-only MSC reference is frozen.
    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset

    from .executor import execute_study_step

    graph = _validation_graph(preprocessing[:1])
    capability = _capability(raw)
    matrices = []
    for fold in plan.folds:
        training, held_out = await _fold_matrices(graph, capability, raw, fold.train, fold.test)
        corrected = np.empty(raw.shape, dtype=np.float32)
        corrected[fold.train], corrected[fold.test] = training, held_out
        transformed_fold = await execute_study_step(
            "preprocess.derivative", steps[1][0], steps[1][2], SherpaDataset(X=corrected, feature_axis=raw.feature_axis)
        )
        x = transformed_fold.outputs["default"].X
        matrices.append((x[fold.train], x[fold.test]))
    summary, receipt = publisher.evaluate(raw, actual, specimens, record["wells"], expected, fold_inputs=matrices)
    publisher.verify_fold_evidence(receipt)
    responses = list(expected["r_squared"])
    transformed = transformed.copy()
    transformed.target = actual
    transformed.target_context = TargetContext(target_type="continuous", target_names=responses, target_units="g/L")
    output = await execute_study_step(
        "model.fitted_pls", model.node_id, {**model.parameters, "target_names": responses}, transformed
    )
    predicted = np.empty_like(actual)
    for fold, run in zip(plan.folds, receipt["runs"], strict=True):
        predicted[fold.test] = run["validation_predictions"]
    comparison = build_regression_comparison(
        actual, predicted, role="cross_validation", target_names=responses, sample_dataset=raw
    )
    scope = {
        "scope": "cross_validation",
        "method": "published",
        "n_folds": len(plan.folds),
        "repeats": 1,
        "refitted_node_ids": [key for key, _, _ in steps] + [model.node_id],
    }
    glucose = summary["metrics"][0]
    result = {
        **summary,
        "task_type": "regression",
        "glucose_oof_r2": glucose["sherpa_r2"],
        "published_glucose_r2": float(glucose["published_r2"]),
        "glucose_printed_match": glucose["printed_match"],
        "folds": len(plan.folds),
        "evaluated_spectra": raw.n_samples,
        "fold_evidence": receipt["runs"],
        "membership": receipt["sample_folds"],
        "fold_validation": scope,
        "cv_method": "published",
        "selected_components": params["n_components"],
        "selection_rule": "fixed",
        "response_names": responses,
        "response_units": ["g/L"] * len(responses),
        "fold_column": "source_fold",
    }
    output.outputs["component_curve"]["cross_validation"] = {
        **scope,
        "status": "available",
        "role": "development_tuning",
        "selected_comparison": {"components": params["n_components"], "comparison": comparison},
        "study": result,
        "rows": [],
        "n_samples": raw.n_samples,
    }
    return output
