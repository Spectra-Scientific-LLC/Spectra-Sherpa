"""Exercise the published template through Workbench's DAG executor."""

import json
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.lib.anton_publisher_replay import verify_local_receipt
from spectra_sherpa.app.services.dag.executor import DAGExecutor, WorkflowEdge, WorkflowNode


@pytest.mark.asyncio
async def test_retained_anton_glucose_report(tmp_path):
    template = next(t for t in TemplateLoader().load_all() if t["slug"] == "anton-532-publisher-fold-pls")
    from spectra_sherpa.app.services.model_store import ModelStore
    from spectra_sherpa.core.execution_runtime import ExecutionRuntime

    executor = DAGExecutor(process_pool=None, runtime=ExecutionRuntime(model_artifact_writer=ModelStore(tmp_path)))
    for node in template["template_data"]["nodes"]:
        parameters = (
            {"experiment_id": 1, "file_id": 1, "stage": "raw"} if node["node_id"] == "data_1" else node["parameters"]
        )
        executor.add_node(WorkflowNode(node["node_id"], node["node_type"], parameters))
    from spectra_sherpa.app.lib.local_example_pack import prepared_example_view
    from spectra_sherpa.app.services.dag.nodes.selection.anton_publisher_replay_node import AntonPublisherReplayNode

    for edge in template["template_data"]["edges"]:
        executor.add_edge(WorkflowEdge(edge["from_node_id"], edge["to_node_id"]))
    executor.inject_result("data_1", {"default": prepared_example_view("prepared-bioprocess-analytes-anton-532")})
    result = (await executor.execute())["evaluation"]["default"]
    old = (await AntonPublisherReplayNode("old", {}).run()).outputs["default"]
    assert result["metrics"] == old["metrics"]
    for fold, prior in zip(result["fold_evidence"], old["fold_evidence"], strict=True):
        assert fold["partition"] == prior["partition"]
        assert fold["validation_predictions"] == prior["validation_predictions"]
    path = tmp_path / "report.json"
    path.write_text(json.dumps(result))
    report = json.loads(path.read_text())
    assert report["fold_sizes"] == [50, 55, 55, 55, 55]
    assert report["specimens"] == 54
    assert len(report["membership"]) == report["evaluated_spectra"] == 270
    assert report["published_glucose_r2"] == 0.87
    assert report["glucose_oof_r2"] == pytest.approx(0.87, abs=0.005)
    assert report["glucose_printed_match"] is True
    assert report["status"] == "Fold replay only"
    assert report["printed_matches"] == 2
    assert {m["target"]: (m["printed_r2"], m["printed_match"]) for m in report["metrics"]} == {
        "glucose": ("0.87", True),
        "Na_acetate": ("0.42", False),
        "Mg_SO4": ("0.87", True),
    }
    assert template["template_data"]["publication"]["status"] == "partly_reproduced"
    assert {m["target"]: m["sherpa_r2"] for m in report["metrics"]} == pytest.approx(
        {"glucose": 0.86786, "Na_acetate": 0.42484, "Mg_SO4": 0.87099}, abs=1e-5
    )
    from spectra_sherpa.app.services.retained_study_metrics import _facts

    kind = "selection.anton_publisher_replay"
    assert len(_facts("evaluation", kind, report)) == 3
    for mutate in (
        lambda r: r["fold_evidence"].append(r["fold_evidence"][0]),
        lambda r: r["membership"].append(r["membership"][0]),
        lambda r: r["membership"][0].update(specimen_id="unknown"),
        lambda r: r["fold_evidence"][0]["calibration_ids"].append(r["fold_evidence"][0]["calibration_ids"][0]),
        lambda r: r["fold_evidence"][0]["validation_identity"]["sample_ids"].append(
            r["fold_evidence"][0]["validation_identity"]["sample_ids"][0]
        ),
        lambda r: r["fold_evidence"][0]["validation_predictions"][0].pop(),
        lambda r: r["fold_evidence"][0]["validation_identity"]["response_identity"]["names"].reverse(),
        lambda r: r["fold_evidence"][0]["validation_identity"]["response_identity"]["units"].pop(),
    ):
        changed = deepcopy(report)
        mutate(changed)
        with pytest.raises(ValueError):
            _facts("evaluation", kind, changed)
    verify_local_receipt(
        {"runs": report["fold_evidence"], "sample_folds": report["membership"]},
        {"runs": result["fold_evidence"], "sample_folds": result["membership"]},
    )


@pytest.mark.parametrize("success, slope", [(False, 1.0), (True, 0.0), (True, -1.0), (True, np.nan), (True, np.inf)])
def test_msc_refuses_failed_or_invalid_fit(monkeypatch, success, slope):
    from spectra_sherpa.app.lib import anton_publisher_replay as replay

    fit = SimpleNamespace(success=success, x=(0.0, slope), fun=1.0)
    monkeypatch.setattr(replay, "minimize", lambda *args, **kwargs: fit)
    with pytest.raises(ValueError, match="Anton 532 MSC"):
        replay.publisher_msc(np.ones((1, 3)), np.ones(3))


@pytest.mark.parametrize("value, printed", [(0.42499999, "0.42"), (0.425, "0.43"), (0.435, "0.44"), (-0.425, "-0.43")])
def test_printed_precision(value, printed):
    from spectra_sherpa.app.lib.anton_publisher_replay import printed_r2

    assert printed_r2(value) == printed


def test_anton_method_help_distinguishes_replay_from_validation():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "docs/nodes/selection-validation.md").read_text(encoding="utf-8")
    help_section = text.rsplit("## Anton 532 publisher-fold PLS (", 1)[1].split("\n## ", 1)[0]
    assert "0.42 versus 0.43" in help_section and "no independent test" in help_section


def test_publisher_msc_keeps_spectral_precision_across_numpy_versions(monkeypatch):
    from spectra_sherpa.app.lib import anton_publisher_replay as replay

    signals = np.array([[0.5, 1.0, 2.0]], dtype=np.float32)
    reference = np.ones(3, dtype=np.float32)
    parameters = np.array([0.71, 1.12], dtype=np.float64)

    def fixed_fit(objective, *args, **kwargs):
        loss = objective(parameters)
        expected = float(np.mean((signals[0] - (np.float32(0.71) + np.float32(1.12))) ** 2)) + 1e6
        assert loss == expected
        return SimpleNamespace(success=True, x=parameters, fun=loss)

    monkeypatch.setattr(replay, "minimize", fixed_fit)
    corrected = replay.publisher_msc(signals, reference)
    assert corrected.dtype == signals.dtype
    np.testing.assert_array_equal(corrected, (signals - np.float32(0.71)) / np.float32(1.12))
