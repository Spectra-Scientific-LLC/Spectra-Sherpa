"""Real MCP SDK subprocess interoperability against the local HTTP bridge."""

import asyncio
import os
import socket
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("mcp")

import uvicorn
from fastapi import FastAPI
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from scripts.qualify_mcp_install import verify_catalog
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.api.v1.routes import inspection as routes
from spectra_sherpa.app.core.logging import fastapi_telemetry_options
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.services.inspection_grants import issue_inspection_credential, revoke_inspection_credential


async def check_local_csv(client, http, project_id, *, paired=False):
    import csv
    import io
    import json

    from tests.test_inspection_dataset_checks import _fixture

    dataset, columns = _fixture()
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow([*columns, *range(1100, 1500, 4)])
    for i, row in enumerate(dataset.X):
        writer.writerow([*(values[i] for values in columns.values()), *row])
    saved = await http.post("/api/v1/experiments", json={"name": "Oil", "project_id": project_id})
    saved.raise_for_status()
    eid = saved.json()["id"]
    uploaded = await http.post(
        f"/api/v1/experiments/{eid}/files",
        data={"stage": "raw"},
        files={"file": ("oils.csv", stream.getvalue(), "text/csv")},
    )
    uploaded.raise_for_status()
    args = {"dataset_id": eid, "file_id": uploaded.json()["id"]}
    if paired:
        args["project_id"] = project_id

    async def read(name, **extra):
        result = await client.call_tool(name, {**args, **extra})
        assert not result.is_error, result.content
        text = json.dumps(result.structured_content, allow_nan=False)
        assert "private-" not in text
        return result.structured_content

    for choose in (False, True):
        if choose:
            selection = await http.put(
                f"/api/v1/experiments/{eid}/analysis-selection",
                json={"selected_target": "moisture", "target_type": "continuous", "group_column": "specimen_id"},
            )
            selection.raise_for_status()
        description = await read("describe_dataset")
        fields = {row["name"]: row for row in description["attributes"]}
        assert set(fields) == set(columns)
        assert fields["batch"]["kind"] == fields["specimen_id"]["kind"] == "coded"
        assert fields["specimen_id"]["distinct"] == 20
        assert fields["moisture"]["range"][1] == 200
        assert all(r["name"] == "moisture" for r in description["responses"])
    report = await read("examine_dataset")
    assert report["splits"][0]["identities_in_multiple_groups"] == 20
    assert report["target"]["extreme_rows"]["count"] == 1
    assert report["batch_relationship"]["strong_association"]
    assert report["spectra"]["duplicate_rows"]["count"] == 2
    assert report["spectra"]["unusual_scale_rows"]["count"] == 1
    for question, column in [("summary", "moisture"), ("crosstab", "fold")]:
        reply = await read("query_dataset", question=question, column=column, group_by="batch")
        assert sorted(g["count"] for g in reply["groups"]) == [30, 30]
        assert all(g["group"].startswith("BAT-") for g in reply["groups"])
    for bad in [
        dict(question="summary", column="moisture", group_by="sample_id"),
        dict(question="summary", column="specimen_id", group_by="batch"),
        dict(question="spectrum", column="moisture", group_by="batch"),
    ]:
        assert (await client.call_tool("query_dataset", {**args, **bad})).is_error


