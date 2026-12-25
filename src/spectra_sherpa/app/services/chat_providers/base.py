"""Shared local-assistance transport types."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Protocol

import anyio
import httpx


@asynccontextmanager
async def provider_response(url: str, body: dict, headers: dict[str, str]) -> AsyncIterator[httpx.Response]:
    """Keep network reads cancellable and finish closing both HTTP contexts on disconnect."""
    stack = AsyncExitStack()
    try:
        client = await stack.enter_async_context(httpx.AsyncClient(timeout=120.0, trust_env=False))
        response = await stack.enter_async_context(client.stream("POST", url, json=body, headers=headers))
        yield response
    finally:
        with anyio.CancelScope(shield=True):
            await stack.aclose()


class ChatContextLimitError(ValueError):
    """The endpoint explicitly reported an input context overflow."""


def check_provider_error(payload: object) -> None:
    """Classify structured HTTP and stream errors without exposing provider text."""
    if not isinstance(payload, dict) or not payload.get("error"):
        return
    error = payload["error"]
    if isinstance(error, dict):
        message = str(error.get("message", "")).lower()
        if (
            error.get("code") == "context_length_exceeded"
            or error.get("type") == "context_length_exceeded"
            or message.startswith(("prompt is too long", "this model's maximum context length"))
        ):
            raise ChatContextLimitError("Provider context window exceeded")
    raise ValueError("Chat provider reported an error")


def check_http_context(status: int, content: bytes) -> None:
    if status not in (400, 413, 422):
        return
    try:
        payload = json.loads(content)
    except (ValueError, RecursionError):
        return
    check_provider_error(payload)


class ChatOutputLimitError(ValueError):
    """The provider finished because its output token ceiling was reached."""


@dataclass(frozen=True)
class ChatEndpointConfig:
    """A user-controlled local-assistance endpoint, never a managed service."""

    provider: str
    url: str
    key: str
    model: str
    allow_private_endpoint: bool = False


@dataclass(frozen=True)
class ChatRequest:
    message: str
    verbose: bool
    max_paragraphs: int
    metadata: dict | None
    system_prompt: str | None = None
    max_tokens: int | None = None
    bounded_explanation: bool = False
    previous_turn: tuple[str, str] | None = None

    def user_messages(self) -> list[dict[str, str]]:
        messages = []
        if self.previous_turn:
            question, answer = self.previous_turn
            messages.extend([{"role": "user", "content": question}, {"role": "assistant", "content": answer}])
        return [*messages, {"role": "user", "content": self.message}]


class ChatProvider(Protocol):
    """Protocol implemented by a supported plain-HTTP provider family."""

    id: str
    requires_key: bool

    def request_url(self, endpoint_url: str) -> str:
        """Canonical request URL from the configured provider base URL."""

    def stream(self, config: ChatEndpointConfig, request: ChatRequest, request_url: str) -> AsyncIterator[str]:
        """Yield provider text deltas from an SSE response."""

    async def test_connection(self, config: ChatEndpointConfig, request_url: str) -> tuple[bool, str]:
        """Perform a minimal, non-streaming provider-specific validation request."""
