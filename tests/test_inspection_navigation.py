"""The OSS registry and saved references are independent of client names and current tabs."""

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, update

from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.workflow_node import WorkflowNode
from spectra_sherpa.app.models.workflow_version import WorkflowVersion
from spectra_sherpa.app.services.inspection_bridge import ARGUMENT_MODELS, OPERATIONS, InspectionRefused
from spectra_sherpa.app.services.inspection_grants import InspectionAccessDenied, revoke_inspection_credential
from spectra_sherpa.app.services.inspection_navigation import (
    ModelSummary,
    NavigationPage,
    NodeRef,
    ProjectSummary,
    RevisionRef,
    WorkflowRef,
    WorkflowSummary,
)
from spectra_sherpa.app.services.tools.registry import ToolRegistry
from spectra_sherpa.mcp.catalog import build_inspection_registry
from tests.inspection_navigation_fixtures import navigation  # noqa: F401


def test_oss_tool_and_disclosure_snapshot():
    metadata = {"metadata"}
    science = metadata | {"metrics", "statistics"}
    expected = {
        "list_node_types": metadata,
        "describe_node_type": metadata,
        "list_templates": metadata,
        "get_template": metadata,
        "validate_template_request": metadata | {"statistics"},
        "describe_dataset": metadata | {"statistics", "values", "identifiers"},
        "list_workflows": metadata,
        "list_models": metadata,
        "inspect_model": metadata,
        "inspect_workflow": metadata | {"values", "identifiers"},
        "list_runs": metadata,
        "get_run": metadata,
        "get_run_settings": metadata,
        "get_results": science,
        "get_diagnostics": science,
        "compare_runs": science,
        "compare_models": science,
    }
    registry = build_inspection_registry()
    assert registry.operation_names() == OPERATIONS == set(ARGUMENT_MODELS) == set(expected)
    for name, disclosures in expected.items():
        definition, _ = registry.get(name)
        assert (definition.version, definition.mutation, definition.distribution) == ("1.0", "read", "oss")
        assert set(definition.disclosure) == disclosures


@pytest.mark.parametrize(
    "change",
    [
        {"mutation": "compute"},
        {"mutation": "write"},
        {"distribution": "pro"},
        {"name": "export_model", "mcp_name": "export_model"},
    ],
)
def test_reject_substituted_definition_before_rendering(monkeypatch, change):
    get = ToolRegistry.get

    def substitute(self, name):
        entry = get(self, name)
        if name == "list_runs" and entry:
            return entry[0].model_copy(update=change), entry[1]
        return entry

    monkeypatch.setattr(ToolRegistry, "get", substitute)
    with pytest.raises(ValueError, match="Unreviewed MCP read contract"):
        build_inspection_registry()


def test_navigation_is_bounded_closed_and_versioned():
    page = NavigationPage[ProjectSummary]
    item = {"project_id": 1, "name": "Repeat"}
    valid = dict(schema_version="sherpa-navigation/1", items=[item], next_offset=None)
    assert page.model_validate(valid).model_dump() == valid
    for change in (
        {"items": [item] * 26},
        {"schema_version": "future"},
        {"next_offset": -1},
        {"items": [dict(item, project_id=True)]},
        {"items": [dict(item, name="A" * 256)]},
        {"items": [dict(item, credential="secret")]},
        {"raw": [1]},
    ):
        with pytest.raises(ValidationError):
            page.model_validate({**valid, **change})
    revision = RevisionRef(project_id=1, workflow_id=2, workflow_version_id=4)
    with pytest.raises(ValidationError):
        WorkflowSummary(project_id=1, workflow_id=3, sheet_order=0, name="Repeat", revision=revision)