async def test_real_sdk_stdio_reads_and_revocation(
    auth_client, test_session, test_engine, test_user, monkeypatch, tmp_path
):
    # The real Workbench imports its workflow catalog before serving requests.
    # This router-only fixture must also finish scientific module registration
    # before timing a bounded inspection request (not during its first read).
    from spectra_sherpa.app.services.dag import node_registry

    assert node_registry.list_catalog_nodes()
    project = Project(name="MCP interoperability", user_id=test_user.id)
    test_session.add(project)
    await test_session.flush()
    from datetime import datetime, timedelta, timezone

    import numpy as np

    from spectra_sherpa.app.core import security
    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
    from spectra_sherpa.app.models.data_egress import UserEgressDefaults
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.workflow import Workflow
    from spectra_sherpa.app.services.dataset_registry import dataset_registry

    monkeypatch.setattr(security, "is_egress_enabled", lambda: True)
    test_session.add(UserEgressDefaults(user_id=test_user.id, allow_llm_context=True, allow_llm_chat=True))
    workflow = Workflow(name="Saved facts", user_id=test_user.id, project_id=project.id)
    test_session.add(workflow)
    await test_session.flush()
    run = ExecutionRun(
        user_id=test_user.id,
        project_id=project.id,
        workflow_id=workflow.id,
        name="Retained run",
        status="completed",
        run_kind="data",
        params_snapshot={"model": {"n_components": 4}},
        results_summary={},
        executed_at=datetime.now(timezone.utc),
    )
    test_session.add(run)
    await test_session.flush()
    handle = dataset_registry.register(
        SherpaDataset(X=np.zeros((3, 4))), owner_user_id=test_user.id, project_id=project.id
    )
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.services import run_output_retention as retention
    from spectra_sherpa.app.services.reproduction_evidence import capture_oland_comparison, oland_claim

    definitions = {item["slug"]: item for item in TemplateLoader().load_all()}
    test_session.add_all([WorkflowTemplate(**definitions[slug]) for slug in ("pls_calibration", "oland-grassland-pca")])
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    claim = oland_claim()
    oland_definition = {
        **definitions["oland-grassland-pca"]["template_data"],
        "template_origin": {"name": "Öland Grassland PCA", "revision": "1"},
    }
    fits = []
    for samples in (104, 103):
        source = SherpaDataset(X=np.zeros((samples, 317)))
        source.set_extra("ingestion.authority", {"source_members": [{"sha256": claim["source"]["sha256"]}]})
        comparison = capture_oland_comparison(
            oland_definition,
            {
                "data_1": {"default": source},
                "model_1": {
                    "scores": SherpaDataset(X=np.zeros((samples, 10))),
                    "explained_variance": [
                        float(row["published_value"]) / 100 for row in claim["metric"]["components"]
                    ],
                },
            },
            "completed",
        )
        fit = ExecutionRun(
            user_id=test_user.id,
            project_id=project.id,
            workflow_id=workflow.id,
            name=f"Öland test record {samples}",
            status="completed",
            run_kind="data",
            params_snapshot={},
            results_summary={},
            executed_at=run.executed_at - timedelta(seconds=samples),
            evidence_completeness=retention.retain_run_outputs(
                test_user.id,
                {"__workflow__": {"reproduction": {**comparison, "raw_test_marker": "PRIVATE_TEST_VALUE"}}},
                {},
            ),
        )
        test_session.add(fit)
        await test_session.flush()
        fits.append(fit)
    from tests.test_run_population_summary import saved_run

    saved, source_map, _ = saved_run(user_id=test_user.id)
    saved.params_snapshot["load"].update(experiment_id=343, file_ids=[1504])
    curated = ExecutionRun(
        user_id=test_user.id,
        project_id=project.id,
        workflow_id=workflow.id,
        name="Saved input selection",
        status="completed",
        run_kind="data",
        params_snapshot=saved.params_snapshot,
        results_summary={},
        executed_at=run.executed_at - timedelta(seconds=200),
        evidence_completeness=saved.evidence_completeness,
    )
    test_session.add(curated)
    credential = await issue_inspection_credential(
        test_session, test_user, project.id, "MCP SDK 2.3.0", project_summaries=True, retained_results=True
    )
    await test_session.commit()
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
                    initialized = await client.initialize()
                    check_navigation(initialized.instructions, managed=False)
                    assert initialized.server_info.title == "Spectra Sherpa Local"
                    assert "This is Spectra Sherpa Local." in initialized.instructions
                    assert credential.token not in initialized.instructions
                    # Generic guidance is served as prompts; resources stay closed.
                    assert initialized.capabilities.prompts is not None
                    assert initialized.capabilities.resources is None
                    prompts = await client.list_prompts()
                    assert {prompt.name for prompt in prompts.prompts} == {
                        "sherpa_calibration_journey",
                        "sherpa_reading_run_evidence",
                        "sherpa_reading_worksheet_designs",
                        "sherpa_building_a_portfolio",
                    }
                    guidance = await client.get_prompt("sherpa_calibration_journey")
                    assert "validate_template_request" in guidance.messages[0].content.text
                    listing = await client.list_tools()
                    verify_catalog(listing.tools)
                    await check_local_csv(client, auth_client, project.id)
                    evidence = await client.get_prompt("sherpa_reading_run_evidence")
                    descriptions = {tool.name: tool.description for tool in listing.tools}
                    assert "target_authority.source_digest" in descriptions["get_run_settings"]
                    assert "population source_digest" in descriptions["get_results"]
                    assert "file checksum" in evidence.messages[0].content.text
                    result = await client.call_tool("list_node_types", {"limit": 1})
                    assert not result.is_error and len(result.structured_content["items"]) == 1
                    node = await client.call_tool("describe_node_type", {"node_type": "model.pca"})
                    assert not node.is_error
                    assert node.structured_content["availability"] == "available"
                    assert node.structured_content["node_type"] == "model.pca"
                    assert node.structured_content["parameters"]
                    assert node.structured_content["lifecycle_kind"]
                    assert node.structured_content["help_reference"]
                    loader = await client.call_tool("describe_node_type", {"node_type": "data.file_load"})
                    assert not loader.is_error
                    parameter_names = {param["name"] for param in loader.structured_content["parameters"]}
                    assert parameter_names.isdisjoint({"workflow_exclusions", "target_authority"})
                    unknown = await client.call_tool("describe_node_type", {"node_type": "missing.node"})
                    assert not unknown.is_error
                    assert unknown.structured_content == {"availability": "unavailable", "node_type": "missing.node"}
                    templates = await client.call_tool("list_templates", {"limit": 1})
                    assert not templates.is_error
                    starter = templates.structured_content["items"][0]
                    assert starter["slug"] == "oland-grassland-pca"
                    assert starter["reproduction"]["status"] == "Partly reproduced"
                    assert starter["reproduction"]["population"]["samples"] == 104
                    template = await client.call_tool(
                        "get_template", {"slug": starter["slug"], "template_digest": starter["template_digest"]}
                    )
                    assert not template.is_error
                    detail = template.structured_content
                    assert detail["availability"] == "available"
                    assert detail["scientific_projection"]["definition"]["nodes"]
                    assert detail["summary"]["reproduction"] == starter["reproduction"]
                    stale = await client.call_tool(
                        "get_template", {"slug": starter["slug"], "template_digest": "0" * 64}
                    )
                    assert stale.structured_content == {"availability": "stale", "slug": starter["slug"]}
                    validation = await client.call_tool(
                        "validate_template_request",
                        {
                            "slug": starter["slug"],
                            "template_digest": starter["template_digest"],
                            "project_id": project.id,
                        },
                    )
                    assert not validation.is_error
                    assert validation.structured_content["definition_checks"] == "partial"
                    assert validation.structured_content["data_admission"] == "not_assessed"
                    dataset = await client.call_tool("describe_dataset", {"dataset_id": handle})
                    assert not dataset.is_error and dataset.structured_content["structured"]["shape"] == [3, 4]
                    summary = await client.call_tool("inspect_workflow", {"workflow_id": workflow.id})
                    assert not summary.is_error and summary.structured_content["node_count"] == 0
                    page = await client.call_tool("list_runs", {"limit": 1})
                    assert not page.is_error and page.structured_content["runs"][0]["id"] == run.id
                    detail = await client.call_tool("get_run", {"run_id": run.id})
                    assert not detail.is_error and detail.structured_content["name"] == "Retained run"
                    steps = await client.call_tool("get_run_settings", {"run_id": run.id})
                    assert not steps.is_error
                    assert steps.structured_content["steps"][0]["settings"] == {"n_components": 4}
                    inputs = await client.call_tool("get_run_settings", {"run_id": curated.id})
                    loaded = inputs.structured_content["steps"][0]
                    assert loaded["settings"]["experiment_id"] == 343
                    assert loaded["settings"]["file_ids"] == [1504]
                    counts = await client.call_tool("get_results", {"run_id": curated.id})
                    population = counts.structured_content["retained_context"]["source_populations"][0]
                    assert population["node_id"] == loaded["node_id"] == "load"
                    assert population["source_digest"] == source_map["source_digest"]
                    assert population["source_count"] == 6 and population["active_count"] == 4
                    assert population["source_excluded_count"] == 1
                    assert population["workflow_excluded_count"] == 2
                    assert population["excluded_count"] == 2
                    metrics = await client.call_tool("get_results", {"run_id": run.id})
                    assert not metrics.is_error and metrics.structured_content["availability"] == "unavailable"
                    match = await client.call_tool("get_results", {"run_id": fits[0].id})
                    assert not match.is_error
                    comparison = match.structured_content["reproduction"]
                    assert comparison["status"] == "Partly reproduced"
                    assert comparison["expected"] == starter["reproduction"]
                    assert len(comparison["components"]) == 10
                    assert "PRIVATE_TEST_VALUE" not in str(match)
                    mismatch = await client.call_tool("get_results", {"run_id": fits[1].id})
                    assert not mismatch.is_error
                    comparison = mismatch.structured_content["reproduction"]
                    assert comparison["status"] == "Unverified"
                    assert comparison["reason"] == "population_mismatch"
                    assert comparison["components"] == []
                    from sqlalchemy import select

                    async with sessions() as session:
                        template_row = await session.scalar(
                            select(WorkflowTemplate).where(WorkflowTemplate.slug == starter["slug"])
                        )
                        altered = deepcopy(template_row.template_data)
                        for node in altered["nodes"]:
                            if node["node_id"] == "model_1":
                                node["parameters"]["n_components"] = "9"
                        template_row.template_data = altered
                        await session.commit()
                    changed_template = await client.call_tool("get_template", {"slug": starter["slug"]})
                    assert not changed_template.is_error
                    changed_digest = changed_template.structured_content["summary"]["template_digest"]
                    invalid_settings = await client.call_tool(
                        "validate_template_request",
                        {"slug": starter["slug"], "template_digest": changed_digest, "project_id": project.id},
                    )
                    assert not invalid_settings.is_error
                    assert invalid_settings.structured_content["issues"] == [
                        {"code": "settings_mismatch", "severity": "error"}
                    ]
                    denied = await client.call_tool("run_workflow", {})
                    assert denied.is_error
                    async with sessions() as session:
                        await revoke_inspection_credential(session, test_user, credential.identity.client_id)
                        await session.commit()
                    refused = await client.call_tool("list_node_types", {})
                    assert refused.is_error
                    assert credential.token not in str(refused)
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, 5)
        sock.close()


