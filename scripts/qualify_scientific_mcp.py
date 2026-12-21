#!/usr/bin/env python3
"""Qualify the scientific MCP reads on an installed wheel, through the real stdio adapter.

Run with the interpreter that has the exact wheel[mcp] installed. The script
starts Sherpa on a new profile, builds the synthetic wafer project
(scripts/scientific_mcp_project.py) and reads it as an assistant would, with
full access and with design-only access. It then edits a worksheet, deletes a
worksheet that was never run and the dataset, restarts the application, and
reads again. It checks:

1. no sample, measurement, acquisition, lot, wafer or target identity leaves at
   either access level, before or after the changes
2. design-only access sees datasets, portfolios and designs, and Run counts are
   withheld, never zero
3. measurement identity, coordinates in their own frames and the executed group
   overlap are reported
4. Runs keep their settings, results and overlap after the edit, the deletions and
   the restart, and the edited worksheet shows its new setting

The project is synthetic. This does not start Claude Desktop.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import platform
import sys
import sysconfig
import tempfile
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent


def _module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


recovery = _module("qualify_run_recovery")
project = _module("scientific_mcp_project")
require = recovery.require


async def read_all(app, connection, pid, built) -> dict:
    reads = [
        ("list_datasets", {}),
        ("describe_dataset", {"dataset_id": built["dataset_id"]}),
        ("describe_dataset", {"dataset_id": built["dataset_id"], "file_id": built["file_ids"][0]}),
        ("list_portfolios", {}),
        ("get_portfolio", {"portfolio_id": built["portfolios"]["curated"]["id"]}),
        ("list_workflows", {}),
        ("inspect_workflow", {"workflow_id": built["sheets"]["grouped"]}),
        ("list_runs", {}),
        *[
            (name, {"run_id": run})
            for run in built["runs"].values()
            for name in ("get_run", "get_run_settings", "get_results")
        ],
    ]
    answers = {}
    async with asyncio.timeout(300), stdio_client(recovery.adapter(app, connection, pid)) as streams:
        async with ClientSession(*streams, read_timeout_seconds=90) as client:
            await client.initialize()
            for name, arguments in reads:
                reply = await client.call_tool(name, arguments)
                key = name + json.dumps(arguments, sort_keys=True)
                answers[key] = {"refused": reply.content[0].text} if reply.is_error else reply.structured_content
    return answers


async def target_designs(http, pid, runs) -> dict:
    """Each physical target's design and die location, as every saved Run retained it."""
    designs = {}
    for key, run in sorted(runs.items()):
        response = await http.get(f"/api/v1/runs/{run}/outputs/data_1/default", params={"project_id": pid})
        require(response.is_success, f"Retained data of Run {run}: {response.status_code}")
        table = response.json()["value"]["y_axis"]["sample_table"]
        designs[key] = sorted(
            set(zip(table["target_instance_id"], table["target_geometry"], table["target_x"], table["target_y"]))
        )
    return designs


def leaked(answers) -> list[str]:
    text = json.dumps(answers)
    return sorted(
        value for value in project.identities() if f'"{value}"' in text or f" {value}" in text or f"{value} " in text
    )


def find(answers, name, **arguments):
    return answers[name + json.dumps(arguments, sort_keys=True)]


