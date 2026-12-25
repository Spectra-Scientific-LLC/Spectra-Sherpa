"""A transformed held-out score must still belong to its exact training branch."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis, TargetContext
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.services.dag.nodes.data.split_planner import materialize_split_outputs, plan_train_test_split
from spectra_sherpa.app.services.dag.nodes.preprocessing.msc_node import MSCNode
from spectra_sherpa.app.services.dag.nodes.preprocessing.normalize_node import NormalizeNode
from spectra_sherpa.app.services.dag.nodes.preprocessing.smooth_node import SmoothNode
from spectra_sherpa.app.services.retained_regression_comparison import _BoundedOutputReader
from spectra_sherpa.app.services.saved_model_overview import heldout_regression_evaluator_nodes


@pytest.fixture
def paired(tmp_path, monkeypatch):
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))

    def build(smooth=False, leak=False, snv=False):
        x = np.random.default_rng(4).normal(size=(16, 9)) + np.arange(9.0)
        y = np.arange(16.0)
        context = TargetContext(
            target_names=["Water"], selected_target="Water", target_units="%", target_type="continuous"
        )
        source = SherpaDataset(
            X=x,
            target=y,
            target_context=context,
            sample_axis=SampleAxis(sample_table={"sample_id": [str(i) for i in range(16)]}),
            feature_axis=SpectralAxis(values=np.arange(9.0) + 800.0, units="nm", title="Wavelength"),
        )
        plan = plan_train_test_split(x, y, method="random", random_seed=42)
        split = materialize_split_outputs(source, x, y, plan, node_id="split", target_context=context)
        outputs = {"split": split}
        nodes = [
            dict(node_id=key, node_type=kind)
            for key, kind in [
                ("split", "data.train_test_split"),
                ("fit", "model.fitted_pcr"),
                ("predict", "model.predict_regression"),
                ("score", "diagnostics.labeled_regression_evaluator"),
            ]
        ]
        edges = [
            ("fit", "fitted_state", "predict", "fitted_state"),
            ("predict", "default", "score", "default"),
            ("split", "y_test", "score", "y_true"),
            ("split", "X_test", "score", "sample_context"),
        ]
        for key, port, target in [("train", "X_train", "fit"), ("test", "X_test", "predict")]:
            if smooth:
                op = SmoothNode
                params = dict(method="savitzky_golay", size=5, order=2)
                kwargs = {}
            elif snv:
                op = NormalizeNode
                params = dict(method="snv")
                kwargs = {}
            else:
                op = MSCNode
                params = dict(reference_method="mean")
                kwargs = {"reference": split["X_test" if leak else "X_train"]}
                edges.append(("split", "X_train", key, "reference"))
            nodes.append(dict(node_id=key, node_type=op.metadata.node_type, parameters=params))
            edges.extend([("split", port, key, "default"), (key, "default", target, "default")])
            outputs[key] = asyncio.run(op(key, params).execute(input_data=split[port], **kwargs)).outputs
        graph = dict(
            nodes=nodes, edges=[dict(from_node_id=a, from_output=b, to_node_id=c, to_input=d) for a, b, c, d in edges]
        )
        inventory = RunEvidence.model_validate(retention.retain_run_outputs(1, outputs, {}))
        return graph, _BoundedOutputReader(SimpleNamespace(user_id=1), inventory)

    return build


@pytest.mark.parametrize("smooth", [False, True])
def test_exact_pair_requires_saved_outputs(paired, smooth):
    graph, read = paired(smooth=smooth)
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == ["score"]
    assert heldout_regression_evaluator_nodes(graph, "fit") == []
    del read.evidence.outputs["test"]["default"]
    read.reads.clear()
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == []


def test_matching_states_fitted_on_test_rows_are_refused(paired):
    graph, read = paired(leak=True)
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == []


@pytest.mark.parametrize(
    "damage",
    ["test_reference", "missing_reference", "second_reference", "wrong_split", "settings", "order", "branch", "model"],
)
def test_damaged_pair_has_no_evaluator(paired, damage):
    graph, read = paired()
    ref = next(e for e in graph["edges"] if e["to_node_id"] == "test" and e["to_input"] == "reference")
    if damage == "test_reference":
        ref["from_output"] = "X_test"
    elif damage == "missing_reference":
        graph["edges"].remove(ref)
    elif damage == "second_reference":
        graph["edges"].append(ref.copy())
    elif damage == "wrong_split":
        graph["nodes"].append(dict(node_id="other", node_type="data.train_test_split"))
        ref["from_node_id"] = "other"
    elif damage == "settings":
        graph["nodes"][-1]["parameters"]["reference_method"] = "median"
    elif damage == "order":
        read("test", "default")["y_axis"]["sample_table"]["sample_id"].reverse()
    elif damage == "branch":
        next(e for e in graph["edges"] if e["to_node_id"] == "test" and e["to_input"] == "default")[
            "from_output"
        ] = "X_train"
    else:
        graph["edges"][0]["from_node_id"] = "train"
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == []


def test_smoothing_must_use_the_saved_training_settings(paired):
    graph, read = paired(smooth=True)
    graph["nodes"][-1]["parameters"]["size"] = 7
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == []
    graph["nodes"][-2]["parameters"]["size"] = 7
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == []


def test_unrelated_multi_input_does_not_hide_the_exact_fit(paired):
    graph, read = paired()
    graph["nodes"].append(dict(node_id="unrelated", node_type="data.concatenate"))
    for source in ("train", "test"):
        graph["edges"].append(
            dict(from_node_id=source, from_output="default", to_node_id="unrelated", to_input="datasets")
        )
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == ["score"]


def test_snv_branches_need_matching_settings_and_sample_local_replay(paired):
    graph, read = paired(snv=True)
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == ["score"]
    step = read("test", "default")["provenance"][-1]["parameters"]
    step["transform_state"]["replay"] = "fitted"
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == []
    step["transform_state"]["replay"] = "sample_local"
    graph["nodes"][-1]["parameters"]["std_ddof"] = 1
    assert heldout_regression_evaluator_nodes(graph, "fit", read) == []
