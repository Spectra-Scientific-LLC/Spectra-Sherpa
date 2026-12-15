"""Exercise the published template through Workbench's DAG executor."""

import json
from types import SimpleNamespace

import numpy as np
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
    assert report["status"] == "Reproduced within ±0.03"
    assert report["publication_r2_tolerance"] == 0.03
    assert {m["target"]: m["sherpa_r2"] for m in report["metrics"]} == pytest.approx(
        {"glucose": 0.86786, "Na_acetate": 0.42484, "Mg_SO4": 0.87099}, abs=1e-5
    )
    assert all(metric["within_publication_tolerance"] for metric in report["metrics"])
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


def test_anton_method_help_distinguishes_status_from_print_precision():
    from pathlib import Path

    from spectra_sherpa.app.lib.anton_publisher_replay import PUBLICATION_R2_TOLERANCE

    text = (Path(__file__).resolve().parents[2] / "docs/nodes/selection-validation.md").read_text(encoding="utf-8")
    help_section = text.rsplit("## Anton 532 publisher-fold PLS (", 1)[1].split("\n## ", 1)[0]
    assert f"Reproduced within ±{PUBLICATION_R2_TOLERANCE}" in help_section
    assert "±0.005" in help_section and "printed" in help_section
