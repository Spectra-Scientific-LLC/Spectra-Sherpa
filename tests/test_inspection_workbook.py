"""Discovery is authorized separately from run evidence and follows saved sheet IDs."""

import pytest
from sqlalchemy import update

from spectra_sherpa.app.lib.workflow_purpose import MANAGED_CANDIDATE_AUTHORITY
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.services import inspection_bridge as bridge
from tests.inspection_navigation_fixtures import navigation  # noqa: F401


async def test_saved_workbook_order_and_duplicate_names(navigation, test_user):  # noqa: F811
    nav = navigation
    async with nav.sessions.begin() as db:
        copy = Workflow(user_id=test_user.id, project_id=nav.projects["A"].id, name="Baseline", sheet_order=4)
        db.add_all(
            [
                copy,
                Workflow(
                    user_id=test_user.id,
                    project_id=nav.projects["A"].id,
                    name="Private",
                    sheet_order=0,
                    purpose=MANAGED_CANDIDATE_AUTHORITY,
                ),
            ]
        )
        await db.execute(update(Workflow).where(Workflow.id == nav.sheets["ASG"].id).values(name="Renamed"))
    page = await nav.read("SummaryA", "list_workflows", limit=2)
    assert page["schema_version"] == "sherpa-navigation/1" and page["next_offset"] == 2
    more = await nav.read("SummaryA", "list_workflows", offset=page["next_offset"])
    assert more["next_offset"] is None
    items = page["items"] + more["items"]
    assert [row["name"] for row in items] == ["Baseline", "MSC", "Renamed", "Empty", "Baseline"]
    assert [row["workflow_id"] for row in items] == [
        nav.sheets["A" + k].id for k in ("Baseline", "MSC", "SG", "Empty")
    ] + [copy.id]
    for i, row in enumerate(items):
        assert set(row) == {"project_id", "workflow_id", "name", "sheet_order", "revision"}
        assert row["project_id"] == nav.projects["A"].id and row["sheet_order"] == i and row["revision"] is None
    other = await nav.read("ClaudeB", "list_workflows")
    assert [row["workflow_id"] for row in other["items"]] == [nav.sheets["BBaseline"].id]
    with pytest.raises(bridge.InspectionRefused, match="project_summary_consent_required"):
        await nav.read("MethodsA", "list_workflows")


async def test_filter_runs_before_paging(navigation):  # noqa: F811
    nav = navigation
    baseline = nav.sheets["ABaseline"].id
    with pytest.raises(bridge.InspectionRefused, match="retained_result_consent_required"):
        await nav.read("SummaryA", "list_runs", workflow_id=baseline)
    page = await nav.read("ClaudeA", "list_runs", workflow_id=baseline, limit=1)
    assert [row["id"] for row in page["runs"]] == [nav.runs["ABaseline"].id]
    assert page["next_offset"] is None
    for key in ("AEmpty", "BBaseline", "CBaseline"):
        assert await nav.read("ClaudeA", "list_runs", workflow_id=nav.sheets[key].id) == {
            "runs": [],
            "next_offset": None,
        }


@pytest.mark.parametrize(
    "op,args",
    [
        ("list_workflows", {"project_id": 2}),
        ("list_workflows", {"limit": 26}),
        ("list_workflows", {"offset": -1}),
        ("list_runs", {"workflow_id": True}),
        ("list_runs", {"workflow_id": "1"}),
        ("list_runs", {"workflow_id": 0}),
    ],
)
async def test_reject_bad_navigation(navigation, op, args):  # noqa: F811
    with pytest.raises(bridge.InspectionRefused, match="invalid_arguments"):
        await navigation.read("ClaudeA", op, **args)


@pytest.mark.parametrize("operation", ["list_workflows", "list_runs"])
async def test_moved_sheet_suppresses_page(navigation, monkeypatch, operation):  # noqa: F811
    nav = navigation
    original = bridge.read_inspection
    sheet = nav.sheets["ABaseline"].id

    async def move(*args):
        result = await original(*args)
        async with nav.sessions.begin() as db:
            await db.execute(update(Workflow).where(Workflow.id == sheet).values(project_id=nav.projects["C"].id))
        return result

    monkeypatch.setattr(bridge, "read_inspection", move)
    params = {"workflow_id": sheet} if operation == "list_runs" else {}
    with pytest.raises(bridge.InspectionRefused, match="object_unavailable"):
        await nav.read("ClaudeA", operation, **params)
