"""MCP operation definitions independent of the transport and its authorization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jsonschema import Draft7Validator
from pydantic import BaseModel

from spectra_sherpa.app.services.tools.registry import ToolRegistry
from spectra_sherpa.app.services.tools.schemas import ToolDefinition, ToolHandler


@dataclass(frozen=True)
class MCPPromptDefinition:
    name: str
    title: str


class MCPRegistry(ToolRegistry):
    """Project and validate the same registered contract for every MCP transport."""

    def __init__(self) -> None:
        super().__init__()
        self._arguments: dict[str, type[BaseModel] | None] = {}
        self._prompts: dict[str, MCPPromptDefinition] = {}

    def register_operation(
        self,
        definition: ToolDefinition,
        arguments: type[BaseModel] | None,
        handler: ToolHandler,
    ) -> None:
        if definition.mcp_name != definition.name:
            raise ValueError("MCP operation and wire name must match")
        if arguments is not None:
            definition = definition.model_copy(update={"parameters": arguments.model_json_schema()})
        self.register(definition, handler)
        self._arguments[definition.name] = arguments

    def unregister(self, name: str) -> bool:
        removed = super().unregister(name)
        self._arguments.pop(name, None)
        return removed

    def operation_names(self) -> frozenset[str]:
        return frozenset(self._arguments)

    def validate_arguments(self, operation: str, arguments: dict[str, Any]) -> BaseModel | dict[str, Any]:
        model = self._arguments[operation]
        if model is not None:
            return model.model_validate(arguments)
        entry = self.get(operation)
        assert entry is not None
        Draft7Validator(entry[0].parameters).validate(arguments)
        return arguments

    def register_prompt(self, definition: MCPPromptDefinition) -> MCPPromptDefinition:
        registered = self._prompts.setdefault(definition.name, definition)
        if registered != definition:
            raise ValueError(f"MCP prompt {definition.name!r} changed its registered metadata")
        return registered


def render_mcp_tool(
    entry: dict[str, Any], *, output_schema: dict[str, Any] | None = None, idempotent: bool = True
) -> Any:
    """Serialize one classified operation for a transport's admitted catalog."""
    import mcp.types as types

    return types.Tool(
        name=entry["name"],
        description=entry["description"],
        inputSchema=entry["input_schema"],
        outputSchema=entry["output_schema"] if output_schema is None else output_schema,
        annotations=types.ToolAnnotations(
            readOnlyHint=entry["mutation"] == "read",
            destructiveHint=False,
            idempotentHint=idempotent,
            openWorldHint=False,
        ),
    )