def test_oversized_protocol_line_terminates_without_echoing_input(tmp_path):
    import subprocess

    env = {
        **os.environ,
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        "DATA_DIR": str(tmp_path),
        "SPECTRA_INSPECTION_CREDENTIAL": "ssmcp_" + "A" * 43,
    }
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from spectra_sherpa.cli import main; main()",
            "mcp",
            "--project-id",
            "1",
            "--client-id",
            "fb54eea9-177d-44fa-9e34-de62b1493d59",
        ],
        input="x" * 16385 + "\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert result.returncode != 0
    assert "MCP message exceeds limit" in result.stderr
    assert "ssmcp_" not in result.stderr and "x" * 100 not in result.stderr


def test_template_digest_binds_scientific_changes_and_ignores_presentation():
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.services.template_identity import template_digest

    template = next(item for item in TemplateLoader().load_all() if item["slug"] == "pls_calibration")
    original = template["template_data"]
    presentation = deepcopy(original)
    presentation["nodes"][0]["label"] = "A different label"
    presentation["nodes"][0]["position_x"] += 50
    assert template_digest(template["slug"], presentation) == template_digest(template["slug"], original)

    science = deepcopy(original)
    science["governed_procedure"]["tunable"] = {}
    assert template_digest(template["slug"], science) != template_digest(template["slug"], original)


