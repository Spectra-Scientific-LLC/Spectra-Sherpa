from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from spectra_sherpa.app.api.v1.routes import workflow_export
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_node import WorkflowNode
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.services import run_population_summary, run_validation_summary


@pytest.mark.asyncio
async def test_report_uses_saved_graph_not_current_canvas_and_discloses_missing_history(
    test_session,
    test_user,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(workflow_export, "check_export_allowed", AsyncMock(return_value=True))
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    workflow = Workflow(user_id=test_user.id, name="Changed canvas", description="New hypothesis")
    test_session.add(workflow)
    await test_session.flush()
    test_session.add(
        WorkflowNode(
            workflow_id=workflow.id,
            node_id="edited",
            node_type="preprocess.scale",
            label="Not the saved method",
            parameters={"method": "autoscale"},
            position_x=0,
            position_y=0,
        )
    )
    definition = {
        "schema_version": 1,
        "name": "Original method",
        "nodes": [
            {
                "node_id": "saved",
                "node_type": "preprocess.scale",
                "label": "Saved center",
                "parameters": {"method": "mean_center"},
                "position_x": 0,
                "position_y": 0,
            },
        ],
        "edges": [],
    }
    run = ExecutionRun(
        user_id=test_user.id,
        workflow_id=workflow.id,
        name="Inspected run",
        status="completed",
        params_snapshot={},
        results_summary={"saved": {"rmse": 0.5}},
        executed_at=datetime.now(timezone.utc),
        run_kind="data",
        evidence_completeness=retention.retain_run_outputs(
            test_user.id,
            {"__workflow__": {"definition": definition}},
            {},
        ),
    )
    test_session.add(run)
    await test_session.commit()

    from unittest.mock import Mock

    opened = []
    read = retention.read_output

    def checked_read(owner, item):
        opened.append((owner, item.sha256))
        return read(owner, item)

    monkeypatch.setattr(retention, "read_output", checked_read)
    monkeypatch.setattr(run_population_summary, "read_output", checked_read)
    summary_spy = Mock(wraps=run_validation_summary.validation_summary)
    monkeypatch.setattr(run_validation_summary, "validation_summary", summary_spy)
    report = await workflow_export.get_report_data(
        workflow.id, run_ids=str(run.id), session=test_session, current_user=test_user
    )
    assert len(opened) == 1, "Report and population summary must share one verified definition read"
    assert summary_spy.call_args.kwargs["include_row_level_plots"] is False
    await workflow_export.get_report_data(
        workflow.id,
        run_ids=str(run.id),
        include_row_level_plots=True,
        session=test_session,
        current_user=test_user,
    )
    assert len(opened) == 2, "A new report request must reverify the retained definition"
    assert summary_spy.call_args.kwargs["include_row_level_plots"] is True
    assert report["name"] == "Original method"
    assert report["description"] is None
    assert report["nodes"] == definition["nodes"]
    assert report["runs"][0]["saved_definition"] == definition
    assert "not the complete" in report["runs"][0]["evidence_notice"]
    assert report["runs"][0]["prediction_context"] is None
    assert report["runs"][0]["selection_provenance"]["state"] == "unavailable"
    assert report["runs"][0]["selection_provenance"]["reason"] is None

    context = {
        "role": "prediction_only",
        "instrument_relation": "different",
        "calibration_instrument": "M5",
        "prediction_instrument": "MP5",
        "transfer_correction": "none",
        "held_out_accuracy_applies": False,
    }
    run.source_metadata = {**(run.source_metadata or {}), "prediction_context": context}
    await test_session.commit()
    report = await workflow_export.get_report_data(
        workflow.id, run_ids=str(run.id), session=test_session, current_user=test_user
    )
    assert report["runs"][0]["prediction_context"] == context

    run.evidence_completeness = None
    await test_session.commit()
    report = await workflow_export.get_report_data(
        workflow.id, run_ids=str(run.id), session=test_session, current_user=test_user
    )
    assert report["nodes"] == []
    assert report["runs"][0]["saved_definition"] is None
    assert "not substituted" in report["runs"][0]["evidence_notice"]

    with pytest.raises(HTTPException) as exc:
        await workflow_export.get_report_data(
            workflow.id, run_ids=f"{run.id},999999", session=test_session, current_user=test_user
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("exact_selection", [False, True])
async def test_fresh_report_without_source_outputs_never_infers_age_or_a_viewable_map(
    test_session, test_user, tmp_path, monkeypatch, exact_selection
):
    monkeypatch.setattr(workflow_export, "check_export_allowed", AsyncMock(return_value=True))
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    workflow = Workflow(user_id=test_user.id, name="Soil nitrogen")
    test_session.add(workflow)
    await test_session.flush()
    definition = {
        "schema_version": 1,
        "name": workflow.name,
        "nodes": [{"node_id": "data_1", "node_type": "data.collection_load", "parameters": {}}],
        "edges": [],
    }
    revisions = (
        [{"source_node_id": "data_1", "revision_number": 1, "selection": {"dataset_name": "Soil NIR"}}]
        if exact_selection
        else []
    )
    run = ExecutionRun(
        user_id=test_user.id,
        workflow_id=workflow.id,
        name="Calibration",
        status="completed",
        params_snapshot={},
        results_summary={},
        executed_at=datetime.now(timezone.utc),
        run_kind="data",
        source_metadata={"data_selection_revisions": revisions},
        evidence_completeness=retention.retain_run_outputs(
            test_user.id, {"__workflow__": {"definition": definition}}, {}
        ),
    )
    test_session.add(run)
    await test_session.commit()
    report = await workflow_export.get_report_data(
        workflow.id, run_ids=str(run.id), session=test_session, current_user=test_user
    )
    saved = report["runs"][0]
    selection = saved["selection_provenance"]
    assert selection["state"] == ("exact" if exact_selection else "unavailable")
    assert selection["reason"] is None and selection["revisions"] == revisions
    assert saved["evidence_gaps"] == []
    assert "No retained output gaps" not in saved["evidence_notice"]
    for key in ("summary_rows", "rows"):
        values = [row["value"] for row in saved["validation_summary"][key]]
        assert run_population_summary.NOT_RECORDED in values
        assert run_population_summary.SCOPE not in values
        assert "in Runs" not in str(values)
        assert ("Soil NIR" in values) == exact_selection
        assert ("current selections were not substituted" in str(values)) != exact_selection


@pytest.mark.parametrize("status", ["pending", "running"])
def test_report_waits_until_retention_has_finished(status):
    run = ExecutionRun(status=status, evidence_completeness=None)
    assert workflow_export._run_evidence_gaps(run) == []
    run.status = "completed"
    assert workflow_export._run_evidence_gaps(run)[0].category == "unverified"
