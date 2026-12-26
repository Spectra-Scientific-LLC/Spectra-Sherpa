"""Bounded local inspection admission, with no arbitrary registry dispatch."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spectra_sherpa.app.models.inspection_grant import InspectionCall
from spectra_sherpa.app.services.inspection_comparison import (
    ComparisonArguments,
    authorize_comparison,
    read_comparison,
)
from spectra_sherpa.app.services.inspection_grants import (
    InspectionAccessDenied,
    InspectionIdentity,
    authenticate_inspection_client,
)
from spectra_sherpa.app.services.inspection_nodes import NodeDescriptionArguments, read_node_description
from spectra_sherpa.app.services.inspection_readers import (
    DatasetArguments,
    WorkflowArguments,
    authorize_policy,
    authorize_reader,
    read_project_facts,
)
from spectra_sherpa.app.services.inspection_run_models import authorize_run_detail, read_run_detail
from spectra_sherpa.app.services.inspection_runs import authorize_run_reader, read_run_facts
from spectra_sherpa.app.services.inspection_science import (
    DiagnosticArguments,
    ResultArguments,
    ScientificArguments,
    authorize_scientific_reader,
    read_scientific_facts,
)
from spectra_sherpa.app.services.inspection_settings import (
    RunSettingsArguments,
    authorize_run_settings,
    read_run_settings,
)
from spectra_sherpa.app.services.inspection_sources import (
    LOCAL_ANALYSIS,
    DatasetListArguments,
    PortfolioArguments,
    PortfolioListArguments,
    SavedDatasetArguments,
    authorize_sources,
    read_sources,
)
from spectra_sherpa.app.services.inspection_template_validation import (
    ValidateTemplateArguments,
    authorize_template_validation,
    validate_template_request,
)
from spectra_sherpa.app.services.inspection_templates import (
    GetTemplateArguments,
    ListTemplateArguments,
    get_template,
    list_templates,
)
from spectra_sherpa.app.services.inspection_worksheets import (
    WorksheetListArguments,
    authorize_worksheets,
    read_worksheets,
)
from spectra_sherpa.app.services.tools.builtin.runs import RunDetailArguments, RunListArguments
from spectra_sherpa.mcp.response_contract import legacy_response, previous_response

MAX_RESPONSE_BYTES = 64 * 1024
MAX_CATALOG_NODES = 4096


class NodeListArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    category: str | None = Field(default=None, max_length=64)
    offset: int = Field(default=0, ge=0, le=MAX_CATALOG_NODES)
    limit: int = Field(default=200, ge=1, le=200)


ARGUMENT_MODELS = {
    "list_node_types": NodeListArguments,
    "describe_node_type": NodeDescriptionArguments,
    "list_templates": ListTemplateArguments,
    "get_template": GetTemplateArguments,
    "validate_template_request": ValidateTemplateArguments,
    "list_datasets": DatasetListArguments,
    "describe_dataset": SavedDatasetArguments,
    "list_portfolios": PortfolioListArguments,
    "get_portfolio": PortfolioArguments,
    "list_workflows": WorksheetListArguments,
    "inspect_workflow": WorkflowArguments,
    "list_runs": RunListArguments,
    "get_run": RunDetailArguments,
    "get_run_settings": RunSettingsArguments,
    "get_results": ResultArguments,
    "get_diagnostics": DiagnosticArguments,
    "compare_runs": ComparisonArguments,
}
OPERATIONS = frozenset(ARGUMENT_MODELS)
LOCAL_OPERATIONS = OPERATIONS | frozenset(LOCAL_ANALYSIS)


class InspectionRefused(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _node_page(arguments: NodeListArguments) -> dict[str, Any]:
    from spectra_sherpa.app.services.dag.node_base import node_registry
    from spectra_sherpa.app.services.tools.builtin.spectral import list_node_types

    if len(node_registry.list_catalog_nodes()) > MAX_CATALOG_NODES:
        raise InspectionRefused("catalog_limit")
    rows = list_node_types(category=arguments.category)
    end = arguments.offset + arguments.limit
    return {"items": rows[arguments.offset : end], "next_offset": end if end < len(rows) else None}


def _session_handle(parsed) -> bool:
    """A string dataset_id is a Workbench session handle with the earlier summary contract."""
    if not isinstance(parsed, SavedDatasetArguments) or not isinstance(parsed.dataset_id, str):
        return False
    if parsed.file_id is not None or parsed.asset_id is not None or parsed.offset:
        raise InspectionRefused("invalid_arguments")
    if not 1 <= len(parsed.dataset_id) <= 128:
        raise InspectionRefused("invalid_arguments")
    return True


async def read_inspection(sessions, identity, operation, parsed):
    if isinstance(parsed, NodeListArguments):
        return await asyncio.to_thread(_node_page, parsed)
    if isinstance(parsed, NodeDescriptionArguments):
        return await asyncio.to_thread(read_node_description, parsed.node_type)
    if isinstance(parsed, ListTemplateArguments):
        async with sessions() as session:
            return await list_templates(session, parsed)
    if isinstance(parsed, ValidateTemplateArguments):
        return await validate_template_request(sessions, identity, parsed)
    if isinstance(parsed, GetTemplateArguments):
        async with sessions() as session:
            return await get_template(session, parsed)
    if isinstance(parsed, ComparisonArguments):
        return await read_comparison(sessions, identity, parsed)
    if isinstance(parsed, ScientificArguments):
        return await read_scientific_facts(sessions, identity, parsed)
    if isinstance(parsed, RunSettingsArguments):
        return await read_run_settings(sessions, identity, parsed)
    if isinstance(parsed, RunDetailArguments):
        return await read_run_detail(sessions, identity, parsed)
    if isinstance(parsed, RunListArguments):
        return await read_run_facts(sessions, identity, parsed)
    if isinstance(parsed, WorksheetListArguments):
        return await read_worksheets(sessions, identity, parsed)
    if _session_handle(parsed):
        return await read_project_facts(sessions, identity, operation, DatasetArguments(dataset_id=parsed.dataset_id))
    if isinstance(parsed, (DatasetListArguments, SavedDatasetArguments, PortfolioListArguments, PortfolioArguments)):
        return await read_sources(sessions, identity, operation, parsed)
    return await read_project_facts(sessions, identity, operation, parsed)


async def authorize_inspection_result(session, identity, operation, parsed, result):
    """Recheck canonical disclosure policy on freshly admitted reader authority."""
    if isinstance(parsed, ComparisonArguments):
        await authorize_comparison(session, identity, parsed, result)
    elif isinstance(parsed, ScientificArguments):
        await authorize_scientific_reader(session, identity, parsed, result)
    elif isinstance(parsed, RunSettingsArguments):
        await authorize_run_settings(session, identity, parsed)
    elif isinstance(parsed, RunDetailArguments):
        await authorize_run_detail(session, identity, parsed, result)
    elif isinstance(parsed, RunListArguments):
        await authorize_run_reader(session, identity, parsed, result)
    elif isinstance(parsed, WorksheetListArguments):
        await authorize_worksheets(session, identity, parsed, result)
    elif _session_handle(parsed):
        await authorize_reader(session, identity, operation, DatasetArguments(dataset_id=parsed.dataset_id))
    elif isinstance(parsed, (DatasetListArguments, SavedDatasetArguments, PortfolioListArguments, PortfolioArguments)):
        await authorize_sources(session, identity, operation, parsed, result)
    elif isinstance(parsed, ValidateTemplateArguments):
        await authorize_template_validation(session, identity, parsed)
    elif not isinstance(
        parsed, (NodeListArguments, NodeDescriptionArguments, ListTemplateArguments, GetTemplateArguments)
    ):
        await authorize_reader(session, identity, operation, parsed)


class InspectionBridge:
    """Per-process capacity; construct once per Workbench application instance."""

    def __init__(self, *, concurrency: int = 4, timeout_seconds: float = 5):
        if concurrency < 1 or timeout_seconds <= 0:
            raise ValueError("Invalid inspection limits")
        self._slots = asyncio.Semaphore(concurrency)
        self._timeout = timeout_seconds

    @asynccontextmanager
    async def discovery_slot(self):
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=self._timeout)
        except TimeoutError as exc:
            raise InspectionRefused("busy") from exc
        try:
            async with asyncio.timeout(self._timeout):
                yield
        finally:
            self._slots.release()

    async def call(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        token: str,
        client_id: str,
        project_id: int,
        operation: str,
        arguments: dict[str, Any],
        routed: bool = False,
        legacy_schema: bool = False,
        previous_schema: bool = False,
    ) -> dict[str, Any]:
        async with sessions() as session:
            identity = await authenticate_inspection_client(
                session, token, client_id=client_id, project_id=project_id, routed=routed
            )
        logged_operation = operation if operation in LOCAL_OPERATIONS else "unsupported"
        try:
            if operation not in LOCAL_OPERATIONS:
                raise InspectionRefused("unsupported_operation")
            if "metadata" not in identity.disclosures:
                raise InspectionRefused("disclosure_denied")
            try:
                from spectra_sherpa.mcp.catalog import inspection_registry

                parsed = inspection_registry().validate_arguments(operation, arguments)
            except ValidationError as exc:
                raise InspectionRefused("invalid_arguments") from exc
            try:
                await asyncio.wait_for(self._slots.acquire(), timeout=self._timeout)
            except TimeoutError as exc:
                raise InspectionRefused("busy") from exc
            try:
                # Cancellation cannot kill a Python worker thread. Keep its capacity
                # reserved until it actually exits, even after caller timeout/cancel.
                from spectra_sherpa.app.services import inspection_disclosure

                disclosure = inspection_disclosure.for_identity(identity)
                if not disclosure.policy.legacy and identity.project_summaries:
                    from spectra_sherpa.app.services.inspection_sources import project_grouping

                    async with sessions() as session:
                        disclosure.grouping.update(
                            await project_grouping(session, identity.project_id, identity.actor_id)
                        )
                # The task copies this context, so every reader of this call sees the same disclosure.
                bound = inspection_disclosure.bind(disclosure)
                try:
                    task = asyncio.create_task(read_inspection(sessions, identity, operation, parsed))
                finally:
                    inspection_disclosure.unbind(bound)

                def finished(worker: asyncio.Task) -> None:
                    self._slots.release()
                    if not worker.cancelled():
                        worker.exception()

                task.add_done_callback(finished)
            except BaseException:
                self._slots.release()
                raise
            try:
                result = await asyncio.wait_for(asyncio.shield(task), timeout=self._timeout)
            except TimeoutError as exc:
                raise InspectionRefused("timeout") from exc
            except InspectionRefused:
                raise
            except Exception as exc:
                raise InspectionRefused("inspection_failed") from exc
            try:
                wire = result
                if legacy_schema:
                    wire = legacy_response(operation, result)
                elif previous_schema:
                    wire = previous_response(operation, result)
                response = disclosure.release(wire)
                encoded = json.dumps(response, allow_nan=False, ensure_ascii=False).encode()
            except (KeyError, AttributeError, TypeError, ValueError, UnicodeError) as exc:
                raise InspectionRefused("invalid_response") from exc
            if len(encoded) > MAX_RESPONSE_BYTES:
                raise InspectionRefused("response_limit")
            # Fresh transaction: a concurrent revoke or lost project access
            # during inspection must prevent disclosure of the computed page.
            async with sessions() as session:
                current = await authenticate_inspection_client(
                    session, token, client_id=client_id, project_id=project_id, routed=routed
                )
                if "metadata" not in current.disclosures:
                    raise InspectionRefused("disclosure_denied")
                # Revocation followed by re-grant must not release an earlier read.
                if current.client_id != identity.client_id or current.actor_id != identity.actor_id:
                    raise InspectionAccessDenied("Inspection access denied")
                # Rereads must project the same values as the read they confirm.
                bound = inspection_disclosure.bind(disclosure)
                try:
                    await authorize_inspection_result(session, current, operation, parsed, result)
                finally:
                    inspection_disclosure.unbind(bound)
                data_types = sorted(session.info.get("inspection_data_types", ()))
            # Reopening saved artifacts and checking comparison operands can outlive
            # the grant. Use a fresh transaction after that work. Flushing the audit
            # first serializes this short decision with SQLite grant writes. A denial
            # rolls it back and the handler below records only the original identity.
            async with sessions.begin() as session:
                self.record(session, current, logged_operation, "success", len(encoded))
                await session.flush()
                final = await authenticate_inspection_client(
                    session, token, client_id=client_id, project_id=project_id, routed=routed
                )
                if final != identity:
                    raise InspectionAccessDenied("Inspection access denied")
                if data_types:
                    await authorize_policy(session, final, data_types)
            return response
        except (InspectionRefused, InspectionAccessDenied) as exc:
            code = exc.code if isinstance(exc, InspectionRefused) else "access_denied"
            async with sessions() as session:
                self.record(session, identity, logged_operation, code)
                await session.commit()
            exc.recorded = True
            raise

    @staticmethod
    async def record_denied(sessions, *, token: str, client_id: str, project_id: Any, operation: str) -> None:
        """Keep a refused request in the owner's log when its credential is one that Sherpa issued.

        The caller still learns nothing beyond the refusal. An unknown credential leaves no row.
        """
        from spectra_sherpa.app.services.inspection_grants import known_inspection_grant

        async with sessions() as session:
            grant, reason = await known_inspection_grant(session, token, client_id, project_id)
            if grant is None:
                return
            session.add(
                InspectionCall(
                    client_id=grant.id,
                    project_id=grant.project_id,
                    operation=operation if operation in LOCAL_OPERATIONS | {"list_projects"} else "unsupported",
                    outcome=reason,
                    response_bytes=0,
                    created_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

    @staticmethod
    def record(
        session: AsyncSession, identity: InspectionIdentity, operation: str, outcome: str, response_bytes: int = 0
    ) -> None:
        session.add(
            InspectionCall(
                client_id=identity.client_id,
                project_id=identity.project_id,
                operation=operation,
                outcome=outcome,
                response_bytes=response_bytes,
                created_at=datetime.now(timezone.utc),
            )
        )
