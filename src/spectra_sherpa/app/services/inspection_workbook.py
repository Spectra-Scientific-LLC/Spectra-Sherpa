"""Read saved workbook sheets without loading graphs or execution evidence."""

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from spectra_sherpa.app.lib.workflow_purpose import ANALYSIS_WORKFLOW
from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.services.inspection_navigation import PAGE_SIZE, NavigationPage, WorkflowSummary
from spectra_sherpa.app.services.inspection_readers import authorize_policy


class WorkbookArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    offset: int = Field(default=0, ge=0, le=2**31 - 1)
    limit: int = Field(default=10, ge=1, le=PAGE_SIZE)


def workbook_query(actor_id: int, project_id: int):
    """Match the interactive workbook, breaking equal order and timestamp ties by ID."""
    return select(Workflow.id, Workflow.name, Workflow.sheet_order).where(
        Workflow.user_id == actor_id,
        Workflow.project_id == project_id,
        Workflow.purpose == ANALYSIS_WORKFLOW,
        Workflow.sheet_order.is_not(None),
    )


async def list_workflows(session, identity, arguments: WorkbookArguments):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not identity.project_summaries:
        raise InspectionRefused("project_summary_consent_required")
    await authorize_policy(session, identity, [DataType.METADATA, DataType.WORKFLOWS])
    rows = (
        await session.execute(
            workbook_query(identity.actor_id, identity.project_id)
            .order_by(Workflow.sheet_order, Workflow.updated_at.desc(), Workflow.id)
            .offset(arguments.offset)
            .limit(arguments.limit + 1)
        )
    ).all()
    # Version history does not identify which snapshot matches the mutable graph.
    items = [
        WorkflowSummary(
            project_id=identity.project_id,
            workflow_id=row.id,
            name=row.name,
            sheet_order=row.sheet_order,
            revision=None,
        )
        for row in rows[: arguments.limit]
    ]
    return NavigationPage[WorkflowSummary](
        schema_version="sherpa-navigation/1",
        items=items,
        next_offset=arguments.offset + arguments.limit if len(rows) > arguments.limit else None,
    ).model_dump(mode="json")


def register_workbook_catalog(registry) -> None:
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register(
        ToolDefinition(
            name="list_workflows",
            description=(
                "List saved analysis sheets in workbook order, including sheets without runs. "
                "Use workflow_id for inspect_workflow or list_runs. Names may repeat. "
                "Ask which sheet is intended when ambiguous."
            ),
            category=ToolCategory.workflow,
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata"],
            mcp_name="list_workflows",
            parameters=WorkbookArguments.model_json_schema(),
            output_schema=NavigationPage[WorkflowSummary].model_json_schema(),
        ),
        list_workflows,
    )