async def test_managed_stdio_restart_and_live_project_selection(
    auth_client, test_session, test_engine, test_user, monkeypatch, tmp_path
):
    """Exercise the real CLI and desktop boundary with an isolated, in-memory test keyring."""
    import json
    import secrets

    import httpx

    from spectra_sherpa.app.core import security
    from spectra_sherpa.app.core.config import app_config
    from spectra_sherpa.app.models.data_egress import UserEgressDefaults
    from spectra_sherpa.app.models.workflow import Workflow
    from spectra_sherpa.app.services.dag import node_registry
    from spectra_sherpa.app.services.inspection_grants import grant_inspection_project, pair_inspection_client
    from spectra_sherpa.desktop_session import DesktopAccess

    assert node_registry.list_catalog_nodes()
    monkeypatch.setattr(app_config, "mode", "local")
    monkeypatch.setattr(security, "is_egress_enabled", lambda: True)
    test_session.add(UserEgressDefaults(user_id=test_user.id, allow_llm_context=True, allow_llm_chat=True))
    a, b = [Project(name="Repeated", user_id=test_user.id) for _ in range(2)]
    test_session.add_all([a, b])
    await test_session.flush()
    sheets = [Workflow(name="Baseline", project_id=p.id, user_id=test_user.id, sheet_order=0) for p in (a, b)]
    test_session.add_all(sheets)
    pair = await pair_inspection_client(test_session, test_user, "Claude")
    grant = await grant_inspection_project(test_session, test_user, pair.pairing_id, a.id, project_summaries=True)
    await test_session.commit()
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    app = FastAPI(**fastapi_telemetry_options())
    app.include_router(routes.router, prefix="/api/v1")
    app.dependency_overrides[routes.inspection_sessions] = lambda: sessions
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(
        uvicorn.Config(DesktopAccess(app, secrets.token_urlsafe(32)), log_level="error", lifespan="off")
    )
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-c",
            "import os,types; from spectra_sherpa.mcp import managed_connection as v; "
            "v._vault=lambda:types.SimpleNamespace(get_password=lambda *_:os.environ['TEST_RECORD']); "
            "from spectra_sherpa.cli import main; main()",
            "mcp",
            "--pairing-id",
            pair.pairing_id,
        ],
        env={
            "PATH": os.environ.get("PATH", ""),
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
            "DATA_DIR": str(tmp_path),
            "TEST_RECORD": json.dumps({"origin": base, "id": pair.pairing_id, "token": pair.token, "profile": None}),
        },
    )
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                await asyncio.sleep(0.01)
        async with httpx.AsyncClient(base_url=base, trust_env=False) as probe:
            path = f"/api/v1/inspection/{pair.pairing_id}/call"
            headers = {"Authorization": f"Bearer {pair.token}"}
            assert (await probe.post(path, headers={**headers, "Origin": base})).status_code == 403
            assert (await probe.post("/api/v1/inspection-pairings", headers=headers)).status_code == 403
            assert (await probe.get(path, headers=headers)).status_code == 403
        for restart in (False, True):
            async with (
                asyncio.timeout(120),
                stdio_client(params) as (reader, writer),
                ClientSession(reader, writer) as client,
            ):
                initialized = await client.initialize()
                check_navigation(initialized.instructions, managed=True)
                assert initialized.server_info.title == "Spectra Sherpa Local"
                assert "This is Spectra Sherpa Local." in initialized.instructions
                assert pair.token not in initialized.instructions and pair.pairing_id not in initialized.instructions
                assert "Repeated" not in initialized.instructions and "Baseline" not in initialized.instructions
                tools = (await client.list_tools()).tools
                verify_catalog(tools, managed=True)
                assert "project_id" in next(t for t in tools if t.name == "inspect_workflow").input_schema["required"]
                assert (await client.call_tool("inspect_workflow", {"workflow_id": sheets[0].id})).is_error
                if not restart:
                    await check_local_csv(client, auth_client, a.id, paired=True)
                    before = await client.call_tool("list_projects", {})
                    assert before.structured_content["items"] == [{"name": "Repeated", "project_id": a.id}]
                    async with sessions.begin() as db:
                        await grant_inspection_project(db, test_user, pair.pairing_id, b.id, project_summaries=True)
                    for p, sheet in zip((a, b), sheets, strict=True):
                        result = await client.call_tool(
                            "inspect_workflow", {"project_id": p.id, "workflow_id": sheet.id}
                        )
                        assert not result.is_error and result.structured_content["name"] == "Baseline"
                    async with sessions.begin() as db:
                        await revoke_inspection_credential(db, test_user, grant.client_id)
                page = await client.call_tool("list_projects", {})
                assert page.structured_content["items"] == [{"name": "Repeated", "project_id": b.id}]
                for p, sheet, denied in ((a, sheets[0], True), (b, sheets[1], False)):
                    arguments = {"project_id": p.id, "workflow_id": sheet.id}
                    assert (await client.call_tool("inspect_workflow", arguments)).is_error == denied
    finally:
        server.should_exit = True
        await serving
        sock.close()


