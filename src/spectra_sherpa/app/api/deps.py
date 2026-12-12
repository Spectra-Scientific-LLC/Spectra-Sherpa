from __future__ import annotations

from typing import TYPE_CHECKING, AsyncGenerator, Optional, cast

from spectra_sherpa.app.contracts.project_access import ProjectOperation

if TYPE_CHECKING:
    from spectra_sherpa.app.models.experiment import Experiment
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.models.workflow import Workflow

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.core import security
from spectra_sherpa.app.core.config import app_config, settings
from spectra_sherpa.app.core.mode_policy import (
    allows_implicit_loopback_identity,
    blocks_local_network_client,
    is_local,
    is_loopback,
)

logger = __import__("logging").getLogger(__name__)
from spectra_sherpa.app.contracts.actors import CurrentActor  # noqa: F401 — re-export for new code
from spectra_sherpa.app.contracts.auth_resolver import (
    get_extra_bearer_token_resolver,
    get_extra_bearer_token_validator,
    get_extra_user_api_key_authenticator,
)
from spectra_sherpa.app.db.session import async_session
from spectra_sherpa.app.models.user import PRINCIPAL_KIND_HUMAN, User


def invalidate_api_key_cache(api_key: Optional[str] = None) -> None:
    """Invalidate API key cache (delegates to security module's canonical cache)."""
    security.invalidate_gateway_api_key_cache(api_key)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        yield session


api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="UserAPIKeyHeader",
    auto_error=False,
)


_local_user_cache: Optional[User] = None


async def _get_or_create_local_user(session: AsyncSession) -> User:
    """Return the implicit local-mode user, creating it on first call.

    The user object is cached in-memory so subsequent requests skip
    the database entirely.  ``session.merge()`` re-attaches the cached
    instance to the current session to avoid DetachedInstanceError.
    """
    global _local_user_cache
    if _local_user_cache is not None:
        return cast(User, await session.merge(_local_user_cache))
    result = await session.execute(select(User).order_by(User.id).limit(1))
    user = cast(Optional[User], result.scalar_one_or_none())
    if not user:
        user = User(username="local", principal_kind=PRINCIPAL_KIND_HUMAN)
        session.add(user)
        await session.commit()
        await session.refresh(user)
    _local_user_cache = user
    return user


