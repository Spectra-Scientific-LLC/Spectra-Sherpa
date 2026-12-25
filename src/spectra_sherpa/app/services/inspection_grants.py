"""Trusted Workbench credential lifecycle; never an agent-callable operation.

Callers supply an authenticated Workbench actor for issuance and revocation.
Possession of a bearer credential authenticates its registered client, not an
arbitrary handshake label. Admission rechecks account and project access.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.contracts.actors import CurrentActor
from spectra_sherpa.app.contracts.project_access import project_access_allowed
from spectra_sherpa.app.core.mode_policy import is_local
from spectra_sherpa.app.models.data_egress import UserEgressDefaults
from spectra_sherpa.app.models.inspection_grant import InspectionGrant, InspectionPairing, InspectionProjectLink
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.models.user import User
from spectra_sherpa.app.services.inspection_disclosure import new_policy


def policy_json(stored: object) -> str | None:
    """A comparable, hashable copy of a stored policy."""
    return None if stored is None else json.dumps(stored, sort_keys=True, separators=(",", ":"))


DEFAULT_DISCLOSURES = frozenset({"metadata", "statistics", "metrics"})
MAX_TTL_SECONDS = 30 * 24 * 60 * 60
_TOKEN_PREFIX = "ssmcp_"


class InspectionAccessDenied(ValueError):
    """Uniform refusal that does not disclose another client's grant or project."""


@dataclass(frozen=True)
class InspectionIdentity:
    client_id: str
    actor_id: int
    project_id: int
    disclosures: frozenset[str]
    project_summaries: bool = False
    retained_results: bool = False
    routed: bool = False
    # Canonical JSON of the stored attribute policy; None sends no attribute values.
    attribute_policy: str | None = None


@dataclass(frozen=True)
class IssuedInspectionCredential:
    identity: InspectionIdentity
    expires_at: datetime
    token: str = field(repr=False)


def _utc(value: datetime) -> datetime:
    # SQLite returns timezone-naive values for DateTime(timezone=True).
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


async def _require_live_access(session: AsyncSession, actor_id: int, project_id: int) -> None:
    user = await session.get(User, actor_id, populate_existing=True)
    project = await session.get(Project, project_id, populate_existing=True)
    if (
        user is None
        or not user.is_active
        or project is None
        or not await project_access_allowed(session, actor_id, project, "read")
    ):
        raise InspectionAccessDenied("Inspection access denied")


async def _require_external_mcp(session: AsyncSession, actor_id: int) -> None:
    if is_local():
        prefs = (
            await session.execute(
                select(UserEgressDefaults.allow_llm_chat, UserEgressDefaults.allow_external_mcp).where(
                    UserEgressDefaults.user_id == actor_id
                )
            )
        ).one_or_none()
        if prefs is not None and not all(prefs):
            raise InspectionAccessDenied("External MCP access is disabled")


