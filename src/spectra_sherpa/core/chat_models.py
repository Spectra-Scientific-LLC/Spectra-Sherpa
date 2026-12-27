"""The chat providers and models offered in this release.

``data/chat_models_v1.json`` is the only list. The Workbench reads the same
file, so a release refresh is one edit. Model names a user types, or that a
provider reports, are always accepted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from importlib.resources import files
from typing import Any
from urllib.parse import urlsplit

CHAT_MODELS_SCHEMA = "spectrasherpa.chat-models/1"
_PATH = files("spectra_sherpa.data").joinpath("chat_models_v1.json")

# Some models always think before they answer, and providers count that against
# the output limit. Reserve room so that a short answer is not cut off empty.
REASONING_TOKENS = 8_000


@dataclass(frozen=True)
class ChatModel:
    id: str
    label: str
    request: dict[str, Any]
    reasoning: bool


@dataclass(frozen=True)
class ChatProviderPreset:
    id: str
    label: str
    transport: str
    base_url: str
    token_limit_field: str
    default_model: str
    models: tuple[ChatModel, ...]
    retired: dict[str, dict[str, str]]

    def model(self, model_id: str) -> ChatModel | None:
        return next((model for model in self.models if model.id == model_id), None)


def _load() -> tuple[str, dict[str, ChatProviderPreset]]:
    raw = json.loads(_PATH.read_text(encoding="utf-8"))
    if raw.get("schema_version") != CHAT_MODELS_SCHEMA:
        raise RuntimeError("Chat model catalog schema is unsupported")
    presets = {}
    for entry in raw["providers"]:
        presets[entry["id"]] = ChatProviderPreset(
            id=entry["id"],
            label=entry["label"],
            transport=entry["transport"],
            base_url=entry["base_url"],
            token_limit_field=entry["token_limit_field"],
            default_model=entry["default_model"],
            models=tuple(ChatModel(**model) for model in entry["models"]),
            retired=entry["retired"],
        )
    return raw["default_provider"], presets


_DEFAULT_PROVIDER, PRESETS = _load()


def default_preset() -> ChatProviderPreset:
    return PRESETS[_DEFAULT_PROVIDER]


def preset_for(transport: str, endpoint_url: str) -> ChatProviderPreset | None:
    """The vendor behind an endpoint. A proxy on another host is nobody's preset."""
    try:
        host = (urlsplit(endpoint_url.strip()).hostname or "").lower()
    except ValueError:
        return None
    for preset in PRESETS.values():
        if preset.transport == transport and (
            transport == "ollama" or host == (urlsplit(preset.base_url).hostname or "").lower()
        ):
            return preset
    return None


def current_model(transport: str, endpoint_url: str, model: str, *, today: date | None = None) -> str:
    """Replace a saved name that its provider has shut down, and nothing else."""
    model = model.strip()
    preset = preset_for(transport, endpoint_url)
    if preset is None:
        return model
    retired = preset.retired.get(model)
    if retired and (today or date.today()) > date.fromisoformat(retired["after"]):
        return retired["replacement"]
    return model or preset.default_model


def request_limits(transport: str, endpoint_url: str, model: str, answer_tokens: int) -> dict[str, Any]:
    """Output limit and reasoning settings for one request."""
    preset = preset_for(transport, endpoint_url)
    if preset is None or transport == "ollama":
        return {"max_tokens": answer_tokens}
    known = preset.model(model)
    # An unlisted model of a hosted vendor may think by default. The limit is a ceiling, not a target.
    reserve = REASONING_TOKENS if known is None or known.reasoning else 0
    return {preset.token_limit_field: answer_tokens + reserve, **(known.request if known else {})}
