"""Real MCP SDK subprocess interoperability against the local HTTP bridge."""

import asyncio
import os
import socket
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")

import uvicorn
from fastapi import FastAPI
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.api.v1.routes import inspection as routes
from spectra_sherpa.app.core.logging import fastapi_telemetry_options
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.services.inspection_grants import issue_inspection_credential, revoke_inspection_credential


async def inspect_saved(test_session, test_user, root, proof):
    import json

    from sqlalchemy import select

    from spectra_sherpa.app.models.data_egress import UserEgressDefaults

    project = await test_session.get(Project, proof["project"])
    test_engine = test_session.bind
    prefs = await test_session.scalar(select(UserEgressDefaults).where(UserEgressDefaults.user_id == test_user.id))
    if not prefs:
        prefs = UserEgressDefaults(user_id=test_user.id)
        test_session.add(prefs)
    prefs.allow_llm_context = prefs.allow_llm_chat = prefs.allow_external_mcp = True
    tmp_path = root
    credential = await issue_inspection_credential(
        test_session, test_user, project.id, "MCP SDK 2.3.0", project_summaries=True, retained_results=True
    )
    await test_session.commit()
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    app = FastAPI(**fastapi_telemetry_options())
    app.include_router(routes.router, prefix="/api/v1")
    app.dependency_overrides[routes.inspection_sessions] = lambda: sessions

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
        import httpx

        async with httpx.AsyncClient(trust_env=False) as probe:
            checked = await probe.post(
                f"http://127.0.0.1:{port}/api/v1/inspection/{project.id}/{credential.identity.client_id}/call",
                headers={"Authorization": f"Bearer {credential.token}"},
                json={"operation": "list_node_types", "arguments": {"limit": 1}},
            )
            assert checked.status_code == 200, checked.text
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-c",
                "from spectra_sherpa.cli import main; main()",
                "mcp",
                "--workbench-url",
                f"http://127.0.0.1:{port}",
                "--project-id",
                str(project.id),
                "--client-id",
                credential.identity.client_id,
            ],
            env={
                "PATH": os.environ.get("PATH", ""),
                # Use the same checkout as the Workbench even with an older editable install.
                "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
                "DATA_DIR": str(tmp_path),
                "SPECTRA_INSPECTION_CREDENTIAL": credential.token,
            },
        )
        async with asyncio.timeout(60):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=10) as client:
                    await client.initialize()
                    answers = {}
                    for tool in ("get_run", "get_results"):
                        result = await client.call_tool(tool, {"run_id": proof["run"]})
                        assert not result.is_error, result.content
                        answers[tool] = result.structured_content
                    assert answers["get_run"]["id"] == answers["get_results"]["run_id"] == proof["run"]
                    (root / "mcp.json").write_text(json.dumps(answers))
                    denied = await client.call_tool("run_workflow", {})
                    assert denied.is_error
    finally:
        await revoke_inspection_credential(test_session, test_user, credential.identity.client_id)
        await test_session.commit()
        server.should_exit = True
        await asyncio.wait_for(serving, 5)
        sock.close()
