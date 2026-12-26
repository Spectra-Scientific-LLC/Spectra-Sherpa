#!/usr/bin/env python3
"""Exercise an installed wheel through real Workbench HTTP and MCP stdio.

Run with the interpreter into which the exact wheel[mcp] was installed. This
probe uses an isolated local profile. The Windows Actions job also creates
and removes a disposable pairing in the runner's Credential Manager.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import os
import platform
import socket
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Keep the qualification expectation independent of the installed runtime registry.
FIXED_READS = frozenset(
    {
        "list_node_types",
        "describe_node_type",
        "get_template",
        "list_templates",
        "validate_template_request",
        "list_datasets",
        "describe_dataset",
        "examine_dataset",
        "query_dataset",
        "list_portfolios",
        "get_portfolio",
        "list_workflows",
        "inspect_workflow",
        "list_runs",
        "get_run",
        "get_run_settings",
        "get_results",
        "get_diagnostics",
        "compare_runs",
    }
)


def verify_catalog(tools, *, managed=False):
    expected = FIXED_READS | {"list_projects"} if managed else FIXED_READS
    names = {tool.name for tool in tools}
    if names != expected or len(tools) != len(expected):
        raise AssertionError(
            f"MCP catalog missing={sorted(expected - names)}, extra={sorted(names - expected)}, count={len(tools)}"
        )
    for tool in tools:
        if tool.annotations is None or tool.annotations.read_only_hint is not True:
            raise AssertionError(f"Missing read-only declaration for {tool.name}")


def stop(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def windows_actions() -> bool:
    return (
        sys.platform == "win32"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_OS") == "Windows"
    )


async def verify_windows_storage(http, headers, root, env):
    """Exercise only the pairing created in this temporary Workbench."""
    if not windows_actions():
        raise RuntimeError("Disposable Windows runner required")
    from spectra_sherpa.mcp import managed_connection as vault
    from spectra_sherpa.mcp.refusals import refusal_text

    projects = []
    for name in ("First grant", "Second grant", "Refused grant"):
        response = await http.post("/projects", json={"name": name})
        response.raise_for_status()
        projects.append(response.json()["id"])
    first, second, third = projects

    async def grant(project, pair=None):
        return await http.post(
            f"/projects/{project}/inspection-pairings",
            headers=headers,
            json=dict(
                assistant="Claude", pairing_id=pair, access="results", ttl_seconds=900, confirm_external_provider=True
            ),
        )

    created = await grant(first)
    created.raise_for_status()
    pair = created.json()["pairing_id"]
    try:
        added = await grant(second, pair)
        added.raise_for_status()
        assert added.json()["pairing_id"] == pair
        args = ["-m", "spectra_sherpa.cli", "mcp", "--pairing-id", pair]
        params = StdioServerParameters(command=sys.executable, args=args, cwd=root, env=env)
        async with asyncio.timeout(120), stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            verify_catalog((await client.list_tools()).tools, managed=True)

            async def discover():
                result = await client.call_tool("list_projects", {})
                assert not result.is_error
                assert {p["project_id"] for p in result.structured_content["items"]} == {first, second}

            await discover()
            removed = await asyncio.to_thread(vault.forget, pair)
            assert removed
            restarted = await asyncio.to_thread(
                subprocess.run,
                [sys.executable, *args],
                cwd=root,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=30,
            )
            assert restarted.returncode == 1 and not restarted.stdout
            assert restarted.stderr.strip().endswith(b"Invalid inspection connection configuration")
            assert b"ssmcp_" not in restarted.stderr
            denied = await grant(third, pair)
            assert denied.status_code == 503 and denied.json() == {"detail": "Protected assistant storage unavailable"}
            absent = await http.get(f"/projects/{third}/inspection-clients", headers=headers)
            absent.raise_for_status()
            assert absent.json() == []
            await discover()
            disconnected = await http.delete(f"/inspection-pairings/{pair}", headers=headers)
            disconnected.raise_for_status()
            assert disconnected.json() == {"credential_removed": True, "settings_removed": True}
            for operation, arguments in (
                ("list_projects", {}),
                ("list_runs", {"project_id": first}),
                ("list_runs", {"project_id": second}),
            ):
                refused = await client.call_tool(operation, arguments)
                assert refused.is_error and refused.structured_content is None
                assert len(refused.content) == 1 and refused.content[0].text == refusal_text("access_denied")
            for project in (first, second):
                records = await http.get(f"/projects/{project}/inspection-clients", headers=headers)
                records.raise_for_status()
                (record,) = records.json()
                assert record["revoked_at"] is not None
    finally:
        if not vault.forget(pair):
            raise RuntimeError("Disposable Windows pairing cleanup failed")


async def qualify(root: Path) -> dict:
    import spectra_sherpa
    from spectra_sherpa.mcp.refusals import refusal_text

    # Source tests are a separate gate and cannot stand in for installed proof.
    Path(spectra_sherpa.__file__).resolve().relative_to(Path(sysconfig.get_paths()["purelib"]).resolve())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "APP_MODE": "local",
        "SITE_PROFILE": "local",
        "EGRESS_ENABLED": "false",
        "DATA_DIR": str(root / "data"),
        "DATABASE_URL": f"sqlite+aiosqlite:///{root / 'data' / 'sherpa.db'}",
        "MPLCONFIGDIR": str(root / "mpl"),
        "SCP_CONFIG_HOME": str(root / "scp"),
        "SCP_PROJECTS_HOME": str(root / "scp-projects"),
    }
    env.pop("PYTHONPATH", None)
    (root / "data").mkdir()
    log = (root / "workbench.log").open("w")
    process = None

    async def start() -> subprocess.Popen:
        candidate = subprocess.Popen(
            [sys.executable, "-c", "from spectra_sherpa.cli import main; main()", "--port", str(port), "--no-browser"],
            cwd=root,
            env=env,
            stdout=log,
            stderr=log,
        )
        try:
            async with asyncio.timeout(90), httpx.AsyncClient(trust_env=False, timeout=2) as http:
                while True:
                    if candidate.poll() is not None:
                        raise RuntimeError("Installed Workbench exited during startup")
                    try:
                        response = await http.get(f"{origin}/api/v1/health")
                        if response.status_code == 200:
                            return candidate
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)
        except BaseException:
            stop(candidate)
            raise

    try:
        process = await start()
        headers = {"X-Spectra-Workbench": "inspection", "Origin": origin}
        async with httpx.AsyncClient(base_url=f"{origin}/api/v1", trust_env=False, timeout=15) as http:
            project = await http.post("/projects", json={"name": "Installed MCP qualification"})
            project.raise_for_status()
            project_id = project.json()["id"]
            path = f"/projects/{project_id}/inspection-clients"
            workflow = await http.post("/workflows", json={"name": "Saved inspection facts", "project_id": project_id})
            workflow.raise_for_status()
            workflow_id = workflow.json()["id"]
            issued = await http.post(
                path,
                headers=headers,
                json={
                    "client_label": "MCP Python SDK qualification",
                    "confirm_external_provider": True,
                    "project_summaries": True,
                    "retained_results": True,
                },
            )
            issued.raise_for_status()
            connection = issued.json()
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-c",
                    "from spectra_sherpa.cli import main; main()",
                    "mcp",
                    "--workbench-url",
                    origin,
                    "--project-id",
                    str(project_id),
                    "--client-id",
                    connection["client_id"],
                ],
                cwd=root,
                env={**env, "SPECTRA_INSPECTION_CREDENTIAL": connection["credential"]},
            )
            async with asyncio.timeout(180), stdio_client(params) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=35) as client:
                    initialized = await client.initialize()
                    assert initialized.capabilities.prompts is not None
                    assert initialized.capabilities.resources is None
                    prompts = await client.list_prompts()
                    assert {prompt.name for prompt in prompts.prompts} == {
                        "sherpa_calibration_journey",
                        "sherpa_reading_run_evidence",
                        "sherpa_reading_worksheet_designs",
                        "sherpa_building_a_portfolio",
                    }
                    catalog = await client.list_tools()
                    verify_catalog(catalog.tools)
                    first = await client.call_tool("list_node_types", {"limit": 1})
                    assert not first.is_error and len(first.structured_content["items"]) == 1
                    detail = await client.call_tool("describe_node_type", {"node_type": "model.pca"})
                    assert not detail.is_error and detail.structured_content["availability"] == "available"
                    assert detail.structured_content["lifecycle_kind"]
                    page = await client.call_tool("list_templates", {"limit": 1})
                    assert not page.is_error and page.structured_content["items"]
                    starter = page.structured_content["items"][0]
                    template = await client.call_tool(
                        "get_template", {"slug": starter["slug"], "template_digest": starter["template_digest"]}
                    )
                    assert not template.is_error and template.structured_content["availability"] == "available"
                    preflight = await client.call_tool(
                        "validate_template_request",
                        {
                            "slug": starter["slug"],
                            "template_digest": starter["template_digest"],
                            "project_id": project_id,
                        },
                    )
                    assert not preflight.is_error
                    assert preflight.structured_content["definition_checks"] == "partial"
                    assert preflight.structured_content["data_admission"] == "not_assessed"
                    for operation in ("run_workflow", "save_workflow", "export_run", "apply_model"):
                        refused = await client.call_tool(operation, {})
                        assert refused.is_error
                    privacy_refused = await client.call_tool("inspect_workflow", {"workflow_id": workflow_id})
                    assert privacy_refused.is_error
                    stop(process)
                    env["EGRESS_ENABLED"] = "true"
                    process = await start()
                    workflow_summary = await client.call_tool("inspect_workflow", {"workflow_id": workflow_id})
                    assert not workflow_summary.is_error and workflow_summary.structured_content["node_count"] == 0
                    assert workflow_summary.structured_content["scientific_results"] == "not_provided"
                    sheets = await client.call_tool("list_workflows", {})
                    assert not sheets.is_error and {
                        row["workflow_id"]: (row["run_count"], row["run_count_status"])
                        for row in sheets.structured_content["worksheets"]
                    } == {workflow_id: (0, "reported")}
                    absent = await client.call_tool("get_run", {"run_id": 999999})
                    assert absent.is_error and not absent.structured_content
                    assert len(absent.content) == 1 and absent.content[0].text == refusal_text("object_unavailable")
                    run_page = await client.call_tool("list_runs", {})
                    assert not run_page.is_error and run_page.structured_content == {"runs": [], "next_offset": None}
                    seeded = subprocess.run(
                        [
                            sys.executable,
                            str(Path(__file__).resolve().with_name("mcp_retained_fixture.py")),
                            str(project_id),
                            str(workflow_id),
                        ],
                        cwd=root,
                        env=env,
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=60,
                    )
                    fixture = json.loads(seeded.stdout)
                    run_id = fixture["run_id"]
                    filtered = await client.call_tool("list_runs", {})
                    assert not filtered.is_error and run_id in {
                        row["id"] for row in filtered.structured_content["runs"]
                    }
                    sheets = await client.call_tool("list_workflows", {})
                    listed = [row["workflow_id"] for row in filtered.structured_content["runs"]]
                    assert listed.count(workflow_id) >= 1
                    assert {
                        row["workflow_id"]: row["run_count"] for row in sheets.structured_content["worksheets"]
                    } == {workflow_id: listed.count(workflow_id)}
                    metrics = await client.call_tool("get_results", {"run_id": run_id})
                    assert not metrics.is_error
                    record = metrics.structured_content["regression_results"][0]
                    assert record["role"] == "held_out_test" and record["metrics"]["n_samples"] == 4
                    assert abs(record["metrics"]["rmse"] - 0.5**0.5) < 1e-12
                    assert abs(record["metrics"]["bias"] - 0.5) < 1e-12
                    diagnostic = await client.call_tool("get_diagnostics", {"run_id": run_id, "node_id": "model"})
                    assert not diagnostic.is_error
                    assert diagnostic.structured_content["facts"]["calibration.t2.median"]["value"] == 1.5
                    assert "fixture-private" not in json.dumps(
                        [metrics.structured_content, diagnostic.structured_content]
                    )
                    classification = metrics.structured_content["classification_results"]
                    assert len(classification) == 1 and classification[0]["n_classes"] == 3
                    assert classification[0]["primary_split"] == "train"
                    assert set(classification[0]["splits"]) == {"train"}
                    assert metrics.structured_content["retained_context"]["graph_digest"] == "b" * 64
                    classifier = await client.call_tool("get_diagnostics", {"run_id": run_id, "node_id": "classifier"})
                    assert not classifier.is_error and classifier.structured_content["model_kind"] == "plsda"
                    classifier_facts = classifier.structured_content["facts"]
                    assert classifier_facts["selection.q.outside"]["value"] == fixture["classifier_q_outside"]
                    assert classifier_facts["screening.t2_limit"]["value"] == fixture["classifier_t2_limit"]
                    assert "fixture-private" not in json.dumps(classifier.structured_content)
                    compared = await client.call_tool("compare_runs", {"run_ids": fixture["comparison_run_ids"]})
                    assert not compared.is_error
                    calibration = next(s for s in compared.structured_content["sections"] if s["role"] == "calibration")
                    assert calibration["state"] == "comparable"
                    for side, expected in (("left", 0.1), ("right", 0.2)):
                        assert abs(calibration["metric_values"]["rmse"][side] - expected) < 1e-12
                    assert "fixture-private" not in json.dumps(compared.structured_content)
                    stop(process)
                    process = await start()
                    reopened = await client.call_tool("get_results", {"run_id": run_id})
                    assert reopened.structured_content == metrics.structured_content
                    reopened_classifier = await client.call_tool(
                        "get_diagnostics", {"run_id": run_id, "node_id": "classifier"}
                    )
                    assert reopened_classifier.structured_content == classifier.structured_content
                    reopened_comparison = await client.call_tool(
                        "compare_runs", {"run_ids": fixture["comparison_run_ids"]}
                    )
                    assert reopened_comparison.structured_content == compared.structured_content
                    resumed = await client.call_tool("list_node_types", {"limit": 1})
                    assert resumed.structured_content == first.structured_content
                    revoked = await http.delete(f"{path}/{connection['client_id']}", headers=headers)
                    revoked.raise_for_status()
                    stop(process)
                    process = await start()
                    refused = await client.call_tool("list_node_types", {})
                    assert refused.is_error and connection["credential"] not in str(refused)
                    history = await http.get(f"/projects/{project_id}/inspection-calls", headers=headers)
                    history.raise_for_status()
                    assert len(history.json()) >= 3
                    assert connection["credential"] not in history.text
            native_checks = ()
            if windows_actions():
                await verify_windows_storage(http, headers, root, env)
                stop(process)
                process = await start()
                remaining = await http.get("/inspection-pairings", headers=headers)
                remaining.raise_for_status()
                assert remaining.json() == []
                native_checks = (
                    "windows_credential_removal",
                    "managed_restart_refusal",
                    "managed_disconnect_two_projects",
                )
        return {
            "client": "MCP Python SDK",
            "client_version": importlib.metadata.version("mcp"),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "package_version": importlib.metadata.version("spectra-sherpa"),
            "checks": {
                name: True
                for name in (
                    "installed_workbench_startup",
                    "stdio_handshake",
                    "closed_tool_catalog",
                    "model_page_and_missing_model_refusals",
                    "bounded_node_read",
                    "workflow_summary_read",
                    "saved_workbook_and_filtered_runs",
                    "empty_run_navigation_read",
                    "seeded_retained_regression_numeric_oracle",
                    "seeded_retained_pca_quantile",
                    "seeded_retained_classification_scope",
                    "seeded_retained_plsda_scalar_oracle",
                    "retained_provenance_projection",
                    "retained_classifier_facts_after_restart",
                    "seeded_retained_comparison_numeric_oracle",
                    "retained_comparison_after_restart",
                    "retained_scientific_facts_after_restart",
                    "global_privacy_denial",
                    "guidance_prompts_without_resources",
                    "write_refusal",
                    "read_after_restart",
                    "revocation_after_restart",
                    "payload_free_local_history",
                    *native_checks,
                )
            },
        }
    finally:
        if process is not None and process.poll() is None:
            stop(process)
        log.close()


def main() -> None:
    if not __debug__:
        raise RuntimeError("Installed qualification requires assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    wheel_hash = hashlib.sha256(args.wheel.read_bytes()).hexdigest()
    direct = json.loads(importlib.metadata.distribution("spectra-sherpa").read_text("direct_url.json") or "{}")
    assert (
        direct.get("archive_info", {}).get("hashes", {}).get("sha256") == wheel_hash
    ), "Installed wheel identity mismatch"
    with tempfile.TemporaryDirectory(prefix="spectra-mcp-installed-") as temporary:
        result = asyncio.run(qualify(Path(temporary)))
    result.update(
        schema_version="spectra-mcp-install-qualification/1",
        source_revision=args.source_revision,
        wheel_sha256=wheel_hash,
        wheel=args.wheel.name,
        target_release=result["package_version"],
    )
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
