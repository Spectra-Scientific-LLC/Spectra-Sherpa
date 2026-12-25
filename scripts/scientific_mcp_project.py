#!/usr/bin/env python3
"""Build the synthetic wafer project for scientific MCP qualification and rehearsal.

Uses only the Workbench HTTP API, so it runs against a test client, an
installed application or a running desktop app:

- one Virtual Fab version 2 dataset (scripts/virtual_fab_targets_fixture.py)
- Data Portfolios grouped by wafer and by lot, and a curated copy that excludes two
  sites with a reason
- a two-model calibration validated on unseen wafers, one on unseen lots, and a worksheet
  that is never run

    python scripts/scientific_mcp_project.py --workbench-url http://127.0.0.1:8000

The project is synthetic. It qualifies identity and pipeline handling, not industrial data.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_NAME = "Line width study (synthetic)"
# A generic starter whose random split keeps each bound group whole. Its design is then
# replaced by two models on that shared split: SNV with 3 and MSC with 5 latent variables.
TEMPLATE = "vip_assisted_pls"
BRANCHES = (
    ("snv", "preprocess.normalize", {"method": "snv"}, 3),
    ("msc", "preprocess.msc", {"reference_method": "mean"}, 5),
)


def _node(node_id, node_type, label=None, **parameters):
    return {
        "node_id": node_id,
        "node_type": node_type,
        "label": label or node_id,
        "parameters": parameters,
        "position_x": 0,
        "position_y": 0,
    }


def two_models(sheet: dict) -> dict:
    """Keep the starter's bound source and split; fit SNV · 3 LV and MSC · 5 LV on the same split."""
    keep = {node["node_id"]: node for node in sheet["nodes"] if node["node_id"] in {"data_1", "partition_1"}}
    nodes = [
        {k: keep[n][k] for k in ("node_id", "node_type", "label", "parameters", "position_x", "position_y")}
        for n in ("data_1", "partition_1")
    ]
    edges = [("data_1", "default", "partition_1", "X")]
    for key, kind, parameters, components in BRANCHES:
        nodes += [
            _node(f"{key}_train", kind, **parameters),
            _node(f"{key}_test", kind, **parameters),
            _node(
                f"{key}_fit",
                "model.fitted_pls",
                f"{key.upper()} · {components} LV",
                n_components=components,
                scale=False,
            ),
            _node(f"{key}_predict", "model.predict_regression"),
            _node(f"{key}_score", "diagnostics.labeled_regression_evaluator"),
        ]
        edges += [
            ("partition_1", "X_train", f"{key}_train", "default"),
            ("partition_1", "X_test", f"{key}_test", "default"),
            (f"{key}_train", "default", f"{key}_fit", "default"),
            ("partition_1", "y_train", f"{key}_fit", "y"),
            (f"{key}_test", "default", f"{key}_predict", "default"),
            (f"{key}_fit", "fitted_state", f"{key}_predict", "fitted_state"),
            (f"{key}_predict", "default", f"{key}_score", "default"),
            ("partition_1", "y_test", f"{key}_score", "y_true"),
            ("partition_1", "X_test", f"{key}_score", "sample_context"),
        ]
        if kind == "preprocess.msc":
            edges += [("partition_1", "X_train", f"{key}_{side}", "reference") for side in ("train", "test")]
    return {
        "nodes": nodes,
        "edges": [dict(from_node_id=a, from_output=b, to_node_id=c, to_input=d) for a, b, c, d in edges],
    }


