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
    {
        "path",
        "file_path",
        "folder_path",
        "filepath",
        "file",
        "filename",
        "directory",
        "dir",
        "uri",
        "url",
        "storage_key",
    }
)


class RunSettingsArguments(RunArguments):
    pass


class InactiveSetting(ClosedModel):
    value: JsonValue
    unused_because: str


class Step(ClosedModel):
    node_id: Text
    node_type: Text | None
    label: Text | None
    inputs: list[Text]
    settings: dict[str, JsonValue]
    # Recorded values the step ignored because another of its settings turned
    # them off, e.g. a manual latent-variable count under automatic selection.
    inactive_settings: dict[str, InactiveSetting] = {}
    settings_source: Literal["effective", "saved"]


class SettingDifference(ClosedModel):
    node_id: Text
    setting: Text | None
    left: JsonValue
    right: JsonValue


class RunSettings(ClosedModel):
    selection_identity: str | None = None
    run_id: int
    workflow_id: int | None
    steps: list[Step]
    # Group overlap between the training and test assignments each split step executed.
    partitions: list[dict] = []
    limitations: list[str]


# Settings whose values are observations or groups. Each leaf passes through the call's disclosure
# under the attribute it belongs to, so it leaves as a code or as recorded, never by accident.
IDENTITY_SETTINGS = {
    "sample_ids": "sample_id",
    "sample_id": "sample_id",
    "excluded_ids": "sample_id",
    "observation_ids": "sample_id",
    "specimen_ids": "specimen_id",
    "held_out_groups": None,
    "filter_values": None,
    "pattern": None,
}


def _setting(name: str, value: Any, depth: int = 0, identity: dict[str, str] | None = None) -> Any:
    """A JSON-safe copy of one setting; file locations are withheld and identities pass the disclosure."""
    if name.casefold() in LOCATION_SETTINGS:
        return {"omitted": "location"}
    attribute = (identity or {}).get(name.casefold())
    if attribute == "" and value is not None:
        return {"omitted": "unresolved_attribute"}
    if attribute is not None:
        return _disclosed(attribute, value)
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else str(value)
    if depth >= MAX_DEPTH:
        return {"omitted": "too_deep"}
    if isinstance(value, (list, tuple)):
        return [_setting("", item, depth + 1, identity) for item in value]
    if isinstance(value, dict):
        return {str(key): _setting(str(key), item, depth + 1, identity) for key, item in value.items()}
    return str(value)


def _disclosed(attribute: str, value: Any) -> Any:
    from spectra_sherpa.app.services import inspection_disclosure

    if isinstance(value, (list, tuple)):
        return [_disclosed(attribute, item) for item in value]
    if isinstance(value, dict):
        return {str(key): _disclosed(attribute, item) for key, item in value.items()}
    if value is None or isinstance(value, bool) or (isinstance(value, (int, float)) and attribute == "sample_index"):
        return value
    disclosed = inspection_disclosure.current().value(attribute, value)
    return disclosed if disclosed is not None else {"omitted": "withheld"}


def _identity_settings(values: dict[str, Any], group: str | None) -> dict[str, str]:
    """Which attribute each identity-bearing setting of one step belongs to."""
    column = values.get("sample_table_column") if isinstance(values.get("sample_table_column"), str) else None
    field = values.get("field") if isinstance(values.get("field"), str) else None
    mapped = {}
    for key, attribute in IDENTITY_SETTINGS.items():
        if attribute is None:
            if key == "held_out_groups":
                attribute = values.get("group_column") if isinstance(values.get("group_column"), str) else group
            else:
                attribute = column if field == "sample_table" else field or "sample_label"
        mapped[key] = attribute or ""
    return mapped


