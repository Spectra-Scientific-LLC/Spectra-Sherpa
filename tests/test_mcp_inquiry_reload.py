"""Seven scientific inquiries over stdio, repeated from a reopened project."""

import asyncio
import os
import socket
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

pytest.importorskip("mcp")

import uvicorn
from fastapi import FastAPI
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from spectra_sherpa.app.api.v1.routes import inspection as routes
from spectra_sherpa.app.core.logging import fastapi_telemetry_options
from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from tests.test_run_models import two_models  # noqa: F401

SLUG = "pub-munawar-2020-soil-nitrogen"


async def test_seven_questions_after_reload(two_models, test_engine, monkeypatch, tmp_path):  # noqa: F811
    case = await two_models()
    template = WorkflowTemplate(**next(t for t in TemplateLoader().load_all() if t["slug"] == SLUG))
    case.db.add(template)
    await case.db.commit()
    launch = await case.client.post(
        f"/api/v1/workflow-templates/{template.id}/instantiate",
        json={"workflow_name": "Soil", "project_id": case.project, "launch_mode": "example"},
    )
    assert launch.is_success, launch.text
    workflow = launch.json()["id"]
    response = await case.client.post(f"/api/v1/workflows/{workflow}/execute", json={})
    assert response.is_success, response.text
    assert response.json()["status"] == "completed"
    soil = response.json()["run_id"]
    await case.db.commit()
    before = await _inspect(test_engine, case, soil, monkeypatch, tmp_path)
    path = tmp_path / "reopened.sqlite"
    async with test_engine.connect() as connection:
        with closing(sqlite3.connect(path)) as dest:
            raw = await connection.get_raw_connection()
            await raw.driver_connection.backup(dest)
    reopened = create_async_engine(f"sqlite+aiosqlite:///{path}")
    try:
        assert await _inspect(reopened, case, soil, monkeypatch, tmp_path) == before
    finally:
        await reopened.dispose()


async def _inspect(test_engine, case, soil, monkeypatch, tmp_path):
    credential = case.grant
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    app = FastAPI(**fastapi_telemetry_options())
    app.include_router(routes.router, prefix="/api/v1")
    app.dependency_overrides[routes.inspection_sessions] = lambda: sessions
    monkeypatch.setattr(routes, "is_local", lambda: True)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                await asyncio.sleep(0.01)
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-c",
                "from spectra_sherpa.cli import main; main()",
                "mcp",
                "--workbench-url",
                f"http://127.0.0.1:{port}",
                "--project-id",
                str(case.project),
                "--client-id",
                credential.identity.client_id,
            ],
            env={
                "PATH": os.environ.get("PATH", ""),
                "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
                "DATA_DIR": str(tmp_path),
                "SPECTRA_INSPECTION_CREDENTIAL": credential.token,
            },
        )
        # Starting the adapter imports the scientific stack, which took over 10 s
        # on a loaded macOS runner. These limits only stop a hang.
        async with asyncio.timeout(120):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=60) as client:
                    await client.initialize()
                    return await _questions(client, case, soil)
    finally:
        server.should_exit = True
        await serving
        sock.close()


async def _questions(client, case, soil):
    async def call(name, **args):
        answer = await client.call_tool(name, args)
        assert not answer.is_error, (name, answer.content)
        return answer.structured_content

    assert (await client.call_tool("execute_workflow", {"workflow_id": case.workflow})).is_error
    run = await call("get_run", run_id=case.run)
    ids = [model["model_id"] for model in run["models"]]
    facts = await call("get_results", run_id=case.run, model_id=ids[0])
    # What am I modeling? What entered the fit?
    held = next(r for r in facts["regression_results"] if r["role"] == "held_out_test")
    assert (held["target"], held["units"]) == ("Moisture", "%")
    settings = await call("get_run_settings", run_id=case.run)
    assert facts["selection_identity"] == settings["selection_identity"]
    inputs = facts["model_population"]["inputs"]
    assert (inputs[-1]["rows"], inputs[0]["rows"]) == (136, 102)
    # What changed? Can I compare the held-out scores?
    assert [m["settings"]["n_components"] for m in run["models"]] == [3, 5]
    comparison = await call("compare_runs", run_ids=[case.run], model_ids=ids)
    section = next(s for s in comparison["sections"] if s["role"] == "held_out")
    assert section["state"] == "comparable" and section["reason_code"]
    assert held["metrics"]["n_samples"] == 34
    assert comparison["model_ranking"]["lower_error"] == "right"
    # Which published claims matched?
    template = await call("get_template", slug=SLUG)
    claims = (await call("get_results", run_id=soil))["publication_claims"]
    assert all(c["doi"] == template["catalog_publication"]["doi"] for c in claims)
    assert {c["metric"]: c["agreement"] for c in claims} == {"Calibration RMSEC": True, "Calibration R²": False}
    # What can I try next? Which run was mine?
    node = await call("describe_node_type", node_type="model.pca")
    assert node["availability"] == "available" and node["parameters"]
    history = await call("list_runs", workflow_id=case.workflow)
    assert [r["id"] for r in history["runs"]] == [case.run]
    page = await call("list_runs", target="Soil nitrogen")
    assert [r["id"] for r in page["runs"]] == [soil], page
    return ids, facts["selection_identity"], section, claims
