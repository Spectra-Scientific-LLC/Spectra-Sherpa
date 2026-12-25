from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Response


def test_model_application_has_one_durable_runs_resource_family() -> None:
    from fastapi import FastAPI

    from spectra_sherpa.app.api.v1.api import build_api_router

    app = FastAPI()
    app.include_router(build_api_router(include_server_routers=False))
    paths = set(app.openapi()["paths"])
    assert "/runs/batch" in paths
    assert "/runs/batch/folder" in paths
    assert "/runs/batch/files/{artifact_uid}" in paths
    assert "/models/{artifact_uid}/apply" not in paths
    assert "/workflows/{workflow_id}/predict" not in paths
    assert "/deploy/workflows/{workflow_id}/predict/batch" not in paths
    assert "/deploy/models/{artifact_uid}/predict/files" not in paths


async def _seed_artifact(test_session, test_user, *, project_id: int | None = None):
    from spectra_sherpa.app.models.model_artifact import ModelArtifact
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.models.workflow import Workflow

    project = Project(user_id=test_user.id, name="Run project")
    test_session.add(project)
    await test_session.flush()

    workflow = Workflow(user_id=test_user.id, project_id=project.id, name="Training workflow")
    test_session.add(workflow)
    await test_session.flush()

    artifact = ModelArtifact(
        artifact_uid=f"artifact-{project_id or project.id}",
        user_id=test_user.id,
        project_id=project_id or project.id,
        workflow_id=workflow.id,
        workflow_version_id=None,
        node_id="model_train_1",
        model_type="plsda",
        name="PLSDA — auto",
        display_name="PLSDA — named",
        artifact_dir="/tmp/model",
        integrity_hash="hash",
        n_features=4,
        tags=["calibration"],
        is_active=True,
    )
    test_session.add(artifact)
    await test_session.commit()
    return project, workflow, artifact


@pytest.mark.asyncio
async def test_file_batch_creates_durable_pending_run_before_worker_starts(
    test_session, test_user, monkeypatch, tmp_path
):
    from sqlalchemy import select

    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.schemas.deploy import BatchPredictRequest

    project, workflow, artifact = await _seed_artifact(test_session, test_user)
    scheduled: list[int] = []

    async def capture_job(job_id, _work):
        scheduled.append(job_id)

    monkeypatch.setattr(runs_route.job_manager, "run_job", capture_job)
    payload = BatchPredictRequest(
        folder_path=str(tmp_path),
        artifact_uid=artifact.artifact_uid,
        run_name="Private prediction batch",
    )
    response = await runs_route._start_file_batch(
        payload,
        SimpleNamespace(
            workflow=SimpleNamespace(id=workflow.id, project_id=project.id, nodes=[]),
            artifact=artifact,
        ),
        [Path(tmp_path / "sample.csv")],
        test_session,
        test_user,
        input_metadata={"inputs": [{"name": "sample.csv", "sha256": "f" * 64}]},
    )

    run = await test_session.scalar(select(ExecutionRun).where(ExecutionRun.id == response.run_id))
    assert run is not None
    assert run.status == "running"
    assert run.run_kind == "batch_inference"
    assert run.produced_artifact_uids == []
    assert run.attempted_artifact_uids == [artifact.artifact_uid]
    assert run.succeeded_artifact_uids == []
    assert run.source_metadata["inputs"][0]["name"] == "sample.csv"
    await runs_route.asyncio.sleep(0)
    assert scheduled == [response.job_id]


@pytest.mark.asyncio
async def test_folder_batch_route_resolves_authorized_files_and_starts_durable_run(
    test_session, test_user, monkeypatch, tmp_path
):
    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.schemas.deploy import BatchPredictRequest, BatchPredictResponse
    from spectra_sherpa.app.services import batch_predict, workflow_access

    binding = SimpleNamespace(workflow=SimpleNamespace(nodes=[], project_id=17))
    files = [tmp_path / "sample.csv"]
    resolve = AsyncMock(return_value=binding)
    validate_access = AsyncMock()
    validate_folder = AsyncMock(return_value=tmp_path)
    discover = Mock(return_value=files)
    started = BatchPredictResponse(job_id=9, run_id=12, message="started")
    start = AsyncMock(return_value=started)
    monkeypatch.setattr(runs_route, "_resolve_owned_deployment_binding", resolve)
    monkeypatch.setattr(runs_route, "_start_file_batch", start)
    monkeypatch.setattr(workflow_access, "validate_workflow_execution_access", validate_access)
    monkeypatch.setattr(batch_predict, "validate_user_folder_path", validate_folder)
    monkeypatch.setattr(batch_predict, "discover_files", discover)
    payload = BatchPredictRequest(folder_path=str(tmp_path), artifact_uid="artifact-a")

    response = await runs_route.batch_run_folder(payload, session=test_session, current_user=test_user)

    assert response == started
    resolve.assert_awaited_once_with(test_session, user_id=test_user.id, artifact_uid="artifact-a")
    validate_access.assert_awaited_once_with([], None, test_user.id, 17, test_session)
    validate_folder.assert_awaited_once_with(test_session, str(tmp_path), test_user.id)
    discover.assert_called_once_with(str(tmp_path), payload.file_pattern)
    start.assert_awaited_once_with(payload, binding, files, test_session, test_user, started_via="api")