def targets_fixture():
    spec = importlib.util.spec_from_file_location("vf_targets", HERE / "virtual_fab_targets_fixture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def identities() -> set[str]:
    """Every value that must leave only as a code: sample, measurement, acquisition, lot, wafer and target IDs."""
    data = json.loads(targets_fixture().build()["sherpa/manifest.json"])
    values = set()
    for record in data["measurements"]:
        row = record["metadata"]
        values |= {row[key] for key in ("measurement_id", "acquisition_id", "lot_id", "wafer_id", "target_name")}
        values.add(f"{row['lot_id']}/{row['wafer_id']}/{row['die_number']}/{row['target_name']}")
    return values


async def _ok(response, status=200):
    if response.status_code != status:
        raise RuntimeError(
            f"{response.request.method} {response.request.url}: {response.status_code} {response.text[:600]}"
        )
    return response.json()


async def build_project(http, template_id: int | None = None) -> dict:
    """Return the IDs of everything created. ``http`` is an httpx-style async client."""
    if template_id is None:
        listed = await _ok(await http.get("/api/v1/workflow-templates", params={"limit": 200}))
        items = listed["templates"] if isinstance(listed, dict) else listed
        template_id = next(item["id"] for item in items if item.get("slug") == TEMPLATE)
    post = http.post
    project = await _ok(await post("/api/v1/projects", json={"name": PROJECT_NAME}), 201)
    pid = project["id"]
    experiment = await _ok(
        await post("/api/v1/experiments", json={"name": "Resist line CD", "metadata": {}, "project_id": pid}), 201
    )
    eid = experiment["id"]
    package = targets_fixture().build()
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(package):
            archive.writestr(zipfile.ZipInfo(name, date_time=(2026, 11, 2, 0, 0, 0)), package[name])
    staged = await _ok(
        await post(
            "/api/v1/builder/upload/stage-batch",
            files=[("files", ("targets.zip", buffer.getvalue(), "application/zip"))],
        )
    )
    await _ok(
        await post(
            "/api/v1/builder/upload/commit",
            json={
                "experiment_id": eid,
                "stage": "raw",
                "files": [{"staging_id": f["staging_id"]} for f in staged["files"]],
            },
        )
    )
    files = [row["id"] for row in await _ok(await http.get(f"/api/v1/experiments/{eid}/files"))]
    await _ok(
        await http.put(
            f"/api/v1/experiments/{eid}/analysis-selection",
            json={"selected_target": "measured_cd_nm", "target_type": "continuous", "group_column": "wafer_id"},
        )
    )
    info = await _ok(
        await post("/api/v1/builder/file-info", json={"experiment_id": eid, "stage": "raw", "file_ids": [files[0]]})
    )
    authority = {
        "schema_version": "spectrasherpa-target-authority/1",
        "column": "measured_cd_nm",
        "target_type": "continuous",
        "units": "nm",
        "source_digest": info["metadata"]["source_collection"]["scientific_collection_sha256"],
    }
    portfolios = {}
    for key, name, group in (("grouped", "Step 4 Psi by wafer", "wafer_id"), ("by_lot", "Step 4 Psi by lot", "lot_id")):
        portfolios[key] = await _ok(
            await post(
                f"/api/v1/experiments/{eid}/dataset-views",
                json={
                    "name": name,
                    "stage": "raw",
                    "selected_file_ids": [files[0]],
                    "target_authority": authority,
                    "group_column": group,
                },
            ),
            201,
        )
    source = {
        "stage": "raw",
        "selected_file_ids": [files[0]],
        "target_authority": authority,
        "group_column": "wafer_id",
    }
    parent = {"parent_view_id": portfolios["grouped"]["id"], "parent_sha256": portfolios["grouped"]["selection_sha256"]}
    context = await _ok(
        await post(f"/api/v1/experiments/{eid}/dataset-views/curation-context", json={**source, **parent})
    )
    excluded = [row["sample_id"] for row in context["rows"][:2]]
    portfolios["curated"] = await _ok(
        await post(
            f"/api/v1/experiments/{eid}/dataset-views/curations",
            json={
                **source,
                **parent,
                "name": "Step 4 Psi without two drifted sites",
                "reason": f"Focus drift reported for {excluded[0]} and {excluded[1]}",
                "action": "exclude",
                "sample_ids": excluded,
                "expected_selection_sha256": context["selection_sha256"],
                "expected_observations_sha256": context["observations_sha256"],
            },
        ),
        201,
    )
    sheets, runs = {}, {}
    for key, name in (("grouped", "CD calibration, unseen wafers"), ("by_lot", "CD calibration, unseen lots")):
        view = portfolios[key]
        binding = {
            "source": "experiment",
            "experiment_id": eid,
            "stage": "raw",
            "file_ids": [files[0]],
            "all_files": False,
            "target_authority": authority,
            "group_column": view["selection"]["group_column"],
            "dataset_view_id": view["id"],
            "dataset_view_sha256": view["selection_sha256"],
        }
        sheet = await _ok(
            await post(
                f"/api/v1/workflow-templates/{template_id}/instantiate",
                json={"workflow_name": name, "project_id": pid, "data_bindings": {"data_1": binding}},
            ),
            201,
        )
        await _ok(await http.put(f"/api/v1/workflows/{sheet['id']}", json=two_models(sheet)))
        executed = await _ok(await post(f"/api/v1/workflows/{sheet['id']}/execute", json={}))
        if executed["status"] != "completed":
            raise RuntimeError(f"{name} did not complete: {executed.get('error')}")
        sheets[key], runs[key] = sheet["id"], executed["run_id"]
    planned = await _ok(
        await post("/api/v1/workflows", json={"name": "Planned reflectance model", "project_id": pid}), 201
    )
    sheets["planned"] = planned["id"]
    return {
        "project_id": pid,
        "dataset_id": eid,
        "file_ids": files,
        "portfolios": portfolios,
        "sheets": sheets,
        "runs": runs,
    }


async def _main(url: str) -> None:
    import httpx

    async with httpx.AsyncClient(base_url=url, headers={"Origin": url}, trust_env=False, timeout=180) as http:
        built = await build_project(http)
    print(json.dumps({key: built[key] for key in ("project_id", "dataset_id", "sheets", "runs")}, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workbench-url", required=True, help="For example http://127.0.0.1:8000")
    asyncio.run(_main(parser.parse_args().workbench_url.rstrip("/")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
