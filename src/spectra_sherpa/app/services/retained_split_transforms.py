"""Verify matched post-split preprocessing from retained outputs only."""

from __future__ import annotations

import numpy as np


def _branch(exact, split, branch, node, kind):
    from spectra_sherpa.app.services.paired_evaluation import restore_dataset

    source = exact(split, "X_" + branch)
    output = exact(node, "default")
    raw = restore_dataset(source)
    transformed = restore_dataset(output)
    history = source["provenance"]
    steps = output["provenance"]
    if (
        history[-1]["node_id"] != split
        or history[-1]["op_id"] != "data.train_test_split"
        or history[-1]["parameters"]["split"] != branch
        or len(steps) != len(history) + 1
        or steps[:-1] != history
        or steps[-1]["node_id"] != node
        or steps[-1]["op_id"] != kind
        or raw.shape != transformed.shape
        or any(source[k] != output[k] for k in ("target", "target_context", "y_axis", "x_axis"))
        or any(source["extra"].get(k) != output["extra"].get(k) for k in ("ingestion.authority", "source_collection"))
    ):
        raise ValueError("Unverified split transform")
    return raw, steps[-1]["parameters"]


def verified_split_pair(nodes, inputs, split, train, test, exact):
    """Admit two sibling transforms only with matching settings and row custody."""
    from spectra_sherpa.app.services.dag.fitted_input_identity import require_fitted_input_identity
    from spectra_sherpa.app.services.dag.nodes.preprocessing.msc_node import MSCNode, _validated_msc_state
    from spectra_sherpa.app.services.dag.nodes.preprocessing.normalize_node import (
        NormalizeNode,
        _normalize_transform_state,
    )
    from spectra_sherpa.app.services.dag.nodes.preprocessing.smooth_node import SmoothNode

    operations = {
        "preprocess.msc": MSCNode,
        "preprocess.smooth": SmoothNode,
        "preprocess.normalize": NormalizeNode,
    }
    if exact is None or train == test:
        return False
    kind = nodes[train]["node_type"]
    if kind != nodes[test]["node_type"] or kind not in operations:
        return False
    msc = kind == "preprocess.msc"
    for key, port in ((train, "X_train"), (test, "X_test")):
        expected = {"default": (split, port)}
        if msc and (key == test or "reference" in inputs[key]):
            expected["reference"] = (split, "X_train")
        if inputs[key] != expected:
            return False
    try:
        metadata = operations[kind].metadata
        params = metadata.canonicalize_parameters(nodes[train]["parameters"])
        if params != metadata.canonicalize_parameters(nodes[test]["parameters"]):
            return False
        training, left = _branch(exact, split, "train", train, kind)
        held_out, right = _branch(exact, split, "test", test, kind)
        if left != right:
            return False
        if kind == "preprocess.normalize":
            # Every statistic comes from the spectrum itself, so equal settings
            # and the sample-local replay record leave no training state to leak.
            return left == {**params, "transform_state": _normalize_transform_state(training.data, params)}
        if not msc:
            return left == params
        state = left["transform_state"]
        reference, _, _ = _validated_msc_state(state)
        if left["state_serializer"] != state["serializer"] or left["reference_method"] != state["reference_method"]:
            return False
        for source in (training, held_out):
            require_fitted_input_identity(source, state["input_identity"], features=source.n_features)
        # Verify the recorded mean against training rows alone. No correction,
        # fitting, prediction or scoring is performed during a read.
        return params["reference_method"] == state["reference_method"] == "mean" and np.array_equal(
            reference, np.mean(training.data, axis=0, dtype=np.float64)
        )
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, np.linalg.LinAlgError):
        return False
