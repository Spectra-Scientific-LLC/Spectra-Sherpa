"""One construction of the read-tool catalog for every MCP surface.

The local OSS MCP, the hosted public MCP and the commercial MCP all project the
same canonical read operations. A surface may only replace an output schema or
the idempotency hint for named tools; names, descriptions and input schemas
always come from the shared catalog.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import cache
from typing import Any

from spectra_sherpa.mcp.registry import MCPRegistry, render_mcp_tool

NODE_PAGE_OUTPUT_DESCRIPTION = "Next page offset, or null."


def build_inspection_registry(*, paired: bool = False) -> MCPRegistry:
    """Create a canonical registry that a hosted application can extend."""
    from spectra_sherpa.app.services.inspection_bridge import ARGUMENT_MODELS
    from spectra_sherpa.app.services.inspection_comparison import register_comparison_catalog
    from spectra_sherpa.app.services.inspection_model_comparison import register_model_comparison_catalog
    from spectra_sherpa.app.services.inspection_models import register_model_catalog
    from spectra_sherpa.app.services.inspection_nodes import register_node_description_catalog
    from spectra_sherpa.app.services.inspection_science import register_scientific_catalog
    from spectra_sherpa.app.services.inspection_settings import register_settings_catalog
    from spectra_sherpa.app.services.inspection_template_validation import register_template_validation_catalog
    from spectra_sherpa.app.services.inspection_templates import register_template_catalog
    from spectra_sherpa.app.services.inspection_workbook import register_workbook_catalog
    from spectra_sherpa.app.services.tools import builtin  # noqa: F401
    from spectra_sherpa.app.services.tools.builtin.runs import inspection_run_catalog
    from spectra_sherpa.app.services.tools.registry import tool_registry

    definitions = inspection_run_catalog()
    register_workbook_catalog(definitions)
    register_model_catalog(definitions)
    register_model_comparison_catalog(definitions)
    register_scientific_catalog(definitions)
    register_settings_catalog(definitions)
    register_comparison_catalog(definitions)
    register_node_description_catalog(definitions)
    register_template_catalog(definitions)
    register_template_validation_catalog(definitions)
    registry = MCPRegistry()
    for name, arguments in ARGUMENT_MODELS.items():
        entry = definitions.get(name) or tool_registry.get(name)
        if entry is None:
            raise ValueError("Unregistered inspection interface")
        definition, handler = entry
        # The bridge validates calls without rendering MCP tools. Enforce the
        # same boundary here, before any transport can consume this registry.
        if definition.name != name or definition.mutation != "read" or definition.distribution != "oss":
            raise ValueError("Unreviewed MCP read contract")
        if paired:
            from pydantic import create_model

            from spectra_sherpa.app.services.inspection_navigation import RecordId
            from spectra_sherpa.app.services.inspection_projects import METHODS

            if name not in METHODS:
                arguments = create_model(f"Routed{arguments.__name__}", __base__=arguments, project_id=(RecordId, ...))
        registry.register_operation(definition, arguments, handler)
    if paired:
        from spectra_sherpa.app.services.inspection_projects import register_project_catalog

        register_project_catalog(registry)
    from spectra_sherpa.mcp.guidance import register_guidance

    register_guidance(registry)
    return registry


@cache
def paired_registry() -> MCPRegistry:
    """Only the managed local adapter admits discovery and explicit project selection."""
    return build_inspection_registry(paired=True)


@cache
def inspection_registry() -> MCPRegistry:
    """The closed built-in inspection registry for readers and stdio."""
    return build_inspection_registry()


def read_catalog(
    names: Iterable[str] | None = None,
    *,
    output_schema: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    idempotent: Callable[[str], bool] | None = None,
    registry: MCPRegistry | None = None,
) -> list[tuple[dict[str, Any], Any]]:
    """Return ``(catalog_entry, mcp.types.Tool)`` pairs for admitted read operations."""
    from spectra_sherpa.app.services.tools.catalog import project_tool_catalog

    registry = inspection_registry() if registry is None else registry
    available = registry.operation_names()
    selected = sorted(available if names is None else names)
    if not set(selected) <= available:
        raise ValueError("Unregistered inspection interface")
    catalog = []
    for entry in project_tool_catalog(registry, selected):
        if entry["mutation"] != "read" or entry["distribution"] != "oss":
            raise ValueError("Unreviewed MCP read contract")
        schema = entry["output_schema"]
        if entry["tool_id"] == "list_node_types":
            schema = {
                "type": "object",
                "properties": {
                    "items": schema,
                    "next_offset": {"type": ["integer", "null"], "description": NODE_PAGE_OUTPUT_DESCRIPTION},
                },
                "required": ["items", "next_offset"],
                "additionalProperties": False,
            }
        if output_schema is not None:
            schema = output_schema(entry["tool_id"], schema)
        catalog.append(
            (
                entry,
                render_mcp_tool(
                    entry, output_schema=schema, idempotent=True if idempotent is None else idempotent(entry["tool_id"])
                ),
            )
        )
    return catalog