async def qualify(root: Path) -> dict:
    import spectra_sherpa

    Path(spectra_sherpa.__file__).resolve().relative_to(Path(sysconfig.get_paths()["purelib"]).resolve())
    app = recovery.Application(root)
    try:
        await app.start()
        async with httpx.AsyncClient(
            base_url=app.origin, headers={"Origin": app.origin}, trust_env=False, timeout=300
        ) as http:
            built = await project.build_project(http)
            pid = built["project_id"]
            control = {"X-Spectra-Workbench": "inspection"}
            connections = {}
            for key, results in (("full", True), ("designs", False)):
                response = await http.post(
                    f"/api/v1/projects/{pid}/inspection-clients",
                    headers=control,
                    json={
                        "client_label": f"Qualification {key}",
                        "confirm_external_provider": True,
                        "project_summaries": True,
                        "retained_results": results,
                    },
                )
                require(response.status_code == 201, response.text)
                connections[key] = response.json()
            retained = await target_designs(http, pid, built["runs"])
        for key, rows in retained.items():
            # 144 physical targets; scoped definitions give some of them their own design or location.
            require(len(rows) == 144 and len({row[1:] for row in rows}) == 6, f"Target designs of Run {key}")
        before = {key: await read_all(app, connection, pid, built) for key, connection in connections.items()}
        for key, answers in before.items():
            require(not leaked(answers), f"{key} access leaked identities: {leaked(answers)[:5]}")
        designs = before["designs"]
        require("refused" in find(designs, "list_runs"), "Design-only access listed runs")
        sheets = find(designs, "list_workflows")["worksheets"]
        require({row["run_count_status"] for row in sheets} == {"withheld"}, "Run counts were not withheld")
        require(all(row["run_count"] is None for row in sheets), "A withheld Run count was reported")
        full = before["full"]
        detail = find(full, "describe_dataset", dataset_id=built["dataset_id"], file_id=built["file_ids"][0])
        levels = {row["level"]: row["distinct"] for row in detail["measurement_identity"]["levels"]}
        require((levels["wafer"], levels["target"], levels["site"]) == (12, 144, 2), f"Identity levels: {levels}")
        scoped = [row["scope"] for row in detail["coordinates"]["target_designs"] if row["scope"]]
        require(len(scoped) == 3, f"Scoped target definitions: {scoped}")
        require(detail["coordinates"]["alignment"] == "unevaluated", "Coordinate frames were compared")
        overlap = {
            key: find(full, "get_run_settings", run_id=run)["partitions"][0] for key, run in built["runs"].items()
        }
        verdicts = {key: {row["level"]: row["verdict"] for row in value["levels"]} for key, value in overlap.items()}
        require(verdicts["grouped"]["executed_grouping"] == "disjoint", f"Wafer hold-out: {verdicts['grouped']}")
        require(set(verdicts["by_lot"].values()) == {"disjoint"}, f"Lot hold-out: {verdicts['by_lot']}")
        models = {key: len(find(full, "get_run", run_id=run)["models"]) for key, run in built["runs"].items()}
        require(set(models.values()) == {2}, f"Models per Run: {models}")

        async with httpx.AsyncClient(
            base_url=app.origin, headers={"Origin": app.origin}, trust_env=False, timeout=120
        ) as http:
            sheet = (await http.get(f"/api/v1/workflows/{built['sheets']['grouped']}")).json()
            for node in sheet["nodes"]:
                if node["node_id"] == "snv_fit":
                    node["parameters"] = {**node["parameters"], "n_components": 4}
            keys = ("node_id", "node_type", "label", "parameters", "position_x", "position_y")
            edit = {
                "nodes": [{k: n[k] for k in keys} for n in sheet["nodes"]],
                "edges": [
                    {k: e[k] for k in ("from_node_id", "to_node_id", "from_output", "to_input")} for e in sheet["edges"]
                ],
            }
            require((await http.put(f"/api/v1/workflows/{built['sheets']['grouped']}", json=edit)).is_success, "Edit")
            require((await http.delete(f"/api/v1/workflows/{built['sheets']['planned']}")).is_success, "Delete sheet")
            removed = await http.delete(f"/api/v1/experiments/{built['dataset_id']}")
            require(removed.is_success, f"Delete dataset: {removed.status_code} {removed.text[:200]}")
        await app.stop()
        await app.require_stopped()
        await app.start()
        require(len(set(app.pids)) == 2, "The application was not restarted")
        async with httpx.AsyncClient(
            base_url=app.origin, headers={"Origin": app.origin}, trust_env=False, timeout=120
        ) as http:
            require(await target_designs(http, pid, built["runs"]) == retained, "Target designs changed in saved Runs")
        after = {key: await read_all(app, connection, pid, built) for key, connection in connections.items()}
        for key, answers in after.items():
            require(not leaked(answers), f"{key} access leaked identities after the changes")
        kept = after["full"]
        for run in built["runs"].values():
            for name in ("get_run_settings", "get_results"):
                require(find(kept, name, run_id=run) == find(full, name, run_id=run), f"{name} {run} changed")
        design = find(kept, "inspect_workflow", workflow_id=built["sheets"]["grouped"])
        current = {step["node_id"]: step for step in design["steps"]}
        require(current["snv_fit"]["settings"]["n_components"] == 4, "The edited design was not current")
        listed = {row["workflow_id"] for row in find(kept, "list_workflows")["worksheets"]}
        require(built["sheets"]["planned"] not in listed, "A deleted worksheet is still listed")
        require(find(kept, "list_datasets")["datasets"] == [], "A deleted dataset is still listed")
        return {
            "identities_checked": len(project.identities()),
            "access_levels": sorted(connections),
            "models_per_run": models,
            "target_designs_per_run": {key: len({row[1:] for row in rows}) for key, rows in retained.items()},
            "overlap": verdicts,
            "after_edit_deletion_restart": "Run settings, results and target designs unchanged; edited design "
            "current; deleted worksheet and dataset not listed",
            "application_processes": len(app.pids),
        }
    finally:
        await app.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sherpa-scientific-mcp-", ignore_cleanup_errors=True) as temporary:
        root = Path(temporary)
        try:
            result = asyncio.run(qualify(root))
        except BaseException:
            log = root / "workbench.log"
            if log.exists():
                print(log.read_text(encoding="utf-8", errors="replace")[-4000:], file=sys.stderr)
            raise
    receipt = {
        "schema_version": "spectra-scientific-mcp/1",
        "source_revision": args.source_revision,
        "wheel_sha256": hashlib.sha256(args.wheel.read_bytes()).hexdigest(),
        "platform": {"system": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
        "result": "passed",
        **result,
        "not_covered": ["Claude Desktop", "browser rendering", "signed installers", "industrial data"],
    }
    args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
