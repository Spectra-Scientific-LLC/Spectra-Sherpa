"""Exercise the published template through Workbench's DAG executor."""

import json

import pytest

from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.lib.anton_publisher_replay import verify_local_receipt
from spectra_sherpa.app.services.dag.executor import DAGExecutor, WorkflowNode


@pytest.mark.asyncio
async def test_retained_anton_glucose_report(tmp_path):
    template = next(t for t in TemplateLoader().load_all() if t["slug"] == "anton-532-publisher-fold-pls")
    executor = DAGExecutor(process_pool=None)
    for node in template["template_data"]["nodes"]:
        executor.add_node(WorkflowNode(node["node_id"], node["node_type"], node["parameters"]))
    result = (await executor.execute())["evaluation"]["default"]
    path = tmp_path / "report.json"
    path.write_text(json.dumps(result))
    report = json.loads(path.read_text())
    assert report["fold_sizes"] == [50, 55, 55, 55, 55]
    assert report["specimens"] == 54
    assert len(report["membership"]) == report["evaluated_spectra"] == 270
    assert report["published_glucose_r2"] == 0.87
    assert report["glucose_oof_r2"] == pytest.approx(0.87, abs=0.005)
    assert report["glucose_within_tolerance"] is True
    assert report["metrics"][1]["within_tolerance"] is False
    assert report["status"] == "Reproduced"
    assert all(metric["within_publication_tolerance"] for metric in report["metrics"])
    verify_local_receipt(
        {"runs": report["fold_evidence"], "sample_folds": report["membership"]},
        {"runs": result["fold_evidence"], "sample_folds": result["membership"]},
    )
