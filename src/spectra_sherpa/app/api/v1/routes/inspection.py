"""Local Workbench connection control and credential-only inspection bridge."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spectra_sherpa.app.api.deps import get_current_user, get_session, require_project
from spectra_sherpa.app.core.mode_policy import is_local, is_loopback
from spectra_sherpa.app.core.security import get_client_host
from spectra_sherpa.app.models.inspection_grant import (
    InspectionCall,
    InspectionGrant,
    InspectionPairing,
    InspectionProjectLink,
)
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.models.user import User
from spectra_sherpa.app.services.inspection_bridge import InspectionBridge, InspectionRefused
from spectra_sherpa.app.services.inspection_grants import (
    MAX_TTL_SECONDS,
    InspectionAccessDenied,
    disconnect_inspection_client,
    grant_inspection_project,
    issue_inspection_credential,
    pair_inspection_client,
    renew_inspection_credential,
    revoke_inspection_credential,
)
from spectra_sherpa.mcp.response_contract import CURRENT_SCHEMA, SCHEMA_HEADER

if TYPE_CHECKING:
    from spectra_sherpa.mcp.claude_desktop import LegacyClient, Owner, ResetPlan


class BoundedInspectionRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            body = bytearray()
            try:
                async with asyncio.timeout(5):
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > 8192:
                            raise HTTPException(413, "Inspection request exceeds limit")
                        body.extend(chunk)
            except TimeoutError as exc:
                raise HTTPException(408, "Inspection request timed out") from exc

            async def receive():
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            response = await handler(Request(request.scope, receive))
            response.headers["Cache-Control"] = "no-store"
            return response

        return bounded


router = APIRouter(route_class=BoundedInspectionRoute)
bearer = HTTPBearer(auto_error=False)


class CreateInspectionClient(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client_label: str = Field(min_length=1, max_length=80)
    ttl_seconds: int = Field(default=86400, ge=1, le=MAX_TTL_SECONDS)
    confirm_external_provider: Literal[True]
    project_summaries: bool = False
    retained_results: bool = False
    attributes: dict[str, Literal["open", "coded"]] = Field(default_factory=dict, max_length=256)


class InspectionClientInfo(BaseModel):
    project_summaries: bool
    retained_results: bool
    client_id: str
    project_id: int
    client_label: str
    expires_at: datetime
    revoked_at: datetime | None


class CreatedInspectionClient(InspectionClientInfo):
    credential: str = Field(repr=False)


class InspectionSetup(BaseModel):
    """What a local MCP client needs to launch the stdio adapter on this machine."""

    workbench_url: str
    command: str
    args: list[str]
    credential_env: str
    adapter_installed: bool
    previous_port: int | None = None
    started_at: datetime | None = None


class InspectionCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class InspectionCallInfo(BaseModel):
    id: int
    client_id: str
    operation: str
    outcome: str
    response_bytes: int
    created_at: datetime


def _local_only(request: Request) -> None:
    if not is_local() or not is_loopback(get_client_host(request)):
        raise HTTPException(404, "Not found")


def _workbench_control(request: Request) -> None:
    _local_only(request)
    # The bridge credential is not a Workbench control credential. Browser
    # origin checks also prevent credential issuance through cross-site forms.
    if request.headers.get("authorization", "").lower().startswith("bearer ssmcp_"):
        raise HTTPException(403, "Workbench control required")
    from spectra_sherpa.app.main import get_cors_origins

    # Same-origin browser GETs may omit Origin. A non-simple header is
    # mandatory so cross-site forms cannot invoke connection control.
    if request.headers.get("x-spectra-workbench") != "inspection":
        raise HTTPException(403, "Workbench control required")
    origin = request.headers.get("origin")
    same_local_origin = (
        request.url.hostname in {"localhost", "127.0.0.1", "::1"}
        and origin == f"{request.url.scheme}://{request.url.netloc}"
    )
    if origin is not None and origin not in get_cors_origins() and not same_local_origin:
        raise HTTPException(403, "Workbench origin required")


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _info(grant: InspectionGrant) -> InspectionClientInfo:
    return InspectionClientInfo(
        client_id=grant.id,
        project_summaries=grant.project_summaries,
        retained_results=grant.retained_results,
        project_id=grant.project_id,
        client_label=grant.client_label,
        expires_at=_utc(grant.expires_at),
        revoked_at=_utc(grant.revoked_at),
    )


@router.get("/inspection-setup", response_model=InspectionSetup)
async def inspection_setup(request: Request, user: User = Depends(get_current_user)) -> InspectionSetup:
    """Describe this installation's adapter launch; no credential is involved."""
    _workbench_control(request)
    # The adapter accepts only a loopback IP, so a browser on "localhost" still
    # yields a 127.0.0.1 URL with the port this Workbench is serving.
    host = "[::1]" if request.url.hostname == "::1" else "127.0.0.1"
    return InspectionSetup(
        workbench_url=f"http://{host}:{request.url.port or 80}",
        command=_adapter_command()[0],
        args=_adapter_command()[1],
        credential_env="SPECTRA_INSPECTION_CREDENTIAL",
        previous_port=getattr(request.app.state, "workbench_previous_port", None),
        started_at=getattr(request.app.state, "workbench_started_at", None),
        adapter_installed=importlib.util.find_spec("mcp") is not None,
    )


