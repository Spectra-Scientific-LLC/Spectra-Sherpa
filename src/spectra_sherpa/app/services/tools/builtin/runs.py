"""Bounded projections of the existing retained-run navigation authority."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, String, cast, func, select

from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.schemas.execution_runs import RunKind, RunListItem
from spectra_sherpa.app.services.run_navigation import navigation_columns, run_navigation, workflow_name_query
from spectra_sherpa.app.services.tools.registry import ToolRegistry
from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

MAX_NAVIGATION_FIELD_CHARS = 2048
# One Run may name several hundred models. A page of Runs keeps the smaller bound.
MAX_PRODUCED_IDS_CHARS = 16 * 1024


class RunListArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workflow_id: int | None = Field(default=None, gt=0)
    workflow_version_id: int | None = Field(default=None, gt=0)
    run_kind: RunKind | None = None
    target: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
        description="Exact response column. Follow next_offset even on empty pages. Unknown bindings listed.",
    )
    offset: int = Field(default=0, ge=0, le=4096)
    limit: int = Field(default=10, ge=1, le=25)


class RunArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    run_id: int = Field(gt=0)


class RunDetailArguments(RunArguments):
    model_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="Describe only this model. Any ID in produced_artifact_uids works, including ones not listed.",
    )


class RunNavigationPage(BaseModel):
    """Live navigation page; no claim of an immutable result snapshot."""

    runs: list[RunListItem]
    next_offset: int | None
    unverified_target_run_ids: list[int] | None = None


def _bound_targets(raw):
    from spectra_sherpa.app.services.inspection_disclosure import current

    if not raw or len(raw) > 65536:
        return set()
    try:
        snapshot = json.loads(raw)
    except (ValueError, RecursionError):
        return set()
    if not isinstance(snapshot, dict):
        return set()
    return {
        current().value("response_column", binding["column"])
        for node in snapshot.values()
        if isinstance(node, dict)
        and isinstance(binding := node.get("target_authority"), dict)
        and binding.get("schema_version") == "spectrasherpa-target-authority/1"
        and isinstance(binding.get("column"), str)
        and binding["column"].strip()
    } - {None}


async def _read_navigation(session, user, project_id, *, run_id=None, offset=0, limit=1, filters=None):
    if session is None or user is None or type(project_id) is not int or project_id < 1:
        raise ValueError("Run inspection requires trusted owner/project context")
    # Select no scientific blobs. Bound text/JSON at the database boundary,
    # before decoding or constructing ORM models, including malformed old rows.
    columns = {column.key: column for column in navigation_columns()}

    def bound(name):
        one_run = run_id is not None and name == "produced_artifact_uids"
        return MAX_PRODUCED_IDS_CHARS if one_run else MAX_NAVIGATION_FIELD_CHARS

    projections = [
        (
            func.substr(cast(column, String), 1, bound(name) + 1).label(name)
            if isinstance(column.type, (JSON, String))
            else column
        )
        for name, column in columns.items()
    ]
    if filters and filters.target:
        projections.append(func.substr(cast(ExecutionRun.params_snapshot, String), 1, 65537).label("_bindings"))
    query = select(
        *projections, func.substr(workflow_name_query(), 1, MAX_NAVIGATION_FIELD_CHARS + 1).label("workflow_name")
    ).where(
        ExecutionRun.user_id == user.id,
        ExecutionRun.project_id == project_id,
    )
    if run_id is not None:
        query = query.where(ExecutionRun.id == run_id)
    if filters:
        for key in ("workflow_id", "workflow_version_id", "run_kind"):
            if (expected := getattr(filters, key)) is not None:
                query = query.where(getattr(ExecutionRun, key) == expected)
    query = query.order_by(ExecutionRun.executed_at.desc(), ExecutionRun.id.desc()).offset(offset).limit(limit)
    rows = (await session.execute(query)).mappings().all()
    result = []
    for row in rows:
        values = dict(row)
        bindings = values.pop("_bindings", None)
        for name, value in values.items():
            if isinstance(value, str) and len(value) > bound(name):
                raise ValueError("Run navigation field exceeds inspection limit")
            if name in columns and isinstance(columns[name].type, JSON) and value is not None:
                values[name] = json.loads(value)
        workflow_name = values.pop("workflow_name")
        item = run_navigation(SimpleNamespace(**values), workflow_name)
        result.append((item, bindings) if filters and filters.target else item)
    return result


async def list_runs(
    offset: int = 0,
    limit: int = 10,
    *,
    workflow_id=None,
    workflow_version_id=None,
    run_kind=None,
    target=None,
    session: Any = None,
    user: Any = None,
    project_id: int | None = None,
):
    args = RunListArguments(
        offset=offset,
        limit=limit,
        workflow_id=workflow_id,
        workflow_version_id=workflow_version_id,
        run_kind=run_kind,
        target=target,
    )
    rows = await _read_navigation(session, user, project_id, offset=args.offset, limit=args.limit + 1, filters=args)
    page = rows[: args.limit]
    coverage = {}
    if args.target:
        unknown = []
        matches = []
        for item, raw in page:
            targets = _bound_targets(raw)
            if not targets:
                unknown.append(item.id)
            elif args.target in targets:
                matches.append(item)
        coverage["unverified_target_run_ids"] = unknown
        page = matches
    return RunNavigationPage(
        runs=page,
        **coverage,
        next_offset=args.offset + args.limit if len(rows) > args.limit else None,
    ).model_dump(mode="json", exclude=set() if args.target else {"unverified_target_run_ids"})


async def get_run(run_id: int, *, session: Any = None, user: Any = None, project_id: int | None = None):
    args = RunArguments(run_id=run_id)
    rows = await _read_navigation(session, user, project_id, run_id=args.run_id)
    if not rows:
        raise ValueError("Run unavailable")
    return rows[0].model_dump(mode="json")


def inspection_run_catalog() -> ToolRegistry:
    """Confine project-context-only interfaces to the MCP discovery instance."""
    from spectra_sherpa.app.services.inspection_run_models import RunDetail

    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="list_runs",
            description="List retained run navigation facts in the granted project, newest first; no result values.",
            category=ToolCategory.workflow,
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata"],
            mcp_name="list_runs",
            parameters=RunListArguments.model_json_schema(),
            output_schema=RunNavigationPage.model_json_schema(),
        ),
        list_runs,
    )
    registry.register(
        ToolDefinition(
            name="get_run",
            description=(
                "Read one retained run's navigation facts and the models it fitted, each with a stable model_id, "
                "training step, settings and verified evaluations. "
                "Status is not scientific validity or evidence completeness."
            ),
            category=ToolCategory.workflow,
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata"],
            mcp_name="get_run",
            parameters=RunDetailArguments.model_json_schema(),
            output_schema=RunDetail.model_json_schema(),
        ),
        get_run,
    )
    return registry
