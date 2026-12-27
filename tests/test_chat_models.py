"""The release's chat model list, and what one request sends for a listed or unlisted model."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from spectra_sherpa.app.services import basic_chat, byok_reply
from spectra_sherpa.app.services.chat_providers import ChatEndpointConfig, ChatRequest, get_chat_provider
from spectra_sherpa.core import chat_models
from spectra_sherpa.core.chat_models import PRESETS, REASONING_TOKENS, current_model, preset_for, request_limits

OPENAI, DEEPSEEK = "https://api.openai.com/v1", "https://api.deepseek.com/v1"
AFTER = date(2027, 2, 1)


def test_every_preset_is_usable():
    assert chat_models.default_preset().id in PRESETS
    for preset in PRESETS.values():
        ids = [model.id for model in preset.models]
        assert len(ids) == len(set(ids))
        assert preset.default_model in (ids or [""])
        assert get_chat_provider(preset.transport).request_url(preset.base_url).startswith(preset.base_url)
        assert preset_for(preset.transport, preset.base_url) is preset
        for name, entry in preset.retired.items():
            date.fromisoformat(entry["after"])
            # A retired name is never offered, and its replacement always is.
            assert name not in ids and entry["replacement"] in ids


def test_a_retired_name_is_replaced_only_at_its_own_vendor_and_only_once_it_stops_working():
    assert current_model("openai_compatible", DEEPSEEK, "deepseek-chat", today=AFTER) == "deepseek-flash"
    assert current_model("openai_compatible", "https://api.deepseek.com", "", today=AFTER) == "deepseek-flash"
    assert current_model("openai_compatible", OPENAI, "gpt-4o", today=date(2027, 1, 14)) == "gpt-4o"
    assert current_model("openai_compatible", OPENAI, "gpt-4o", today=date(2027, 1, 15)) == "gpt-6-luna"
    # A proxy or a local server can still serve that name, even with a vendor name in its path.
    for url in ("https://proxy.example/api.deepseek.com/v1", "http://localhost:8080/v1", "not a url"):
        assert current_model("openai_compatible", url, "deepseek-chat", today=AFTER) == "deepseek-chat"
    assert current_model("openai_compatible", OPENAI, "a-model-released-later", today=AFTER) == "a-model-released-later"
    assert current_model("ollama", "http://localhost:11434/v1", "") == ""


def test_short_answers_keep_room_for_models_that_always_reason():
    def limits(transport, url, model):
        return request_limits(transport, url, model, 256)

    assert limits("openai_compatible", OPENAI, "gpt-6-luna") == {
        "max_completion_tokens": 256,
        "reasoning_effort": "none",
    }
    assert limits("openai_compatible", OPENAI, "gpt-6.3-astra") == {
        "max_completion_tokens": 256 + REASONING_TOKENS,
        "reasoning_effort": "low",
    }
    assert limits("openai_compatible", OPENAI, "unlisted") == {"max_completion_tokens": 256 + REASONING_TOKENS}
    assert limits("openai_compatible", DEEPSEEK, "deepseek-flash") == {
        "max_tokens": 256,
        "thinking": {"type": "disabled"},
    }
    assert limits("anthropic", "https://api.anthropic.com", "claude-sonnet-5-6") == {
        "max_tokens": 256 + REASONING_TOKENS
    }
    # Unknown servers get only the field that every one of them understands.
    assert limits("openai_compatible", "https://proxy.example/v1", "gpt-6-luna") == {"max_tokens": 256}
    assert limits("ollama", "http://localhost:11434/v1", "qwen3") == {"max_tokens": 256}


def _provider_answers(monkeypatch, handler):
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(basic_chat.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, ("1.1.1.1", 0))])


@pytest.mark.asyncio
async def test_connection_test_uses_the_same_model_settings_as_chat(monkeypatch):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    _provider_answers(monkeypatch, handler)
    ok, message = await basic_chat.test_connection(OPENAI, "test-key", "gpt-6.2-sol", provider="openai_compatible")
    assert ok, message
    assert sent[0]["max_completion_tokens"] == 8 + REASONING_TOKENS and "max_tokens" not in sent[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider", "url", "path"),
    [
        ("openai_compatible", OPENAI, "/v1/models"),
        ("anthropic", "https://api.anthropic.com", "/v1/models"),
        ("ollama", "http://localhost:11434/v1", "/v1/models"),
    ],
)
async def test_each_transport_lists_its_chat_models(monkeypatch, provider, url, path):
    requests = []
    rows = [
        {"id": "models/new-model"},
        {"id": "text-embedding-3"},
        {"id": "gone", "shutdown_date": "2020-01-01"},
        {"id": "bad\nname"},
        {"id": 7},
        "nonsense",
        {"id": "new-model"},
        {"id": "library/qwen3:8b"},
    ]

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": rows})

    _provider_answers(monkeypatch, handler)
    found = await basic_chat.list_models(url, "test-key", provider=provider, allow_private_endpoint=True)
    assert found == ["new-model", "library/qwen3:8b"]
    assert requests[0].method == "GET" and requests[0].url.path == path
    if provider == "ollama":
        assert "authorization" not in requests[0].headers


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(401, text="secret detail"), "Check the API key"),
        (httpx.Response(302, headers={"location": "http://169.254.169.254/"}), "HTTP 302"),
        (httpx.Response(200, text="<html>"), "no readable model list"),
        (httpx.Response(200, json=[]), "no readable model list"),
    ],
)
async def test_an_unreadable_model_list_says_why_without_provider_text(monkeypatch, response, message):
    _provider_answers(monkeypatch, lambda request: response)
    with pytest.raises(ValueError, match=message) as caught:
        await basic_chat.list_models(OPENAI, "test-key", provider="openai_compatible")
    assert "secret detail" not in str(caught.value)


@pytest.mark.asyncio
async def test_a_model_list_needs_a_key_and_a_permitted_address(monkeypatch):
    _provider_answers(monkeypatch, lambda request: pytest.fail("no request may leave"))
    with pytest.raises(ValueError, match="Enter the API key"):
        await basic_chat.list_models(OPENAI, "", provider="openai_compatible")
    monkeypatch.setattr(basic_chat.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, ("127.0.0.1", 0))])
    with pytest.raises(ValueError, match="private"):
        await basic_chat.list_models("http://localhost:11434/v1", "", provider="ollama")


@pytest.mark.asyncio
async def test_model_list_route_never_sends_a_saved_key_to_another_endpoint(monkeypatch):
    from starlette.requests import Request

    from spectra_sherpa.app.api.v1.routes import config as routes
    from spectra_sherpa.app.core import mode_policy

    monkeypatch.setattr(mode_policy, "is_local", lambda: True)
    monkeypatch.setattr(routes, "_can_manage_byo_chat", lambda request: True)
    saved = ChatEndpointConfig("openai_compatible", DEEPSEEK, "saved-key", "deepseek-flash")
    monkeypatch.setattr(basic_chat, "get_config", lambda: saved)
    keys = []

    async def listed(url, key, **_kwargs):
        keys.append(key)
        return ["a"]

    monkeypatch.setattr(basic_chat, "list_models", listed)
    http = Request({"type": "http", "headers": []})
    for url in (DEEPSEEK + "/", OPENAI):
        body = routes.ByoChatConfigRequest(endpoint_url=url)
        assert (await routes.list_byo_chat_models(body, http, SimpleNamespace(id=1))).models == ["a"]
    assert keys == ["saved-key", ""]


def test_only_an_allowed_unknown_server_may_have_no_key(monkeypatch):
    def configured(provider, url, private, model="m"):
        return basic_chat.is_configured(ChatEndpointConfig(provider, url, "", model, private))

    assert configured("openai_compatible", "http://localhost:8080/v1", True)
    assert not configured("openai_compatible", "http://localhost:8080/v1", False)
    assert not configured("openai_compatible", OPENAI, True)
    assert not configured("anthropic", "http://localhost:8080", True)
    assert not configured("ollama", "http://localhost:11434/v1", True, model="")


def test_a_local_ollama_model_has_a_default_context_limit(monkeypatch):
    monkeypatch.delenv("SPECTRA_BYOK_CONTEXT_TOKENS", raising=False)
    config = ChatEndpointConfig("ollama", "http://localhost:11434/v1", "", "qwen3", True)
    monkeypatch.setattr(basic_chat, "get_config", lambda: config)
    assert byok_reply.fits_context("x" * 4_000, "Why?", 256)
    assert not byok_reply.fits_context("x" * 9_000, "Why?", 256)
    # The user states the model's real context, for example after raising num_ctx.
    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", "32768")
    assert byok_reply.fits_context("x" * 9_000, "Why?", 256)
    monkeypatch.delenv("SPECTRA_BYOK_CONTEXT_TOKENS")
    hosted = ChatEndpointConfig("openai_compatible", OPENAI, "k", "gpt-6-luna")
    monkeypatch.setattr(basic_chat, "get_config", lambda: hosted)
    assert byok_reply.fits_context("x" * 90_000, "Why?", 256)


def test_the_request_body_carries_the_catalog_settings():
    config = ChatEndpointConfig("openai_compatible", OPENAI, "k", "gpt-6-luna")
    provider = get_chat_provider("openai_compatible")
    limits = request_limits(config.provider, config.url, config.model, 256)
    assert limits["reasoning_effort"] == "none"
    assert ChatRequest("q", False, 1, None, max_tokens=256).max_tokens == 256
    assert provider.request_url(PRESETS["gemini"].base_url).endswith("/v1beta/openai/chat/completions")