@pytest.mark.asyncio
@pytest.mark.parametrize("n_features", [4, 60_000])
async def test_batch_run_artifacts_persists_artifact_keyed_run(test_session, test_user, monkeypatch, n_features):
    import numpy as np

    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset
    from spectra_sherpa.app.services.run_output_retention import read_output

    project, _, artifact = await _seed_artifact(test_session, test_user)
    original = SherpaDataset(
        X=np.ones((2, n_features)), sample_axis=SampleAxis(labels=["A", "B"], include_mask=[True, False])
    )

    async def fake_load_project_dataset(*_args, **_kwargs):
        return SimpleNamespace(
            dataset=original,
            experiment_id=123,
            experiment_name="Wine",
            project_id=project.id,
            file_ids=[456],
            stage="raw",
            asset_id="a",
            source_manifest_sha256="f" * 64,
        )

    async def fake_apply_model_to_dataset(
        artifact_uid,
        _dataset,
        *,
        scope,
        execution_evidence=None,
        presentation_multiplier=1,
        acknowledge_legacy_input_uncertainty=False,
    ):
        assert acknowledge_legacy_input_uncertainty is False
        execution_evidence.update(
            definition={
                "nodes": [{"node_id": node_id} for node_id in ("sink", "emitter", "unknown")],
                "edges": [],
            },
            outputs={"emitter": {"default": [1, 2]}},
            node_statuses={"sink": "completed"},
        )
        return {
            "artifact_uid": artifact_uid,
            "model_type": "plsda",
            "n_samples": 2,
            "sample_indices": [0, 1],
            "predictions": ["A", "B"],
            "applicability": {
                "method": "fitted_t2_q",
                "reference_samples": 12,
                "t2_limit": 4.0,
                "q_limit": 1.0,
                "claim_scope": "provisional_calibration_screening",
                "rows": [
                    {"row_index": 0, "screening_status": "within_global_screen", "t2": 2.0, "q": 0.3},
                    {"row_index": 1, "screening_status": "outside_global_screen", "t2": 5.0, "q": 0.4},
                ],
            },
            "metrics": {"accuracy": 0.9},
            "scope": scope,
        }

    monkeypatch.setattr(runs_route, "load_project_dataset", fake_load_project_dataset)
    monkeypatch.setattr(runs_route, "apply_model_to_dataset", fake_apply_model_to_dataset)

    payload = runs_route.ArtifactBatchRunRequest(
        artifact_uids=[artifact.artifact_uid],
        dataset=runs_route.RunDatasetRef(experiment_id=123),
        scope="all",
        run_name="Artifact batch on wine",
    )

    http_response = Response()
    response = await runs_route.batch_run_artifacts(
        payload,
        response=http_response,
        _dg=None,
        session=test_session,
        current_user=test_user,
    )

    assert http_response.status_code == 201
    assert response.status == "completed"
    assert response.run is not None
    assert response.run.name == "Artifact batch on wine"
    assert response.run.run_kind == "batch_inference"
    assert response.run.attempted_artifact_uids == [artifact.artifact_uid]
    assert response.run.succeeded_artifact_uids == [artifact.artifact_uid]
    assert response.run.node_statuses[f"{artifact.artifact_uid}::sink"] == "completed"
    assert response.run.node_statuses[f"{artifact.artifact_uid}::emitter"] == "completed"
    assert response.run.node_statuses[f"{artifact.artifact_uid}::unknown"] == "pending"
    assert response.run.source_type == "batch"
    assert response.run.source_metadata["dataset"]["experiment_id"] == 123
    assert response.run.source_metadata["dataset"]["asset_id"] == "a"
    assert response.run.source_metadata["dataset"]["source_manifest_sha256"] == "f" * 64
    assert response.run.results_summary[artifact.artifact_uid]["accuracy"] == 0.9
    assert response.results[0].status == "completed"
    inventory = response.run.evidence_completeness.outputs
    result = read_output(test_user.id, inventory[artifact.artifact_uid]["default"])
    assert result["predictions"] == ["A", "B"]
    assert [row["screening_status"] for row in result["applicability"]["rows"]] == [
        "within_global_screen",
        "outside_global_screen",
    ]
    original.X[0, 0] = 99
    saved = read_output(test_user.id, inventory["__application__"]["input"])
    assert saved["data"][0][0] == 1
    assert saved["y_axis"]["include_mask"] == [True, False]


@pytest.mark.asyncio
async def test_batch_run_artifacts_rejects_cross_project_dataset(test_session, test_user, monkeypatch):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes import runs as runs_route

    _, _, artifact = await _seed_artifact(test_session, test_user)

    async def fake_load_project_dataset(*_args, **_kwargs):
        return SimpleNamespace(
            dataset=object(),
            experiment_id=123,
            experiment_name="Other",
            project_id=999,
            file_ids=[],
            stage="raw",
            asset_id=None,
            source_manifest_sha256="f" * 64,
        )

    monkeypatch.setattr(runs_route, "load_project_dataset", fake_load_project_dataset)

    payload = runs_route.ArtifactBatchRunRequest(
        artifact_uids=[artifact.artifact_uid],
        dataset=runs_route.RunDatasetRef(experiment_id=123),
        scope="all",
    )

    with pytest.raises(HTTPException) as exc:
        await runs_route.batch_run_artifacts(
            payload,
            response=Response(),
            _dg=None,
            session=test_session,
            current_user=test_user,
        )

    assert exc.value.status_code == 400
    assert "same project" in exc.value.detail


@pytest.mark.asyncio
async def test_batch_run_artifacts_reports_failing_artifact(test_session, test_user, monkeypatch):
    from spectra_sherpa.app.api.v1.routes import runs as runs_route

    project, _, artifact = await _seed_artifact(test_session, test_user)

    async def fake_load_project_dataset(*_args, **_kwargs):
        return SimpleNamespace(
            dataset=object(),
            experiment_id=123,
            experiment_name="Wine",
            project_id=project.id,
            file_ids=[456],
            stage="raw",
            asset_id=None,
            source_manifest_sha256="f" * 64,
        )

    async def fake_apply_model_to_dataset(
        _artifact_uid,
        _dataset,
        *,
        scope,
        execution_evidence=None,
        presentation_multiplier=1,
        acknowledge_legacy_input_uncertainty=False,
    ):
        assert scope == "all"
        from spectra_sherpa.app.services.dag.fitted_input_identity import FittedInputMismatch

        raise FittedInputMismatch(("axis",))

    monkeypatch.setattr(runs_route, "load_project_dataset", fake_load_project_dataset)
    monkeypatch.setattr(runs_route, "apply_model_to_dataset", fake_apply_model_to_dataset)

    payload = runs_route.ArtifactBatchRunRequest(
        artifact_uids=[artifact.artifact_uid],
        dataset=runs_route.RunDatasetRef(experiment_id=123),
        scope="all",
    )

    http_response = Response()
    response = await runs_route.batch_run_artifacts(
        payload,
        response=http_response,
        _dg=None,
        session=test_session,
        current_user=test_user,
    )

    assert http_response.status_code == 207
    assert response.status == "failed"
    assert response.run is not None
    assert response.run.status == "error"
    assert response.run.run_kind == "batch_inference"
    assert response.run.attempted_artifact_uids == [artifact.artifact_uid]
    assert response.run.source_metadata["results"][0]["status"] == "failed"
    assert response.run.succeeded_artifact_uids == []
    assert response.results[0].artifact_uid == artifact.artifact_uid
    assert response.results[0].status == "failed"
    assert response.results[0].error is not None
    from spectra_sherpa.app.services.dag.fitted_input_identity import fitted_input_refusal_reason

    assert response.results[0].error == fitted_input_refusal_reason(("axis",))


