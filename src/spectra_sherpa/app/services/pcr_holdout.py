"""Identify the direct PCR holdout used for evidence and controlled method changes."""


def direct_pcr_path(nodes, edges, model_id):
    # Scope this first method change to a single direct holdout. Refuse
    # extra consumers, alternative targets or disconnected evaluation paths.
    steps = {node["node_type"]: node for node in nodes}
    if len(steps) != len(nodes) or set(steps) != {
        "data.file_load",
        "data.train_test_split",
        "model.fitted_pcr",
        "model.predict_regression",
        "diagnostics.labeled_regression_evaluator",
    }:
        raise ValueError("Expected a single direct PCR evaluation")
    model = steps["model.fitted_pcr"]
    source = steps["data.file_load"]["node_id"]
    split = steps["data.train_test_split"]["node_id"]
    predict = steps["model.predict_regression"]["node_id"]
    evaluate = steps["diagnostics.labeled_regression_evaluator"]["node_id"]
    expected = {
        (source, "default", split, "X"),
        (split, "X_train", model_id, "default"),
        (model_id, "fitted_state", predict, "fitted_state"),
        (split, "X_test", predict, "default"),
        (predict, "default", evaluate, "default"),
        (split, "y_test", evaluate, "y_true"),
        (split, "X_test", evaluate, "sample_context"),
    }
    actual = {(e["from_node_id"], e["from_output"], e["to_node_id"], e["to_input"]) for e in edges}
    if model["node_id"] != model_id or actual != expected or len(actual) != len(edges):
        raise ValueError("Different model or evaluation bindings")
    return model, source
