from datetime import datetime, timezone

import numpy as np
import pytest
from fastapi import HTTPException

from spectra_sherpa.app.api.v1.routes.workflow_export import (
    ReportExportInput,
    list_report_exports,
    record_report_export,
)
from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.services.dataset_target_statistics import target_correlations
from spectra_sherpa.app.services.run_lineage import project_run_lineage


def test_target_correlations_follow_inclusion_and_complete_pairs():
    data = SherpaDataset(
        np.ones((6, 2)),
        sample_axis=SampleAxis(include_mask=[True, True, True, True, True, False]),
        extra={
            "prop_names": ["A", "B", "constant", "misaligned"],
            "properties": {
                "A": [1.0, 2, 3, 4, 5, 1000],
                "B": [2.0, 4, np.nan, 8, np.nan, -1000],
                "constant": [1, 1, 1, 1, 1, 1],
                "misaligned": [1, 2, 3],
            },
        },
    )
    rows = target_correlations(data)
    assert rows == [
        {"left": "A", "right": "B", "n": 3, "r": pytest.approx(1.0)},
        {"left": "A", "right": "constant", "n": 5, "r": None},
        {"left": "B", "right": "constant", "n": 3, "r": None},
    ]


def test_worker_limit_survives_restart_and_respects_operator_override(tmp_path, monkeypatch):
    from spectra_sherpa.app.services import compute_settings

    monkeypatch.setattr(compute_settings, "is_local", lambda: True)
    monkeypatch.setattr(compute_settings, "_worker_file", lambda: tmp_path / "workers")
    monkeypatch.setattr(compute_settings, "logical_cpus", lambda: 4)
    monkeypatch.delenv(compute_settings.WORKER_ENV, raising=False)
    compute_settings.save_compute_limits(compute_settings.ComputeLimits(2))
    assert compute_settings.configured_limits().workers == 2
    with pytest.raises(ValueError):
        compute_settings.save_compute_limits(compute_settings.ComputeLimits(5))
    assert compute_settings.configured_limits().workers == 2
    monkeypatch.setenv(compute_settings.WORKER_ENV, "3")
    assert not compute_settings.user_controls_workers()
    assert compute_settings.configured_limits().workers == compute_settings.settings.dag_worker_pool_size


@pytest.fixture
async def saved_run_context(test_session, test_user):
    project = Project(user_id=test_user.id, name="Analyst project")
    other = Project(user_id=test_user.id, name="Other project")
    test_session.add_all([project, other])
    await test_session.flush()
    workflow = Workflow(user_id=test_user.id, project_id=project.id, name="PLS")
    test_session.add(workflow)
    await test_session.flush()
    common = dict(
        user_id=test_user.id,
        workflow_id=workflow.id,
        status="completed",
        params_snapshot={},
        results_summary={},
        executed_at=datetime.now(timezone.utc),
    )
    fitted = ExecutionRun(name="Fitted", project_id=project.id, run_kind="training", **common)
    test_session.add(fitted)
    await test_session.flush()
    artifact = ModelArtifact(
        artifact_uid="fitted-model",
        user_id=test_user.id,
        project_id=project.id,
        name="PLS",
        source_run_id=fitted.id,
        node_id="fit",
        model_type="pls",
        n_features=3,
        artifact_dir="unused",
        integrity_hash="example",
    )
    application = ExecutionRun(
        name="Applied",
        project_id=project.id,
        run_kind="batch_inference",
        succeeded_artifact_uids=["fitted-model"],
        **common,
    )
    unrelated = ExecutionRun(
        name="Applied",
        project_id=other.id,
        run_kind="batch_inference",
        succeeded_artifact_uids=["fitted-model"],
        **common,
    )
    test_session.add_all([artifact, application, unrelated])
    await test_session.commit()
    return project, other, workflow, fitted, application, unrelated


async def test_application_lineage_resolves_a_parent_outside_current_page(test_session, test_user, saved_run_context):
    project, other, _, fitted, application, unrelated = saved_run_context
    links = await project_run_lineage(test_session, test_user.id, project.id, [application])
    assert links[application.id].application_of_run_id == fitted.id
    assert await project_run_lineage(test_session, test_user.id, other.id, [unrelated]) == {}


async def test_report_history_retains_scoped_source_metadata(test_session, test_user, saved_run_context, monkeypatch):
    from spectra_sherpa.app.api.v1.routes import workflow_export

    async def allow_export(_user):
        return True

    monkeypatch.setattr(workflow_export, "check_export_allowed", allow_export)
    project, other, workflow, fitted, application, unrelated = saved_run_context
    payload = ReportExportInput(format="markdown", workflow_id=workflow.id, run_ids=[fitted.id, application.id])
    result = await record_report_export(project.id, payload, test_session, test_user)
    test_session.expunge_all()
    (retained,) = await list_report_exports(project.id, test_session, test_user)
    assert retained.id == result.id and retained.run_ids == [fitted.id, application.id]
    assert await list_report_exports(other.id, test_session, test_user) == []
    payload.run_ids = [unrelated.id]
    with pytest.raises(HTTPException, match="Report runs not found"):
        await record_report_export(project.id, payload, test_session, test_user)


async def test_dashboard_progress_keeps_target_units_and_exact_activity(
    test_session, test_user, saved_run_context, monkeypatch
):
    from spectra_sherpa.app.models.report_export import ReportExport
    from spectra_sherpa.app.services import project_target_progress

    monkeypatch.setattr(project_target_progress, "_model_targets", lambda artifact: [("Moisture", "%")])
    project, other, workflow, _, application, _ = saved_run_context
    test_session.add(
        ReportExport(
            user_id=test_user.id,
            project_id=project.id,
            workflow_id=workflow.id,
            workflow_name=workflow.name,
            run_ids=[application.id],
            format="html",
        )
    )
    await test_session.flush()
    progress = await project_target_progress.recent_target_progress(test_session, test_user.id, [project.id, other.id])
    (target,) = progress[project.id]
    assert (target.target, target.units) == ("Moisture", "%")
    assert target.development and target.applied and target.reported
    assert not target.held_out and progress[other.id] == []


def test_development_leaders_require_named_units_and_one_common_cv_protocol():
    from dataclasses import replace

    from spectra_sherpa.app.contracts.comparison_evidence import EvaluationEvidence, ResolvedComparisonEvidence
    from spectra_sherpa.app.schemas.scientific_comparison import EvidenceReference
    from spectra_sherpa.app.services.development_leaders import _rank_resolved

    def result(run_id, score, feature="common", units="mg/L"):
        return ResolvedComparisonEvidence(
            reference=EvidenceReference(kind="run", id=str(run_id), provider="runs", revision="a" * 64),
            label=f"Run {run_id}",
            evaluations=(
                EvaluationEvidence(
                    role="training_cv",
                    sample_ids=(),
                    observations=(),
                    predictions=(),
                    feature_receipt=feature,
                    response_identity="analyte",
                    response="Analyte",
                    units=units,
                    aggregate_metrics={"rmsecv": score},
                    aggregate_protocol="folds-one",
                ),
            ),
        )

    first, second = result(1, 1.0), result(2, 0.8)
    (leader,) = _rank_resolved([first, second])
    assert (leader.run_id, leader.rmsecv, leader.compared_runs) == (2, 0.8, 2)
    assert _rank_resolved([first, second, result(3, 0.7, feature="different")]) == []
    assert _rank_resolved([first, replace(second, incomplete_roles=frozenset({"training_cv"}))]) == []
    assert _rank_resolved([result(1, 1.0, units=None), result(2, 0.8, units=None)]) == []
