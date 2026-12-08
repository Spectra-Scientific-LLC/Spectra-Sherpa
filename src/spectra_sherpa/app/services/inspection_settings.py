"""Every step's settings, for retained runs and saved workflows, in execution order."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from pydantic import JsonValue
from sqlalchemy import JSON, String, cast, func, select

from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.inspection_readers import MAX_WORKFLOW_NODES
from spectra_sherpa.app.services.inspection_runs import authorize_run_reader
from spectra_sherpa.app.services.inspection_science import (
    MAX_FIELD_CHARS,
    MAX_FILE_READ_BYTES,
    ClosedModel,
    Text,
)
from spectra_sherpa.app.services.tools.builtin.runs import RunArguments

# Every setting of every step is reported. Only a response that would exceed
# the shared inspection response cap trims its largest values, and says so.
SETTINGS_BUDGET_BYTES = 48 * 1024
MAX_DEPTH = 8
MAX_TEXT_CHARS = 256
# Settings that locate files or stored objects describe where data lives, not
# how it was processed. They stay out of the projection.
LOCATION_SETTINGS = frozenset(
    {"path", "file_path", "filepath", "file", "filename", "directory", "dir", "uri", "url", "storage_key"}
)


class RunSettingsArguments(RunArguments):
    pass


class Step(ClosedModel):
    node_id: Text
    node_type: Text | None
    label: Text | None
    inputs: list[Text]
    settings: dict[str, JsonValue]
    settings_source: Literal["effective", "saved"]


class RunSettings(ClosedModel):
    run_id: int
    workflow_id: int | None
    steps: list[Step]
    limitations: list[str]


def _setting(name: str, value: Any, depth: int = 0) -> Any:
    """A JSON-safe copy of one setting; only file locations are withheld."""
    if name.casefold() in LOCATION_SETTINGS:
        return {"omitted": "location"}
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else str(value)
    if depth >= MAX_DEPTH:
        return {"omitted": "too_deep"}
    if isinstance(value, (list, tuple)):
        return [_setting("", item, depth + 1) for item in value]
    if isinstance(value, dict):
        return {str(key): _setting(str(key), item, depth + 1) for key, item in value.items()}
    return str(value)


def _size(value: Any) -> int:
    return len(json.dumps(value, allow_nan=False, ensure_ascii=False).encode())


def _fit(steps: list[dict[str, Any]], limitations: list[str]) -> None:
    """Trim the largest values until the response fits, recording each trim."""
    trimmed = []
    while _size(steps) > SETTINGS_BUDGET_BYTES:
        candidates = [
            (_size(value), step, name)
            for step in steps
            for name, value in step["settings"].items()
            if not (isinstance(value, dict) and set(value) <= {"omitted", "length", "bytes"})
        ]
        if not candidates:
            break
        size, step, name = max(candidates, key=lambda item: item[0])
        value = step["settings"][name]
        step["settings"][name] = {
            "omitted": "too_large",
            "length": len(value) if isinstance(value, (list, dict, str)) else None,
            "bytes": size,
        }
        trimmed.append(f"{step['node_id']}.{name}")
    if trimmed:
        limitations.append(
            "Some values were too large for one response and report only their length: " + ", ".join(trimmed) + "."
        )


def project_steps(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    recorded: dict[str, Any],
    limitations: list[str],
) -> list[dict[str, Any]]:
    """Every step in execution order with all of its settings.

    ``recorded`` holds settings with defaults resolved; a step without an entry
    falls back to the parameters saved on the node.
    """
    by_id = {node["node_id"]: node for node in nodes}
    steps = []
    for node_id in _ordered(nodes, edges):
        node = by_id[node_id]
        values = recorded.get(node_id)
        source = "effective"
        if not isinstance(values, dict):
            values = node.get("parameters") if isinstance(node.get("parameters"), dict) else {}
            source = "saved"
        label = node.get("label")
        steps.append(
            Step(
                node_id=node_id,
                node_type=node.get("node_type") if isinstance(node.get("node_type"), str) else None,
                label=label[:MAX_TEXT_CHARS] if isinstance(label, str) and label else None,
                inputs=[
                    edge["from_node_id"]
                    for edge in edges
                    if edge.get("to_node_id") == node_id and edge.get("from_node_id") in by_id
                ],
                settings={str(name): _setting(str(name), value) for name, value in sorted(values.items())},
                settings_source=source,
            ).model_dump(mode="json")
        )
    _fit(steps, limitations)
    return steps


def _ordered(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[str]:
    """Kahn order, stable on definition order, so steps read in execution order."""
    position = {node["node_id"]: index for index, node in enumerate(nodes)}
    incoming = {node_id: set() for node_id in position}
    for edge in edges:
        source, target = edge.get("from_node_id"), edge.get("to_node_id")
        if source in position and target in position:
            incoming[target].add(source)
    order: list[str] = []
    ready = sorted((n for n, sources in incoming.items() if not sources), key=position.get)
    remaining = {n: set(sources) for n, sources in incoming.items()}
    while ready:
        current = ready.pop(0)
        order.append(current)
        for node_id, sources in remaining.items():
            if current in sources:
                sources.discard(current)
                if not sources and node_id not in order and node_id not in ready:
                    ready.append(node_id)
        ready.sort(key=position.get)
    return order + [n for n in position if n not in order]


async def _run_row(session, identity, run_id):
    columns = {
        "workflow_id": ExecutionRun.workflow_id,
        "params_snapshot": ExecutionRun.params_snapshot,
        "evidence_completeness": ExecutionRun.evidence_completeness,
    }
    query = select(
        ExecutionRun.user_id,
        *[
            (
                func.substr(cast(column, String), 1, MAX_FIELD_CHARS + 1).label(name)
                if isinstance(column.type, (JSON, String))
                else column.label(name)
            )
            for name, column in columns.items()
        ],
    ).where(
        ExecutionRun.id == run_id,
        ExecutionRun.user_id == identity.actor_id,
        ExecutionRun.project_id == identity.project_id,
    )
    row = (await session.execute(query)).mappings().one_or_none()
    if row is None:
        raise ValueError("Run unavailable")
    values = dict(row)
    for name in ("params_snapshot", "evidence_completeness"):
        value = values[name]
        if isinstance(value, str) and len(value) > MAX_FIELD_CHARS:
            raise ValueError("Retained settings exceed inspection budget")
        values[name] = json.loads(value) if value is not None else None
    return values


def _project(run_id: int, row: dict[str, Any]) -> dict[str, Any]:
    from spectra_sherpa.app.services.run_output_retention import retained_read_budget
    from spectra_sherpa.app.services.run_population_summary import RetainedDefinitionRead

    limitations = [
        "Settings are the parameters recorded when the run executed, including resolved defaults; "
        "they are not the workflow's current settings.",
        "File and storage locations are omitted.",
        "Use describe_node_type for what each setting means.",
    ]
    effective = row["params_snapshot"] if isinstance(row["params_snapshot"], dict) else {}
    definition = None
    try:
        evidence = RunEvidence.model_validate(row["evidence_completeness"] or {})
        with retained_read_budget(MAX_FILE_READ_BYTES):
            definition = RetainedDefinitionRead().read(
                row["user_id"], evidence.outputs.get("__workflow__", {}).get("definition")
            )
    except (ValueError, OSError, TypeError):
        definition = None
    nodes = [
        node
        for node in (definition or {}).get("nodes", [])
        if isinstance(node, dict) and isinstance(node.get("node_id"), str)
    ]
    edges = [edge for edge in (definition or {}).get("edges", []) if isinstance(edge, dict)]
    if not nodes:
        limitations.append(
            "The run's saved workflow definition is unavailable: step types, labels and order are not reported."
        )
        nodes = [{"node_id": str(node_id)} for node_id in effective]
    if len(nodes) > MAX_WORKFLOW_NODES:
        raise ValueError("Run has more steps than the inspection limit")
    steps = project_steps(nodes, edges, effective, limitations)
    return RunSettings(
        run_id=run_id,
        workflow_id=row["workflow_id"],
        steps=steps,
        limitations=limitations,
    ).model_dump(mode="json")


async def read_run_settings(sessions, identity, arguments: RunSettingsArguments):
    async with sessions() as session:
        await authorize_run_reader(session, identity, RunArguments(run_id=arguments.run_id))
        row = await _run_row(session, identity, arguments.run_id)
    return await asyncio.to_thread(_project, arguments.run_id, row)


async def authorize_run_settings(session, identity, arguments: RunSettingsArguments):
    await authorize_run_reader(session, identity, RunArguments(run_id=arguments.run_id))


async def get_run_settings(run_id, *, sessions, identity):
    return await read_run_settings(sessions, identity, RunSettingsArguments(run_id=run_id))


def register_settings_catalog(registry):
    """Register in the isolated MCP instance only, never ordinary providers."""
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register(
        ToolDefinition(
            name="get_run_settings",
            description=(
                "Read every step a retained run executed, in order, with each step's id, node type, inputs and "
                "all the settings it ran with, defaults resolved; no data values."
            ),
            category=ToolCategory.workflow,
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata"],
            mcp_name="get_run_settings",
            parameters=RunSettingsArguments.model_json_schema(),
            output_schema=RunSettings.model_json_schema(),
        ),
        get_run_settings,
    )
