"""Local pairing discovery. A project reference never confers access."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from spectra_sherpa.app.core.mode_policy import is_local
from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.inspection_grant import InspectionGrant, InspectionPairing, InspectionProjectLink
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.services.inspection_grants import (
    InspectionAccessDenied,
    authenticate_inspection_client,
    inspection_token_digest,
)
from spectra_sherpa.app.services.inspection_navigation import PAGE_SIZE, NavigationPage, ProjectSummary
from spectra_sherpa.app.services.inspection_readers import authorize_policy

# Only public method descriptions can run without a project selector.
METHODS = frozenset({"list_node_types", "describe_node_type", "list_templates", "get_template"})


class ProjectArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    offset: int = Field(default=0, ge=0, le=2**31 - 1)
    limit: int = Field(default=10, ge=1, le=PAGE_SIZE)


def _grants(token, client_id):
    if not is_local() or len(client_id) != 36:
        raise InspectionAccessDenied("Inspection access denied")
    return (
        select(Project.id, Project.name)
        .join(InspectionProjectLink, InspectionProjectLink.project_id == Project.id)
        .join(InspectionPairing, InspectionPairing.id == InspectionProjectLink.pairing_id)
        .join(InspectionGrant, InspectionGrant.id == InspectionProjectLink.grant_id)
        .where(
            InspectionPairing.id == client_id,
            InspectionPairing.token_digest == inspection_token_digest(token),
            InspectionPairing.revoked_at.is_(None),
            InspectionGrant.user_id == InspectionPairing.user_id,
            InspectionGrant.project_id == Project.id,
            InspectionGrant.revoked_at.is_(None),
            InspectionGrant.expires_at > datetime.now(timezone.utc),
            Project.user_id == InspectionPairing.user_id,
            Project.deleted_at.is_(None),
        )
        .order_by(Project.id)
    )


async def _admit(session, token, client_id, project_id):
    identity = await authenticate_inspection_client(session, token, client_id=client_id, project_id=project_id)
    if "metadata" not in identity.disclosures:
        raise InspectionAccessDenied("Inspection access denied")
    return identity


async def _page(session, token, client_id, args):
    # Filter before pagination so methods-only grants cannot affect continuation.
    query = _grants(token, client_id).where(InspectionGrant.project_summaries.is_(True))
    rows = (await session.execute(query.offset(args.offset).limit(args.limit + 1))).all()
    items, identities = [], []
    for row in rows:
        identity = await _admit(session, token, client_id, row.id)
        if not identity.project_summaries:
            raise InspectionAccessDenied("Inspection access denied")
        if not identities:
            # Egress policy is per actor. Every row belongs to the same pairing.
            await authorize_policy(session, identity, [DataType.METADATA])
        identities.append(identity)
        items.append(ProjectSummary(project_id=row.id, name=row.name))
    page = NavigationPage[ProjectSummary](
        schema_version="sherpa-navigation/1",
        items=items[: args.limit],
        next_offset=args.offset + args.limit if len(items) > args.limit else None,
    )
    return page.model_dump(mode="json"), identities


async def paired_call(bridge, sessions, *, token, client_id, operation, arguments, previous_schema=False):
    """No selection state. Resolve a live credential for catalog access only."""
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if operation not in METHODS and operation != "list_projects":
        from spectra_sherpa.app.services.inspection_bridge import ARGUMENT_MODELS, LOCAL_ANALYSIS

        model = ARGUMENT_MODELS.get(operation) or LOCAL_ANALYSIS.get(operation)

        project_id = arguments.get("project_id")
        if type(project_id) is not int or not 1 <= project_id < 2**53 or model is None:
            raise InspectionRefused("invalid_arguments")
        # Some readers (template validation) already require project_id in their own contract.
        if "project_id" not in model.model_fields:
            arguments = {k: v for k, v in arguments.items() if k != "project_id"}
        return await bridge.call(
            sessions,
            token=token,
            client_id=client_id,
            project_id=project_id,
            operation=operation,
            arguments=arguments,
            routed=True,
            previous_schema=previous_schema,
        )

    async with sessions() as session:
        anchor = await session.scalar(_grants(token, client_id).limit(1))
        if anchor is None:
            raise InspectionAccessDenied("Inspection access denied")
        identity = await _admit(session, token, client_id, anchor)
    if operation in METHODS:
        return await bridge.call(
            sessions,
            token=token,
            client_id=client_id,
            project_id=anchor,
            operation=operation,
            arguments=arguments,
            previous_schema=previous_schema,
        )
    try:
        return await _discover(bridge, sessions, token, client_id, arguments, anchor, identity)
    except (InspectionRefused, InspectionAccessDenied) as exc:
        outcome = exc.code if isinstance(exc, InspectionRefused) else "access_denied"
        async with sessions.begin() as session:
            bridge.record(session, identity, "list_projects", outcome)
        exc.recorded = True
        raise


async def _discover(bridge, sessions, token, client_id, arguments, anchor, identity):
    from spectra_sherpa.app.services.inspection_bridge import MAX_RESPONSE_BYTES, InspectionRefused

    try:
        args = ProjectArguments.model_validate(arguments)
    except ValidationError as exc:
        raise InspectionRefused("invalid_arguments") from exc
    async with bridge.discovery_slot():
        async with sessions() as session:
            result, owners = await _page(session, token, client_id, args)
        size = len(json.dumps(result, ensure_ascii=False).encode())
        if size > MAX_RESPONSE_BYTES:
            raise InspectionRefused("response_limit")
        # Serialize the final bounded page check with local grant changes.
        # A changed page rolls back all provisional success rows together.
        async with sessions.begin() as session:
            for owner in owners[: args.limit] or [identity]:
                bridge.record(session, owner, "list_projects", "success", size)
            await session.flush()
            if not owners and await _admit(session, token, client_id, anchor) != identity:
                raise InspectionAccessDenied("Inspection access denied")
            if (result, owners) != await _page(session, token, client_id, args):
                raise InspectionAccessDenied("Inspection access denied")
        return result


def register_project_catalog(registry):
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    registry.register_operation(
        ToolDefinition(
            name="list_projects",
            mcp_name="list_projects",
            description=(
                "List granted projects by ID. Use project_id for every project read. "
                "Names may repeat. Ask which project is intended when ambiguous."
            ),
            category=ToolCategory.workflow,
            requires_user=True,
            requires_session=True,
            version="1.0",
            mutation="read",
            distribution="oss",
            disclosure=["metadata"],
            parameters=ProjectArguments.model_json_schema(),
            output_schema=NavigationPage[ProjectSummary].model_json_schema(),
        ),
        ProjectArguments,
        paired_call,
    )
