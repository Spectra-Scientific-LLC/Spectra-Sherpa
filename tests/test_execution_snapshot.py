"""Equivalent inputs produce one snapshot independent of invocation surface."""

import pytest
from pydantic import ValidationError

from spectra_sherpa.app.services.execution_snapshot import RunSnapshotReceipt, build_execution_snapshot


def receipt(channel, **overrides):
    values = {
        "actor_id": 7,
        "project_id": 3,
        "workflow_id": 9,
        "workflow_version_id": 4,
        "definition": {"nodes": [{"node_id": "source", "node_type": "data.file_load"}]},
        "parameters": {"model": {"components": 3}},
        "selection_revisions": [{"source": "source", "revision": 2}],
        "review_provenance": {"digest": "a" * 64},
        "input_digests": {"spectra": "b" * 64, "target": "c" * 64},
    }
    return RunSnapshotReceipt(snapshot=build_execution_snapshot(**(values | overrides)), started_via=channel)


def test_equivalent_channels_share_snapshot_identity():
    ui = receipt("ui")
    api = receipt("api", input_digests={"target": "c" * 64, "spectra": "b" * 64})
    mcp = receipt("mcp")
    assert ui.snapshot == api.snapshot == mcp.snapshot
    assert ui.snapshot.digest() == api.snapshot.digest() == mcp.snapshot.digest()
    assert {item.started_via for item in (ui, api, mcp)} == {"ui", "api", "mcp"}


@pytest.mark.parametrize(
    "change",
    [
        {"workflow_version_id": 5},
        {"parameters": {"model": {"components": 2}}},
        {"selection_revisions": [{"source": "source", "revision": 3}]},
        {"review_provenance": {"digest": "d" * 64}},
        {"input_digests": {"spectra": "e" * 64, "target": "c" * 64}},
    ],
)
def test_changed_authority_changes_digest(change):
    assert receipt("api").snapshot.digest() != receipt("api", **change).snapshot.digest()


def test_invalid_digest_is_rejected():
    with pytest.raises(ValidationError):
        receipt("api", input_digests={"spectra": "mutable path"})


def test_captured_input_identity_ignores_temporary_location_but_binds_prepared_data():
    from dataclasses import replace

    from spectra_sherpa.app.services.frozen_workflow_sources import FrozenWorkflowSources
    from spectra_sherpa.core.execution_runtime import ResolvedExperimentFile

    source = ResolvedExperimentFile(
        path="/tmp/one/source.csv",
        original_file_path="raw/source.csv",
        created_datetime="2026-11-29T00:00:00Z",
        file_id=2,
        stage="raw",
        size_bytes=153,
        sha256="d" * 64,
        prepared_overrides={"target_column": "temperature"},
    )

    def digests(file):
        return FrozenWorkflowSources({(1, "raw", 2): file}, {}, {}).execution_input_digests()

    assert digests(source) == digests(replace(source, path="/other/temp/source.csv"))
    assert digests(source) != digests(replace(source, prepared_overrides={"target_column": "concentration"}))


async def test_run_snapshot_can_be_replayed_but_cannot_be_rebound(test_session, test_user):
    from datetime import datetime, timezone

    from spectra_sherpa.app.models.execution_run import ExecutionRun, ExecutionRunSnapshot
    from spectra_sherpa.app.services.execution_snapshot import retain_execution_snapshot

    row = ExecutionRun(
        user_id=test_user.id,
        name="Synthetic workflow",
        status="running",
        params_snapshot={},
        results_summary={},
        executed_at=datetime.now(timezone.utc),
    )
    test_session.add(row)
    scope = {"actor_id": test_user.id, "project_id": None, "workflow_id": None, "workflow_version_id": None}
    original = receipt("ui", **scope)
    retained = await retain_execution_snapshot(test_session, row, original)
    assert await retain_execution_snapshot(test_session, row, original) == retained
    assert retained.snapshot == original.snapshot.canonical_payload()
    assert retained.snapshot_digest == original.snapshot.digest()
    assert retained.started_via == "ui"
    with pytest.raises(ValueError, match="cannot change"):
        await retain_execution_snapshot(test_session, row, receipt("mcp", **scope))
    with pytest.raises(ValueError, match="another run scope"):
        await retain_execution_snapshot(test_session, row, receipt("ui", **(scope | {"project_id": 12})))
    await test_session.commit()
    assert (await test_session.get(ExecutionRunSnapshot, row.id)).started_via == "ui"


