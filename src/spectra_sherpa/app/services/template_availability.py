"""Deployment-profile projection of canonical scientific analysis starters."""

from collections.abc import Awaitable, Callable
from typing import cast, get_args

from sqlalchemy import select

from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.schemas.template_schema import TemplateStatus
from spectra_sherpa.app.services.dag.node_base import node_registry


def template_status(template: WorkflowTemplate) -> TemplateStatus:
    payload = template.template_data
    value = payload.get("status") if isinstance(payload, dict) else None
    if value not in get_args(TemplateStatus):
        raise ValueError(f"Template {template.slug!r} has no declared supported status")
    return cast(TemplateStatus, value)


def active_templates():
    return select(WorkflowTemplate).where(WorkflowTemplate.is_active.is_(True))


def template_visible(template: WorkflowTemplate, *, include_wip: bool = False) -> bool:
    return template_admitted_in_profile(template) and (include_wip or template_status(template) == "ready")


def supports_cross_block_validation(nodes) -> bool:
    """Cross-block validation requires a grouped supervised classification starter."""
    return any(node.get("node_type") == "data.train_test_split" for node in nodes) and any(
        str(node.get("node_type", "")).startswith("classification.") for node in nodes
    )


def template_example_unavailable_reason(template: WorkflowTemplate) -> str | None:
    """Expose provider-dependent examples without advertising a closed import."""
    from spectra_sherpa.app.contracts.demo_policy import get_demo_policy
    from spectra_sherpa.app.contracts.project_access import uses_managed_project_access
    from spectra_sherpa.app.core.config import app_config

    if app_config.site_profile == "demo" and "reference_data_import" in get_demo_policy().disabled_capabilities:
        return "Example import is unavailable on the demo. Choose project data, then use Workflow on My Dataset."
    if not uses_managed_project_access():
        return None
    for node in (template.template_data or {}).get("nodes", []):
        binding = node.get("example_binding") if isinstance(node, dict) else None
        if isinstance(binding, dict) and binding.get("source") != "synthetic":
            return "Provider example import is unavailable in this deployment. Select an uploaded My Dataset instead."
    return None


def template_admitted_in_profile(template: WorkflowTemplate) -> bool:
    """A starter cannot advertise operations/settings this profile refuses.

    This is availability projection only. Source bindings, project custody and
    the complete effective graph are still authorized at execution.
    """
    from spectra_sherpa.app.contracts.project_access import uses_managed_project_access
    from spectra_sherpa.app.contracts.scientific_access import (
        QUALIFIED_SCIENTIFIC_NODES,
        QUALIFIED_SCIENTIFIC_TEMPLATES,
    )

    if not uses_managed_project_access():
        return True
    if template.slug not in QUALIFIED_SCIENTIFIC_TEMPLATES:
        return False
    payload = template.template_data
    if not isinstance(payload, dict) or not isinstance(payload.get("nodes"), list) or not payload["nodes"]:
        return False
    for node in payload["nodes"]:
        if not isinstance(node, dict) or node.get("node_type") not in QUALIFIED_SCIENTIFIC_NODES:
            return False
        parameters = node.get("parameters", {})
        if not isinstance(parameters, dict):
            return False
        # File identifiers are supplied by the user at launch, not the starter.
        if node["node_type"] in {"data.file_load", "data.collection_load"}:
            continue
        try:
            node_registry.get_metadata(node["node_type"]).canonicalize_managed_parameters(parameters)
        except (KeyError, TypeError, ValueError):
            return False
    return True


# The hosted deployment can substitute a governed development sheet after
# the shared template boundary has admitted and resolved its source bindings.
_template_launch = None


def set_template_launch_handler(handler: Callable[..., Awaitable] | None) -> None:
    global _template_launch
    _template_launch = handler


async def launch_host_template(**kwargs):
    if _template_launch is None:
        return None
    return await _template_launch(**kwargs)
