"""Project-scoped discovery of analysis worksheets, including ones that were never run.

The registered provider tool with the same name lists every worksheet of a user
and has no paging. It must never answer an inspection connection.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from spectra_sherpa.app.lib.workflow_purpose import ANALYSIS_WORKFLOW
from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_edge import WorkflowEdge
from spectra_sherpa.app.models.workflow_node import WorkflowNode
from spectra_sherpa.app.schemas.timestamps import UtcTimestamp
from spectra_sherpa.app.services.inspection_navigation import PAGE_SIZE
from spectra_sherpa.app.services.inspection_readers import authorize_policy

MAX_NAME_CHARS = 255
LAST_SAVED_DESCRIPTION = (
    "When the steps were last saved. Running, renaming or reordering the worksheet does not change it. "
    "Null when the worksheet has no steps."
)


class WorksheetListArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    offset: int = Field(default=0, ge=0, le=4096)
    limit: int = Field(default=PAGE_SIZE, ge=1, le=PAGE_SIZE)


class Worksheet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow_id: int
    name: str
    last_saved_at: UtcTimestamp | None = Field(description=LAST_SAVED_DESCRIPTION)
    node_count: int
    run_count: int | None = Field(
        description="Saved runs of this worksheet, whatever their status. Null when run_count_status is withheld."
    )
    run_count_status: Literal["reported", "withheld"] = Field(
        description="Withheld means this connection may not read runs. It does not mean that there are none."
    )


class WorksheetPage(BaseModel):
    """Live navigation page in workbook order."""

    model_config = ConfigDict(extra="forbid")
    project_id: int
    worksheets: list[Worksheet]
    next_offset: int | None


async def last_saved(session, workflow_ids: list[int]) -> dict[int, datetime]:
    """When each worksheet's steps were last written.

    Saving a design rewrites its step rows. ``Workflow.updated_at`` also moves
    when the worksheet is run or reordered, so it cannot describe the design.
    """
    latest: dict[int, datetime] = {}
    for owner, columns in (
        (WorkflowNode.workflow_id, (WorkflowNode.created_at, WorkflowNode.updated_at)),
        (WorkflowEdge.workflow_id, (WorkflowEdge.created_at,)),
    ):
        query = select(owner, *(func.max(column) for column in columns)).where(owner.in_(workflow_ids)).group_by(owner)
        for workflow_id, *times in (await session.execute(query)).all():
            known = [time for time in (latest.get(workflow_id), *times) if time is not None]
            if known:
                latest[workflow_id] = max(known)
    return latest


async def _may_count_runs(session, identity) -> bool:
    """Counting runs needs everything that listing them needs."""
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not identity.retained_results:
        return False
    required = set(session.info.get("inspection_data_types", ()))
    try:
        await authorize_policy(session, identity, [DataType.MODELS])
    except InspectionRefused as exc:
        if exc.code != "privacy_denied":
            raise
        # The count is withheld, so the page itself does not depend on this permission.
        session.info["inspection_data_types"] = required
        return False
    return True


async def list_worksheets(session, identity, arguments: WorksheetListArguments) -> dict[str, Any]:
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not identity.project_summaries:
        raise InspectionRefused("project_summary_consent_required")
    await authorize_policy(session, identity, [DataType.METADATA, DataType.WORKFLOWS])
    counted = await _may_count_runs(session, identity)
    rows = (
        await session.execute(
            select(Workflow.id, func.substr(Workflow.name, 1, MAX_NAME_CHARS).label("name"))
            .where(
                Workflow.user_id == identity.actor_id,
                Workflow.project_id == identity.project_id,
                Workflow.purpose == ANALYSIS_WORKFLOW,
            )
            # Workbook order. The ID keeps pages stable when positions repeat.
            .order_by(Workflow.sheet_order, Workflow.id)
            .offset(arguments.offset)
            .limit(arguments.limit + 1)
        )
    ).all()
    page = rows[: arguments.limit]
    ids = [row.id for row in page]
    nodes: dict[int, int] = {}
    runs: dict[int, int] = {}
    saved: dict[int, datetime] = {}
    if ids:
        saved = await last_saved(session, ids)
        nodes = dict(
            (
                await session.execute(
                    select(WorkflowNode.workflow_id, func.count(WorkflowNode.id))
                    .where(WorkflowNode.workflow_id.in_(ids))
                    .group_by(WorkflowNode.workflow_id)
                )
            )
            .tuples()
            .all()
        )
        if counted:
            # The same ownership boundary as list_runs, so both always agree.
            runs = dict(
                (
                    await session.execute(
                        select(ExecutionRun.workflow_id, func.count(ExecutionRun.id))
                        .where(
                            ExecutionRun.workflow_id.in_(ids),
                            ExecutionRun.user_id == identity.actor_id,
                            ExecutionRun.project_id == identity.project_id,
                        )
                        .group_by(ExecutionRun.workflow_id)
                    )
                )
                .tuples()
                .all()
            )
    return WorksheetPage(
        project_id=identity.project_id,
        worksheets=[
            Worksheet(
                workflow_id=row.id,
                name=row.name,
                last_saved_at=saved.get(row.id),
                node_count=nodes.get(row.id, 0),
                run_count=runs.get(row.id, 0) if counted else None,
                run_count_status="reported" if counted else "withheld",
            )
            for row in page
        ],
        next_offset=arguments.offset + arguments.limit if len(rows) > arguments.limit else None,
    ).model_dump(mode="json")


async def read_worksheets(sessions, identity, arguments: WorksheetListArguments) -> dict[str, Any]:
    async with sessions() as session:
        return await list_worksheets(session, identity, arguments)


async def authorize_worksheets(session, identity, arguments: WorksheetListArguments, result) -> None:
    """Read the page again, so a change or a lost permission stops an earlier page."""
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if await list_worksheets(session, identity, arguments) != result:
        raise InspectionRefused("object_unavailable")


def register_worksheet_catalog(registry) -> None:
    """Register in the isolated MCP instance only, never ordinary providers."""
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register(
        ToolDefinition(
            name="list_workflows",
            description=(
                "List the analysis worksheets of the granted project in workbook order, including worksheets that were "
                "never run. Pass a workflow_id to inspect_workflow to read that design. When several worksheets could "
                "be meant, ask the scientist which one."
            ),
            category=ToolCategory.workflow,
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata"],
            mcp_name="list_workflows",
            parameters=WorksheetListArguments.model_json_schema(),
            output_schema=WorksheetPage.model_json_schema(),
        ),
        read_worksheets,
    )