@router.post("/projects/{project_id}/inspection-clients", response_model=CreatedInspectionClient, status_code=201)
async def create_client(
    project_id: int,
    body: CreateInspectionClient,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CreatedInspectionClient:
    _workbench_control(request)
    await require_project(project_id, user.id, session, operation="read")
    try:
        credential = await issue_inspection_credential(
            session,
            user,
            project_id,
            body.client_label,
            ttl_seconds=body.ttl_seconds,
            disclosures=(
                frozenset({"metadata", "metrics", "statistics"}) if body.retained_results else frozenset({"metadata"})
            ),
            project_summaries=body.project_summaries,
            retained_results=body.retained_results,
            attribute_choices=body.attributes,
        )
    except (InspectionAccessDenied, ValueError) as exc:
        raise HTTPException(400, "Inspection connection refused") from exc
    grant = await session.get(InspectionGrant, credential.identity.client_id)
    info = _info(grant)
    await session.commit()
    return CreatedInspectionClient(**info.model_dump(), credential=credential.token)


@router.get("/projects/{project_id}/inspection-clients", response_model=list[InspectionClientInfo])
async def list_clients(
    project_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[InspectionClientInfo]:
    _workbench_control(request)
    await require_project(project_id, user.id, session, operation="read")
    rows = (
        await session.scalars(
            select(InspectionGrant)
            .where(
                InspectionGrant.project_id == project_id,
                InspectionGrant.user_id == user.id,
            )
            .order_by(InspectionGrant.created_at.desc())
            .limit(100)
        )
    ).all()
    return [_info(row) for row in rows]


class RenewInspectionClient(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ttl_seconds: int = Field(ge=1, le=MAX_TTL_SECONDS)


@router.post("/projects/{project_id}/inspection-clients/{client_id}/renew", response_model=InspectionClientInfo)
async def renew_client(
    project_id: int,
    client_id: str,
    body: RenewInspectionClient,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    _workbench_control(request)
    try:
        grant = await renew_inspection_credential(session, user, project_id, client_id, body.ttl_seconds)
    except InspectionAccessDenied as exc:
        raise HTTPException(403, "Connection cannot be renewed") from exc
    info = _info(grant)
    await session.commit()
    return info


@router.delete("/projects/{project_id}/inspection-clients/{client_id}", status_code=204)
async def revoke_client(
    project_id: int,
    client_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    _workbench_control(request)
    grant = await session.get(InspectionGrant, client_id)
    if grant is None or grant.project_id != project_id:
        raise HTTPException(404, "Connection not found")
    try:
        await revoke_inspection_credential(session, user, client_id)
    except InspectionAccessDenied as exc:
        raise HTTPException(404, "Connection not found") from exc
    await session.commit()
    return Response(status_code=204)


def inspection_sessions() -> async_sessionmaker[AsyncSession]:
    from spectra_sherpa.app.db.session import async_session

    return async_session


@router.post("/inspection/{project_id}/{client_id}/call")
async def inspect(
    project_id: int,
    client_id: str,
    body: InspectionCallRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    sessions: async_sessionmaker[AsyncSession] = Depends(inspection_sessions),
) -> dict[str, Any]:
    return await _dispatch(request, sessions, credentials, client_id, body, project_id)


@router.post("/inspection/{client_id}/call")
async def inspect_pairing(
    client_id: str,
    body: InspectionCallRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    sessions: async_sessionmaker[AsyncSession] = Depends(inspection_sessions),
) -> dict[str, Any]:
    return await _dispatch(request, sessions, credentials, client_id, body, None)


async def _dispatch(request, sessions, credentials, client_id, body, project_id):
    _local_only(request)
    if credentials is None:
        raise HTTPException(401, "Inspection access denied")
    bridge = getattr(request.app.state, "inspection_bridge", None)
    if bridge is None:
        bridge = request.app.state.inspection_bridge = InspectionBridge()
    try:
        async with asyncio.timeout(20):
            schema = request.headers.get(SCHEMA_HEADER)
            if schema not in (None, "2", CURRENT_SCHEMA):
                raise InspectionRefused("invalid_arguments")
            if project_id is None:
                from spectra_sherpa.app.services.inspection_projects import paired_call

                result = await paired_call(
                    bridge,
                    sessions,
                    token=credentials.credentials,
                    client_id=client_id,
                    operation=body.operation,
                    arguments=body.arguments,
                    previous_schema=schema == "2",
                )
                return result
            result = await bridge.call(
                sessions,
                legacy_schema=schema is None,
                previous_schema=schema == "2",
                token=credentials.credentials,
                client_id=client_id,
                project_id=project_id,
                operation=body.operation,
                arguments=body.arguments,
            )
            return result
    except InspectionAccessDenied as exc:
        if not getattr(exc, "recorded", False):
            await bridge.record_denied(
                sessions,
                token=credentials.credentials,
                client_id=client_id,
                project_id=body.arguments.get("project_id") if project_id is None else project_id,
                operation=body.operation,
            )
        raise HTTPException(403, "Inspection access denied") from exc
    except InspectionRefused as exc:
        raise HTTPException(429 if exc.code == "busy" else 422, exc.code) from exc
    except TimeoutError as exc:
        raise HTTPException(408, "Inspection timed out") from exc


@router.get("/projects/{project_id}/inspection-calls", response_model=list[InspectionCallInfo])
async def call_history(
    project_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[InspectionCallInfo]:
    _workbench_control(request)
    await require_project(project_id, user.id, session, operation="read")
    rows = (
        await session.scalars(
            select(InspectionCall)
            .join(InspectionGrant)
            .where(
                InspectionCall.project_id == project_id,
                InspectionGrant.user_id == user.id,
            )
            .order_by(InspectionCall.id.desc())
            .limit(100)
        )
    ).all()
    return [
        InspectionCallInfo(
            id=row.id,
            client_id=row.client_id,
            operation=row.operation,
            outcome=row.outcome,
            response_bytes=row.response_bytes,
            created_at=_utc(row.created_at),
        )
        for row in rows
    ]


class ProjectConnection(InspectionClientInfo):
    pairing_id: str | None = None
    last_success: datetime | None


class ProjectConnections(BaseModel):
    id: int
    name: str
    connections: list[ProjectConnection]


class ProjectCall(InspectionCallInfo):
    project_id: int
    project_name: str
    client_label: str


@router.get("/inspection-projects")
async def inspection_projects(
    request: Request, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[ProjectConnections]:
    _workbench_control(request)
    projects = {
        row.id: ProjectConnections(id=row.id, name=row.name, connections=[])
        for row in await session.scalars(
            select(Project)
            .where(Project.user_id == user.id, Project.deleted_at.is_(None))
            .order_by(Project.name, Project.id)
        )
    }
    success = (
        select(func.max(InspectionCall.created_at))
        .where(InspectionCall.client_id == InspectionGrant.id, InspectionCall.outcome == "success")
        .scalar_subquery()
    )
    rows = await session.execute(
        select(InspectionGrant, success, InspectionProjectLink.pairing_id)
        .outerjoin(InspectionProjectLink, InspectionProjectLink.grant_id == InspectionGrant.id)
        .where(InspectionGrant.user_id == user.id)
        .order_by(InspectionGrant.created_at.desc())
    )
    for grant, last, pairing_id in rows:
        if grant.project_id in projects:
            projects[grant.project_id].connections.append(
                ProjectConnection(**_info(grant).model_dump(), last_success=_utc(last), pairing_id=pairing_id)
            )
    return list(projects.values())


@router.get("/inspection-log")
async def inspection_log(
    request: Request,
    project_id: int | None = None,
    client_id: str | None = None,
    operation: str | None = None,
    outcome: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    before: int | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ProjectCall]:
    _workbench_control(request)
    q = (
        select(InspectionCall, Project.name, Project.deleted_at, InspectionGrant.client_label)
        .join(Project, Project.id == InspectionCall.project_id)
        .join(InspectionGrant, InspectionGrant.id == InspectionCall.client_id)
        .where(Project.user_id == user.id, InspectionGrant.user_id == user.id)
    )
    for column, value in (
        (InspectionCall.project_id, project_id),
        (InspectionCall.client_id, client_id),
        (InspectionCall.operation, operation),
        (InspectionCall.outcome, outcome),
    ):
        if value is not None:
            q = q.where(column == value)
    if since is not None:
        q = q.where(InspectionCall.created_at >= _utc(since))
    if until is not None:
        q = q.where(InspectionCall.created_at < _utc(until))
    if before is not None:
        q = q.where(InspectionCall.id < before)
    rows = await session.execute(q.order_by(InspectionCall.id.desc()).limit(limit))
    return [
        ProjectCall(
            id=c.id,
            client_id=c.client_id,
            project_id=c.project_id,
            project_name=name if deleted is None else f"{name} (deleted)",
            client_label=label,
            operation=c.operation,
            outcome=c.outcome,
            response_bytes=c.response_bytes,
            created_at=_utc(c.created_at),
        )
        for c, name, deleted, label in rows
    ]


AttributeChoices = dict[str, Literal["open", "coded"]]


class PairProject(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    assistant: Literal["Claude", "ChatGPT"]
    pairing_id: str | None = Field(default=None, min_length=36, max_length=36)
    access: Literal["catalog", "summaries", "results"]
    ttl_seconds: int = Field(ge=1, le=MAX_TTL_SECONDS)
    confirm_external_provider: Literal[True]
    attributes: AttributeChoices = Field(default_factory=dict, max_length=256)


class PairingInfo(BaseModel):
    pairing_id: str
    assistant: str


class DisconnectResult(BaseModel):
    credential_removed: bool
    settings_removed: bool = Field(
        default=True, description="No Claude Desktop settings file still names this connection."
    )


ClaudeProblem = Literal[
    "not_installed", "unreadable", "invalid", "conflict", "not_writable", "unstable_location", "changed"
]


class ClaudeDesktopStatus(BaseModel):
    """Read from Claude's settings each time. Claude can rewrite them while it runs."""

    state: Literal["not_configured", "configured", "blocked"]
    problem: ClaudeProblem | None = None
    pairing_id: str | None = None
    reset_revision: str | None = None
    reset_revokes_access: bool = False


class ResetClaudeDesktop(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class ConnectClaudeDesktop(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    access: Literal["catalog", "summaries", "results"]
    ttl_seconds: int = Field(ge=1, le=MAX_TTL_SECONDS)
    confirm_external_provider: Literal[True]
    # Only coded restrictions carry across a scope change without confirmation.
    attributes: AttributeChoices = Field(default_factory=dict, max_length=256)


class AttributeInfo(BaseModel):
    name: str
    grouped: bool = Field(default=False, exclude_if=lambda value: not value)
    default: Literal["open", "coded"]
    current: Literal["open", "coded"] | None = Field(
        default=None, description="This project's Claude connection, if there is one."
    )


class ProjectAttributes(BaseModel):
    attributes: list[AttributeInfo]
    truncated: bool


class CodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    attribute: str = Field(min_length=1, max_length=255)
    values: list[str] = Field(min_length=1, max_length=5000)


class CodeAnswer(BaseModel):
    kind: Literal["open", "coded", "withheld"]
    codes: dict[str, str | None]


def _appimage() -> str | None:
    """The AppImage file itself. Its mounted contents move each time it starts."""
    image, mounted = os.environ.get("APPIMAGE", ""), os.environ.get("APPDIR", "")
    if sys.platform != "linux" or not image or not mounted:
        return None
    if not Path(image).is_absolute() or not Path(image).is_file():
        return None
    # Another AppImage can start Sherpa and pass its own variables on.
    return image if Path(sys.executable).resolve().is_relative_to(Path(mounted).resolve()) else None


def _adapter_command() -> tuple[str, list[str]]:
    if not getattr(sys, "frozen", False):
        return sys.executable, ["-m", "spectra_sherpa", "mcp"]
    return _appimage() or sys.executable, ["mcp"]


def _listener_origin(request: Request) -> str:
    """The actual ASGI listener, never a Host header supplied by a client."""
    from spectra_sherpa.mcp import managed_connection as vault

    server = request.scope.get("server")
    if not server:
        raise vault.ProtectionUnavailable()
    host = "[::1]" if server[0] == "::1" else "127.0.0.1"
    return f"http://{host}:{server[1] or 80}"


def _access_options(access: str) -> dict[str, Any]:
    return dict(
        disclosures=(
            frozenset({"metadata", "metrics", "statistics"}) if access == "results" else frozenset({"metadata"})
        ),
        project_summaries=access != "catalog",
        retained_results=access == "results",
    )


@router.get("/inspection-pairings")
async def list_pairings(
    request: Request, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[PairingInfo]:
    _workbench_control(request)
    rows = await session.scalars(
        select(InspectionPairing)
        .where(InspectionPairing.user_id == user.id, InspectionPairing.revoked_at.is_(None))
        .order_by(InspectionPairing.created_at, InspectionPairing.id)
    )
    return [PairingInfo(pairing_id=row.id, assistant=row.client_label) for row in rows]


@router.post("/projects/{project_id}/inspection-pairings", status_code=201)
async def pair_project(
    project_id: int,
    body: PairProject,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PairingInfo:
    """Only the trusted adapter and Workbench access the protected credential."""
    from spectra_sherpa._paths import get_default_data_dir
    from spectra_sherpa.app.core.desktop_policy import is_desktop
    from spectra_sherpa.mcp import managed_connection as vault

    _workbench_control(request)
    await require_project(project_id, user.id, session, operation="read")
    if importlib.util.find_spec("mcp") is None:
        raise HTTPException(503, "Install the local MCP adapter")
    created = None
    try:
        if body.pairing_id is None:
            created = await pair_inspection_client(session, user, body.assistant)
            pairing_id = created.pairing_id
            profile = get_default_data_dir() if is_desktop() else None
            await asyncio.to_thread(vault.store, pairing_id, created.token, _listener_origin(request), profile)
        else:
            pairing_id = body.pairing_id
            pair = await session.scalar(
                select(InspectionPairing).where(
                    InspectionPairing.id == pairing_id,
                    InspectionPairing.user_id == user.id,
                    InspectionPairing.client_label == body.assistant,
                    InspectionPairing.revoked_at.is_(None),
                )
            )
            if pair is None:
                raise InspectionAccessDenied()
            connection = await asyncio.to_thread(vault.load, pairing_id, project_id)
            if hashlib.sha256(connection.credential.encode()).hexdigest() != pair.token_digest:
                raise vault.ProtectionUnavailable()
        await grant_inspection_project(
            session,
            user,
            pairing_id,
            project_id,
            ttl_seconds=body.ttl_seconds,
            attribute_choices=body.attributes,
            **_access_options(body.access),
        )
        await session.commit()
    except BaseException as exc:
        await session.rollback()
        # Unlock was declined before writing. Cleanup would prompt again.
        # Keep cleanup for uncertain writes and failed read-back verification.
        if created is not None and not isinstance(exc, vault.WriteLocked):
            await asyncio.to_thread(vault.forget, created.pairing_id)
        if isinstance(exc, vault.ProtectionUnavailable):
            raise HTTPException(503, "Protected assistant storage unavailable") from None
        if isinstance(exc, InspectionAccessDenied):
            raise HTTPException(403, "Project grant refused") from None
        raise
    return PairingInfo(pairing_id=pairing_id, assistant=body.assistant)


@router.delete("/inspection-pairings/{pairing_id}")
async def disconnect_pairing(
    pairing_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DisconnectResult:
    from spectra_sherpa.mcp import managed_connection as vault

    _workbench_control(request)
    try:
        await disconnect_inspection_client(session, user, pairing_id)
    except InspectionAccessDenied:
        raise HTTPException(404, "Assistant connection not found") from None
    # Refuse any subsequent read even when the OS vault is locked or unavailable.
    await session.commit()
    from spectra_sherpa.mcp import claude_desktop

    owner = await _claude_owner(session, user)
    return DisconnectResult(
        credential_removed=await asyncio.to_thread(vault.forget, pairing_id),
        settings_removed=await asyncio.to_thread(claude_desktop.remove, pairing_id, owner),
    )


async def _claude_owner(session: AsyncSession, user: User):
    """What proves that an entry in Claude's settings was written by Sherpa for this user."""
    from spectra_sherpa._paths import get_default_data_dir
    from spectra_sherpa.mcp import claude_desktop

    issued = await session.scalars(
        select(InspectionPairing.id).where(
            InspectionPairing.user_id == user.id, InspectionPairing.client_label == "Claude"
        )
    )
    command, args = _adapter_command()
    return claude_desktop.Owner(
        command, tuple(args), frozenset(issued), get_default_data_dir() / claude_desktop.RECORD_NAME
    )


async def _active_claude_pairing(session: AsyncSession, user: User, named: set[str]) -> InspectionPairing | None:
    """The pairing that Claude's settings already name, if this user still holds it."""
    if len(named) != 1:
        return None
    return await session.scalar(
        select(InspectionPairing).where(
            InspectionPairing.id == next(iter(named)),
            InspectionPairing.user_id == user.id,
            InspectionPairing.client_label == "Claude",
            InspectionPairing.revoked_at.is_(None),
        )
    )


async def _linked_grant(session: AsyncSession, pairing_id: str, project_id: int, *, lock: bool = False):
    link = await session.get(InspectionProjectLink, (pairing_id, project_id), populate_existing=True)
    if not link:
        return None
    return await session.get(InspectionGrant, link.grant_id, populate_existing=True, with_for_update=lock)


async def _project_claude_grant(
    session: AsyncSession,
    user: User,
    project_id: int,
    *,
    named: set[str] | None = None,
    lock: bool = False,
    restrictions_only: bool = False,
) -> InspectionGrant | None:
    """Only a Desktop-owned pairing can supply or supersede the Desktop policy."""
    from spectra_sherpa.mcp import claude_desktop

    owner = await _claude_owner(session, user)
    if not owner.pairings:
        return None
    if named is None:
        try:
            named = await asyncio.to_thread(claude_desktop.configured_pairings, owner)
        except claude_desktop.ClaudeConfigError:
            return None
    # Repair a dropped entry only from this installation's record. The
    # generic pairing API also accepts "Claude" as a display label.
    recorded = await asyncio.to_thread(claude_desktop.recorded_pairings, owner)
    desktop = named | recorded
    if not desktop:
        return None
    now = datetime.now(timezone.utc)
    active_pair = InspectionPairing.revoked_at.is_(None) & InspectionGrant.revoked_at.is_(None)
    eligible = active_pair & (InspectionGrant.expires_at > now)
    if restrictions_only:
        # Lost vault secrets retire the pair and its siblings in one operation.
        # Use only their recorded coding restrictions. Individual revocations
        # and explicit disconnects (which remove the record) stay excluded.
        retired = (
            InspectionPairing.id.in_(recorded)
            & InspectionPairing.revoked_at.is_not(None)
            & (InspectionPairing.revoked_at == InspectionGrant.revoked_at)
        )
        eligible = (active_pair & (InspectionGrant.expires_at <= now)) | retired
    statement = (
        select(InspectionGrant)
        .join(InspectionProjectLink, InspectionProjectLink.grant_id == InspectionGrant.id)
        .join(InspectionPairing, InspectionPairing.id == InspectionProjectLink.pairing_id)
        .where(
            InspectionProjectLink.project_id == project_id,
            InspectionPairing.id.in_(desktop),
            InspectionPairing.user_id == user.id,
            InspectionPairing.client_label == "Claude",
            eligible,
            InspectionGrant.user_id == user.id,
            InspectionGrant.project_id == project_id,
        )
        .order_by(InspectionPairing.id.in_(named).desc(), InspectionGrant.created_at.desc(), InspectionGrant.id.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return await session.scalar(statement.with_for_update() if lock else statement)


MAX_ATTRIBUTE_FILES = 50


def _attribute_control(request: Request) -> None:
    """The same screens serve local and hosted editions; locally only the Workbench may ask."""
    if is_local():
        _workbench_control(request)
    elif request.headers.get("x-spectra-workbench") != "inspection":
        raise HTTPException(403, "Workbench control required")


async def _project_policy(session: AsyncSession, user: User, project_id: int) -> tuple[bool, dict | None, str | None]:
    """(connected, stored policy, local grant ID) of the connection whose codes the scientist should see."""
    from spectra_sherpa.app.contracts.attribute_codes import get_attribute_policy_provider

    provider = get_attribute_policy_provider()
    if provider is not None:
        found = await provider(session, user, project_id)
        return found is not None, None if found is None else found.get("policy"), None
    grant = await _project_claude_grant(session, user, project_id) if is_local() else None
    return grant is not None, None if grant is None else grant.attribute_policy, grant.id if grant else None


@router.get("/projects/{project_id}/inspection-attributes")
async def project_inspection_attributes(
    response: Response,
    project_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ProjectAttributes:
    """Every categorical attribute in the project's datasets, with its default type and the current choice."""
    from spectra_sherpa.app.models.experiment import Experiment
    from spectra_sherpa.app.models.experiment_file import ExperimentFile
    from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy, default_kind
    from spectra_sherpa.app.services.model_application import load_project_dataset

    _attribute_control(request)
    await require_project(project_id, user.id, session, operation="read")
    files = (
        await session.execute(
            select(ExperimentFile.experiment_id, ExperimentFile.id, ExperimentFile.stage)
            .join(Experiment, Experiment.id == ExperimentFile.experiment_id)
            .where(Experiment.project_id == project_id, Experiment.user_id == user.id)
            .order_by(ExperimentFile.id)
            .limit(MAX_ATTRIBUTE_FILES + 1)
        )
    ).all()
    names: set[str] = set()
    for experiment_id, file_id, stage in files[:MAX_ATTRIBUTE_FILES]:
        try:
            loaded = await load_project_dataset(
                session, user_id=user.id, experiment_id=experiment_id, stage=stage, file_ids=[file_id]
            )
        except (ValueError, FileNotFoundError):
            continue
        table = loaded.dataset.sample_axis.sample_table if loaded.dataset.sample_axis is not None else None
        if is_local():
            from spectra_sherpa.core.recorded_columns import recorded_columns

            names.update(recorded_columns(loaded.dataset))
        else:
            names.update(table or {})
    from spectra_sherpa.app.services.inspection_sources import project_grouping

    connected, stored, grant_id = await _project_policy(session, user, project_id)
    if is_local():
        response.headers["X-Spectra-Grant"] = grant_id or "none"
        response.headers["Access-Control-Expose-Headers"] = "X-Spectra-Grant"
        response.headers["Cache-Control"] = "no-store"
    policy = AttributePolicy.from_stored(stored) if connected else None
    carried: set[str] = set()
    if is_local() and not connected and names:
        # Preview only restrictions carried by renewal. Never authorize codes
        # or carry an expired open exception into a fresh grant.
        prior = await _project_claude_grant(session, user, project_id, restrictions_only=True)
        if prior is not None:
            overrides = AttributePolicy.from_stored(prior.attribute_policy).overrides
            carried = {key for key, value in overrides.items() if value == "coded"}
    grouping = await project_grouping(session, project_id, user.id)
    return ProjectAttributes(
        attributes=[
            AttributeInfo(
                name=name,
                grouped=name in grouping,
                default="coded" if name in grouping else default_kind(name),
                current=(
                    "coded"
                    if name in carried
                    else (None if policy is None or policy.legacy else policy.kind(name, grouping=name in grouping))
                ),
            )
            for name in sorted(names)
        ],
        truncated=len(files) > MAX_ATTRIBUTE_FILES,
    )


@router.post("/projects/{project_id}/inspection-codes")
async def project_inspection_codes(
    project_id: int,
    body: CodeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CodeAnswer:
    """The codes the connected assistant sees for these values, so the scientist can follow its answers."""
    from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy

    _attribute_control(request)
    await require_project(project_id, user.id, session, operation="read")
    connected, stored, _ = await _project_policy(session, user, project_id)
    if not connected:
        raise HTTPException(404, "No assistant is connected to this project")
    from spectra_sherpa.app.services.inspection_sources import project_grouping

    policy = AttributePolicy.from_stored(stored)
    if policy.legacy:
        return CodeAnswer(kind="withheld", codes={value: None for value in body.values})
    grouping = await project_grouping(session, project_id, user.id)
    kind = policy.kind(body.attribute, grouping=body.attribute in grouping)
    return CodeAnswer(
        kind=kind,
        codes={value: value if kind == "open" else policy.code(body.attribute, value) for value in body.values},
    )


async def _stale_legacy_clients(
    session: AsyncSession, clients: frozenset[LegacyClient], *, lock: bool = False
) -> frozenset[LegacyClient]:
    """Recognize both credentials accepted by project-scoped inspection calls."""
    if not clients:
        return frozenset()
    # SQLite ignores FOR UPDATE. Reserve its writer before the final check,
    # without changing any record. Hold the lock through commit.
    if lock and session.get_bind().dialect.name == "sqlite":
        await session.execute(update(InspectionGrant).where(False).values(id=InspectionGrant.id))

    known = set()
    live = set()
    now = datetime.now(timezone.utc)
    ids = sorted({client.client_id for client in clients})
    for start in range(0, len(ids), 500):
        batch = ids[start : start + 500]
        pairs = select(InspectionPairing.id).where(InspectionPairing.id.in_(batch))
        known.update(await session.scalars(pairs.with_for_update() if lock else pairs))
        grants = select(
            InspectionGrant.id,
            InspectionGrant.project_id,
            InspectionGrant.token_digest,
            InspectionGrant.expires_at,
            InspectionGrant.revoked_at,
            Project.deleted_at,
        ).join(Project, Project.id == InspectionGrant.project_id)
        direct = grants.where(InspectionGrant.id.in_(batch))
        paired = (
            select(
                InspectionPairing.id,
                InspectionGrant.project_id,
                InspectionPairing.token_digest,
                InspectionGrant.expires_at,
                InspectionGrant.revoked_at,
                Project.deleted_at,
            )
            .select_from(InspectionPairing)
            .join(InspectionProjectLink, InspectionProjectLink.pairing_id == InspectionPairing.id)
            .join(InspectionGrant, InspectionGrant.id == InspectionProjectLink.grant_id)
            .join(Project, Project.id == InspectionGrant.project_id)
            .where(
                InspectionPairing.id.in_(batch),
                InspectionPairing.revoked_at.is_(None),
                InspectionPairing.user_id == InspectionGrant.user_id,
                InspectionProjectLink.project_id == InspectionGrant.project_id,
            )
        )
        for statement in (direct, paired):
            rows = await session.execute(statement.with_for_update() if lock else statement)
            for client_id, project, digest, expiry, revoked, deleted in rows:
                known.add(client_id)
                expires = _utc(expiry)
                if deleted is None and revoked is None and expires is not None and expires > now:
                    live.add((client_id, str(project), digest))

    # A different executable may use a different database. Absence here
    # is evidence only for a snippet launched by this installation.
    return frozenset(
        client
        for client in clients
        if (client.same_installation or client.client_id in known)
        and (client.client_id, client.project, client.digest) not in live
    )


async def _claude_reset_plan(session: AsyncSession, owner: Owner) -> ResetPlan:
    from spectra_sherpa.mcp import claude_desktop

    clients = await asyncio.to_thread(claude_desktop.legacy_clients, owner)
    stale = await _stale_legacy_clients(session, clients)
    return await asyncio.to_thread(claude_desktop.reset_plan, owner, stale)


@router.get("/claude-desktop")
async def claude_desktop_status(
    request: Request, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ClaudeDesktopStatus:
    from spectra_sherpa.mcp import claude_desktop

    _workbench_control(request)
    owner = await _claude_owner(session, user)
    try:
        claude_desktop.require_stable(owner.command)
        plan = await _claude_reset_plan(session, owner)
        if plan.conflict:
            return ClaudeDesktopStatus(
                state="blocked",
                problem="conflict",
                reset_revision=plan.revision,
                reset_revokes_access=bool(plan.pairings),
            )
        await asyncio.to_thread(claude_desktop.check, owner)
        named = await asyncio.to_thread(claude_desktop.configured_pairings, owner)
    except claude_desktop.ClaudeConfigError as exc:
        return ClaudeDesktopStatus(state="blocked", problem=exc.problem)
    pair = await _active_claude_pairing(session, user, named)
    if pair is None:
        return ClaudeDesktopStatus(state="not_configured", reset_revision=plan.revision)
    return ClaudeDesktopStatus(state="configured", pairing_id=pair.id, reset_revision=plan.revision)


@router.post("/claude-desktop/reset")
async def reset_claude_desktop(
    body: ResetClaudeDesktop,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DisconnectResult:
    """Clear conflicting and stale local entries without granting access."""
    from spectra_sherpa.mcp import claude_desktop
    from spectra_sherpa.mcp import managed_connection as vault

    _workbench_control(request)
    owner = await _claude_owner(session, user)
    try:
        claude_desktop.require_stable(owner.command)
        plan = await _claude_reset_plan(session, owner)
        if body.revision != plan.revision:
            raise claude_desktop.ClaudeConfigError("changed")
        for pairing_id in plan.pairings:
            if await _active_claude_pairing(session, user, {pairing_id}):
                await disconnect_inspection_client(session, user, pairing_id)
        await asyncio.to_thread(plan.apply)
    except (claude_desktop.ClaudeConfigError, InspectionAccessDenied) as exc:
        await session.rollback()
        problem = exc.problem if isinstance(exc, claude_desktop.ClaudeConfigError) else "changed"
        raise HTTPException(409, problem) from None
    try:
        # A renewal may have committed during the file swap. Recheck the
        # removed identities under lock and restore only unchanged files.
        if plan.legacy != await _stale_legacy_clients(session, plan.legacy, lock=True):
            raise HTTPException(409, "changed")
        await session.commit()
    except BaseException:
        await asyncio.to_thread(plan.restore)
        await session.rollback()
        raise
    removed = [await asyncio.to_thread(vault.forget, pairing_id) for pairing_id in plan.pairings]
    return DisconnectResult(credential_removed=all(removed))


@router.post("/projects/{project_id}/claude-desktop", status_code=201)
async def connect_claude_desktop(
    project_id: int,
    body: ConnectClaudeDesktop,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ClaudeDesktopStatus:
    """Grant one project and add Sherpa to Claude Desktop, or leave both as they were.

    The settings entry names a pairing. Its secret stays in protected storage.
    """
    from spectra_sherpa._paths import get_default_data_dir
    from spectra_sherpa.app.core.desktop_policy import is_desktop
    from spectra_sherpa.app.services.inspection_disclosure import MAX_OVERRIDES, AttributePolicy
    from spectra_sherpa.mcp import claude_desktop
    from spectra_sherpa.mcp import managed_connection as vault

    _workbench_control(request)
    await require_project(project_id, user.id, session, operation="read")
    if importlib.util.find_spec("mcp") is None:
        raise HTTPException(503, "Install the local MCP adapter")
    choices = {} if body.access == "catalog" else dict(body.attributes)
    owner = await _claude_owner(session, user)
    created = None
    try:
        # Understand every settings file before creating any access.
        claude_desktop.require_stable(owner.command)
        await asyncio.to_thread(claude_desktop.check, owner)
        named = await asyncio.to_thread(claude_desktop.configured_pairings, owner)
        profile = get_default_data_dir() if is_desktop() else None
        origin = _listener_origin(request)
        pair = await _active_claude_pairing(session, user, named)
        saved = None
        if pair is not None:
            try:
                saved = await asyncio.to_thread(vault.load, pair.id)
            except vault.WriteLocked:
                raise
            except vault.ProtectionUnavailable:
                pass

        # Serialize competing connects even when there is no grant yet. SQLite
        # ignores FOR UPDATE, so take its writer lock without touching project age.
        await session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(updated_at=Project.updated_at)
            .execution_options(synchronize_session=False)
        )
        if pair is not None and await _active_claude_pairing(session, user, named) is None:
            raise HTTPException(409, "Grant changed")
        # Use the same grant as the inventory even if Claude rewrote its settings.
        # Validate before changing protected storage or retiring any access.
        current = await _project_claude_grant(session, user, project_id, named=named, lock=True)
        reviewed = request.headers.get("X-Spectra-Grant")
        if reviewed is not None and reviewed != (current.id if current else "none"):
            raise HTTPException(409, "Grant changed")
        prior = await _linked_grant(session, pair.id, project_id, lock=True) if pair is not None else None
        renewal = current or await _project_claude_grant(
            session, user, project_id, named=named, lock=True, restrictions_only=True
        )
        if body.access != "catalog":
            from spectra_sherpa.app.services.inspection_disclosure import default_kind
            from spectra_sherpa.app.services.inspection_sources import project_grouping

            # A checked group is still restricted after its selection is edited.
            for key in await project_grouping(session, project_id, user.id):
                if default_kind(key) == "open":
                    choices.setdefault(key, "coded")
        # Retain restrictions also on repair and renewal. An open exception
        # requires explicit resubmission from the visible inventory.
        for grant in (renewal, prior):
            if grant is not None and (grant is renewal or grant.revoked_at is None):
                policy = AttributePolicy.from_stored(grant.attribute_policy)
                for key, value in policy.overrides.items():
                    if value == "coded":
                        choices.setdefault(key, value)
        if len(choices) > MAX_OVERRIDES:
            raise HTTPException(422, "Attribute choices must be a bounded mapping")
        if pair is not None:
            if saved is not None and hashlib.sha256(saved.credential.encode()).hexdigest() == pair.token_digest:
                if (saved.base_url, saved.desktop_profile) != (origin, profile):
                    # Workbench moved to another port or profile. Keep the same identity.
                    await asyncio.to_thread(vault.store, pair.id, saved.credential, origin, profile)
            else:
                # Its secret is gone, so no assistant can use it. Retire it with this change.
                await disconnect_inspection_client(session, user, pair.id)
                pair = None
        if pair is None:
            created = await pair_inspection_client(session, user, "Claude")
            pairing_id = created.pairing_id
            await asyncio.to_thread(vault.store, pairing_id, created.token, origin, profile)
        else:
            pairing_id = pair.id
            if prior is not None and prior.revoked_at is None:
                await revoke_inspection_credential(session, user, prior.id)
        if renewal is not None and renewal is not prior and renewal.revoked_at is None:
            # Retire only the superseded project grant, leaving sibling projects intact.
            await revoke_inspection_credential(session, user, renewal.id)
        await grant_inspection_project(
            session,
            user,
            pairing_id,
            project_id,
            ttl_seconds=body.ttl_seconds,
            attribute_choices=choices,
            **_access_options(body.access),
        )
        issued = replace(owner, pairings=owner.pairings | {pairing_id})
        await asyncio.to_thread(claude_desktop.configure, pairing_id, issued)
        try:
            await session.commit()
        except BaseException:
            if created is not None:
                await asyncio.to_thread(claude_desktop.remove, pairing_id, issued)
            raise
    except BaseException as exc:
        await session.rollback()
        if created is not None and not isinstance(exc, vault.WriteLocked):
            await asyncio.to_thread(vault.forget, created.pairing_id)
        if isinstance(exc, claude_desktop.ClaudeConfigError):
            raise HTTPException(409, exc.problem) from None
        if isinstance(exc, vault.ProtectionUnavailable):
            raise HTTPException(503, "Protected assistant storage unavailable") from None
        if isinstance(exc, InspectionAccessDenied):
            raise HTTPException(403, "Project grant refused") from None
        raise
    return ClaudeDesktopStatus(state="configured", pairing_id=pairing_id)
