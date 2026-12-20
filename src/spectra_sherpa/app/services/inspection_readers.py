"""Project-bound projections of existing OSS facts; no interpretation or execution."""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from spectra_sherpa.app.contracts.runtime_status import external_services_available
from spectra_sherpa.app.core.config import app_config
from spectra_sherpa.app.core.security import check_egress_permission
from spectra_sherpa.app.models.data_egress import DataType, EgressDestination
from spectra_sherpa.app.models.user import User
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.schemas.timestamps import utc_timestamp
from spectra_sherpa.app.services.inspection_grants import InspectionIdentity

MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
MAX_WORKFLOW_NODES = 500
MAX_WORKFLOW_EDGES = 1000


class DatasetArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset_id: str = Field(min_length=1, max_length=128)


class WorkflowArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workflow_id: int = Field(gt=0)


def connection_is_consent() -> bool:
    """Whether this connection's own confirmation stands in for local mode's default-off egress switch.

    Creating an inspection connection requires the user to confirm that results
    may reach the client's chosen AI provider. In local mode that confirmation is
    the consent for the connection's reads, so a user does not also have to
    enable network egress globally. An explicit EGRESS_ENABLED setting, an
    unavailable runtime, and hosted deployments keep the global switch.
    """
    return app_config.mode == "local" and not os.getenv("EGRESS_ENABLED") and external_services_available()


async def authorize_policy(session: AsyncSession, identity: InspectionIdentity, data_types: list[str]) -> User:
    """Use the existing current egress authority; no policy cache.

    The user's AI-sharing permission and any per-data-type rule still apply;
    only local mode's default global switch is replaced by the connection's
    confirmation (see ``connection_is_consent``).
    """
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    user = await session.scalar(
        select(User)
        .where(User.id == identity.actor_id)
        .options(selectinload(User.egress_defaults))
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active:
        raise InspectionRefused("access_denied")
    # Remember requirements only, never the allow/deny decision. Nested readers
    # can require additional data types for a particular retained result.
    session.info.setdefault("inspection_data_types", set()).update(data_types)
    for data_type in data_types:
        if not await check_egress_permission(
            user,
            "allow_llm_context",
            data_type=data_type,
            destination=EgressDestination.LLM_CONTEXT,
            session=session,
            skip_global_check=connection_is_consent(),
            fail_closed_on_policy_error=True,
        ):
            raise InspectionRefused("privacy_denied")
    return user


async def authorize_reader(
    session: AsyncSession,
    identity: InspectionIdentity,
    operation: str,
    arguments: DatasetArguments | WorkflowArguments,
) -> User:
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not identity.project_summaries:
        raise InspectionRefused("project_summary_consent_required")
    data_types = [DataType.METADATA]
    if isinstance(arguments, WorkflowArguments) != (operation == "inspect_workflow"):
        raise InspectionRefused("object_unavailable")
    if isinstance(arguments, WorkflowArguments):
        data_types.append(DataType.WORKFLOWS)
    user = await authorize_policy(session, identity, data_types)
    if isinstance(arguments, DatasetArguments):
        from spectra_sherpa.app.services.dataset_registry import dataset_registry

        try:
            project_id = dataset_registry.project_for_owner(arguments.dataset_id, user_id=identity.actor_id)
        except (KeyError, PermissionError) as exc:
            raise InspectionRefused("object_unavailable") from exc
        if project_id != identity.project_id:
            raise InspectionRefused("object_unavailable")
    else:
        found = await session.scalar(
            select(Workflow.id).where(
                Workflow.id == arguments.workflow_id,
                Workflow.project_id == identity.project_id,
                Workflow.user_id == identity.actor_id,
            )
        )
        if found is None:
            raise InspectionRefused("object_unavailable")
    return user


async def read_project_facts(
    sessions: async_sessionmaker[AsyncSession],
    identity: InspectionIdentity,
    operation: str,
    arguments: DatasetArguments | WorkflowArguments,
) -> dict[str, Any]:
    async with sessions() as session:
        user = await authorize_reader(session, identity, operation, arguments)
        if isinstance(arguments, WorkflowArguments):
            from spectra_sherpa.app.services.tools.builtin.workflow import _bounded_workflow_summary

            # authorize_reader checked these two categories under the connection's
            # policy. The generic tool uses a different global egress policy.
            summary = await _bounded_workflow_summary(
                session,
                user,
                identity.project_id,
                arguments.workflow_id,
                MAX_WORKFLOW_NODES,
                MAX_WORKFLOW_EDGES,
                {DataType.METADATA: True, DataType.WORKFLOWS: True},
            )
            from spectra_sherpa.app.services.inspection_worksheets import last_saved

            saved = (await last_saved(session, [arguments.workflow_id])).get(arguments.workflow_id)
            # A saved design is not evidence that it ran. Say so in every response.
            return {
                **summary,
                "project_id": identity.project_id,
                "state": "current_saved_design",
                "last_saved_at": None if saved is None else utc_timestamp(saved),
                "scientific_results": "not_provided",
            }
    from spectra_sherpa.app.services.tools.builtin.datasets import describe_dataset

    return await asyncio.to_thread(
        describe_dataset,
        arguments.dataset_id,
        # Tier 1 adds the spectral axis range and units, the response and the
        # processing state, which a reader needs to describe the calibration.
        tier=1,
        user=SimpleNamespace(id=identity.actor_id),
        project_id=identity.project_id,
        max_snapshot_bytes=MAX_SNAPSHOT_BYTES,
    )