@pytest.mark.asyncio
async def test_batch_run_artifacts_persists_successes_with_partial_207(test_session, test_user, monkeypatch):
    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.models.model_artifact import ModelArtifact

    project, workflow, first = await _seed_artifact(test_session, test_user)
    second = ModelArtifact(
        artifact_uid="artifact-partial-fail",
        user_id=test_user.id,
        project_id=project.id,
        workflow_id=workflow.id,
        workflow_version_id=None,
        node_id="model_train_2",
        model_type="plsda",
        name="PLSDA — second",
        display_name="PLSDA — second",
        artifact_dir="/tmp/model-2",
        integrity_hash="hash-2",
        n_features=4,
        is_active=True,
    )
    test_session.add(second)
    await test_session.commit()

    async def fake_load_project_dataset(*_args, **_kwargs):
        return SimpleNamespace(
            dataset=object(),
            experiment_id=123,
            experiment_name="Wine",
            project_id=project.id,
            file_ids=[456],
            stage="raw",
            asset_id=None,
            source_manifest_sha256="f" * 64,
        )

    async def fake_apply_model_to_dataset(
        artifact_uid,
        _dataset,
        *,
        scope,
        execution_evidence=None,
        presentation_multiplier=1,
        acknowledge_legacy_input_uncertainty=False,
    ):
        assert scope == "all"
        if artifact_uid == second.artifact_uid:
            raise ValueError("feature-axis values differ from the artifact")
        return {
            "artifact_uid": artifact_uid,
            "model_type": "plsda",
            "n_samples": 10,
            "predictions": ["A", "B"],
            "metrics": {"accuracy": 0.9},
            "scope": scope,
        }

    monkeypatch.setattr(runs_route, "load_project_dataset", fake_load_project_dataset)
    monkeypatch.setattr(runs_route, "apply_model_to_dataset", fake_apply_model_to_dataset)

    payload = runs_route.ArtifactBatchRunRequest(
        artifact_uids=[first.artifact_uid, second.artifact_uid],
        dataset=runs_route.RunDatasetRef(experiment_id=123),
        scope="all",
    )

    http_response = Response()
    response = await runs_route.batch_run_artifacts(
        payload,
        response=http_response,
        _dg=None,
        session=test_session,
        current_user=test_user,
    )

    assert http_response.status_code == 207
    assert response.status == "partial"
    assert response.run is not None
    assert response.run.status == "partial"
    assert response.run.attempted_artifact_uids == [first.artifact_uid, second.artifact_uid]
    assert response.run.source_metadata["successful_artifact_uids"] == [first.artifact_uid]
    assert response.run.succeeded_artifact_uids == [first.artifact_uid]
    assert response.results[0].status == "completed"
    assert response.results[1].status == "failed"
    assert response.results[1].artifact_uid == second.artifact_uid


@pytest.mark.asyncio
async def test_batch_run_artifacts_allows_mixed_workflow_lineage(test_session, test_user, monkeypatch):
    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.models.model_artifact import ModelArtifact
    from spectra_sherpa.app.models.workflow import Workflow

    project, _, first = await _seed_artifact(test_session, test_user)
    other_workflow = Workflow(user_id=test_user.id, project_id=project.id, name="Other training workflow")
    test_session.add(other_workflow)
    await test_session.flush()
    second = ModelArtifact(
        artifact_uid="artifact-other-workflow",
        user_id=test_user.id,
        project_id=project.id,
        workflow_id=other_workflow.id,
        workflow_version_id=None,
        node_id="model_train_2",
        model_type="knn",
        name="KNN — auto",
        display_name="KNN — named",
        artifact_dir="/tmp/model-2",
        integrity_hash="hash-2",
        n_features=4,
        is_active=True,
    )
    test_session.add(second)
    await test_session.commit()

    payload = runs_route.ArtifactBatchRunRequest(
        artifact_uids=[first.artifact_uid, second.artifact_uid],
        dataset=runs_route.RunDatasetRef(experiment_id=123),
    )

    async def fake_load_project_dataset(*_args, **_kwargs):
        return SimpleNamespace(
            dataset=object(),
            experiment_id=123,
            experiment_name="Wine",
            project_id=project.id,
            file_ids=[],
            stage="raw",
            asset_id=None,
            source_manifest_sha256="f" * 64,
        )

    async def fake_apply_model_to_dataset(
        artifact_uid,
        _dataset,
        *,
        scope,
        execution_evidence=None,
        presentation_multiplier=1,
        acknowledge_legacy_input_uncertainty=False,
    ):
        return {"artifact_uid": artifact_uid, "n_samples": 3, "metrics": {"ok": True}, "scope": scope}

    monkeypatch.setattr(runs_route, "load_project_dataset", fake_load_project_dataset)
    monkeypatch.setattr(runs_route, "apply_model_to_dataset", fake_apply_model_to_dataset)

    http_response = Response()
    response = await runs_route.batch_run_artifacts(
        payload,
        response=http_response,
        _dg=None,
        session=test_session,
        current_user=test_user,
    )

    assert http_response.status_code == 201
    assert response.run is not None
    assert response.run.workflow_id is None
    assert response.run.workflow_version_id is None
    assert response.run.attempted_artifact_uids == [first.artifact_uid, second.artifact_uid]
    assert response.run.source_metadata["artifact_lineage"] == [
        {
            "artifact_uid": first.artifact_uid,
            "workflow_id": first.workflow_id,
            "workflow_version_id": first.workflow_version_id,
            "source_run_id": first.source_run_id,
        },
        {
            "artifact_uid": second.artifact_uid,
            "workflow_id": second.workflow_id,
            "workflow_version_id": second.workflow_version_id,
            "source_run_id": second.source_run_id,
        },
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [1, 2, 24, 25, 27])
async def test_development_leaders_only_load_evidence_for_rankable_sets(test_session, test_user, monkeypatch, count):
    from sqlalchemy import event, inspect

    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.user import User
    from spectra_sherpa.app.schemas.execution_runs import DevelopmentLeader
    from spectra_sherpa.app.services import development_leaders

    project, _, _ = await _seed_artifact(test_session, test_user)
    common = dict(
        project_id=project.id,
        user_id=test_user.id,
        run_kind="training",
        params_snapshot={},
        results_summary={"score": 1},
        diagnostics={"large": "payload"},
        executed_at=datetime.now(timezone.utc),
        environment_snapshot={},
    )
    runs = [ExecutionRun(**common, name=f"Run {i}", status="completed") for i in range(count)]
    other = User(username="other-user")
    test_session.add(other)
    await test_session.flush()
    test_session.add(ExecutionRun(**{**common, "user_id": other.id}, name="Other user", status="completed"))
    test_session.add(ExecutionRun(**{**common, "project_id": None}, name="No project", status="completed"))
    test_session.add_all([*runs, ExecutionRun(**common, name="Failed", status="failed")])
    await test_session.flush()
    ids = [run.id for run in reversed(runs)]
    test_session.expunge_all()

    # Keep the page row too, so a second query filling its deferred columns is observable.
    loaded = []

    @event.listens_for(test_session.sync_session, "loaded_as_persistent")
    def track_run(session, instance):
        if isinstance(instance, ExecutionRun):
            loaded.append(instance)

    leader = DevelopmentLeader(run_id=ids[0], target="Water", units="%", rmsecv=1, compared_runs=count)
    rank = Mock(return_value=[leader])
    monkeypatch.setattr(development_leaders, "development_leaders", rank)
    page = await runs_route.list_project_runs(
        project_id=project.id,
        kind="training",
        artifact_uid=None,
        session=test_session,
        current_user=test_user,
        limit=1,
        offset=1,
        include_development_leaders=True,
    )
    assert page.total == count + 1 and [run.id for run in page.runs] == ids[:1]
    heavy = {"params_snapshot", "results_summary", "diagnostics", "evidence_completeness"}
    if 2 <= count <= 24:
        assert page.development_leaders == [leader]
        assert [run.id for run in rank.call_args.args[0]] == ids
        assert all(heavy.isdisjoint(inspect(run).unloaded) for run in loaded)
    else:
        rank.assert_not_called()
        assert page.development_leaders == []
        assert [run.id for run in loaded] == ids[:1]
        assert heavy <= inspect(loaded[0]).unloaded


