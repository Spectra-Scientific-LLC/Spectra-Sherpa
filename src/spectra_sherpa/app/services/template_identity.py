"""Versioned scientific identity for a canonical workflow template."""

from typing import Any

from spectra_sherpa.app.schemas.template_schema import TemplateData
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.app.services.dag.proposal_contract import content_digest

TEMPLATE_DIGEST_SCHEMA = "spectrasherpa-scientific-template/1"

_NODE_PRESENTATION = {"label", "position_x", "position_y"}


def scientific_template_projection(slug: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Project template construction inputs using the canonical template schema."""
    template = TemplateData.model_validate(payload)
    projection = template.model_dump(
        mode="json",
        exclude={
            "canvas_state": True,
            "nodes": {"__all__": _NODE_PRESENTATION},
            "data_roles": {"__all__": {"description"}},
            "canonical_project": {
                "managed_candidate": {
                    "name": True,
                    "description": True,
                    "canvas_state": True,
                    "nodes": {"__all__": _NODE_PRESENTATION},
                },
            },
        },
    )
    # Include the canonical default/constraint identity for nodes in both sheets.
    # Missing optional runtimes affect readiness. An absent operation is represented
    # explicitly so it cannot share identity with a different installed contract.
    nodes = list(template.nodes)
    if template.canonical_project is not None:
        nodes.extend(template.canonical_project.managed_candidate.nodes)
    contracts: dict[str, str | None] = {}
    for node_type in sorted({node.node_type for node in nodes}):
        try:
            metadata = node_registry.get_metadata(node_type)
        except KeyError:
            contracts[node_type] = None
            continue
        contract = metadata.resolved_execution_contract()
        contracts[node_type] = contract.digest if contract is not None else None
    return {
        "schema_version": TEMPLATE_DIGEST_SCHEMA,
        "slug": slug,
        "template_schema_version": payload.get("schema_version"),
        "data_modalities": payload.get("data_modalities"),
        "definition": projection,
        "operation_contracts": contracts,
    }


def template_digest(slug: str, payload: dict[str, Any]) -> str:
    return content_digest(scientific_template_projection(slug, payload))
