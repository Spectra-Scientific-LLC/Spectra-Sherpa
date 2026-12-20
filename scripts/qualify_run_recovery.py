#!/usr/bin/env python3
"""Prove that a saved Run is the scientific record, using an installed wheel.

Run with the interpreter that has the exact wheel[mcp] installed. The script
starts Sherpa, saves a Run with two models, then edits the worksheet, deletes
the source dataset and both saved models, stops the application and starts a
new process on the same profile. Everything recorded before must come back
unchanged and must agree across the Run page, the exported report, MCP and a
calculation from the original file that uses no Sherpa code.

It checks, in order:
1. original numerical inputs and targets
2. executed graph and effective parameters
3. fitted preprocessing and model evidence
4. predictions, metrics and sample assignments
5. survival of permitted deletion and an application restart
6. agreement of the Run page source, the exported report and MCP
7. worksheets over MCP: one changed after its Run, one never run, and one
   deleted after its Run, each kept apart from what the Runs show

The report is read as data. The script does not render HTML, write the full JSON
file, open a browser or start Claude Desktop.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import importlib.util
import json
import os
import platform
import socket
import subprocess
import sys
import sysconfig
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
BRANCHES = {"snv": 3, "msc": 5}
TARGET = "Moisture"


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(condition, message) -> None:
    if not condition:
        raise AssertionError(message)


def standard_case():
    """The two-model workflow shared with the source tests."""
    path = HERE.parent / "tests/two_model_run.py"
    spec = importlib.util.spec_from_file_location("two_model_run", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def original_rows(dataset: str):
    """Read the bundled CSV directly. Returns sample ids, spectra and targets in file order."""
    import spectra_sherpa

    pack = Path(spectra_sherpa.__file__).parent / "data/release_reference_datasets"
    (path,) = pack.glob(f"{dataset}-*.csv")
    lines = path.read_text(encoding="utf-8").splitlines()[1:]
    rows = list(csv.DictReader(lines))
    bands = []
    for name in next(csv.reader(lines[:1])):
        try:
            float(name)
        except ValueError:
            continue
        bands.append(name)
    return (
        [row["sample_meta.sample_id"] for row in rows],
        np.array([[float(row[band]) for band in bands] for row in rows]),
        np.array([float(row[TARGET]) for row in rows]),
        np.array([float(band) for band in bands]),
    )


def pls1(x, y, components):
    """NIPALS PLS1, written out so that no model library is shared with Sherpa."""
    mean_x, mean_y = x.mean(axis=0), y.mean()
    e, f = x - mean_x, y - mean_y
    weights, loadings, scores = [], [], []
    for _ in range(components):
        w = e.T @ f
        w /= np.linalg.norm(w)
        t = e @ w
        p, q = e.T @ t / (t @ t), f @ t / (t @ t)
        e, f = e - np.outer(t, p), f - q * t
        weights.append(w), loadings.append(p), scores.append(q)
    w, p = np.array(weights).T, np.array(loadings).T
    beta = w @ np.linalg.solve(p.T @ w, np.array(scores))
    return mean_x, mean_y, beta


def snv(x, _reference):
    return (x - x.mean(axis=1, keepdims=True)) / x.std(axis=1, keepdims=True)


def msc(x, reference):
    slope, offset = np.polyfit(reference, x.T, 1)
    return (x - offset[:, None]) / slope[:, None]


class Application:
    """One installed Sherpa process on a disposable profile."""

    def __init__(self, root: Path):
        self.root = root
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.env = {
            **os.environ,
            "APP_MODE": "local",
            "SITE_PROFILE": "local",
            "EGRESS_ENABLED": "true",
            "DATA_DIR": str(root / "data"),
            "DATABASE_URL": f"sqlite+aiosqlite:///{root / 'data' / 'sherpa.db'}",
            "MPLCONFIGDIR": str(root / "mpl"),
            "SCP_CONFIG_HOME": str(root / "scp"),
            "SCP_PROJECTS_HOME": str(root / "scp-projects"),
        }
        self.env.pop("PYTHONPATH", None)
        self.env.pop("SPECTRA_LOCAL_EXAMPLE_PACK", None)
        (root / "data").mkdir()
        self.process: subprocess.Popen | None = None
        self.pids: list[int] = []

    async def start(self) -> None:
        with (self.root / "workbench.log").open("a") as log:
            command = [sys.executable, "-c", "from spectra_sherpa.cli import main; main()"]
            self.process = subprocess.Popen(
                [*command, "--port", str(self.port), "--no-browser"],
                cwd=self.root,
                env=self.env,
                stdout=log,
                stderr=log,
            )
        async with asyncio.timeout(120), httpx.AsyncClient(trust_env=False, timeout=2) as http:
            while True:
                require(self.process.poll() is None, "Installed application exited during startup")
                try:
                    if (await http.get(f"{self.origin}/api/v1/health")).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.2)
        self.pids.append(self.process.pid)

    async def stop(self) -> None:
        process, self.process = self.process, None
        if process is None:
            return
        process.terminate()
        try:
            await asyncio.to_thread(process.wait, 20)
        except subprocess.TimeoutExpired:
            process.kill()
            await asyncio.to_thread(process.wait, 5)

    async def require_stopped(self) -> None:
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=2) as http:
                await http.get(f"{self.origin}/api/v1/health")
        except httpx.HTTPError:
            return
        raise AssertionError("The application still answered after it was stopped")

    @asynccontextmanager
    async def api(self):
        headers = {"Origin": self.origin}
        base = f"{self.origin}/api/v1"
        async with httpx.AsyncClient(base_url=base, headers=headers, trust_env=False, timeout=120) as http:

            async def call(method, path, *, expect=None, **kwargs):
                response = await http.request(method, path, **kwargs)
                ok = response.status_code == expect if expect else response.is_success
                require(ok, f"{method} {path}: {response.status_code} {response.text[:300]}")
                return response.json() if response.content else None

            yield call


def seed_template(app: Application, case) -> int:
    """Register the workflow through the installed package, in its own process."""
    template = json.dumps(case.two_model_template())
    code = (
        "import json,sys\n"
        "from sqlalchemy import create_engine\nfrom sqlalchemy.orm import Session\n"
        "from spectra_sherpa.app.types import ensure_type_registry_loaded\n"
        "from spectra_sherpa.app.models.workflow_template import WorkflowTemplate\n"
        "ensure_type_registry_loaded()\n"
        "with Session(create_engine('sqlite:///'+sys.argv[1])) as s:\n"
        "    t=WorkflowTemplate(**json.load(sys.stdin)); s.add(t); s.commit(); print(t.id)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, str(app.root / "data/sherpa.db")],
        input=template,
        env=app.env,
        cwd=app.root,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return int(result.stdout.strip().splitlines()[-1])


def adapter(app: Application, connection: dict, project: int) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[
            *("-c", "from spectra_sherpa.cli import main; main()", "mcp", "--workbench-url", app.origin),
            *("--project-id", str(project), "--client-id", connection["client_id"]),
        ],
        cwd=app.root,
        env={**app.env, "SPECTRA_INSPECTION_CREDENTIAL": connection["credential"]},
    )


async def ask_mcp(app: Application, connection: dict, project: int, run: int) -> dict:
    """Read the Run through the installed stdio adapter, as an assistant does."""
    answers = {}
    async with asyncio.timeout(240), stdio_client(adapter(app, connection, project)) as streams:
        async with ClientSession(*streams, read_timeout_seconds=60) as client:
            await client.initialize()

            async def ask(key, tool, **arguments):
                reply = await client.call_tool(tool, arguments)
                require(not reply.is_error, f"{tool} refused: {reply.content}")
                answers[key] = reply.structured_content

            await ask("run", "get_run", run_id=run)
            await ask("settings", "get_run_settings", run_id=run)
            await ask("results", "get_results", run_id=run)
            ids = [model["model_id"] for model in answers["run"]["models"]]
            for model in answers["run"]["models"]:
                await ask("model:" + model["node_id"], "get_results", run_id=run, model_id=model["model_id"])
                await ask("diagnostics:" + model["node_id"], "get_diagnostics", run_id=run, node_id=model["node_id"])
            await ask("compared", "compare_runs", run_ids=[run], model_ids=ids)
            await ask("reversed", "compare_runs", run_ids=[run], model_ids=ids[::-1])
    return answers


async def collect(app: Application, connection: dict, project: int, workflow: int, run: int) -> dict:
    """Everything a scientist can recover: the Run page source, each output, the export and MCP."""
    async with app.api() as call:
        params = {"project_id": project}
        page = await call("GET", f"/runs/{run}/evidence", params=params)
        outputs = {}
        for node, ports in page["evidence"]["outputs"].items():
            for port, item in ports.items():
                if item["storage"] == "file":
                    saved = await call("GET", f"/runs/{run}/outputs/{node}/{port}", params=params)
                    outputs[f"{node}/{port}"] = saved["value"]
        report = await call(
            "GET",
            f"/workflows/{workflow}/export/report-data",
            params={"run_ids": str(run), "include_row_level_plots": "true"},
        )
    return {
        "page": page,
        "outputs": outputs,
        "report": report["runs"][0],
        "mcp": await ask_mcp(app, connection, project, run),
    }


def check_science(record: dict, case) -> dict:
    """Points 1 to 4 and 6, from recovered values only."""
    outputs, page, report, mcp = (record[key] for key in ("outputs", "page", "report", "mcp"))
    ids, spectra, moisture, bands = original_rows(case.DATASET)
    position = {sample: index for index, sample in enumerate(ids)}

    # 1. Original inputs and targets, compared with the file and not with another Sherpa value.
    source = outputs["data_1/default"]
    recovered = source["y_axis"]["sample_table"]["sample_id"]
    order = [position[sample] for sample in recovered]
    require(sorted(order) == list(range(len(ids))), "The saved Run does not hold every original sample once")
    np.testing.assert_array_equal(np.asarray(source["data"], float), spectra[order])
    np.testing.assert_array_equal(np.asarray(source["target"], float).ravel(), moisture[order])
    np.testing.assert_allclose(np.asarray(source["x_axis"]["data"], float), bands, rtol=0, atol=0)
    require(source["target_context"]["target_units"] == "%", "Target units were lost")

    # 2. Executed graph and effective parameters.
    graph = outputs["__workflow__/definition"]
    nodes = {node["node_id"]: node for node in graph["nodes"]}
    require(page["integrity_hash"] == graph["integrity_hash"], "The graph does not match its Run")
    require(report["saved_definition"]["nodes"] == graph["nodes"], "The export shows another graph")
    steps = {step["node_id"]: step for step in mcp["settings"]["steps"]}
    for key, components in BRANCHES.items():
        require(nodes[f"{key}_fit"]["parameters"]["n_components"] == components, "The graph shows later edits")
        for where, value in (
            ("Run page", page["params_snapshot"][f"{key}_fit"]["n_components"]),
            ("export", report["params_snapshot"][f"{key}_fit"]["n_components"]),
            ("MCP", steps[f"{key}_fit"]["settings"]["n_components"]),
        ):
            require(value == components, f"{where} shows {value} components for {key}")

    # 4a. Sample assignments. They are needed to recompute the fits.
    train, test = (outputs[f"split/{port}"]["y_axis"]["sample_table"]["sample_id"] for port in ("X_train", "X_test"))
    require(not set(train) & set(test) and len(train) + len(test) == len(ids), "The split does not cover the samples")
    rows = {side: [position[sample] for sample in samples] for side, samples in (("train", train), ("test", test))}
    reference = spectra[rows["train"]].mean(axis=0)

    summary = {}
    page_models = {model["node_id"]: model for model in page["fitted_models"]}
    mcp_models = {model["node_id"]: model for model in mcp["run"]["models"]}
    require(page_models == mcp_models and set(page_models) == {"snv_fit", "msc_fit"}, "Model lists disagree")
    for key, prepare in (("snv", snv), ("msc", msc)):
        fit, score = f"{key}_fit", f"{key}_score"
        # 3. Fitted preprocessing: the saved transformed spectra and, for MSC, its training reference.
        prepared = {side: prepare(spectra[rows[side]], reference) for side in ("train", "test")}
        for side in ("train", "test"):
            saved = np.asarray(outputs[f"{key}_{side}/default"]["data"], float)
            np.testing.assert_allclose(saved, prepared[side], rtol=1e-9, atol=1e-11)
        if key == "msc":
            # Both steps must hold the reference fitted on the training samples.
            for side in ("train", "test"):
                state = outputs[f"msc_{side}/default"]["provenance"][-1]["parameters"]["transform_state"]
                np.testing.assert_allclose(np.asarray(state["reference_spectrum"], float), reference, rtol=1e-12)
        # 3. Fitted model: its identity, and the saved coefficients and offsets themselves.
        require(outputs[f"{fit}/model_id"] == page_models[fit]["model_id"], "A model lost its identity")
        mean_x, mean_y, beta = pls1(prepared["train"], moisture[rows["train"]], BRANCHES[key])
        state = outputs[f"{fit}/fitted_state"]["state"]
        saved_beta, offset_x, offset_y = (
            np.asarray(state[name], float).ravel() for name in ("coefficients", "feature_offset", "prediction_offset")
        )
        np.testing.assert_allclose(saved_beta, beta, rtol=1e-6, atol=1e-8 * np.abs(beta).max())
        np.testing.assert_allclose(offset_x, mean_x, rtol=1e-12, atol=1e-13)
        np.testing.assert_allclose(offset_y, mean_y, rtol=1e-12)
        require(state["effective_n_components"] == BRANCHES[key], "The fitted model has other components")
        require(state["reference_samples"] == len(train), "The fitted model has another training set")

        def predict(new, beta=beta, mean_x=mean_x, mean_y=mean_y):
            return mean_y + (new - mean_x) @ beta

        def recovered(new, beta=saved_beta, mean_x=offset_x, mean_y=offset_y):
            return mean_y + (new - mean_x) @ beta

        for port, side in ((f"{fit}/calibration_comparison", "train"), (f"{score}/comparison", "test")):
            # 4. Predictions and references, sample by sample.
            saved = outputs[port]["data"]
            require(len(saved) == len(rows[side]), f"{port} has another population")
            np.testing.assert_allclose([row["reference"] for row in saved], moisture[rows[side]], rtol=0, atol=0)
            predicted = [row["predicted"] for row in saved]
            np.testing.assert_allclose(predicted, predict(prepared[side]), rtol=1e-8)
            # The recovered model itself gives the saved predictions from the original file.
            np.testing.assert_allclose(predicted, recovered(prepared[side]), rtol=1e-10)
        # 6. One error, four places.
        rmse = float(np.sqrt(np.mean((predict(prepared["test"]) - moisture[rows["test"]]) ** 2)))
        linked = [row["node_id"] for row in page_models[fit]["evaluations"] if row["role"] == "held_out_test"]
        require(linked == [score], f"{fit} is tied to {linked}")

        def held_out(records, node=score):
            found = [row for row in records if row["node_id"] == node and row["role"] == "held_out_test"]
            require(len(found) == 1, f"Expected one held-out result for {node}")
            return found[0]

        shown = {
            "run_page": outputs[f"{score}/comparison"]["statistics"]["targets"][0]["metrics"]["rmse"],
            "report": held_out(report["validation_summary"]["regression_results"])["metrics"]["rmse"],
            "mcp": held_out(mcp["results"]["regression_results"])["metrics"]["rmse"],
            "mcp_one_model": held_out(mcp[f"model:{fit}"]["regression_results"])["metrics"]["rmse"],
        }
        for where, value in shown.items():
            np.testing.assert_allclose(value, rmse, rtol=1e-8, err_msg=where)
        require(len(set(shown.values())) == 1, f"Surfaces show different values: {shown}")
        summary[key] = {"components": BRANCHES[key], "held_out_rmse": shown["run_page"], "independent_rmse": rmse}
    better = "right" if summary["msc"]["held_out_rmse"] < summary["snv"]["held_out_rmse"] else "left"
    first = mcp["compared"]["runs"][0]["model"]["node_id"]
    expected = better if first == "snv_fit" else {"left": "right", "right": "left"}[better]
    ranking = mcp["compared"]["model_ranking"]
    require((ranking["state"], ranking["lower_error"]) == ("ranked", expected), f"MCP ranked the models as {ranking}")
    require(mcp["reversed"]["model_ranking"]["lower_error"] != expected, "Reversing the models kept the same side")
    return {"samples": len(ids), "train": len(train), "test": len(test), "models": summary}


async def connect(call, project: int, label: str, *, results: bool) -> dict:
    return await call(
        "POST",
        f"/projects/{project}/inspection-clients",
        headers={"X-Spectra-Workbench": "inspection"},
        json={
            "client_label": label,
            "confirm_external_provider": True,
            "project_summaries": True,
            "retained_results": results,
        },
    )


async def add_worksheets(call, template: int, project: int) -> dict:
    """One worksheet that is never run, and one whose Run fits no model."""
    body = {"workflow_name": "Deleted later", "project_id": project, "launch_mode": "example"}
    sheet = await call("POST", f"/workflow-templates/{template}/instantiate", json=body)
    # Loading and splitting fits no model, so nothing protects this worksheet from deletion.
    keep = {"data_1", "split"}
    small = {
        "nodes": [node for node in sheet["nodes"] if node["node_id"] in keep],
        "edges": [e for e in sheet["edges"] if {e["from_node_id"], e["to_node_id"]} <= keep],
    }
    planned = await call("POST", "/workflows", json={**small, "name": "Never run", "project_id": project})
    await call("PUT", f"/workflows/{sheet['id']}", json=small)
    executed = await call("POST", f"/workflows/{sheet['id']}/execute", json={})
    require(executed["status"] == "completed", f"The second Run did not complete: {executed.get('error')}")
    return {"steps": keep, "planned": planned["id"], "doomed": sheet["id"], "doomed_run": executed["run_id"]}


async def check_worksheets(app: Application, connection: dict, project: int, changed: int, run: int, added: dict):
    """Point 7. Three worksheets in one project, read through the installed adapter."""
    keep, planned, doomed, doomed_run = (added[key] for key in ("steps", "planned", "doomed", "doomed_run"))
    async with app.api() as call:
        designs_only = await connect(call, project, "Designs only", results=False)

    async def names_and_counts(client):
        reply = await client.call_tool("list_workflows", {})
        require(not reply.is_error, f"list_workflows refused: {reply.content}")
        return {r["name"]: (r["run_count"], r["run_count_status"]) for r in reply.structured_content["worksheets"]}

    async with asyncio.timeout(240), stdio_client(adapter(app, designs_only, project)) as streams:
        async with ClientSession(*streams, read_timeout_seconds=60) as client:
            await client.initialize()
            withheld = await names_and_counts(client)
            require(set(withheld) == {"Two models", "Never run", "Deleted later"}, f"Worksheets found: {withheld}")
            require(set(withheld.values()) == {(None, "withheld")}, f"Run counts were not withheld: {withheld}")
            require((await client.call_tool("list_runs", {})).is_error, "Runs were readable without consent")
            async with app.api() as call:
                path = f"/projects/{project}/inspection-clients/{designs_only['client_id']}"
                await call("DELETE", path, headers={"X-Spectra-Workbench": "inspection"})
            require((await client.call_tool("list_workflows", {})).is_error, "Worksheets stayed readable after revoke")

    async with asyncio.timeout(240), stdio_client(adapter(app, connection, project)) as streams:
        async with ClientSession(*streams, read_timeout_seconds=60) as client:
            await client.initialize()

            async def ask(tool, **arguments):
                reply = await client.call_tool(tool, arguments)
                require(not reply.is_error, f"{tool} refused: {reply.content}")
                return reply.structured_content

            counts = await names_and_counts(client)
            expected = {"Two models": (1, "reported"), "Never run": (0, "reported"), "Deleted later": (1, "reported")}
            require(counts == expected, f"Run counts: {counts}")
            unexecuted = await ask("inspect_workflow", workflow_id=planned)
            require({step["node_id"] for step in unexecuted["steps"]} == keep, "The unexecuted design is incomplete")
            require(
                (unexecuted["state"], unexecuted["scientific_results"]) == ("current_saved_design", "not_provided"),
                "A design was not labelled as a design",
            )
            now = {s["node_id"]: s for s in (await ask("inspect_workflow", workflow_id=changed))["steps"]}
            then = {s["node_id"]: s for s in (await ask("get_run_settings", run_id=run))["steps"]}
            fitted = [steps["snv_fit"]["settings"]["n_components"] for steps in (then, now)]
            require(fitted == [BRANCHES["snv"], 7], f"Executed and current components: {fitted}")
            executed_settings = await ask("get_run_settings", run_id=doomed_run)
            async with app.api() as call:
                await call("DELETE", f"/workflows/{doomed}")
            require("Deleted later" not in await names_and_counts(client), "A deleted worksheet is still listed")
            gone = await client.call_tool("inspect_workflow", {"workflow_id": doomed})
            require(gone.is_error, "A deleted worksheet is still readable")
            kept = await ask("get_run_settings", run_id=doomed_run)
            require(kept["steps"] == executed_settings["steps"], "The Run lost the settings it executed")
            require(
                kept["workflow_id"] is None and any("cannot be determined" in text for text in kept["limitations"]),
                "The missing worksheet was not reported",
            )
    return {
        "changed_after_run": {"executed_components": fitted[0], "current_components": fitted[1]},
        "never_run": "found and read without results",
        "deleted_after_run": "Run settings kept, comparison reported as unavailable",
        "run_counts_without_results_access": "withheld",
        "after_revocation": "refused",
    }


async def qualify(root: Path) -> dict:
    import spectra_sherpa

    # A source checkout cannot stand in for the installed product.
    Path(spectra_sherpa.__file__).resolve().relative_to(Path(sysconfig.get_paths()["purelib"]).resolve())
    case, app = standard_case(), Application(root)
    try:
        await app.start()
        template = seed_template(app, case)
        async with app.api() as call:
            project = (await call("POST", "/projects", json={"name": "Run recovery"}))["id"]
            body = {"workflow_name": "Two models", "project_id": project, "launch_mode": "example"}
            workflow = (await call("POST", f"/workflow-templates/{template}/instantiate", json=body))["id"]
            executed = await call("POST", f"/workflows/{workflow}/execute", json={})
            require(executed["status"] == "completed", f"The Run did not complete: {executed.get('error')}")
            run = executed["run_id"]
            connection = await connect(call, project, "Run recovery", results=True)
        before = await collect(app, connection, project, workflow, run)
        science = check_science(before, case)

        # 5. Change and delete what may be changed and deleted.
        async with app.api() as call:
            added = await add_worksheets(call, template, project)
            sheet = await call("GET", f"/workflows/{workflow}")
            for node in sheet["nodes"]:
                if node["node_id"] == "snv_fit":
                    node.update(label="Edited later", parameters={**node["parameters"], "n_components": 7})
            edit = {"nodes": sheet["nodes"], "edges": sheet["edges"]}
            await call("PUT", f"/workflows/{workflow}", json=edit)
            detail = await call("GET", f"/projects/{project}")
            datasets = [row["id"] for row in detail["experiments"]]
            require(datasets, "The project has no source dataset to delete")
            for dataset in datasets:
                await call("DELETE", f"/experiments/{dataset}")
                await call("GET", f"/experiments/{dataset}", expect=404)
            models = [model["model_id"] for model in before["mcp"]["run"]["models"]]
            for model in models:
                await call("DELETE", f"/models/{model}")
                await call("GET", f"/models/{model}", expect=404)
            # The worksheet behind a saved Run stays protected.
            await call("DELETE", f"/workflows/{workflow}", expect=409)
        await app.stop()
        await app.require_stopped()
        await app.start()
        require(len(set(app.pids)) == 2, "The application was not restarted")

        after = await collect(app, connection, project, workflow, run)
        require(check_science(after, case) == science, "The recovered science changed")
        changed = [key for key, value in before["outputs"].items() if after["outputs"].get(key) != value]
        require(not changed and set(after["outputs"]) == set(before["outputs"]), f"Saved outputs changed: {changed}")
        for surface in ("page", "report", "mcp"):
            differing = [key for key in before[surface] if before[surface][key] != after[surface].get(key)]
            require(not differing, f"{surface} changed after restart and deletion: {differing}")
        worksheets = await check_worksheets(app, connection, project, workflow, run, added)
        return {
            **science,
            "application_processes": len(app.pids),
            "outputs_recovered": len(after["outputs"]),
            "record_sha256": digest(after["outputs"]),
            "deleted": {"datasets": len(datasets), "models": len(models)},
            "worksheet": "edited, deletion refused",
            "worksheets_over_mcp": worksheets,
            "surfaces": ["run page data", "report data", "mcp stdio", "independent calculation"],
        }
    finally:
        await app.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sherpa-run-recovery-", ignore_cleanup_errors=True) as temporary:
        root = Path(temporary)
        try:
            result = asyncio.run(qualify(root))
        except BaseException:
            log = root / "workbench.log"
            if log.exists():
                print(log.read_text(encoding="utf-8", errors="replace")[-4000:], file=sys.stderr)
            raise
    receipt = {
        "schema_version": "spectra-run-recovery/1",
        "source_revision": args.source_revision,
        "wheel_sha256": hashlib.sha256(args.wheel.read_bytes()).hexdigest(),
        "platform": {"system": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
        "result": "passed",
        **result,
        "not_covered": [
            "browser rendering",
            "rendered HTML report",
            "full JSON export file",
            "Claude Desktop",
            "signed installers",
        ],
    }
    args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