def check_navigation(text, *, managed):
    assert "Spectra Sherpa Cloud cannot see these local projects" in text
    assert text and "read-only" in text and "ask" in text
    assert ("list_projects" in text) == managed
    assert ("project_id" in text) == managed
    assert ("fixed project" in text) != managed
    for term in (
        "list_workflows",
        "inspect_workflow",
        "not evidence that it ran",
        "list_runs",
        "get_run_settings",
        "get_results",
        "node_id",
        "comparable",
    ):
        assert term in text
    for absent in ("list_models", "inspect_model", "compare_models"):
        assert absent not in text


def test_qualification_rejects_catalog_drift():
    from types import SimpleNamespace

    from scripts.qualify_mcp_install import FIXED_READS

    def tool(name, read=True):
        return SimpleNamespace(name=name, annotations=SimpleNamespace(read_only_hint=read))

    fixed = [tool(name) for name in sorted(FIXED_READS)]
    verify_catalog(fixed)
    for changed in (
        fixed[:-1],
        [*fixed, fixed[0]],
        [*fixed, tool("run_workflow")],
        [*fixed, tool("list_projects")],
        [*fixed[:-1], tool(fixed[-1].name, False)],
        [*fixed[:-1], SimpleNamespace(name=fixed[-1].name, annotations=None)],
    ):
        with pytest.raises(AssertionError):
            verify_catalog(changed)
    with pytest.raises(AssertionError):
        verify_catalog(fixed, managed=True)
    verify_catalog([*fixed, tool("list_projects")], managed=True)


def test_native_removal_is_windows_ci_only(monkeypatch):
    from scripts.qualify_mcp_install import windows_actions

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_OS", "Windows")
    for platform in ("linux", "darwin"):
        monkeypatch.setattr(sys, "platform", platform)
        assert not windows_actions()
    monkeypatch.setattr(sys, "platform", "win32")
    assert windows_actions()
    monkeypatch.delenv("GITHUB_ACTIONS")
    assert not windows_actions()


def test_local_analysis_tools_are_absent_from_shared_registry():
    from spectra_sherpa.mcp.catalog import build_inspection_registry, read_catalog

    shared = {tool.name for _, tool in read_catalog(registry=build_inspection_registry())}
    local = {tool.name for _, tool in read_catalog()}
    assert local - shared == {"examine_dataset", "query_dataset"}
