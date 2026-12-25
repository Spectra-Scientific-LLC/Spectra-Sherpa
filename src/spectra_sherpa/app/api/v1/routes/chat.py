"""OSS-only BYO chat streaming endpoint.

Capability-gated behind ``CHAT_ASSISTANT``. This is deliberately
NOT under ``/api/v1/llm/*`` so the OSS/server boundary is visible by URL prefix.
The ``chatAssistant`` capability is enabled whenever the BYO chat endpoint is
configured (see ``routes/config.py`` ``has_llm or byo_chat_configured()``).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from typing import TypedDict

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from starlette.types import Send

from spectra_sherpa.app.api.deps import get_current_user, require_local_chat_access
from spectra_sherpa.app.contracts.capabilities import CHAT_ASSISTANT
from spectra_sherpa.app.services import basic_chat, byok_followup, byok_reply
from spectra_sherpa.app.services.byok_evidence import InspectionRefused, WorkbenchView, read_workbench_evidence
from spectra_sherpa.app.services.chat_providers import ChatEndpointConfig
from spectra_sherpa.app.services.chat_providers.base import ChatContextLimitError, ChatOutputLimitError
from spectra_sherpa.app.services.inspection_grants import InspectionAccessDenied

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat")

_chat_limiter = basic_chat.chat_limiter


class _ChatOptions(TypedDict, total=False):
    evidence_prompt: str
    expected_config: ChatEndpointConfig
    before_disclosure: Callable[[], Awaitable[None]]
    interactive_verbose: bool
    previous_turn: tuple[str, str]


class _ChatResponse(StreamingResponse):
    async def stream_response(self, send: Send) -> None:
        # A disconnect during send leaves the generator suspended at yield.
        # Close it in its original task so the exchange context can be reset.
        try:
            await super().stream_response(send)
        finally:
            close = getattr(self.body_iterator, "aclose", None)
            if close is not None:
                with anyio.CancelScope(shield=True):
                    await close()


def _followup_options(user, project, config, view, evidence, metadata, continuation, message, output_tokens, options):
    from spectra_sherpa.app.db.session import async_session
    from spectra_sherpa.app.services.inspection_grants import _require_live_access

    async def check_followup():
        async with async_session() as session:
            try:
                await require_local_chat_access(user, session)
            except HTTPException as exc:
                raise InspectionRefused("privacy_denied") from exc
            await _require_live_access(session, user.id, project)
        if evidence is not None:
            await evidence.revalidate(async_session)

    options.update(expected_config=config, before_disclosure=check_followup)
    selection = [
        view.model_dump() if view else None,
        evidence.facts if evidence else None,
        evidence.prediction if evidence else None,
        evidence.settings if evidence else None,
        metadata if view is None else None,
    ]
    identity = byok_followup.scope(user.id, project, config, json.dumps(selection, sort_keys=True))
    previous = byok_followup.recall(continuation, identity)
    if previous and byok_reply.fits_context(
        options.get("evidence_prompt", ""), message + "".join(previous), output_tokens
    ):
        options["previous_turn"] = previous
    return identity


def _paragraph_limit(body: dict) -> int:
    try:
        return max(1, min(6, int(body.get("max_paragraphs", 2))))
    except (TypeError, ValueError):
        return 2


@router.post(
    "/stream",
    dependencies=[Depends(require_local_chat_access)],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["message"],
                        "properties": {
                            "message": {"type": "string", "minLength": 1, "maxLength": basic_chat.MAX_INPUT_CHARS},
                            "metadata": {"type": ["object", "null"], "additionalProperties": True},
                            "project_id": {"type": "integer", "minimum": 1},
                            "interactive": {"type": "boolean"},
                            "continuation": {"type": "string", "maxLength": 32},
                            "verbose": {"type": "boolean"},
                            "max_paragraphs": {"type": "integer", "minimum": 1, "maximum": 6},
                            "max_tokens": {"type": ["integer", "null"], "minimum": 1, "maximum": 4096},
                            "workbench_view": {"anyOf": [WorkbenchView.model_json_schema(), {"type": "null"}]},
                        },
                    }
                }
            },
        }
    },
)
async def chat_stream(
    request: Request,
    user=Depends(get_current_user),
):
    """Stream a local BYOK reply with optional one-turn follow-up context.

    Returns 503 when the BYO chat endpoint is not configured — which is
    exactly when the ``chatAssistant`` capability is disabled in ``/config``.
    The frontend checks the capability flag before showing the chat UI, so
    in practice this only fires on direct API calls when the endpoint is missing.
    """
    from spectra_sherpa.app.core.mode_policy import is_local

    if not is_local():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found.",
        )

    if not basic_chat.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "capability_unavailable",
                "capability": CHAT_ASSISTANT,
                "message": "Configure BYO Chat in Settings. Advanced setup can use environment variables.",
            },
        )
    user_key = f"user:{getattr(user, 'id', None) or 'anonymous'}"
    if not _chat_limiter.allow(user_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Chat rate limit reached. Try again later.",
        )

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Invalid chat request.")
    try:
        view = WorkbenchView.model_validate(body["workbench_view"]) if body.get("workbench_view") is not None else None
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid Workbench selection.") from exc
    message = body.get("message", "")
    if not message:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Missing 'message' field.",
        )
    if not isinstance(message, str) or len(message) > basic_chat.MAX_INPUT_CHARS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Chat message is too long.",
        )
    verbose = bool(body.get("verbose", True))
    max_paragraphs = _paragraph_limit(body)
    max_tokens = body.get("max_tokens")
    if max_tokens is not None and (
        isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or not 1 <= max_tokens <= 4096
    ):
        raise HTTPException(status_code=422, detail="max_tokens must be an integer from 1 to 4096.")
    metadata = body.get("metadata", None)

    interactive = body.get("interactive") is True
    project = view.project_id if view else body.get("project_id")
    if project is not None and (type(project) is not int or project < 1):
        raise HTTPException(422, "Invalid project.")
    continuation = body.get("continuation", "")
    if not isinstance(continuation, str) or len(continuation) > 32:
        raise HTTPException(422, "Invalid continuation.")
    config = basic_chat.get_config()
    cap = byok_reply.VERBOSE_TOKENS if verbose else byok_reply.BRIEF_TOKENS

    def _event(kind, **fields):
        return f"data: {json.dumps({'type': kind, **fields})}\n\n"

    async def _generate():
        options: _ChatOptions = {}
        identity = None
        answer = ""
        evidence = None
        output_tokens = max_tokens
        try:
            if view is not None:
                from spectra_sherpa.app.db.session import async_session

                if (view.screen == "results" and byok_reply.needs_pair(message)) or (
                    view.screen == "compare" and view.run_ids is None
                ):
                    yield _event("notice", text=byok_reply.CHOOSE_PAIR)
                    yield _event("done")
                    return
                if view.screen == "dataset" and view.dataset_id is None:
                    yield _event("notice", text=byok_reply.DATASET_NOT_READY)
                    yield _event("done")
                    return
                evidence = await read_workbench_evidence(async_session, user.id, view)
                if evidence.facts:
                    await evidence.revalidate(async_session)
                    facts = byok_reply.reply_facts(evidence)
                    output_tokens = min(max_tokens or cap, cap)
                    prompt = byok_reply.explanation_prompt(
                        evidence, facts, message, output_tokens, verbose=verbose, max_paragraphs=max_paragraphs
                    )
                    if prompt is None:
                        yield _event("facts", lines=facts)
                        yield _event("notice", text=byok_reply.CONTEXT_TOO_SMALL)
                        yield _event("done")
                        return

                    async def recheck():
                        await evidence.revalidate(async_session)

                    options = {
                        "evidence_prompt": prompt,
                        "expected_config": config,
                        "before_disclosure": recheck,
                    }
                    yield _event("facts", lines=facts, provider=config.provider, model=config.model)
            if interactive:
                options["interactive_verbose"] = verbose
                output_tokens = min(output_tokens or cap, cap)
                if project is not None:
                    identity = _followup_options(
                        user, project, config, view, evidence, metadata, continuation, message, output_tokens, options
                    )
            async with aclosing(
                basic_chat.stream_chat(
                    message,
                    verbose=verbose,
                    max_paragraphs=max_paragraphs,
                    metadata=metadata if view is None else None,
                    exchange_owner=user.id,
                    max_tokens=output_tokens,
                    **options,
                )
            ) as stream:
                async for chunk in stream:
                    if identity and len(answer) < byok_followup.MAX_CHARS:
                        answer += chunk[: byok_followup.MAX_CHARS - len(answer)]
                    yield f"data: {json.dumps({'type': 'chunk', 'text': chunk})}\n\n"
            if identity and answer:
                from spectra_sherpa.app.contracts.scientific_query import is_refusal

                if not is_refusal(answer):
                    token = byok_followup.remember(identity, message, answer)
                    yield _event("done", continuation=token)
                    return
            yield _event("done")
        except (InspectionRefused, InspectionAccessDenied) as exc:
            detail = {
                "privacy_denied": byok_reply.PRIVACY_BLOCKED,
                "configuration_changed": byok_reply.CONFIG_CHANGED,
            }.get(getattr(exc, "code", ""), byok_reply.SCOPE_UNAVAILABLE)
            yield _event("notice", text=detail)
            yield _event("done")
        except ChatContextLimitError:
            yield _event("error", detail=byok_reply.PROVIDER_CONTEXT_EXCEEDED)
        except ChatOutputLimitError:
            detail = "The model stopped at its output limit. Regenerate or ask a narrower question."
            yield f"data: {json.dumps({'type': 'error', 'detail': detail})}\n\n"
        except ValueError as exc:
            # ``ValueError`` from ``basic_chat`` carries operator-facing config
            # errors. Keep exception content out of both logs and the response:
            # a provider exception may contain an authenticated URL.
            logger.warning("BYO chat configuration error (%s)", type(exc).__name__)
            _public_detail = "Chat endpoint is not configured or unreachable."
            yield f"data: {json.dumps({'type': 'error', 'detail': _public_detail})}\n\n"
        except Exception as exc:
            logger.warning("BYO chat stream failed (%s)", type(exc).__name__)
            yield f"data: {json.dumps({'type': 'error', 'detail': 'Chat request failed'})}\n\n"

    return _ChatResponse(_generate(), media_type="text/event-stream")


def _local_history_access(request: Request) -> None:
    from spectra_sherpa.app.core.mode_policy import is_local, is_loopback
    from spectra_sherpa.app.core.security import get_client_host

    if not is_local() or not is_loopback(get_client_host(request)):
        raise HTTPException(status_code=404, detail="Not found.")


@router.get("/exchanges")
async def exchanges(request: Request, user=Depends(get_current_user)):
    """Return only this local user's bounded, redacted process history."""
    _local_history_access(request)
    from spectra_sherpa.app.services.chat_exchange import history

    return {"exchanges": history(user.id), "retention": "Last 20 exchanges; cleared when the backend exits."}


@router.delete("/exchanges", status_code=204)
async def clear_exchanges(request: Request, user=Depends(get_current_user)):
    _local_history_access(request)
    from spectra_sherpa.app.services.chat_exchange import clear

    clear(user.id)