async def test_saved_model_keys_survive_current_graph_edits(navigation, test_session):  # noqa: F811
    refs = []
    for artifact in navigation.artifacts:
        run = next(r for r in navigation.runs.values() if r.id == artifact.source_run_id)
        assert artifact.artifact_uid in run.produced_artifact_uids
        assert (run.project_id, run.workflow_id, run.workflow_version_id) == (
            artifact.project_id,
            artifact.workflow_id,
            artifact.workflow_version_id,
        )
        workflow = WorkflowRef(project_id=run.project_id, workflow_id=run.workflow_id)
        refs.append(
            ModelSummary(
                project_id=artifact.project_id,
                artifact_uid=artifact.artifact_uid,
                name=artifact.name,
                training=NodeRef(project_id=run.project_id, run_id=run.id, node_id=artifact.node_id),
                workflow=workflow,
                revision=RevisionRef(**workflow.model_dump(), workflow_version_id=run.workflow_version_id),
            )
        )
    first, second = refs[:2]
    assert first.training.run_id == second.training.run_id
    assert first.training != second.training
    assert len({ref.artifact_uid for ref in refs}) == len(refs)
    assert len({ref.training for ref in refs}) == len(refs)
    sheet = navigation.sheets["ABaseline"]
    sheet.name = "Renamed"

    newer = WorkflowVersion(
        workflow_id=sheet.id, version_number=2, created_by=sheet.user_id, snapshot={"nodes": [], "edges": []}
    )
    await test_session.execute(
        update(WorkflowNode).where(WorkflowNode.workflow_id == sheet.id).values(parameters={"n_components": 9})
    )
    test_session.add(newer)
    await test_session.commit()
    current = await navigation.read("ClaudeA", "inspect_workflow", workflow_id=sheet.id)
    assert current["name"] == "Renamed"
    retained = await navigation.read("ClaudeA", "get_run_settings", run_id=first.training.run_id)
    assert retained["workflow_id"] == sheet.id
    assert {step["node_id"]: step["settings"]["n_components"] for step in retained["steps"]} == {"fit": 2, "fit_2": 2}
    assert first.revision.workflow_version_id != newer.id
    assert first.revision.workflow_version_id == navigation.artifacts[0].workflow_version_id
    for change in ({"training": refs[-1].training}, {"revision": refs[2].revision}, {"artifact_dir": "private"}):
        with pytest.raises(ValidationError):
            ModelSummary.model_validate({**first.model_dump(), **change})


async def test_live_grants_across_sheets_and_fresh_bridge_sessions(navigation, test_user, test_session):  # noqa: F811
    f = navigation

    async def counts():
        return [
            await test_session.scalar(select(func.count()).select_from(model))
            for model in (ExecutionRun, ModelArtifact)
        ]

    before = await counts()
    for client in ("ClaudeA", "ChatGPTA"):
        for key in ("ABaseline", "AMSC", "ASG", "AEmpty"):
            result = await f.read(client, "inspect_workflow", workflow_id=f.sheets[key].id)
            assert result["node_count"] == (2 if key == "ABaseline" else 1 if key == "AMSC" else 0)
        assert {row["id"] for row in (await f.read(client, "list_runs"))["runs"]} == {
            f.runs["ABaseline"].id,
            f.runs["AMSC"].id,
        }
        for key in ("BBaseline", "CBaseline"):
            with pytest.raises(InspectionRefused, match="object_unavailable"):
                await f.read(client, "inspect_workflow", workflow_id=f.sheets[key].id)
            with pytest.raises(InspectionRefused, match="object_unavailable"):
                await f.read(client, "get_run", run_id=f.runs[key].id)
    with pytest.raises(InspectionRefused, match="project_summary_consent_required"):
        await f.read("MethodsA", "inspect_workflow", workflow_id=f.sheets["AEmpty"].id)
    with pytest.raises(InspectionRefused, match="retained_result_consent_required"):
        await f.read("SummaryA", "list_runs")
    for name in ("save_workflow", "run_workflow", "run_application", "export_model"):
        with pytest.raises(InspectionRefused, match="unsupported_operation"):
            await f.read("ClaudeA", name)
    await revoke_inspection_credential(test_session, test_user, f.grants["ClaudeA"].identity.client_id)
    await test_session.commit()
    with pytest.raises(InspectionAccessDenied):
        await f.read("ClaudeA", "get_run", run_id=f.runs["ABaseline"].id)
    for client, key in (("ChatGPTA", "ABaseline"), ("ClaudeB", "BBaseline")):
        assert (await f.read(client, "get_run", run_id=f.runs[key].id))["id"] == f.runs[key].id
    assert await counts() == before