@pytest.mark.asyncio
async def test_project_runs_list_and_compare_across_project(test_session, test_user):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.schemas.execution_runs import CompareRunsRequest

    project, workflow, artifact = await _seed_artifact(test_session, test_user)
    first = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="Training run",
        status="completed",
        params_snapshot={},
        results_summary={"model": {"accuracy": 0.8}},
        executed_at=datetime.now(timezone.utc),
        labels=[],
        produced_artifact_uids=[artifact.artifact_uid],
        run_kind="training",
    )
    second = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="Batch run",
        status="completed",
        params_snapshot={},
        results_summary={"model": {"accuracy": 0.9}},
        executed_at=datetime.now(timezone.utc),
        labels=[],
        attempted_artifact_uids=[artifact.artifact_uid],
        succeeded_artifact_uids=[artifact.artifact_uid],
        run_kind="batch_inference",
    )
    test_session.add_all([first, second])
    await test_session.commit()

    listed = await runs_route.list_project_runs(
        project_id=project.id,
        kind=None,
        artifact_uid=None,
        session=test_session,
        current_user=test_user,
    )

    assert listed.total == 2
    assert {run.run_kind for run in listed.runs} == {"training", "batch_inference"}

    comparison = await runs_route.compare_project_runs(
        CompareRunsRequest(run_ids=[first.id, second.id]),
        project_id=project.id,
        session=test_session,
        current_user=test_user,
    )

    from spectra_sherpa.app.services.scientific_comparison import compare_saved_run_evidence

    assert comparison.scientific_comparison == compare_saved_run_evidence([first, second])
    assert all(s.state == "unavailable" for s in comparison.scientific_comparison.pairs[0].sections)
    assert comparison.metric_keys == ["model.accuracy"]
    assert comparison.diff["model.accuracy"][str(first.id)] == 0.8
    assert comparison.diff["model.accuracy"][str(second.id)] == 0.9
    with pytest.raises(HTTPException) as missing:
        await runs_route.compare_project_runs(
            CompareRunsRequest(run_ids=[first.id, second.id, 999999]),
            project_id=project.id,
            session=test_session,
            current_user=test_user,
        )
    assert missing.value.status_code == 404


@pytest.mark.asyncio
async def test_project_run_compare_extracts_nested_training_metrics(test_session, test_user):
    from spectra_sherpa.app.api.v1.routes import runs as runs_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.schemas.execution_runs import CompareRunsRequest

    project, workflow, _ = await _seed_artifact(test_session, test_user)
    first = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="SIMCA",
        status="completed",
        params_snapshot={},
        results_summary={"simca": {"train_accuracy": 0.88}},
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="training",
    )
    second = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="KNN",
        status="completed",
        params_snapshot={},
        results_summary={
            "knn": {
                "default": {
                    "metadata": {
                        "train_accuracy": 0.95,
                        "quality_summary": {
                            "cv_accuracy": 0.91,
                            "cv_f1_macro": 0.89,
                            "cv_sensitivity_macro": 0.88,
                            "cv_specificity_macro": 0.93,
                        },
                    }
                }
            }
        },
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="training",
    )
    test_session.add_all([first, second])
    await test_session.commit()

    comparison = await runs_route.compare_project_runs(
        CompareRunsRequest(run_ids=[first.id, second.id]),
        project_id=project.id,
        session=test_session,
        current_user=test_user,
    )

    assert set(comparison.metric_keys) == {
        "simca.train_accuracy",
        "knn.train_accuracy",
        "knn.cv_accuracy",
        "knn.cv_f1_macro",
        "knn.cv_sensitivity_macro",
        "knn.cv_specificity_macro",
    }
    assert comparison.diff["simca.train_accuracy"] == {str(first.id): 0.88}
    assert comparison.diff["knn.train_accuracy"] == {str(second.id): 0.95}
    assert comparison.diff["knn.cv_accuracy"][str(second.id)] == 0.91
    assert comparison.diff["knn.cv_f1_macro"][str(second.id)] == 0.89


