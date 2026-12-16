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


MANAGED_QUALIFICATION_PENDING = (
    "Not yet qualified for managed projects on this site: its operations need a managed "
    "end-to-end journey first. It runs in the local Workbench."
)


def template_listed_status(template: WorkflowTemplate) -> TemplateStatus:
    """Catalog status on this profile.

    Every site lists the same starters. One this profile has not admitted is
    listed as pending qualification; detail, instantiate, compatibility and
    inspection still refuse it (template_visible / template_admitted_in_profile).
    """
    status = template_status(template)
    if status == "ready" and not template_admitted_in_profile(template):
        return "pending_qualification"
    return status


def template_listed(template: WorkflowTemplate, *, include_wip: bool = False) -> bool:
    return include_wip or template_listed_status(template) == "ready"


def supports_cross_block_validation(nodes) -> bool:
    """Cross-block validation requires a grouped supervised classification starter."""
    return any(node.get("node_type") == "data.train_test_split" for node in nodes) and any(
        str(node.get("node_type", "")).startswith("classification.") for node in nodes
    )


def template_example_references(template: WorkflowTemplate) -> list[tuple[str | None, str | None]]:
    """The (source, dataset) of every bundled example the starter declares."""
    references = []
    for node in (template.template_data or {}).get("nodes", []):
        binding = node.get("example_binding") if isinstance(node, dict) else None
        if isinstance(binding, dict):
            references.append((binding.get("source"), binding.get("dataset_name")))
    return references


def template_examples_are_server_local(template: WorkflowTemplate) -> bool:
    """True when every example is a server-local catalog reference.

    This is the same rule Data -> Example datasets applies on Demo and Pro:
    built-in prepared data, synthetic and scikit-learn references are issued by
    the server; provider sources (Eigenvector) remain a separate acquisition
    authority.
    """
    from spectra_sherpa.app.api.v1.routes.experiments import _is_demo_server_reference_dataset

    references = template_example_references(template)
    return all(_is_demo_server_reference_dataset(source, name) for source, name in references)


def admit_effective_example_references(references: list[tuple[str, str]]) -> None:
    """Apply the hosted import policy to the references a launch will really import.

    Called with every resolved reference (template defaults after request
    overrides) before any example binding is reused or created. Demo with
    reference_data_import disabled and managed (Pro) projects admit only
    server-local catalog references.
    """
    from fastapi import HTTPException

    from spectra_sherpa.app.api.deps import check_demo_capability
    from spectra_sherpa.app.api.v1.routes.experiments import _is_demo_server_reference_dataset
    from spectra_sherpa.app.contracts.project_access import uses_managed_project_access

    if all(_is_demo_server_reference_dataset(source, name) for source, name in references):
        return
    check_demo_capability("reference_data_import")
    if uses_managed_project_access():
        raise HTTPException(422, "Provider example import is unavailable. Select an uploaded My Dataset instead.")


def template_example_unavailable_reason(template: WorkflowTemplate) -> str | None:
    """Expose provider-dependent examples without advertising a closed import."""
    from spectra_sherpa.app.contracts.demo_policy import get_demo_policy
    from spectra_sherpa.app.contracts.project_access import uses_managed_project_access
    from spectra_sherpa.app.core.config import app_config

    demo_restricted = (
        app_config.site_profile == "demo" and "reference_data_import" in get_demo_policy().disabled_capabilities
    )
    if not (demo_restricted or uses_managed_project_access()):
        return None
    if template_examples_are_server_local(template):
        return None
    if demo_restricted:
        return "Example import is unavailable on the demo. Choose project data, then use Workflow on My Dataset."
    return "Provider example import is unavailable in this deployment. Select an uploaded My Dataset instead."


def template_admitted_in_profile(template: WorkflowTemplate) -> bool:
    """Whether this profile can open and launch the starter.

    A starter this profile refuses is listed only as pending qualification
    (template_listed_status) and is never opened, matched or launched.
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
