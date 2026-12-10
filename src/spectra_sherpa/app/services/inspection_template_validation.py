"""Non-persisting admission checks for canonical template requests."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from spectra_sherpa.app.api.v1.routes import workflow_templates as authority
from spectra_sherpa.app.contracts.scientific_access import require_scientific_access
from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.experiment_file import ExperimentFile
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.schemas.template_schema import TemplateData
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.app.services.inspection_readers import authorize_policy
from spectra_sherpa.app.services.inspection_reproduction import PREFLIGHT_ISSUES
from spectra_sherpa.app.services.inspection_templates import GetTemplateArguments
from spectra_sherpa.app.services.reproduction_evidence import TEMPLATE_ID, oland_claim, oland_graph_issue
from spectra_sherpa.app.services.template_availability import active_templates, template_visible
from spectra_sherpa.app.services.template_identity import template_digest
from spectra_sherpa.app.services.workflow_access import require_experiment_access

MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_SOURCE_FILES = 16


class ValidateTemplateArguments(GetTemplateArguments):
    template_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    project_id: int = Field(gt=0)
    data_bindings: dict[str, authority.DataBindingSpec] = Field(
        default_factory=dict,
        max_length=8,
        description="Use file_id for data-resolved preview. Collection selections receive partial coverage.",
    )
    validation_goal: Literal["unseen_specimens", "known_specimen_cross_block"] = "unseen_specimens"
    held_out_groups: list[str] = Field(default_factory=list, max_length=20)
    tunable: dict[str, dict[str, Any]] = Field(default_factory=dict, max_length=16)

    @model_validator(mode="after")
    def exact_sources(self):
        for binding in self.data_bindings.values():
            for part in (binding, binding.target_binding):
                if part is None:
                    continue
                if part.all_files or part.dataset_view_id is not None or len(part.file_ids or []) > MAX_SOURCE_FILES:
                    raise ValueError("Use explicitly selected files within the validation budget")
                if part.file_id is not None and any(
                    getattr(part, field) is not None
                    for field in (
                        "source_manifest_sha256",
                        "collection_definition_sha256",
                        "scientific_collection_sha256",
                    )
                ):
                    raise ValueError("Collection identities require an explicit collection binding")
            if binding.target_binding is not None and binding.target_binding.target_binding is not None:
                raise ValueError("A separate target may not itself carry a separate target")
        return self


Status = Literal["passed", "partial", "refused", "not_assessed"]


class ValidationIssue(BaseModel):
    code: str
    severity: Literal["error", "warning"] = "error"


class TemplateValidation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    definition_checks: Status = "not_assessed"
    data_admission: Status = "not_assessed"
    creation_admission: Status = "not_assessed"
    execution_precheck: list[str] = Field(
        default_factory=lambda: ["current_authorization", "exact_execution_snapshot", "execution_policy"]
    )
    issues: list[ValidationIssue] = Field(default_factory=list)
    not_assessed: list[str] = Field(default_factory=lambda: ["model_accuracy", "operational_fitness"])
    withheld: list[str] = Field(default_factory=list)


async def authorize_template_validation(session, identity, arguments):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if arguments.project_id != identity.project_id:
        raise InspectionRefused("access_denied")
    if arguments.data_bindings:
        if not identity.project_summaries or "statistics" not in identity.disclosures:
            raise InspectionRefused("disclosure_denied")
        await authorize_policy(session, identity, [DataType.METADATA, DataType.WORKFLOWS])


async def _admit_source_budget(session, identity, bindings):
    pairs = set()
    for binding in bindings.values():
        for part in (binding, binding.target_binding):
            if part is None:
                continue
            await require_experiment_access(session, part.experiment_id, identity.actor_id, identity.project_id)
            ids = part.file_ids if part.file_ids is not None else [part.file_id]
            pairs.update((part.experiment_id, file_id) for file_id in ids)
    if len(pairs) > MAX_SOURCE_FILES:
        return False
    total = 0
    for experiment_id, file_id in pairs:
        row = await session.scalar(
            select(ExperimentFile).where(ExperimentFile.experiment_id == experiment_id, ExperimentFile.id == file_id)
        )
        if row is None or row.file_size_bytes is None:
            return False
        path = authority.experiment_dir(experiment_id) / row.file_path
        size = (await asyncio.to_thread(path.stat)).st_size
        if size != row.file_size_bytes:
            return False
        total += size
        if total > MAX_SOURCE_BYTES:
            return False
    return True


def _prepare_definition(template, args):
    payload = template.template_data
    canonical_project, _ = authority._canonical_project_contract(payload, project_id=args.project_id)
    authority._validate_declared_node_types(
        template=template, template_data=payload, canonical_project=canonical_project
    )
    nodes = deepcopy(payload["nodes"])
    edges = deepcopy(payload["edges"])
    by_id = {node["node_id"]: node for node in nodes}
    declared = (payload.get("governed_procedure") or {}).get("tunable", {})
    for node_id, overrides in args.tunable.items():
        if node_id not in by_id or not overrides.keys() <= set(declared.get(node_id, [])):
            raise ValueError("Parameter is not configurable for this template")
        node = by_id[node_id]
        metadata = node_registry.get_metadata(node["node_type"])
        explicit = {**node.get("parameters", {}), **overrides}
        validated = metadata.canonicalize_parameters(explicit)
        # Binding supplies source-derived values such as target names. A
        # catalog default must not act as a conflicting explicit selection.
        node["parameters"] = {name: validated[name] for name in explicit}
    request = authority.InstantiateTemplateRequest(
        workflow_name=template.name,
        project_id=args.project_id,
        data_bindings=args.data_bindings,
        validation_goal=args.validation_goal,
        held_out_groups=args.held_out_groups,
    )
    authority._require_cross_block_starter(request, nodes)
    declared_graph = TemplateData.model_validate({**payload, "nodes": nodes, "edges": edges})
    errors: list[str] = []
    TemplateLoader._validate_graph(
        declared_graph.nodes, declared_graph.edges, filename=template.slug, graph_name="template", errors=errors
    )
    if errors:
        raise ValueError("Template graph is not closed")
    return request, nodes, edges


async def validate_template_request(sessions, identity, args: ValidateTemplateArguments):
    result = TemplateValidation()
    async with sessions() as session:
        await authorize_template_validation(session, identity, args)
        template = await session.scalar(active_templates().where(WorkflowTemplate.slug == args.slug))
        if template is None or not template_visible(template):
            result.definition_checks = "refused"
            result.issues.append(ValidationIssue(code="template_unavailable"))
            return result.model_dump()
        if args.template_digest != template_digest(template.slug, template.template_data):
            result.definition_checks = "refused"
            result.issues.append(ValidationIssue(code="template_stale"))
            return result.model_dump()
        try:
            request, nodes, edges = _prepare_definition(template, args)
        except (HTTPException, KeyError, TypeError, ValueError):
            result.definition_checks = "refused"
            result.issues.append(ValidationIssue(code="template_definition_refused"))
            return result.model_dump()
        if template.slug == TEMPLATE_ID and (
            issue := oland_graph_issue({"nodes": nodes, "edges": edges}, oland_claim())
        ):
            result.definition_checks = "refused"
            result.issues.append(ValidationIssue(code=issue))
            return result.model_dump()
        result.definition_checks = "partial"
        if not args.data_bindings:
            result.not_assessed.extend(["bound_graph_preflight", "data_admission", "creation_admission"])
            return result.model_dump()
        try:
            await require_scientific_access(session, identity.actor_id, identity.project_id, "read")
            if not await _admit_source_budget(session, identity, args.data_bindings):
                result.data_admission = "refused"
                result.issues.append(ValidationIssue(code="source_budget_or_identity_refused"))
                return result.model_dump()
            if any(
                part.file_ids is not None
                for binding in args.data_bindings.values()
                for part in (binding, binding.target_binding)
                if part is not None
            ):
                # The canonical collection loader also serves retained workflows.
                # Its unbounded-for-preview ingestion path cannot establish data
                # or creation admission in this read operation.
                result.data_admission = "partial"
                result.not_assessed.extend(["bound_graph_preflight", "collection_admission", "creation_admission"])
                result.issues.append(ValidationIssue(code="collection_preview_unavailable", severity="warning"))
                return result.model_dump()
            required = authority._required_template_bindings(template.template_data.get("data_roles", {}))
            await authority._prepare_template_bindings(
                session,
                identity.actor_id,
                template,
                request,
                nodes,
                edges,
                args.data_bindings,
                *required,
                bounded_preview=True,
            )
        except (HTTPException, OSError, ValueError) as exc:
            code = "template_binding_refused"
            if template.slug == TEMPLATE_ID and isinstance(exc, HTTPException) and isinstance(exc.detail, dict):
                candidate = exc.detail.get("code")
                if isinstance(candidate, str) and candidate in PREFLIGHT_ISSUES:
                    code = candidate
            result.data_admission = "refused"
            result.issues.append(ValidationIssue(code=code))
            return result.model_dump()

        result.definition_checks = "passed"
        result.data_admission = "passed"
        try:
            await require_scientific_access(session, identity.actor_id, identity.project_id, "write")
            authority._enforce_template_runtime_readiness(template)
        except HTTPException:
            result.creation_admission = "refused"
            result.issues.append(ValidationIssue(code="template_creation_refused"))
            return result.model_dump()
        if template.template_data.get("canonical_project") is not None or args.tunable:
            # Secondary-sheet persistence and the future write adapter repeat
            # their own checks. This read does not assert they would succeed.
            result.not_assessed.append("creation_admission")
            return result.model_dump()
        result.creation_admission = "passed"
        return result.model_dump()


def register_template_validation_catalog(registry):
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register(
        ToolDefinition(
            name="validate_template_request",
            description="Preflight an exact template with optional admitted file bindings, without saving or fitting.",
            category=ToolCategory.workflow,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata", "statistics"],
            requires_session=True,
            requires_user=True,
            mcp_name="validate_template_request",
            parameters=ValidateTemplateArguments.model_json_schema(),
            output_schema=TemplateValidation.model_json_schema(),
        ),
        validate_template_request,
    )
