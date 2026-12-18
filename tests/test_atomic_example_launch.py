"""Recovery after losing a committed launch response must not repeat the mutation."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.lib import local_example_pack
from spectra_sherpa.app.models.example_launch import ExampleLaunch
from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.models.workflow_version import WorkflowVersion
from spectra_sherpa.app.types import ensure_type_registry_loaded


@pytest.fixture
async def starter(test_session, monkeypatch):
    ensure_type_registry_loaded()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    row = next(t for t in TemplateLoader().load_all() if t["slug"] == "oland-grassland-pca")
    template = WorkflowTemplate(**row)
    test_session.add(template)
    await test_session.commit()
    return f"/api/v1/workflow-templates/{template.id}/instantiate", dict(
        launch_mode="example", workflow_name="Study", new_project={"name": "Study"}, launch_id=str(uuid4())
    )


@pytest.mark.asyncio
async def test_atomic_failure_replay_and_intentional_copy(starter, auth_client, test_session, test_user, monkeypatch):
    url, body = starter

    def offline(*args, **kwargs):
        raise FileNotFoundError("pack unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(local_example_pack, "materialized_example_files", offline)
        assert (await auth_client.post(url, json=body)).status_code == 404
    for model in (Project, Workflow, Experiment, WorkflowVersion, ExampleLaunch):
        assert not list(await test_session.scalars(select(model)))
    await test_session.refresh(test_user)
    original = await auth_client.post(url, json=body)
    assert original.status_code == 201, original.text
    sheet = original.json()
    with monkeypatch.context() as patch:
        patch.setattr(local_example_pack, "materialized_example_files", offline)
        replay = await auth_client.post(url, json=body)
    assert replay.status_code == 201, replay.text
    assert (replay.json()["project_id"], replay.json()["id"]) == (sheet["project_id"], sheet["id"])
    for model in (Project, Workflow, Experiment, WorkflowVersion, ExampleLaunch):
        assert len(list(await test_session.scalars(select(model)))) == 1
    conflict = await auth_client.post(url, json={**body, "workflow_name": "Changed"})
    assert conflict.status_code == 409
    await test_session.refresh(test_user)
    copy = dict(body, project_id=sheet["project_id"], launch_id=str(uuid4()))
    del copy["new_project"]
    second = await auth_client.post(url, json=copy)
    assert second.status_code == 201 and second.json()["id"] != sheet["id"]
    assert (await auth_client.post(url, json=copy)).json()["id"] == second.json()["id"]
    assert len(list(await test_session.scalars(select(Workflow)))) == 2


@pytest.mark.asyncio
async def test_bad_launch_scope(starter, auth_client):
    url, body = starter
    for change in ({"project_id": 1}, {"launch_mode": "user"}, {"launch_id": None}, {"launch_id": "bad"}):
        assert (await auth_client.post(url, json={**body, **change})).status_code == 422


def test_receipt_upgrade(tmp_path):
    import sqlalchemy as sa

    from tests.test_init_db_bootstrap import _run_downgrade, _run_upgrade

    database = tmp_path / "launch.db"
    url = f"sqlite+aiosqlite:///{database}"
    _run_upgrade(url, "b137f649a271")
    engine = sa.create_engine(f"sqlite:///{database}")
    try:
        assert not sa.inspect(engine).has_table("example_launch")
        _run_upgrade(url, "c248a750b382")
        assert sa.inspect(engine).get_pk_constraint("example_launch")["constrained_columns"] == ["user_id", "launch_id"]
        _run_downgrade(url, "b137f649a271")
        assert not sa.inspect(engine).has_table("example_launch")
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_replay_rechecks_access_and_deleted_results(starter, auth_client, test_session, monkeypatch):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes import workflow_templates

    url, body = starter
    created = (await auth_client.post(url, json=body)).json()

    async def revoked(*args, **kwargs):
        raise HTTPException(403, "Denied")

    with monkeypatch.context() as patch:
        patch.setattr(workflow_templates, "require_scientific_access", revoked)
        assert (await auth_client.post(url, json=body)).status_code == 403
    workflow = await test_session.get(Workflow, created["id"])
    await test_session.delete(workflow)
    await test_session.commit()
    assert (await auth_client.post(url, json=body)).status_code in (404, 409)
    assert not list(await test_session.scalars(select(Workflow)))
    assert len(list(await test_session.scalars(select(Project)))) == 1


@pytest.mark.asyncio
async def test_absent_provider_archive_leaves_no_project(auth_client, test_session, tmp_path, monkeypatch):
    from spectra_sherpa.app.lib import eigenvector
    from spectra_sherpa.app.services import eigenvector_datasets
    from spectra_sherpa.app.services.experiments import experiment_dir

    ensure_type_registry_loaded()
    monkeypatch.setattr(eigenvector, "EIGENVECTOR_DATA_DIR", tmp_path / "empty")
    monkeypatch.setattr(eigenvector_datasets, "_runtime_data_dir", lambda: tmp_path / "offline")
    row = next(t for t in TemplateLoader().load_all() if t["slug"] == "calibration_transfer")
    template = WorkflowTemplate(**row)
    test_session.add(template)
    await test_session.commit()
    response = await auth_client.post(
        f"/api/v1/workflow-templates/{template.id}/instantiate",
        json=dict(
            launch_mode="example", workflow_name="Transfer", new_project={"name": "Corn"}, launch_id=str(uuid4())
        ),
    )
    assert response.status_code == 404, response.text
    assert str(tmp_path) not in response.text
    for model in (Project, Workflow, Experiment, WorkflowVersion, ExampleLaunch):
        assert not list(await test_session.scalars(select(model)))
    assert not list(experiment_dir(1).parent.glob("exp_*"))
