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


async def fit_study(model, transformed, raw, steps, design):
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
    design.pop("target_names", None)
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
    if bound_groups is not None or method == "published":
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
    result = await calibration_cv(
        raw, preprocessing=preprocessing, scale=params["scale"], n_components=params["n_components"], **design
    )
    result.update(group_column=group_column or None, fold_column=fold_column or None)
    selected = result["selected_components"]
    fitted = type(model)(
        model.node_id,
        {**model.parameters, "n_components": selected, "component_curve_max": min(design["max_components"], 20)},
    )
    output = fitted._execute_sync(transformed, study=True)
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