@pytest.mark.asyncio
async def test_workflow_compare_uses_curated_scalar_metrics(test_session, test_user):
    from spectra_sherpa.app.api.v1.routes import execution_runs as execution_runs_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.schemas.execution_runs import CompareRunsRequest

    project, workflow, _ = await _seed_artifact(test_session, test_user)
    first = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="KNN",
        status="completed",
        params_snapshot={},
        results_summary={
            "knn": {
                "default": {"data": [[1, 2]], "metadata": {"cv_accuracy": 0.9}},
                "predictions": ["a", "b"],
                "confusion_matrix": [[1, 0], [0, 1]],
                "model": {"type": "knn"},
            }
        },
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="training",
    )
    second = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="SIMCA",
        status="completed",
        params_snapshot={},
        results_summary={
            "simca": {
                "default": {"data": [[1, 2]], "metadata": {"train_accuracy": 0.95}},
                "predictions": ["a", "b"],
                "confusion_matrix": [[1, 0], [0, 1]],
                "model": {"type": "simca"},
            }
        },
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="training",
    )
    test_session.add_all([first, second])
    await test_session.commit()

    comparison = await execution_runs_route.compare_runs(
        workflow.id,
        CompareRunsRequest(run_ids=[first.id, second.id]),
        session=test_session,
        current_user=test_user,
    )

    from spectra_sherpa.app.services.scientific_comparison import compare_saved_run_evidence

    assert comparison.scientific_comparison == compare_saved_run_evidence([first, second])
    assert all(s.state == "unavailable" for s in comparison.scientific_comparison.pairs[0].sections)
    assert comparison.metric_keys == ["knn.cv_accuracy", "simca.train_accuracy"]
    assert set(comparison.diff) == {"knn.cv_accuracy", "simca.train_accuracy"}
    assert comparison.diff["knn.cv_accuracy"][str(first.id)] == 0.9
    assert comparison.diff["simca.train_accuracy"][str(second.id)] == 0.95


@pytest.mark.asyncio
async def test_workflow_run_routes_exclude_mismatched_user_rows(test_session, test_user):
    """Defence in depth: a malformed legacy row cannot cross the user boundary.

    A normal write path always assigns the workflow owner's user id.  The
    route reads must nevertheless apply their own user filter: old imports,
    manual repair, or a future write bug must not turn that invariant into a
    cross-user read/delete/compare capability.
    """
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes import execution_runs as execution_runs_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.user import User
    from spectra_sherpa.app.schemas.execution_runs import CompareRunsRequest

    project, workflow, _ = await _seed_artifact(test_session, test_user)
    other_user = User(username="run-route-other-user")
    test_session.add(other_user)
    await test_session.flush()

    own_runs = [
        ExecutionRun(
            project_id=project.id,
            workflow_id=workflow.id,
            user_id=test_user.id,
            name=f"Own run {index}",
            status="completed",
            params_snapshot={},
            results_summary={"model": {"metrics": {"cv_accuracy": 0.8 + index / 100}}},
            executed_at=datetime.now(timezone.utc),
            labels=[],
            run_kind="training",
        )
        for index in (1, 2)
    ]
    foreign_run = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=other_user.id,
        name="Corrupt cross-user row",
        status="completed",
        params_snapshot={},
        results_summary={"sensitive": "must not be returned"},
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="training",
    )
    test_session.add_all([*own_runs, foreign_run])
    await test_session.commit()
    await test_session.refresh(foreign_run)

    listed = await execution_runs_route.list_runs(
        workflow.id,
        session=test_session,
        current_user=test_user,
    )
    assert {run.id for run in listed.runs} == {run.id for run in own_runs}

    with pytest.raises(HTTPException) as exc:
        await execution_runs_route.get_run(
            workflow.id,
            foreign_run.id,
            session=test_session,
            current_user=test_user,
        )
    assert exc.value.status_code == 404

    with pytest.raises(HTTPException) as exc:
        await execution_runs_route.compare_runs(
            workflow.id,
            CompareRunsRequest(run_ids=[own_runs[0].id, own_runs[1].id, foreign_run.id]),
            session=test_session,
            current_user=test_user,
        )
    assert exc.value.status_code == 404

    comparison = await execution_runs_route.compare_runs(
        workflow.id,
        CompareRunsRequest(run_ids=[own_runs[0].id, own_runs[1].id]),
        session=test_session,
        current_user=test_user,
    )
    assert set(comparison.diff[next(iter(comparison.diff))]) == {str(run.id) for run in own_runs}

    with pytest.raises(HTTPException) as exc:
        await execution_runs_route.delete_run(
            workflow.id,
            foreign_run.id,
            session=test_session,
            current_user=test_user,
        )
    assert exc.value.status_code == 404
    assert await test_session.get(ExecutionRun, foreign_run.id) is not None


@pytest.mark.asyncio
async def test_workflow_compare_prefers_canonical_classification_contract(test_session, test_user):
    from spectra_sherpa.app.api.v1.routes import execution_runs as execution_runs_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.schemas.execution_runs import CompareRunsRequest

    project, workflow, _ = await _seed_artifact(test_session, test_user)
    first = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="KNN",
        status="completed",
        params_snapshot={},
        results_summary={
            "knn": {
                "accuracy": 0.99,  # ambiguous legacy scalar; must not drive comparison
                "metrics": {
                    "task_type": "classification",
                    "primary_split": "cv",
                    "primary_metric": "balanced_accuracy",
                    "n_classes": 3,
                    "splits": {
                        "train": {"accuracy": 0.94, "balanced_accuracy": 0.93},
                        "cv": {"accuracy": 0.82, "balanced_accuracy": 0.80, "f1_macro": 0.79},
                    },
                },
            }
        },
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="training",
    )
    second = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="SIMCA",
        status="completed",
        params_snapshot={},
        results_summary={
            "simca": {
                "accuracy": 0.98,  # ambiguous legacy scalar; must not drive comparison
                "metrics": {
                    "task_type": "classification",
                    "primary_split": "cv",
                    "primary_metric": "balanced_accuracy",
                    "n_classes": 3,
                    "splits": {
                        "train": {"accuracy": 0.96, "balanced_accuracy": 0.95},
                        "cv": {"accuracy": 0.84, "balanced_accuracy": 0.83, "f1_macro": 0.81},
                    },
                },
            }
        },
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="training",
    )
    test_session.add_all([first, second])
    await test_session.commit()

    comparison = await execution_runs_route.compare_runs(
        workflow.id,
        CompareRunsRequest(run_ids=[first.id, second.id]),
        session=test_session,
        current_user=test_user,
    )

    assert "accuracy" not in comparison.metric_keys
    expected = {
        "knn.cv_balanced_accuracy": (0.80, None),
        "knn.n_classes": (3, None),
        "simca.n_classes": (None, 3),
        "knn.cv_accuracy": (0.82, None),
        "knn.train_accuracy": (0.94, None),
        "knn.train_balanced_accuracy": (0.93, None),
        "knn.cv_f1_macro": (0.79, None),
        "simca.cv_balanced_accuracy": (None, 0.83),
        "simca.cv_accuracy": (None, 0.84),
        "simca.train_accuracy": (None, 0.96),
        "simca.train_balanced_accuracy": (None, 0.95),
        "simca.cv_f1_macro": (None, 0.81),
    }
    assert set(comparison.metric_keys) == set(expected)
    for key, (left, right) in expected.items():
        assert comparison.diff[key].get(str(first.id)) == left
        assert comparison.diff[key].get(str(second.id)) == right


