"""Finding worksheets over the read-only connection, and keeping a design apart from run evidence."""

from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, update

from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_node import WorkflowNode
from spectra_sherpa.app.services import inspection_readers, inspection_worksheets
from spectra_sherpa.app.services.inspection_bridge import InspectionBridge, InspectionRefused
from spectra_sherpa.app.services.inspection_grants import (
    InspectionAccessDenied,
    grant_inspection_project,
    revoke_inspection_credential,
)
from spectra_sherpa.mcp.catalog import build_inspection_registry
from spectra_sherpa.mcp.response_contract import legacy_response
from tests.inspection_navigation_fixtures import navigation  # noqa: F401
from tests.test_inspection_pairing import managed  # noqa: F401
from tests.test_inspection_routing import read as routed_read

OLD = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


async def sheets(nav, client="ClaudeA", **arguments):
    return await nav.read(client, "list_workflows", **arguments)


async def test_every_worksheet_is_found_in_workbook_order(navigation, test_session):  # noqa: F811
    nav = navigation
    test_session.add(
        Workflow(
            user_id=nav.projects["A"].user_id,
            project_id=nav.projects["A"].id,
            name="Candidate authority",
            purpose="managed_candidate_authority",
        )
    )
    await test_session.commit()
    page = await sheets(nav)
    assert page["project_id"] == nav.projects["A"].id and page["next_offset"] is None
    # Includes both worksheets that were never run. Excludes projects B and C and the candidate authority.
    assert [(row["name"], row["node_count"], row["run_count"]) for row in page["worksheets"]] == [
        ("Baseline", 2, 1),
        ("MSC", 1, 1),
        ("SG", 0, 0),
        ("Empty", 0, 0),
    ]
    assert {row["run_count_status"] for row in page["worksheets"]} == {"reported"}
    collected, offset = [], 0
    while offset is not None:
        part = await sheets(nav, offset=offset, limit=1)
        collected += part["worksheets"]
        offset = part["next_offset"]
    assert collected == page["worksheets"]
    for row in page["worksheets"]:
        design = await nav.read("ClaudeA", "inspect_workflow", workflow_id=row["workflow_id"])
        assert (design["name"], design["node_count"]) == (row["name"], row["node_count"])
        assert design["project_id"] == page["project_id"] and design["last_saved_at"] == row["last_saved_at"]
        assert design["state"] == "current_saved_design" and design["scientific_results"] == "not_provided"


@pytest.mark.parametrize("arguments", [{"limit": 26}, {"limit": 0}, {"offset": -1}, {"project_id": 1}, {"user_id": 1}])
async def test_the_page_and_project_cannot_be_widened(navigation, arguments):  # noqa: F811
    with pytest.raises(InspectionRefused, match="invalid_arguments"):
        await sheets(navigation, **arguments)


async def test_run_counts_are_withheld_without_results_access(navigation, monkeypatch):  # noqa: F811
    """A hidden count is never zero, and hiding it does not hide the worksheets."""
    page = await sheets(navigation, "SummaryA")
    assert len(page["worksheets"]) == 4
    assert {(row["run_count"], row["run_count_status"]) for row in page["worksheets"]} == {(None, "withheld")}
    with pytest.raises(InspectionRefused, match="project_summary_consent_required"):
        await sheets(navigation, "MethodsA")

    checked = inspection_readers.check_egress_permission
    denied = {DataType.MODELS}

    async def policy(*args, **kwargs):
        return kwargs["data_type"] not in denied and await checked(*args, **kwargs)

    monkeypatch.setattr(inspection_readers, "check_egress_permission", policy)
    hidden = await sheets(navigation)
    assert hidden == page
    with pytest.raises(InspectionRefused, match="privacy_denied"):
        await navigation.read("ClaudeA", "list_runs")
    denied.add(DataType.WORKFLOWS)
    with pytest.raises(InspectionRefused, match="privacy_denied"):
        await sheets(navigation)