async def _resolve_user(
    session: AsyncSession,
    api_key: Optional[str] = None,
    token: Optional[str] = None,
    client_host: Optional[str] = None,
    authenticated_subject: Optional[str] = None,
) -> Optional[User]:
    """
    Core authentication logic shared by get_current_user and get_user_from_credentials.

    Returns the authenticated User or None if credentials are invalid.

    ``authenticated_subject`` is populated in managed-auth modes by the
    server's ``EnterpriseEnforcementMiddleware`` after a successful JWT
    decode (it writes the token's ``sub`` claim to
    ``request.state.authenticated_subject``). OSS trusts that handoff
    rather than decoding JWTs itself — Phase 2 of v0.4.1 deleted the
    OSS-side decode primitives.
    """
    # 0. Local mode: implicit user identity (single-user, no login needed)
    if is_local():
        if blocks_local_network_client(client_host):
            logger.warning(
                "Local mode: rejected implicit-user request from non-loopback host %r",
                client_host,
            )
            return None
        return await _get_or_create_local_user(session)

    # If system-key auth is disabled, ignore APP_API_KEY for dependency auth.
    # This preserves extension loopback fallback behavior when stale keys are present
    # in local storage, while gateway auth still blocks non-loopback requests.
    if api_key == settings.api_key and not security.is_system_api_key_auth_enabled():
        api_key = None
    has_credentials = bool(api_key or token)

    # 1. API Key Auth (Machine-to-Machine / Cloud Node)
    if api_key:
        # Fast path: global system key
        if api_key == settings.api_key:
            if not security.is_system_api_key_auth_enabled():
                return None
            # Map to a real DB user instead of a synthetic superuser so auth
            # honors actual account state/permissions in non-local modes.
            result = await session.execute(select(User).where(User.is_active.is_(True)).order_by(User.id).limit(1))
            return cast(Optional[User], result.scalar_one_or_none())

        # Check cache first (avoids expensive bcrypt on every request)
        cached_user_id = security._get_cached_user_id(api_key)
        if cached_user_id is not None:
            result = await session.execute(select(User).where(User.id == cached_user_id, User.is_active.is_(True)))
            user = cast(Optional[User], result.scalar_one_or_none())
            if user:
                return user

        authenticator = get_extra_user_api_key_authenticator()
        if authenticator is not None:
            authenticated_user_id = await authenticator(api_key, session)
            if authenticated_user_id is not None:
                result = await session.execute(
                    select(User).where(User.id == authenticated_user_id, User.is_active.is_(True))
                )
                user = cast(Optional[User], result.scalar_one_or_none())
                if user:
                    security._cache_api_key(api_key, user.id)
                    return user

    # 2. JWT handoff — the server's EnterpriseEnforcementMiddleware decoded
    # the Bearer token and stamped request.state.authenticated_subject.
    # OSS just loads the user by that id.
    subject_id: Optional[int] = None
    if authenticated_subject is not None:
        try:
            subject_id = int(authenticated_subject)
        except (TypeError, ValueError):
            subject_id = None

    # 2b. WebSocket fallback: the request-scope stamp isn't available on
    # the WS path. If a raw token was presented, first run the server-injected
    # validator (enforces expiry, revocation, active account). Fall back to the
    # legacy subject resolver only when no validator is injected.
    if subject_id is None and token:
        validator = get_extra_bearer_token_validator()
        if validator is not None:
            validated_payload = await validator(token)
            if validated_payload is None:
                return None
            sub = validated_payload.get("sub")
            if sub is not None:
                try:
                    subject_id = int(sub)
                except (TypeError, ValueError):
                    subject_id = None
        else:
            bearer_resolver = get_extra_bearer_token_resolver()
            if bearer_resolver is not None:
                subject_id = await bearer_resolver(token)

    if subject_id is not None:
        result = await session.execute(select(User).where(User.id == subject_id, User.is_active.is_(True)))
        user = cast(Optional[User], result.scalar_one_or_none())
        if user:
            return user

    # 3. Explicit product fallback: allow implicit local identity only when no
    # credentials were provided AND the client is loopback (defense-in-depth;
    # gateway middleware already enforces this, but we double-check here).
    if allows_implicit_loopback_identity() and not has_credentials:
        # Audit Item 4: a missing client host must be treated as
        # NOT-loopback, not as "skip the loopback check".  Previously
        # ``client_host is None`` fell through to the implicit grant, so
        # any caller that resolved the user without threading the host
        # (e.g. the public /config route) silently obtained local
        # identity in extension mode.  Only an affirmatively-loopback host
        # may receive the implicit local identity.
        if client_host is None or not is_loopback(client_host):
            logger.warning(
                "Product policy: rejected credential-free request from non-loopback/unknown host %r",
                client_host,
            )
            return None
        logger.debug(
            "Product policy: granting implicit local identity to loopback client %r",
            client_host,
        )
        return await _get_or_create_local_user(session)

    return None


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
    token: Optional[str] = Depends(security.get_bearer_token_optional),
    api_key: Optional[str] = Depends(api_key_header),
) -> User:
    """FastAPI dependency that returns the authenticated user or raises 401."""
    from spectra_sherpa.app.services.execution_snapshot import mark_api_key_request

    mark_api_key_request(bool(api_key))
    user = await _resolve_user(
        session,
        api_key=api_key,
        token=token,
        client_host=security.get_client_host(request),
        authenticated_subject=getattr(request.state, "authenticated_subject", None),
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if hasattr(user, "is_active") and not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account disabled",
        )
    return user


async def get_current_actor(
    current_user: User = Depends(get_current_user),
) -> CurrentActor:
    """Narrow actor dependency for OSS compatibility surfaces."""
    return cast(CurrentActor, current_user)


def demo_guard(capability: str):
    """Factory for demo mode route guards. Checks the injected DemoPolicy."""

    def _guard():
        if app_config.site_profile == "demo":
            from spectra_sherpa.app.contracts.demo_policy import get_demo_policy

            policy = get_demo_policy()
            if capability in policy.disabled_capabilities:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This feature is not available in demo mode.",
                )

    return _guard


def enforce_demo_execution_quota(user_id: int | None) -> None:
    """Atomically check-and-consume one demo execution slot; 429 if exhausted.

    Audit Item 2: every workflow-execution entrypoint must call this so
    the advertised per-session demo limit is actually enforced.  No-op
    (and no consumption) outside demo / when no provider is installed.
    """
    from spectra_sherpa.app.contracts.demo_policy import consume_demo_execution_quota

    allowed, remaining = consume_demo_execution_quota(user_id)
    if not allowed:
        # Use the structured shape the server-side gate emits so the SPA's
        # 429 handler can refresh the banner with rolling-window limits
        # (limit_per_hour / limit_per_day) instead of the old
        # single-counter ``{remaining, limit}`` shape.
        from spectra_sherpa.app.contracts.demo_policy import demo_limit_error_detail

        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=demo_limit_error_detail("execution", remaining),
        )