@pytest.mark.asyncio
async def test_project_run_survives_workflow_sheet_delete(test_session, test_user):
    from spectra_sherpa.app.models.execution_run import ExecutionRun

    project, workflow, _ = await _seed_artifact(test_session, test_user)
    run = ExecutionRun(
        project_id=project.id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="Durable run",
        status="completed",
        params_snapshot={},
        results_summary={},
        executed_at=datetime.now(timezone.utc),
        labels=[],
        run_kind="data",
    )
    test_session.add(run)
    await test_session.flush()
    run_id = run.id

    await test_session.delete(workflow)
    await test_session.commit()

    persisted = await test_session.get(ExecutionRun, run_id)
    assert persisted is not None
    assert persisted.project_id == project.id
    assert persisted.workflow_id is None

    from spectra_sherpa.app.api.v1.routes import runs as runs_route

    listed = await runs_route.list_project_runs(
        project_id=project.id,
        kind=None,
        artifact_uid=None,
        session=test_session,
        current_user=test_user,
    )
    assert [item.id for item in listed.runs] == [run_id]


@pytest.mark.asyncio
async def test_workflow_data_access_rejects_dataset_from_other_project(test_session, test_user):
    from fastapi import HTTPException

    from spectra_sherpa.app.models.experiment import Experiment
    from spectra_sherpa.app.models.experiment_file import ExperimentFile
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.services.workflow_access import validate_workflow_execution_access

    project_a = Project(user_id=test_user.id, name="Project A")
    project_b = Project(user_id=test_user.id, name="Project B")
    test_session.add_all([project_a, project_b])
    await test_session.flush()

    foreign_dataset = Experiment(
        user_id=test_user.id,
        project_id=project_b.id,
        name="Foreign dataset",
        metadata_path="/tmp/foreign-metadata.json",
    )
    test_session.add(foreign_dataset)
    await test_session.flush()
    foreign_file = ExperimentFile(
        experiment_id=foreign_dataset.id,
        file_path="raw/foreign.csv",
        file_type="csv",
        stage="raw",
        file_size_bytes=1,
    )
    test_session.add(foreign_file)
    await test_session.commit()

    nodes = [
        SimpleNamespace(
            node_id="src",
            node_type="data.file_load",
            parameters={
                "experiment_id": foreign_dataset.id,
                "file_id": foreign_file.id,
                "stage": "raw",
            },
        )
    ]
    with pytest.raises(HTTPException) as exc:
        await validate_workflow_execution_access(
            nodes,
            None,
            test_user.id,
            project_a.id,
            test_session,
        )

    assert exc.value.status_code == 404
    assert "this project" in exc.value.detail

    collection_nodes = [
        SimpleNamespace(
            node_id="collection",
            node_type="data.load_group",
            parameters={
                "source_mode": "experiment_collection",
                "experiment_id": foreign_dataset.id,
                "stage": "raw",
                "asset_id": "spectrum",
                "source_manifest_sha256": "a" * 64,
            },
        )
    ]
    with pytest.raises(HTTPException) as collection_exc:
        await validate_workflow_execution_access(
            collection_nodes,
            None,
            test_user.id,
            project_a.id,
            test_session,
        )
    assert collection_exc.value.status_code == 404
    assert "this project" in collection_exc.value.detail


@pytest.mark.asyncio
async def test_model_select_and_search_are_project_scoped(test_session, test_user):
    from spectra_sherpa.app.api.v1.routes import models as models_route

    project, _, artifact = await _seed_artifact(test_session, test_user)

    selected = await models_route.select_models(
        model_type=None,
        n_features=None,
        project_id=project.id,
        session=test_session,
        current_user=test_user,
    )

    assert [item.artifact_uid for item in selected] == [artifact.artifact_uid]
    assert selected[0].name == artifact.display_name

    searched = await models_route.list_models(
        model_type=None,
        project_id=project.id,
        workflow_id=None,
        q="calibration",
        deploy_ready=None,
        include_inactive=False,
        limit=100,
        offset=0,
        session=test_session,
        current_user=test_user,
    )

    assert [model.artifact_uid for model in searched] == [artifact.artifact_uid]


@pytest.mark.asyncio
async def test_model_metadata_patch_updates_editable_lifecycle_fields(test_session, test_user, monkeypatch):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes import models as models_route

    _, _, artifact = await _seed_artifact(test_session, test_user)

    from unittest.mock import AsyncMock

    from sqlalchemy import select

    from spectra_sherpa.app.core.config import app_config
    from spectra_sherpa.app.models.application_release import ApplicationRelease

    review = AsyncMock(side_effect=AssertionError("This test must not manufacture a promotion review"))
    monkeypatch.setattr(models_route, "_current_promotion_review", review)
    # Managed Pro still requires a genuine formal decision before admission.
    with monkeypatch.context() as pro:
        pro.setattr(app_config, "mode", "enterprise")
        pro.setattr(app_config, "site_profile", "pro")
        with pytest.raises(HTTPException) as missing_review:
            await models_route.update_model(
                artifact.artifact_uid,
                models_route.ModelUpdateRequest(is_deploy_ready=True),
                session=test_session,
                current_user=test_user,
            )
        assert missing_review.value.status_code == 422
        assert not artifact.is_deploy_ready

    monkeypatch.setattr(app_config, "mode", "local")
    with pytest.raises(HTTPException) as unavailable:
        await models_route.update_model(
            artifact.artifact_uid,
            models_route.ModelUpdateRequest(is_deploy_ready=True),
            session=test_session,
            current_user=test_user,
        )
    assert unavailable.value.status_code == 409
    assert "cannot be verified for application" in unavailable.value.detail
    assert not artifact.is_deploy_ready
    assert await test_session.scalar(select(ApplicationRelease)) is None

    # Metadata remains editable; clearing availability records withdrawal
    # without claiming this fake/missing fitted artifact is deployable.
    updated = await models_route.update_model(
        artifact.artifact_uid,
        models_route.ModelUpdateRequest(
            display_name="Wine PLSDA production candidate",
            tags=["wine", "candidate"],
            is_deploy_ready=False,
        ),
        session=test_session,
        current_user=test_user,
    )

    assert updated.display_name == "Wine PLSDA production candidate"
    assert updated.tags == ["wine", "candidate"]
    assert updated.is_deploy_ready is False
    assert artifact.integrity_hash == "hash"
    assert artifact.artifact_dir == "/tmp/model"
    release = await test_session.scalar(select(ApplicationRelease))
    assert release.state == "revoked"
    assert release.provenance["application_withdrawn"] is True
    with pytest.raises(HTTPException) as still_unavailable:
        await models_route.update_model(
            artifact.artifact_uid,
            models_route.ModelUpdateRequest(is_deploy_ready=True),
            session=test_session,
            current_user=test_user,
        )
    assert still_unavailable.value.status_code == 409
    assert release.state == "revoked" and release.provenance["application_withdrawn"] is True
    assert not artifact.is_deploy_ready
    review.assert_not_awaited()


