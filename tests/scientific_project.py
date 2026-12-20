"""One synthetic wafer project for the scientific MCP tests, built through the Workbench API.

Contents: a Virtual Fab version 2 dataset; three Data Portfolios (grouped by
wafer, grouped by lot, and a curated copy with two exclusions); a worksheet run on the
wafer-grouped portfolio, one run on the lot-grouped portfolio, and one never run.
Connections: full access, design-only, methods only, and one made before 0.7.9.
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("vf_targets", HERE.parent / "scripts/virtual_fab_targets_fixture.py")
targets_fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(targets_fixture)


@dataclass
class ScienceProject:
    sessions: async_sessionmaker
    project_id: int
    other_project_id: int
    dataset_id: int
    file_ids: list[int]
    portfolios: dict[str, dict]
    sheets: dict[str, int]
    runs: dict[str, int]
    grants: dict[str, object] = field(default_factory=dict)

    async def read(self, client: str, operation: str, **arguments):
        from spectra_sherpa.app.services.inspection_bridge import InspectionBridge

        grant = self.grants[client]
        return await InspectionBridge(timeout_seconds=30).call(
            self.sessions,
            token=grant.token,
            client_id=grant.identity.client_id,
            project_id=grant.identity.project_id,
            operation=operation,
            arguments=arguments,
        )


async def _ok(response, status=200):
    assert response.status_code == status, (str(response.request.url), response.text[:800])
    return response.json()


async def build(auth_client, test_session, test_user, monkeypatch, tmp_path) -> ScienceProject:
    from spectra_sherpa.app.core import security
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.data_egress import UserEgressDefaults
    from spectra_sherpa.app.models.inspection_grant import InspectionGrant
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.services.inspection_grants import DEFAULT_DISCLOSURES, issue_inspection_credential
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(security, "is_egress_enabled", lambda: True)
    sessions = async_sessionmaker(test_session.bind, expire_on_commit=False)
    monkeypatch.setattr(db_session, "async_session", sessions)
    template = next(t for t in TemplateLoader().load_all() if t["slug"] == "pls_calibration")
    for node in template["template_data"]["nodes"]:
        if node["node_id"] == "partition_1":
            node["parameters"] = {"split_method": "random", "test_size": 0.25, "random_seed": 42}
        if node["node_id"] == "model_1":
            # Three folds: the lot-grouped design has few independent groups for component selection.
            node["parameters"] = {**node["parameters"], "component_cv_folds": 3}
    seeded = WorkflowTemplate(**template)
    test_session.add(seeded)
    test_session.add(UserEgressDefaults(user_id=test_user.id, allow_llm_chat=True, allow_llm_context=True))
    await test_session.commit()

    post = auth_client.post
    project = await _ok(await post("/api/v1/projects", json={"name": "Line width study"}), 201)
    other = await _ok(await post("/api/v1/projects", json={"name": "Another study"}), 201)
    pid = project["id"]
    experiment = await _ok(
        await post("/api/v1/experiments", json={"name": "Resist line CD", "metadata": {}, "project_id": pid}), 201
    )
    eid = experiment["id"]
    package = targets_fixture.write(tmp_path / "targets.zip").read_bytes()
    staged = await _ok(
        await post("/api/v1/builder/upload/stage-batch", files=[("files", ("targets.zip", package, "application/zip"))])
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
    files = [row["id"] for row in await _ok(await auth_client.get(f"/api/v1/experiments/{eid}/files"))]
    await _ok(
        await auth_client.put(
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
    for key, name, group in (
        ("grouped", "Step 4 Psi by wafer", "wafer_id"),
        ("by_lot", "Step 4 Psi by lot", "lot_id"),
    ):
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
    context = await _ok(
        await post(
            f"/api/v1/experiments/{eid}/dataset-views/curation-context",
            json={
                **source,
                "parent_view_id": portfolios["grouped"]["id"],
                "parent_sha256": portfolios["grouped"]["selection_sha256"],
            },
        )
    )
    excluded = [row["sample_id"] for row in context["rows"][:2]]
    portfolios["curated"] = await _ok(
        await post(
            f"/api/v1/experiments/{eid}/dataset-views/curations",
            json={
                **source,
                "parent_view_id": portfolios["grouped"]["id"],
                "parent_sha256": portfolios["grouped"]["selection_sha256"],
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
    for key, name in (("grouped", "CD calibration by wafer"), ("by_lot", "CD calibration by lot")):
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
                f"/api/v1/workflow-templates/{seeded.id}/instantiate",
                json={"workflow_name": name, "project_id": pid, "data_bindings": {"data_1": binding}},
            ),
            201,
        )
        executed = await _ok(await post(f"/api/v1/workflows/{sheet['id']}/execute", json={}))
        assert executed["status"] == "completed", executed.get("error")
        sheets[key], runs[key] = sheet["id"], executed["run_id"]
    planned = await _ok(
        await post("/api/v1/workflows", json={"name": "Planned reflectance model", "project_id": pid}), 201
    )
    sheets["planned"] = planned["id"]

    grants = {}
    for key, summaries, results in (
        ("full", True, True),
        ("designs", True, False),
        ("methods", False, False),
        ("legacy", True, True),
    ):
        grants[key] = await issue_inspection_credential(
            test_session,
            test_user,
            pid,
            f"Claude {key}",
            disclosures=DEFAULT_DISCLOSURES,
            project_summaries=summaries,
            retained_results=results,
        )
    await test_session.execute(
        update(InspectionGrant)
        .where(InspectionGrant.id == grants["legacy"].identity.client_id)
        .values(attribute_policy=None)
    )
    await test_session.commit()
    grants["legacy"].identity.__dict__  # frozen dataclass; rebuild with the stored policy
    from dataclasses import replace

    grants["legacy"] = replace(grants["legacy"], identity=replace(grants["legacy"].identity, attribute_policy=None))
    return ScienceProject(
        sessions=sessions,
        project_id=pid,
        other_project_id=other["id"],
        dataset_id=eid,
        file_ids=files,
        portfolios=portfolios,
        sheets=sheets,
        runs=runs,
        grants=grants,
    )


@pytest.fixture
async def science(auth_client, test_session, test_user, monkeypatch, tmp_path):
    return await build(auth_client, test_session, test_user, monkeypatch, tmp_path)
