"""Persisted navigation identities, without credentials, measured spectra or model binaries in source."""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.core import security
from spectra_sherpa.app.models.data_egress import UserEgressDefaults
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_node import WorkflowNode
from spectra_sherpa.app.models.workflow_version import WorkflowVersion
from spectra_sherpa.app.services.dag.integrity import compute_workflow_hash
from spectra_sherpa.app.services.inspection_bridge import InspectionBridge
from spectra_sherpa.app.services.inspection_grants import (
    DEFAULT_DISCLOSURES,
    IssuedInspectionCredential,
    issue_inspection_credential,
)


@dataclass
class NavigationFixture:
    sessions: async_sessionmaker
    projects: dict[str, Project]
    grants: dict[str, IssuedInspectionCredential]
    sheets: dict[str, Workflow]
    runs: dict[str, ExecutionRun]
    artifacts: list[ModelArtifact]

    async def read(self, client, operation, **arguments):
        grant = self.grants[client]
        return await InspectionBridge(timeout_seconds=30).call(
            self.sessions,
            token=grant.token,
            client_id=grant.identity.client_id,
            project_id=grant.identity.project_id,
            operation=operation,
            arguments=arguments,
        )


@pytest.fixture
async def navigation(test_session, test_engine, test_user, monkeypatch):
    """A and B reuse names. C belongs to the same scientist but has no grant."""
    monkeypatch.setattr(security, "is_egress_enabled", lambda: True)
    db = test_session
    owner = test_user.id
    db.add(UserEgressDefaults(user_id=owner, allow_llm_chat=True, allow_llm_context=True))
    projects = {key: Project(user_id=owner, name=key) for key in "ABC"}
    db.add_all(projects.values())
    await db.flush()
    grants = {}
    for client, key in (("Claude", "A"), ("Claude", "B"), ("ChatGPT", "A"), ("Methods", "A"), ("Summary", "A")):
        grants[client + key] = await issue_inspection_credential(
            db,
            test_user,
            projects[key].id,
            client,
            disclosures=DEFAULT_DISCLOSURES if client in {"Claude", "ChatGPT"} else frozenset({"metadata"}),
            project_summaries=client != "Methods",
            retained_results=client in {"Claude", "ChatGPT"},
        )
    await db.commit()

    # Add sheets after consent. Insert in an order different from workbook order.
    sheets = {}
    for key, title, order in (
        ("A", "SG", 2),
        ("A", "Baseline", 0),
        ("A", "MSC", 1),
        ("A", "Empty", 3),
        ("B", "Baseline", 0),
        ("C", "Baseline", 0),
    ):
        sheet = Workflow(user_id=owner, project_id=projects[key].id, name=title, sheet_order=order)
        db.add(sheet)
        sheets[key + title] = sheet
    await db.flush()
    runs = {}
    artifacts = []
    for key in ("ABaseline", "AMSC", "BBaseline", "CBaseline"):
        sheet = sheets[key]
        nodes = ["fit", "fit_2"] if key == "ABaseline" else ["fit"]
        graph = [{"node_id": n, "node_type": "model.fitted_pls", "parameters": {"n_components": 2}} for n in nodes]
        db.add_all(WorkflowNode(workflow_id=sheet.id, **row) for row in graph)
        digest = compute_workflow_hash(graph, [])
        version = WorkflowVersion(
            workflow_id=sheet.id,
            version_number=1,
            created_by=owner,
            snapshot={"nodes": graph, "edges": [], "integrity_hash": digest},
        )
        db.add(version)
        await db.flush()
        uids = [str(UUID(int=len(artifacts) + i + 1)) for i in range(len(nodes))]
        run = ExecutionRun(
            user_id=owner,
            project_id=sheet.project_id,
            workflow_id=sheet.id,
            workflow_version_id=version.id,
            integrity_hash=digest,
            status="completed",
            name="Calibration",
            run_kind="training",
            executed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            params_snapshot={n: {"n_components": 2} for n in nodes},
            results_summary={n: {"model_id": uid} for n, uid in zip(nodes, uids, strict=True)},
            produced_artifact_uids=uids,
        )
        db.add(run)
        await db.flush()
        runs[key] = run
        for node, uid in zip(nodes, uids, strict=True):
            artifact = ModelArtifact(
                user_id=owner,
                project_id=sheet.project_id,
                workflow_id=sheet.id,
                workflow_version_id=version.id,
                source_run_id=run.id,
                node_id=node,
                artifact_uid=uid,
                model_type="pls",
                name="Calibration",
                n_features=10,
                artifact_dir="never-open-this-path",
                integrity_hash="a" * 64,
            )
            artifacts.append(artifact)
            db.add(artifact)
    await db.commit()
    return NavigationFixture(
        async_sessionmaker(test_engine, expire_on_commit=False), projects, grants, sheets, runs, artifacts
    )