def test_snapshot_migration_preserves_existing_runs_and_dependents():
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect

    migration = import_module("spectra_sherpa.alembic.versions.d1f6s9e2a652_execution_snapshot_receipts")
    with create_engine("sqlite://").begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys = ON")
        connection.exec_driver_sql("CREATE TABLE execution_run (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TABLE retained_report (run_id INTEGER REFERENCES execution_run(id) ON DELETE CASCADE)"
        )
        connection.exec_driver_sql("INSERT INTO execution_run VALUES (5)")
        connection.exec_driver_sql("INSERT INTO retained_report VALUES (5)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            assert inspect(connection).has_table("execution_run_snapshot")
            assert connection.exec_driver_sql("SELECT COUNT(*) FROM execution_run_snapshot").scalar() == 0
            migration.downgrade()
        assert connection.exec_driver_sql("SELECT id FROM execution_run").scalar() == 5
        assert connection.exec_driver_sql("SELECT run_id FROM retained_report").scalar() == 5


async def test_file_application_scope_is_independent_of_start_channel(test_session, test_user):
    from datetime import datetime, timezone
    from pathlib import Path
    from types import SimpleNamespace

    from spectra_sherpa.app.models.execution_run import ExecutionRun, ExecutionRunSnapshot
    from spectra_sherpa.app.services.deployment_evidence import retain_file_application_snapshot

    workflow = SimpleNamespace(nodes=[], edges=[])
    snapshots = []
    for channel, folder in (("api", "incoming"), ("scheduler", "watch")):
        run = ExecutionRun(
            user_id=test_user.id,
            name=folder,
            status="running",
            params_snapshot={},
            results_summary={},
            executed_at=datetime.now(timezone.utc),
            source_metadata={"asset_id": "spectra", "watch_id": 123 if channel == "scheduler" else None},
        )
        test_session.add(run)
        await retain_file_application_snapshot(
            test_session,
            run,
            workflow,
            [Path(folder) / "sample.csv"],
            started_via=channel,
            model_digest="a" * 64,
        )
        snapshots.append(await test_session.get(ExecutionRunSnapshot, run.id))
    assert snapshots[0].snapshot_digest == snapshots[1].snapshot_digest
    assert [item.started_via for item in snapshots] == ["api", "scheduler"]
    assert snapshots[0].snapshot["uncaptured_inputs"] == ["live_input"]


async def test_api_key_requests_cannot_claim_a_workbench_run():
    from fastapi import Depends, FastAPI, Header
    from httpx import ASGITransport, AsyncClient

    from spectra_sherpa.app.services.execution_snapshot import http_run_start_channel, mark_api_key_request

    app = FastAPI()

    async def authenticate(x_api_key: str | None = Header(default=None)):
        mark_api_key_request(bool(x_api_key))

    @app.post("/run", dependencies=[Depends(authenticate)])
    async def run(x_spectra_run_channel: str | None = Header(default=None)):
        return {"channel": http_run_start_channel(x_spectra_run_channel)}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ui = await client.post("/run", headers={"X-Spectra-Run-Channel": "ui"})
        keyed = await client.post("/run", headers={"X-Spectra-Run-Channel": "ui", "X-API-Key": "k"})
        claimed = await client.post("/run", headers={"X-Spectra-Run-Channel": "mcp"})
    assert ui.json() == {"channel": "ui"}
    assert keyed.json() == {"channel": "api"}
    assert claimed.json() == {"channel": "api"}
