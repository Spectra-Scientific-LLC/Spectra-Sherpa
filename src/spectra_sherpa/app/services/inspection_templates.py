"""Bounded discovery of ready workflow templates."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.lib.data_roles import normalize_modalities
from spectra_sherpa.app.lib.template_runtime import template_runtime_readiness
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.schemas.template_schema import TemplatePublication
from spectra_sherpa.app.services.dag.proposal_contract import content_digest
from spectra_sherpa.app.services.inspection_reproduction import ExpectedReproduction, expected_reproduction
from spectra_sherpa.app.services.template_availability import (
    active_templates,
    supports_cross_block_validation,
    template_visible,
)
from spectra_sherpa.app.services.template_identity import scientific_template_projection

MAX_TEMPLATES = 256


class ListTemplateArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    offset: int = Field(default=0, ge=0, le=MAX_TEMPLATES)
    limit: int = Field(default=10, ge=1, le=20)


class GetTemplateArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9_-]+$")
    template_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class TemplateSummary(BaseModel):
    slug: str
    name: str
    category: str
    description: str
    data_modalities: list[str]
    runtime_readiness: dict[str, Any]
    required_bindings: list[str]
    template_digest: str
    supported_validation_goals: list[str]
    limitations: list[str]
    reproduction: ExpectedReproduction | None = None


class TemplatePage(BaseModel):
    items: list[TemplateSummary]
    next_offset: int | None


class TemplateDetail(BaseModel):
    catalog_publication: TemplatePublication | None = Field(
        default=None, description="Reference protocol and catalog results only. Use get_results for the actual run."
    )
    availability: Literal["available", "unavailable", "stale"]
    slug: str
    summary: TemplateSummary | None = None
    scientific_projection: dict[str, Any] | None = None


def _summary(template: WorkflowTemplate, projection: dict[str, Any]) -> TemplateSummary:
    payload = template.template_data
    roles = projection["definition"]["data_roles"]
    goals = ["unseen_specimens"]
    limitations = ["Template discovery does not assess dataset compatibility, fit quality, or operational fitness."]
    if supports_cross_block_validation(projection["definition"]["nodes"]):
        goals.append("known_specimen_cross_block")
        limitations.append("Known-specimen cross-block validation requires project data and explicit held-out groups.")
    return TemplateSummary(
        slug=template.slug,
        name=template.name,
        category=template.category,
        description=template.description,
        data_modalities=normalize_modalities(payload.get("data_modalities")),
        runtime_readiness=template_runtime_readiness(payload),
        required_bindings=sorted(name for name, role in roles.items() if role["required"]),
        template_digest=content_digest(projection),
        supported_validation_goals=goals,
        limitations=limitations,
        reproduction=expected_reproduction(template.slug),
    )


async def list_templates(session: AsyncSession, arguments: ListTemplateArguments) -> dict[str, Any]:
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    statement = active_templates().order_by(WorkflowTemplate.slug).limit(MAX_TEMPLATES + 1)
    rows = list(await session.scalars(statement))
    if len(rows) > MAX_TEMPLATES:
        raise InspectionRefused("catalog_limit")
    available = [row for row in rows if template_visible(row)]
    end = arguments.offset + arguments.limit
    return TemplatePage(
        items=[
            _summary(row, scientific_template_projection(row.slug, row.template_data))
            for row in available[arguments.offset : end]
        ],
        next_offset=end if end < len(available) else None,
    ).model_dump(mode="json")


async def get_template(session: AsyncSession, arguments: GetTemplateArguments) -> dict[str, Any]:
    row = await session.scalar(active_templates().where(WorkflowTemplate.slug == arguments.slug))
    if row is None or not template_visible(row):
        return TemplateDetail(availability="unavailable", slug=arguments.slug).model_dump(exclude_unset=True)
    projection = scientific_template_projection(row.slug, row.template_data)
    summary = _summary(row, projection)
    if arguments.template_digest is not None and arguments.template_digest != summary.template_digest:
        return TemplateDetail(availability="stale", slug=arguments.slug).model_dump(exclude_unset=True)
    return TemplateDetail(
        catalog_publication=projection["definition"].get("publication"),
        availability="available",
        slug=row.slug,
        summary=summary,
        scientific_projection=projection,
    ).model_dump(mode="json", exclude_unset=True)


def register_template_catalog(registry) -> None:
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    for name, description, arguments, result, reader in (
        (
            "list_templates",
            "List ready workflow templates and their input requirements.",
            ListTemplateArguments,
            TemplatePage,
            list_templates,
        ),
        (
            "get_template",
            "Read one ready template by slug, optionally checking its scientific content digest.",
            GetTemplateArguments,
            TemplateDetail,
            get_template,
        ),
    ):
        registry.register(
            ToolDefinition(
                name=name,
                description=description,
                category=ToolCategory.workflow,
                version="1.0",
                mutation="read",
                distribution="oss",
                requires_session=True,
                disclosure=["metadata"],
                mcp_name=name,
                parameters=arguments.model_json_schema(),
                output_schema=result.model_json_schema(),
            ),
            reader,
        )
