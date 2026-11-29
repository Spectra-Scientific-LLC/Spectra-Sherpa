"""Read-only projection of the public node catalog."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class NodeDescriptionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    node_type: str = Field(min_length=1, max_length=128, description="Canonical node type, not a workflow node ID.")


class NodeDescription(BaseModel):
    model_config = ConfigDict(extra="forbid")

    availability: Literal["available", "unavailable"]
    node_type: str
    label: str | None = None
    category: str | None = None
    description: str | None = None
    parameters: list[dict[str, Any]] | None = None
    input_types: list[str] | None = None
    output_type: str | None = None
    input_ports: list[dict[str, Any]] | None = None
    output_ports: list[dict[str, Any]] | None = None
    lifecycle_kind: str | None = None
    help_reference: str | None = None


def read_node_description(node_type: str) -> dict[str, Any]:
    from spectra_sherpa.app.services.dag.node_base import node_registry
    from spectra_sherpa.app.services.tools.builtin.spectral import project_node_description

    unavailable = {"availability": "unavailable", "node_type": node_type}
    try:
        metadata = node_registry.get_catalog_metadata(node_type)
    except KeyError:
        return unavailable
    if metadata.distribution != "oss":
        return unavailable

    description = project_node_description(metadata, include_internal=False)
    contract = metadata.resolved_execution_contract()
    if contract is not None:
        description["lifecycle_kind"] = contract.payload["lifecycle_kind"]
        description["help_reference"] = contract.payload["help_reference"]
    return NodeDescription(availability="available", **description).model_dump(mode="json", exclude_unset=True)


def register_node_description_catalog(registry):
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register(
        ToolDefinition(
            name="describe_node_type",
            description="Describe one public node type and its declared ports, parameters, and lifecycle.",
            category=ToolCategory.spectral,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata"],
            mcp_name="describe_node_type",
            parameters=NodeDescriptionArguments.model_json_schema(),
            output_schema=NodeDescription.model_json_schema(),
        ),
        read_node_description,
    )