def _parameter_conditions(node_type: str | None) -> tuple[dict[str, dict[str, list[Any]]], dict[str, Any]]:
    """Each parameter's declared use condition, and every parameter's default."""
    if not node_type:
        return {}, {}
    from spectra_sherpa.app.services.dag import node_registry
    from spectra_sherpa.core.node_identity import canonical_node_type

    try:
        metadata = node_registry.get_metadata(canonical_node_type(node_type))
    except Exception:
        return {}, {}
    conditions = {
        parameter.name: dict(parameter.visible_when)
        for parameter in metadata.parameters
        if isinstance(parameter.visible_when, dict) and parameter.visible_when
    }
    # The fitted PLS node uses the recorded choice basis in the manual
    # component-curve path. Automatic fits choose their own basis and count.
    if metadata.node_type == "model.fitted_pls":
        conditions["component_selection_rule"] = conditions["n_components"]
    return conditions, {parameter.name: parameter.default for parameter in metadata.parameters}


def _unmet(condition: dict[str, list[Any]], values: dict[str, Any], defaults: dict[str, Any]) -> list[str]:
    """The parts of a use condition this step's own settings do not satisfy.

    A controlling setting that was not recorded has its declared default.
    """
    unmet = []
    for name, allowed in condition.items():
        current = values.get(name, defaults.get(name))
        if current in allowed or str(current) in {str(option) for option in allowed}:
            continue
        options = " or ".join(str(option) for option in allowed)
        unmet.append(f"{name} is {options} (this step had {current})")
    return unmet