def test_model_update_rejects_overlong_tags():
    from pydantic import ValidationError

    from spectra_sherpa.app.api.v1.routes.models import ModelUpdateRequest

    with pytest.raises(ValidationError):
        ModelUpdateRequest(tags=["x" * 65])


@pytest.mark.asyncio
async def test_auto_persist_run_keeps_artifact_source_run_immutable(test_session, test_user):
    from sqlalchemy import select

    from spectra_sherpa.app.api.v1.routes.workflows._helpers import _auto_persist_run
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.model_artifact import ModelArtifact

    project, workflow, first = await _seed_artifact(test_session, test_user)
    second = ModelArtifact(
        artifact_uid="artifact-second-run",
        user_id=test_user.id,
        project_id=project.id,
        workflow_id=workflow.id,
        workflow_version_id=None,
        node_id="model_train_2",
        model_type="knn",
        name="KNN — auto",
        display_name="KNN — named",
        artifact_dir="/tmp/model-2",
        integrity_hash="hash-2",
        n_features=4,
        is_active=True,
    )
    test_session.add(second)
    await test_session.commit()

    first_run_id = await _auto_persist_run(
        test_session,
        workflow_id=workflow.id,
        project_id=project.id,
        user_id=test_user.id,
        wf_version_id=None,
        serialized_results={"model_train_1": {"model_id": first.artifact_uid}},
        diagnostics_serialized={},
        node_statuses={"model_train_1": "completed"},
        final_status="completed",
        error_msg=None,
        integrity_hash=None,
        produced_artifact_uids=[first.artifact_uid],
        params_snapshot={},
    )
    assert first_run_id is not None
    await test_session.refresh(first)
    first_source_run = first.source_run_id
    assert first_source_run is not None

    second_run_id = await _auto_persist_run(
        test_session,
        workflow_id=workflow.id,
        project_id=project.id,
        user_id=test_user.id,
        wf_version_id=None,
        serialized_results={"model_train_2": {"model_id": second.artifact_uid}},
        diagnostics_serialized={},
        node_statuses={"model_train_2": "completed"},
        final_status="completed",
        error_msg=None,
        integrity_hash=None,
        produced_artifact_uids=[first.artifact_uid, second.artifact_uid],
        params_snapshot={},
    )
    assert second_run_id is not None
    await test_session.refresh(first)
    await test_session.refresh(second)

    assert first.source_run_id == first_source_run
    assert second.source_run_id is not None
    assert second.source_run_id != first_source_run
    run_ids = (await test_session.execute(select(ExecutionRun.id).where(ExecutionRun.workflow_id == workflow.id))).all()
    assert len(run_ids) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["different_run", "unrecorded", "legacy", "valid"])
async def test_naming_cannot_assign_model_provenance(test_session, test_user, case):
    from spectra_sherpa.app.api.v1.routes.execution_runs import create_run
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.schemas.execution_runs import SaveRunRequest

    project, workflow, model = await _seed_artifact(test_session, test_user)
    runs = [
        ExecutionRun(
            project_id=project.id,
            workflow_id=workflow.id,
            user_id=test_user.id,
            name="original",
            status="completed",
            params_snapshot={},
            results_summary={},
            executed_at=datetime.now(timezone.utc),
            source_type="auto",
            produced_artifact_uids=[] if case == "unrecorded" else [model.artifact_uid],
        )
        for _ in range(2)
    ]
    test_session.add_all(runs)
    await test_session.flush()
    source = None if case == "legacy" else runs[int(case == "different_run")].id
    model.source_run_id = source
    model.display_name = model.name
    await test_session.commit()
    payload = SaveRunRequest(
        run_id=runs[0].id,
        name="My fit",
        status="completed",
        results_summary={},
        executed_at="2026-01-01T00:00:00",
        produced_artifact_uids=None if case == "valid" else [model.artifact_uid],
    )
    named = await create_run(workflow.id, payload, session=test_session, current_user=test_user)
    assert named.name == "My fit"
    await test_session.refresh(model)
    assert model.source_run_id == source
    if case == "valid":
        assert "My fit" in model.display_name
    else:
        assert model.display_name == model.name


@pytest.mark.asyncio
async def test_create_run_rejects_client_fabricated_scientific_record(test_session, test_user):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes import execution_runs as run_route
    from spectra_sherpa.app.schemas.execution_runs import SaveRunRequest

    _, workflow, _ = await _seed_artifact(test_session, test_user)

    payload = SaveRunRequest(
        run_id=999999,
        name="Named run",
        status="completed",
        results_summary={"classifier": {"accuracy": 1.0}},
        executed_at="2026-01-01T00:00:00",
    )

    with pytest.raises(HTTPException) as exc:
        await run_route.create_run(workflow.id, payload, session=test_session, current_user=test_user)

    assert exc.value.status_code == 404
    assert "Auto-saved run" in exc.value.detail


