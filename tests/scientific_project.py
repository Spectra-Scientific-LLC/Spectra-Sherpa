"""One synthetic wafer project for the scientific MCP tests, built through the Workbench API.

Contents: see scripts/scientific_mcp_project.py, which builds the same project for
installed qualification and the Claude rehearsal.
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
_spec = importlib.util.spec_from_file_location("science_project", HERE.parent / "scripts/scientific_mcp_project.py")
project_builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(project_builder)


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
    template_id: int = 0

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
    template = next(t for t in TemplateLoader().load_all() if t["slug"] == project_builder.TEMPLATE)
    seeded = WorkflowTemplate(**template)
    test_session.add(seeded)
    test_session.add(UserEgressDefaults(user_id=test_user.id, allow_llm_chat=True, allow_llm_context=True))
    await test_session.commit()

    built = await project_builder.build_project(auth_client, seeded.id)
    other = await _ok(await auth_client.post("/api/v1/projects", json={"name": "Another study"}), 201)
    pid, eid, files = built["project_id"], built["dataset_id"], built["file_ids"]
    portfolios, sheets, runs = built["portfolios"], built["sheets"], built["runs"]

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
        template_id=seeded.id,
    )


@pytest.fixture
async def science(auth_client, test_session, test_user, monkeypatch, tmp_path):
    return await build(auth_client, test_session, test_user, monkeypatch, tmp_path)