def _validate_label(client_label: str) -> None:
    if not isinstance(client_label, str) or not 1 <= len(client_label.strip()) <= 80:
        raise ValueError("Client label must contain 1 to 80 characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in client_label):
        raise ValueError("Client label contains control characters")


async def issue_inspection_credential(
    session: AsyncSession,
    actor: CurrentActor,
    project_id: int,
    client_label: str,
    *,
    ttl_seconds: int = 24 * 60 * 60,
    disclosures: frozenset[str] = DEFAULT_DISCLOSURES,
    project_summaries: bool = False,
    retained_results: bool = False,
    attribute_choices: dict[str, str] | None = None,
) -> IssuedInspectionCredential:
    """Issue once to a trusted Workbench caller; caller owns the transaction.

    Raw values and identifiers cannot be granted by this initial interface.
    The returned secret is shown once; only its SHA-256 digest is persisted.
    """
    if type(project_summaries) is not bool or type(retained_results) is not bool:
        raise ValueError("Invalid project summary consent")
    if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= MAX_TTL_SECONDS:
        raise ValueError("Invalid inspection credential lifetime")
    _validate_label(client_label)
    if not disclosures <= DEFAULT_DISCLOSURES:
        raise ValueError("Unsupported inspection disclosure")
    if not actor.is_active:
        raise InspectionAccessDenied("Inspection access denied")
    await _require_live_access(session, actor.id, project_id)
    await _require_external_mcp(session, actor.id)
    now = datetime.now(timezone.utc)
    token = _TOKEN_PREFIX + secrets.token_urlsafe(32)
    grant = InspectionGrant(
        id=str(uuid.uuid4()),
        user_id=actor.id,
        project_id=project_id,
        client_label=client_label.strip(),
        token_digest=hashlib.sha256(token.encode()).hexdigest(),
        disclosures=sorted(disclosures),
        project_summaries=project_summaries,
        retained_results=retained_results,
        attribute_policy=new_policy(attribute_choices),
        created_at=now,
        expires_at=now + timedelta(seconds=ttl_seconds),
    )
    session.add(grant)
    await session.flush()
    return IssuedInspectionCredential(
        InspectionIdentity(
            grant.id,
            actor.id,
            project_id,
            frozenset(disclosures),
            project_summaries,
            retained_results,
            attribute_policy=policy_json(grant.attribute_policy),
        ),
        grant.expires_at,
        token,
    )


def inspection_token_digest(token: str) -> str:
    if not isinstance(token, str) or not token.startswith(_TOKEN_PREFIX) or len(token) != len(_TOKEN_PREFIX) + 43:
        raise InspectionAccessDenied("Inspection access denied")
    return hashlib.sha256(token.encode()).hexdigest()


async def authenticate_inspection_client(
    session: AsyncSession, token: str, *, client_id: str, project_id: int, routed: bool = False
) -> InspectionIdentity:
    """Resolve the registered client; never infer authority from a client name."""
    digest = inspection_token_digest(token)
    if type(project_id) is not int or project_id < 1 or project_id > 2**53 - 1:
        raise InspectionAccessDenied("Inspection access denied")
    grant = await session.scalar(
        select(InspectionGrant).where(InspectionGrant.token_digest == digest).execution_options(populate_existing=True)
    )
    if grant is None:
        if not is_local():
            raise InspectionAccessDenied("Inspection access denied")
        grant = await session.scalar(
            select(InspectionGrant)
            .join(InspectionProjectLink, InspectionProjectLink.grant_id == InspectionGrant.id)
            .join(InspectionPairing, InspectionPairing.id == InspectionProjectLink.pairing_id)
            .where(
                InspectionPairing.id == client_id,
                InspectionPairing.token_digest == digest,
                InspectionPairing.revoked_at.is_(None),
                InspectionPairing.user_id == InspectionGrant.user_id,
                InspectionProjectLink.project_id == project_id,
            )
            .execution_options(populate_existing=True)
        )
    elif routed or grant.id != client_id:
        raise InspectionAccessDenied("Inspection access denied")
    if (
        grant is None
        or grant.project_id != project_id
        or (routed and not grant.project_summaries)
        or grant.revoked_at is not None
        or _utc(grant.expires_at) <= datetime.now(timezone.utc)
        or not frozenset(grant.disclosures) <= DEFAULT_DISCLOSURES
    ):
        raise InspectionAccessDenied("Inspection access denied")
    await _require_live_access(session, grant.user_id, grant.project_id)
    await _require_external_mcp(session, grant.user_id)
    return InspectionIdentity(
        grant.id,
        grant.user_id,
        grant.project_id,
        frozenset(grant.disclosures),
        grant.project_summaries,
        grant.retained_results,
        routed=routed,
        attribute_policy=policy_json(grant.attribute_policy),
    )


async def known_inspection_grant(
    session: AsyncSession, token: str, client_id: str, project_id: object
) -> tuple[InspectionGrant | None, str]:
    """The grant behind a refused credential and why it was refused. For the owner's log only.

    This never authorizes anything. It ignores revocation and expiry on purpose.
    """
    try:
        digest = inspection_token_digest(token)
    except InspectionAccessDenied:
        return None, "access_denied"
    revoked = False
    grant = await session.scalar(
        select(InspectionGrant).where(InspectionGrant.token_digest == digest, InspectionGrant.id == client_id)
    )
    if grant is None:
        pair = await session.scalar(
            select(InspectionPairing).where(InspectionPairing.id == client_id, InspectionPairing.token_digest == digest)
        )
        if pair is None:
            return None, "access_denied"
        revoked = pair.revoked_at is not None
        linked = list(
            await session.scalars(
                select(InspectionGrant)
                .join(InspectionProjectLink, InspectionProjectLink.grant_id == InspectionGrant.id)
                .where(InspectionProjectLink.pairing_id == pair.id)
                .order_by(InspectionGrant.created_at.desc())
            )
        )
        if not linked:
            return None, "access_denied"
        grant = next((row for row in linked if row.project_id == project_id), None)
        if grant is None:
            if project_id is not None and not revoked:
                return linked[0], "project_not_connected"
            grant = linked[0]
    if revoked or grant.revoked_at is not None:
        return grant, "revoked"
    return grant, "expired" if _utc(grant.expires_at) <= datetime.now(timezone.utc) else "access_denied"


async def renew_inspection_credential(
    session: AsyncSession, actor: CurrentActor, project_id: int, client_id: str, ttl_seconds: int
) -> InspectionGrant:
    if not actor.is_active or not 1 <= ttl_seconds <= MAX_TTL_SECONDS:
        raise InspectionAccessDenied("Inspection access denied")
    await _require_live_access(session, actor.id, project_id)
    await _require_external_mcp(session, actor.id)
    expiry = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
    grant = await session.scalar(
        update(InspectionGrant)
        .where(
            InspectionGrant.id == client_id,
            InspectionGrant.user_id == actor.id,
            InspectionGrant.project_id == project_id,
            InspectionGrant.revoked_at.is_(None),
        )
        .values(expires_at=expiry)
        .returning(InspectionGrant)
        .execution_options(populate_existing=True)
    )
    if grant is None:
        raise InspectionAccessDenied("Inspection access denied")
    return grant


async def revoke_inspection_credential(session: AsyncSession, actor: CurrentActor, client_id: str) -> None:
    """Revoke an actor's own credential, even after project access was removed."""
    grant = await session.get(InspectionGrant, client_id, populate_existing=True)
    if grant is None or grant.user_id != actor.id or not actor.is_active:
        raise InspectionAccessDenied("Inspection access denied")
    if grant.revoked_at is None:
        grant.revoked_at = datetime.now(timezone.utc)
        await session.flush()


@dataclass(frozen=True)
class IssuedPairing:
    pairing_id: str
    token: str = field(repr=False)


async def pair_inspection_client(session: AsyncSession, actor: CurrentActor, client_label: str) -> IssuedPairing:
    """Trusted local Workbench only. Commit only after protected storage succeeds."""
    _validate_label(client_label)
    if not is_local() or not actor.is_active:
        raise InspectionAccessDenied("Inspection access denied")
    await _require_external_mcp(session, actor.id)
    token = _TOKEN_PREFIX + secrets.token_urlsafe(32)
    pair = InspectionPairing(
        id=str(uuid.uuid4()),
        user_id=actor.id,
        client_label=client_label.strip(),
        token_digest=hashlib.sha256(token.encode()).hexdigest(),
        created_at=datetime.now(timezone.utc),
    )
    session.add(pair)
    await session.flush()
    return IssuedPairing(pair.id, token)


async def grant_inspection_project(
    session: AsyncSession,
    actor: CurrentActor,
    pairing_id: str,
    project_id: int,
    *,
    ttl_seconds: int = 86400,
    disclosures: frozenset[str] = DEFAULT_DISCLOSURES,
    project_summaries: bool = False,
    retained_results: bool = False,
    attribute_choices: dict[str, str] | None = None,
) -> InspectionIdentity:
    """Bind a new project grant. Never import a legacy credential by ID or label."""
    if not is_local() or not actor.is_active or type(project_id) is not int or not 1 <= project_id < 2**53:
        raise InspectionAccessDenied("Inspection access denied")
    # Serialize changes with disconnect, including on SQLite where FOR UPDATE is ignored.
    pair = await session.scalar(
        update(InspectionPairing)
        .where(
            InspectionPairing.id == pairing_id,
            InspectionPairing.user_id == actor.id,
            InspectionPairing.revoked_at.is_(None),
        )
        .values(client_label=InspectionPairing.client_label)
        .returning(InspectionPairing)
        .execution_options(populate_existing=True)
    )
    if pair is None:
        raise InspectionAccessDenied("Inspection access denied")
    link = await session.get(InspectionProjectLink, (pairing_id, project_id), populate_existing=True)
    if link is not None:
        previous = await session.get(InspectionGrant, link.grant_id, populate_existing=True)
        if previous is None or previous.revoked_at is None:
            raise InspectionAccessDenied("Inspection access denied")
    # Reuse grant policy and audit IDs. The per-grant secret is discarded immediately.
    identity = (
        await issue_inspection_credential(
            session,
            actor,
            project_id,
            pair.client_label,
            ttl_seconds=ttl_seconds,
            disclosures=disclosures,
            project_summaries=project_summaries,
            retained_results=retained_results,
            attribute_choices=attribute_choices,
        )
    ).identity
    if link is None:
        session.add(InspectionProjectLink(pairing_id=pairing_id, project_id=project_id, grant_id=identity.client_id))
    else:
        link.grant_id = identity.client_id
    await session.flush()
    return identity


async def disconnect_inspection_client(session: AsyncSession, actor: CurrentActor, pairing_id: str) -> None:
    """Revoke all linked grants even after project access or external MCP was disabled."""
    if not is_local() or not actor.is_active:
        raise InspectionAccessDenied("Inspection access denied")
    now = datetime.now(timezone.utc)
    found = await session.scalar(
        update(InspectionPairing)
        .where(
            InspectionPairing.id == pairing_id,
            InspectionPairing.user_id == actor.id,
            InspectionPairing.revoked_at.is_(None),
        )
        .values(revoked_at=now)
        .returning(InspectionPairing.id)
    )
    if found is None:
        raise InspectionAccessDenied("Inspection access denied")
    linked = select(InspectionProjectLink.grant_id).where(InspectionProjectLink.pairing_id == pairing_id)
    await session.execute(
        update(InspectionGrant)
        .where(
            InspectionGrant.id.in_(linked), InspectionGrant.user_id == actor.id, InspectionGrant.revoked_at.is_(None)
        )
        .values(revoked_at=now)
    )