@pytest.mark.asyncio
async def test_create_run_names_explicit_auto_run_once(test_session, test_user):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes import execution_runs as run_route
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.schemas.execution_runs import SaveRunRequest

    _, workflow, _ = await _seed_artifact(test_session, test_user)
    auto_run = ExecutionRun(
        project_id=workflow.project_id,
        workflow_id=workflow.id,
        workflow_version_id=None,
        user_id=test_user.id,
        name="__latest__",
        status="completed",
        params_snapshot={},
        results_summary={},
        diagnostics=None,
        node_statuses=None,
        error=None,
        integrity_hash="hash",
        executed_at=datetime.now(timezone.utc),
        notes=None,
        labels=[],
        source_type="auto",
        produced_artifact_uids=[],
        run_kind="data",
        attempted_artifact_uids=[],
        succeeded_artifact_uids=[],
    )
    test_session.add(auto_run)
    await test_session.commit()
    await test_session.refresh(auto_run)

    newer_run = ExecutionRun(
        project_id=workflow.project_id,
        workflow_id=workflow.id,
        user_id=test_user.id,
        name="__latest__",
        status="completed",
        params_snapshot={"newer": {}},
        results_summary={},
        executed_at=datetime.now(timezone.utc),
        source_type="auto",
        labels=[],
        produced_artifact_uids=[],
        run_kind="data",
        attempted_artifact_uids=[],
        succeeded_artifact_uids=[],
    )
    test_session.add(newer_run)
    await test_session.commit()
    await test_session.refresh(newer_run)

    payload = SaveRunRequest(
        run_id=auto_run.id,
        name="Named exact run",
        status="completed",
        results_summary={},
        executed_at="2026-01-01T00:00:00",
        run_kind="data",
    )

    named = await run_route.create_run(workflow.id, payload, session=test_session, current_user=test_user)
    assert named.id == auto_run.id
    assert named.name == "Named exact run"
    assert named.source_type == "named"
    await test_session.refresh(newer_run)
    assert newer_run.name == "__latest__"
    assert newer_run.source_type == "auto"
    # Name the latest too: reopening must still select it rather than an older auto row.
    await run_route.create_run(
        workflow.id, payload.model_copy(update={"run_id": newer_run.id}), session=test_session, current_user=test_user
    )
    reopened = await run_route.get_latest_run(workflow.id, session=test_session, current_user=test_user)
    assert reopened.id == newer_run.id
    assert reopened.source_type == "named"

    with pytest.raises(HTTPException) as exc:
        await run_route.create_run(workflow.id, payload, session=test_session, current_user=test_user)
    assert exc.value.status_code == 404


@pytest.fixture(autouse=True)
def _isolate_batch_route_logic_from_storage_admission(monkeypatch: pytest.MonkeyPatch) -> None:
    """Batch behavior tests mock application; artifact-storage admission is tested separately."""

    monkeypatch.setattr(
        "spectra_sherpa.app.services.model_store.verify_model_artifact_storage_record",
        lambda _model: None,
    )


def test_save_run_requires_positive_exact_identity():
    from pydantic import ValidationError

    from spectra_sherpa.app.schemas.execution_runs import SaveRunRequest

    payload = {"name": "Run", "status": "completed", "results_summary": {}, "executed_at": "2026-09-21T00:00:00"}
    for identity in ({}, {"run_id": None}, {"run_id": 0}, {"run_id": -1}):
        with pytest.raises(ValidationError):
            SaveRunRequest.model_validate({**payload, **identity})


@pytest.mark.asyncio
async def test_execute_refuses_an_intervening_saved_graph(test_session, test_user):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes.workflows.execute import execute_workflow
    from spectra_sherpa.app.schemas.workflows import WorkflowExecuteRequest

    _, workflow, _ = await _seed_artifact(test_session, test_user)
    request = WorkflowExecuteRequest.model_validate(
        {
            "expected_definition": {
                "nodes": [{"node_id": "caller_graph_A", "node_type": "model.pca", "parameters": {"n_components": 2}}],
                "edges": [],
            }
        }
    )
    # Persisted workflow differs from the caller's earlier saved definition.
    with pytest.raises(HTTPException) as exc:
        await execute_workflow(workflow.id, request, session=test_session, current_user=test_user, idempotency_key=None)
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "workflow_definition_changed"


@pytest.mark.parametrize("received,accepted", [(1, True), (1.0, True), (True, False), ("1", False), (1.01, False)])
@pytest.mark.asyncio
async def test_execute_checks_browser_number_roundtrip_before_admission(
    test_session, test_user, monkeypatch, received, accepted
):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes.workflows import execute as route
    from spectra_sherpa.app.models.workflow_node import WorkflowNode
    from spectra_sherpa.app.schemas.workflows import WorkflowExecuteRequest

    _, workflow, _ = await _seed_artifact(test_session, test_user)
    test_session.add(
        WorkflowNode(
            workflow_id=workflow.id,
            node_id="filter",
            node_type="data.filter_samples",
            parameters={"intensity_threshold": 1.0},
        )
    )
    await test_session.commit()
    admission = AsyncMock(side_effect=HTTPException(status_code=418, detail="admission reached"))
    monkeypatch.setattr(route, "validate_workflow_execution_access", admission)
    payload = WorkflowExecuteRequest.model_validate(
        {
            "expected_definition": {
                "nodes": [
                    {
                        "node_id": "filter",
                        "node_type": "data.filter_samples",
                        "parameters": {"intensity_threshold": received},
                    }
                ],
                "edges": [],
            }
        }
    )
    with pytest.raises(HTTPException) as exc:
        await route.execute_workflow(
            workflow.id,
            payload,
            session=test_session,
            current_user=test_user,
            idempotency_key=None,
        )
    assert exc.value.status_code == (418 if accepted else 409)
    assert admission.await_count == (1 if accepted else 0)


def test_browser_definition_comparison_preserves_hash_and_nested_semantics():
    from copy import deepcopy

    from spectra_sherpa.app.services.dag.integrity import compute_workflow_hash, workflow_definitions_match

    saved = {
        "nodes": [
            {"node_id": "source", "node_type": "data.file_load", "parameters": {"nested": [0.0, {"threshold": 1.0}]}}
        ],
        "edges": [{"from_node_id": "source", "to_node_id": "target", "from_output": "default", "to_input": "X"}],
    }
    browser = deepcopy(saved)
    browser["nodes"][0]["parameters"]["nested"] = [0, {"threshold": 1}]
    original_hash = compute_workflow_hash(saved["nodes"], saved["edges"])
    assert original_hash != compute_workflow_hash(browser["nodes"], browser["edges"])
    assert workflow_definitions_match(browser, saved)
    assert compute_workflow_hash(saved["nodes"], saved["edges"]) == original_hash
    for replacement in ([False, {"threshold": 1}], [0, {"threshold": 2}], [0, {"changed_key": 1}]):
        changed = deepcopy(browser)
        changed["nodes"][0]["parameters"]["nested"] = replacement
        assert not workflow_definitions_match(changed, saved)
    changed = deepcopy(browser)
    changed["edges"][0]["to_input"] = "default"
    assert not workflow_definitions_match(changed, saved)
