"""Exercise the published template through Workbench's DAG executor."""

import json
from copy import deepcopy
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
    _check_study_identity(template, report)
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


def _check_study_identity(template, report):
    from spectra_sherpa.app.services.retained_study_metrics import retained_study_metrics
    from spectra_sherpa.app.services.run_output_retention import retain_run_outputs
    from spectra_sherpa.app.services.study_identity import anton_launch_identity, confirmed_binding, retained_binding

    binding = anton_launch_identity(SimpleNamespace(**template), "1")
    definition = {
        "study_binding": binding.model_dump(),
        "integrity_hash": "a" * 64,
        "nodes": template["template_data"]["nodes"],
    }
    outputs = {"evaluation": {"default": report}}
    assert confirmed_binding(definition, None, None, outputs=outputs) == binding
    assert confirmed_binding(definition, None, None) is None
    assert confirmed_binding({}, None, None, outputs=outputs) is None
    assert confirmed_binding(dict(definition, variant_origin={"parent_run_id": 8}), None, None, outputs=outputs) is None
    run = SimpleNamespace(
        user_id=1, status="completed", integrity_hash="a" * 64, evidence_completeness=retain_run_outputs(1, outputs, {})
    )
    facts = retained_study_metrics(run, definition)
    assert retained_binding(run, definition, None, None, study_metrics=facts) == binding
    assert retained_binding(run, definition, None, None) is None
    for change in ({"source_sha256": "b" * 64}, {"claim_revision": 2}, {"dataset_version": "9" * 40}):
        other = dict(definition, study_binding={**binding.model_dump(), **change})
        assert confirmed_binding(other, None, None, outputs=outputs) is None
        assert retained_study_metrics(run, other) == []
    wrong = dict(report, provenance={**report["provenance"], "source_sha256": "0" * 64})
    assert confirmed_binding(definition, None, None, outputs={"evaluation": {"default": wrong}}) is None
    run.integrity_hash = "f" * 64
    assert retained_binding(run, definition, None, None, study_metrics=facts) is None


@pytest.mark.parametrize("change", ["version", "fold", "bytes"])
def test_anton_launch_refuses_changed_deposit(tmp_path, monkeypatch, change):
    from spectra_sherpa.app.lib import local_example_pack as pack
    from spectra_sherpa.app.lib.anton_publisher_replay import ANTON_DATASET, checked_study_reference

    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    root, example = pack._prepared_example(ANTON_DATASET)
    member = example.files[0]
    if change == "version":
        example.source_version = "b" * 40
    elif change == "fold":
        assignments = member.publisher_folds.by_sample_id
        key = next(iter(assignments))
        assignments[key] = (assignments[key] + 1) % 5
    else:
        root = tmp_path
        (root / member.name).write_bytes(b"changed")
    monkeypatch.setattr(pack, "_prepared_example", lambda name: (root, example))
    with pytest.raises(ValueError, match="publisher folds|SHA-256"):
        checked_study_reference(check_bytes=True)