async def test_last_saved_follows_the_design_and_nothing_else(navigation, test_session):  # noqa: F811
    nav, sheet = navigation, navigation.sheets["ABaseline"]
    await test_session.execute(
        update(WorkflowNode).where(WorkflowNode.workflow_id == sheet.id).values(created_at=OLD, updated_at=OLD)
    )
    await test_session.commit()

    async def row():
        return next(r for r in (await sheets(nav))["worksheets"] if r["workflow_id"] == sheet.id)

    assert (await row())["last_saved_at"] == "2026-01-02T03:04:05Z"
    before = await test_session.scalar(select(Workflow.updated_at).where(Workflow.id == sheet.id))
    await test_session.execute(
        update(Workflow)
        .where(Workflow.id == sheet.id)
        .values(
            last_executed_at=datetime.now(timezone.utc), sheet_order=9, name="Renamed", updated_at=datetime(2030, 1, 1)
        )
    )
    await test_session.commit()
    assert before != await test_session.scalar(select(Workflow.updated_at).where(Workflow.id == sheet.id))
    assert (await row())["last_saved_at"] == "2026-01-02T03:04:05Z" and (await row())["name"] == "Renamed"
    await test_session.execute(
        update(WorkflowNode)
        .where(WorkflowNode.workflow_id == sheet.id, WorkflowNode.node_id == "fit")
        .values(parameters={"n_components": 5})
    )
    await test_session.commit()
    assert (await row())["last_saved_at"] > "2026-01-02T03:04:05Z"
    empty = next(r for r in (await sheets(nav))["worksheets"] if r["name"] == "Empty")
    assert empty["last_saved_at"] is None


async def test_a_change_during_the_read_is_not_released(navigation, test_user, monkeypatch):  # noqa: F811
    nav, listed = navigation, inspection_worksheets.list_worksheets

    async def rename_after_read(sessions, identity, arguments):
        async with sessions.begin() as session:
            result = await listed(session, identity, arguments)
            await session.execute(
                update(Workflow).where(Workflow.id == nav.sheets["AMSC"].id).values(name="Changed meanwhile")
            )
        return result

    with monkeypatch.context() as patch:
        patch.setattr("spectra_sherpa.app.services.inspection_bridge.read_worksheets", rename_after_read)
        with pytest.raises(InspectionRefused, match="object_unavailable"):
            await sheets(nav)
    assert "Changed meanwhile" in {row["name"] for row in (await sheets(nav))["worksheets"]}

    async def revoke_after_read(sessions, identity, arguments):
        async with sessions.begin() as session:
            result = await listed(session, identity, arguments)
            await revoke_inspection_credential(session, test_user, identity.client_id)
        return result

    monkeypatch.setattr("spectra_sherpa.app.services.inspection_bridge.read_worksheets", revoke_after_read)
    with pytest.raises(InspectionAccessDenied):
        await sheets(nav)


async def test_each_connected_project_lists_only_its_own_worksheets(managed, test_user):  # noqa: F811
    nav, pair = managed
    a, b, c = [nav.projects[key].id for key in "ABC"]
    async with nav.sessions.begin() as db:
        first = await grant_inspection_project(
            db, test_user, pair.pairing_id, a, project_summaries=True, retained_results=True
        )
        await grant_inspection_project(db, test_user, pair.pairing_id, b, project_summaries=True)
    page = await routed_read(nav, pair, "list_workflows", project_id=a)
    assert {row["workflow_id"] for row in page["worksheets"]} == {s.id for k, s in nav.sheets.items() if k[0] == "A"}
    page = await routed_read(nav, pair, "list_workflows", project_id=b)
    # B has a run, but this grant does not include results.
    assert [(r["workflow_id"], r["run_count"], r["run_count_status"]) for r in page["worksheets"]] == [
        (nav.sheets["BBaseline"].id, None, "withheld")
    ]
    with pytest.raises(InspectionAccessDenied):
        await routed_read(nav, pair, "list_workflows", project_id=c)
    with pytest.raises(InspectionRefused, match="invalid_arguments"):
        await routed_read(nav, pair, "list_workflows")
    async with nav.sessions.begin() as db:
        await revoke_inspection_credential(db, test_user, first.client_id)
    for operation, arguments in (("list_workflows", {}), ("inspect_workflow", {"workflow_id": nav.sheets["AMSC"].id})):
        with pytest.raises(InspectionAccessDenied):
            await routed_read(nav, pair, operation, project_id=a, **arguments)