def _split_inactive(
    node_type: str | None, values: dict[str, Any], group: str | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    conditions, defaults = _parameter_conditions(node_type)
    identity = _identity_settings(values, group)
    if identity["held_out_groups"] and "held_out_groups" in values:
        from spectra_sherpa.app.services import inspection_disclosure

        inspection_disclosure.current().grouping.add(identity["held_out_groups"])
    active, inactive = {}, {}
    for name, value in sorted(values.items()):
        unmet = _unmet(conditions[name], values, defaults) if name in conditions else []
        if unmet:
            inactive[str(name)] = InactiveSetting(
                value=_setting(str(name), value, identity=identity),
                unused_because="Not used: it applies only when " + "; ".join(unmet) + ".",
            )
        else:
            active[str(name)] = _setting(str(name), value, identity=identity)
    return active, inactive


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
    parents: dict[str, list[str]] = {}
    for edge in edges:
        child, parent = edge.get("to_node_id"), edge.get("from_node_id")
        if isinstance(child, str):
            parents.setdefault(child, []).append(parent if isinstance(parent, str) else "")

    def upstream_group(start: str) -> str | None:
        # A different branch must never determine this split's disclosure policy.
        pending = [start]
        seen: set[str] = set()
        groups = set()
        while pending:
            key = pending.pop()
            if key in seen:
                continue
            seen.add(key)
            if key not in by_id:
                return None
            params = recorded.get(key)
            if not isinstance(params, dict):
                params = by_id[key].get("parameters")
            column = params.get("group_column") if isinstance(params, dict) else None
            if isinstance(column, str) and column.strip():
                groups.add(column)
            elif not parents.get(key):
                return None
            else:
                pending.extend(parents[key])
        return next(iter(groups)) if len(groups) == 1 else None

    steps = []
    for node_id in _ordered(nodes, edges):
        node = by_id[node_id]
        values = recorded.get(node_id)
        source = "effective"
        if not isinstance(values, dict):
            values = node.get("parameters") if isinstance(node.get("parameters"), dict) else {}
            source = "saved"
        label = node.get("label")
        node_type = node.get("node_type") if isinstance(node.get("node_type"), str) else None
        group = upstream_group(node_id) if "held_out_groups" in values else None
        settings, inactive = _split_inactive(node_type, values, group)
        steps.append(
            Step(
                node_id=node_id,
                node_type=node_type,
                label=label[:MAX_TEXT_CHARS] if isinstance(label, str) and label else None,
                inputs=[
                    edge["from_node_id"]
                    for edge in edges
                    if edge.get("to_node_id") == node_id and edge.get("from_node_id") in by_id
                ],
                settings=settings,
                inactive_settings=inactive,
                settings_source=source,
            ).model_dump(mode="json")
        )
    if any(step["inactive_settings"] for step in steps):
        limitations.append(
            "inactive_settings are recorded values the step did not use because another of its settings "
            "turned them off. A value chosen while the run executed, such as an automatically selected "
            "number of latent variables, is not a setting: get_diagnostics reports it (model.components)."
        )
    _fit(steps, limitations)
    return steps


_ABSENT = {"absent": True}


def setting_differences(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Settings that differ between two runs' steps, matched by step id.

    A step present in only one run is one difference with ``setting`` null.
    Inactive settings are compared too: they did not affect the run, but a
    reader should not have to guess whether they changed.
    """
    before = {step["node_id"]: step for step in left}
    after = {step["node_id"]: step for step in right}
    differences = []
    for node_id in [*before, *(node for node in after if node not in before)]:
        a, b = before.get(node_id), after.get(node_id)
        if a is None or b is None:
            differences.append(
                SettingDifference(
                    node_id=node_id,
                    setting=None,
                    left=a["node_type"] if a else _ABSENT,
                    right=b["node_type"] if b else _ABSENT,
                ).model_dump(mode="json")
            )
            continue
        if a.get("node_type") != b.get("node_type"):
            differences.append(
                SettingDifference(
                    node_id=node_id, setting="node_type", left=a.get("node_type"), right=b.get("node_type")
                ).model_dump(mode="json")
            )

        def values(step):
            merged = {name: value["value"] for name, value in (step.get("inactive_settings") or {}).items()}
            merged.update(step["settings"])
            return merged

        x_values, y_values = values(a), values(b)
        for name in sorted(set(x_values) | set(y_values)):
            x, y = x_values.get(name, _ABSENT), y_values.get(name, _ABSENT)
            if x != y:
                differences.append(
                    SettingDifference(node_id=node_id, setting=name, left=x, right=y).model_dump(mode="json")
                )
    return differences


def _has_omission(value: Any) -> bool:
    if isinstance(value, list):
        return any(_has_omission(item) for item in value)
    if isinstance(value, dict):
        return "omitted" in value or any(_has_omission(item) for item in value.values())
    return False


def compare_recorded_settings(left: dict, right: dict) -> tuple[list[dict] | None, str | None]:
    """Compare only disclosed values. Matching omission markers cannot prove equality."""
    for run in (left, right):
        steps = run["steps"]
        if (
            not steps
            or any(not step.get("node_type") for step in steps)
            or len({step["node_id"] for step in steps}) != len(steps)
        ):
            return None, "Settings comparison is incomplete because a saved step definition is missing or ambiguous."
    changes = setting_differences(left["steps"], right["steps"])
    steps = left["steps"] + right["steps"]
    if any(_has_omission(step) or step.get("settings_source") == "saved" for step in steps):
        visible = [row for row in changes if not _has_omission(row)]
        return visible or None, (
            "Settings comparison is incomplete. Only visible differences are listed. "
            "Some values were omitted or taken from the saved workflow."
        )
    return changes, None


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
    if row["workflow_id"] is None:
        limitations.append(
            "This run is not linked to a current worksheet, for example because the worksheet was deleted. "
            "What changed in the design since this run cannot be determined."
        )
    effective = row["params_snapshot"] if isinstance(row["params_snapshot"], dict) else {}
    definition = None
    partitions: list[dict] = []
    try:
        evidence = RunEvidence.model_validate(row["evidence_completeness"] or {})
        with retained_read_budget(MAX_FILE_READ_BYTES):
            definition = RetainedDefinitionRead().read(
                row["user_id"], evidence.outputs.get("__workflow__", {}).get("definition")
            )
            from spectra_sherpa.app.services.inspection_partitions import run_partitions

            partitions = run_partitions(row["user_id"], evidence, list((definition or {}).get("nodes", [])))
    except (ValueError, OSError, TypeError):
        definition = None if definition is None else definition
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
    from spectra_sherpa.app.services.inspection_lineage import selection_identity

    return RunSettings(
        selection_identity=selection_identity(run_id, row["params_snapshot"], row["evidence_completeness"]),
        run_id=run_id,
        workflow_id=row["workflow_id"],
        steps=steps,
        partitions=partitions,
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
                "recorded settings. For a file load, target_authority.source_digest identifies the file. "
                "For a collection it identifies the scientific collection or its manifest. Locations are omitted."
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