def reserve_demo_upload_quota_or_429(user_id: int | None) -> bool:
    """Reserve one demo upload slot; return True when a reservation exists.

    This remains a no-op in OSS/non-demo modes because the default contract
    provider allows unlimited uploads and returns a negative sentinel.
    """
    from spectra_sherpa.app.contracts.demo_policy import reserve_demo_upload_quota

    allowed, remaining = reserve_demo_upload_quota(user_id)
    if not allowed:
        from spectra_sherpa.app.contracts.demo_policy import demo_limit_error_detail

        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=demo_limit_error_detail("upload", remaining),
        )
    return 0 <= remaining < 999999


def consume_reserved_demo_upload_quota_if_needed(user_id: int | None, reserved: bool) -> None:
    """Count a successful upload against a previously reserved slot."""
    if not reserved:
        return
    from spectra_sherpa.app.contracts.demo_policy import consume_reserved_demo_upload_quota

    consume_reserved_demo_upload_quota(user_id)


def release_demo_upload_quota_reservation_if_needed(user_id: int | None, reserved: bool) -> None:
    """Release a reserved upload slot after failed validation/transaction."""
    if not reserved:
        return
    from spectra_sherpa.app.contracts.demo_policy import release_demo_upload_quota_reservation

    release_demo_upload_quota_reservation(user_id)


def check_demo_capability(capability: str) -> None:
    """Callable guard for use inside handler bodies (not as a Depends).

    Use this when the block is conditional on request data — e.g. only
    when ``initial_data`` is non-empty — rather than on every request
    to the endpoint.
    """
    if app_config.site_profile == "demo":
        from spectra_sherpa.app.contracts.demo_policy import get_demo_policy

        policy = get_demo_policy()
        if capability in policy.disabled_capabilities:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This feature is not available in demo mode.",
            )


# ── Shared entity loading helpers ─────────────────────────────────────
# Use these in route handlers to replace inline load-or-404 boilerplate.


async def require_workflow(
    workflow_id: int,
    user_id: int,
    session: AsyncSession,
    *,
    options: list | None = None,
) -> "Workflow":
    """Load a workflow owned by *user_id*, or raise 404.

    Parameters
    ----------
    options
        SQLAlchemy loader options (e.g. ``selectinload(Workflow.nodes)``).
    """
    from spectra_sherpa.app.models.workflow import Workflow

    query = select(Workflow).where(Workflow.id == workflow_id, Workflow.user_id == user_id)
    if options:
        query = query.options(*options)
    result = await session.execute(query)
    workflow = cast(Optional[Workflow], result.scalar_one_or_none())
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return workflow


async def require_project(
    project_id: int,
    user_id: int,
    session: AsyncSession,
    *,
    operation: "ProjectOperation" = "owner",
) -> "Project":
    """Load a project owned by *user_id*, or raise 404."""
    from spectra_sherpa.app.contracts.project_access import require_project_access
    from spectra_sherpa.app.models.project import Project

    result = await session.execute(
        select(Project)
        .where(Project.id == project_id, Project.deleted_at.is_(None))
        .execution_options(populate_existing=True)
    )
    project = cast(Optional[Project], result.scalar_one_or_none())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await require_project_access(session, user_id, project, operation)
    return project


async def require_experiment(
    experiment_id: int,
    user_id: int,
    session: AsyncSession,
) -> "Experiment":
    """Load an experiment owned by *user_id*, or raise 404."""
    from spectra_sherpa.app.models.experiment import Experiment

    result = await session.execute(
        select(Experiment).where(Experiment.id == experiment_id, Experiment.user_id == user_id)
    )
    experiment = cast(Optional[Experiment], result.scalar_one_or_none())
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return experiment


async def require_local_chat_access(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> None:
    if is_local():
        from spectra_sherpa.app.models.data_egress import UserEgressDefaults

        enabled = await session.scalar(
            select(UserEgressDefaults.allow_llm_chat).where(UserEgressDefaults.user_id == user.id)
        )
        if enabled is False:
            raise HTTPException(status_code=403, detail="Enable Chat Access in Settings to use AI chat.")


async def get_user_from_credentials(
    session: AsyncSession,
    api_key: Optional[str] = None,
    token: Optional[str] = None,
    client_host: Optional[str] = None,
) -> Optional[User]:
    """
    Resolve user from API key or JWT token (for WebSocket auth).

    This is a non-Depends version of get_current_user for use in
    WebSocket handlers where FastAPI dependency injection isn't available.

    Returns None if credentials are invalid (doesn't raise HTTPException).
    """
    return await _resolve_user(session, api_key=api_key, token=token, client_host=client_host)