async def test_a_run_keeps_its_settings_after_its_worksheet_changes_or_goes(
    navigation, test_session, test_user  # noqa: F811
):
    from spectra_sherpa.app.api.v1.routes.workflows.crud import delete_workflow

    nav, sheet, run = navigation, navigation.sheets["AMSC"], navigation.runs["AMSC"]
    sheet_id, run_id = sheet.id, run.id
    await test_session.execute(
        update(WorkflowNode).where(WorkflowNode.workflow_id == sheet_id).values(parameters={"n_components": 5})
    )
    await test_session.commit()
    design = await nav.read("ClaudeA", "inspect_workflow", workflow_id=sheet_id)
    executed = await nav.read("ClaudeA", "get_run_settings", run_id=run_id)
    assert design["steps"][0]["settings"]["n_components"] == 5
    assert executed["workflow_id"] == sheet_id and executed["steps"][0]["settings"]["n_components"] == 2
    assert not any("not linked" in text for text in executed["limitations"])

    # A saved model depends on this worksheet, so deletion is refused and nothing changes.
    with pytest.raises(HTTPException) as refused:
        await delete_workflow(sheet_id, test_session, test_user)
    assert refused.value.status_code == 409
    assert sheet_id in {row["workflow_id"] for row in (await sheets(nav))["worksheets"]}

    await test_session.execute(delete(ModelArtifact).where(ModelArtifact.workflow_id == sheet_id))
    await test_session.commit()
    await delete_workflow(sheet_id, test_session, test_user)
    assert sheet_id not in {row["workflow_id"] for row in (await sheets(nav))["worksheets"]}
    with pytest.raises(InspectionRefused, match="object_unavailable"):
        await nav.read("ClaudeA", "inspect_workflow", workflow_id=sheet_id)
    assert run_id in {row["id"] for row in (await nav.read("ClaudeA", "list_runs"))["runs"]}
    after = await nav.read("ClaudeA", "get_run_settings", run_id=run_id)
    assert after["workflow_id"] is None and after["steps"] == executed["steps"]
    assert any("cannot be determined" in text for text in after["limitations"])


async def test_older_adapters_receive_the_earlier_design_fields(navigation):  # noqa: F811
    sheet = navigation.sheets["ABaseline"]
    current = await navigation.read("ClaudeA", "inspect_workflow", workflow_id=sheet.id)
    added = {"project_id", "state", "last_saved_at", "scientific_results"}
    assert added < set(current)
    assert legacy_response("inspect_workflow", current) == {k: v for k, v in current.items() if k not in added}


async def test_the_unscoped_provider_tool_never_answers_a_connection(navigation, monkeypatch):  # noqa: F811
    from spectra_sherpa.app.services.tools.registry import tool_registry

    definition, handler = build_inspection_registry().get("list_workflows")
    provider, unscoped = tool_registry.get("list_workflows")
    assert handler is inspection_worksheets.read_worksheets and handler is not unscoped
    assert "limit" in provider.parameters["properties"] and provider.mcp_name is None
    assert definition.parameters["additionalProperties"] is False
    result = await InspectionBridge(timeout_seconds=30).call(
        navigation.sessions,
        token=navigation.grants["ClaudeB"].token,
        client_id=navigation.grants["ClaudeB"].identity.client_id,
        project_id=navigation.projects["B"].id,
        operation="list_workflows",
        arguments={},
    )
    assert [row["workflow_id"] for row in result["worksheets"]] == [navigation.sheets["BBaseline"].id]
