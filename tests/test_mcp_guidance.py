"""Generic guidance is registered once and served unchanged as MCP prompts."""

import pytest

from spectra_sherpa.mcp.guidance import GUIDANCE, guidance_prompt_handlers, register_guidance
from spectra_sherpa.mcp.registry import MCPRegistry


def test_guidance_names_only_operations_that_exist():
    from spectra_sherpa.app.services.inspection_bridge import ARGUMENT_MODELS

    for prompt in GUIDANCE:
        named = {word.strip(",.()") for word in prompt.text.split() if "_" in word and word.islower()}
        operations = {word for word in named if word in ARGUMENT_MODELS or word.startswith(("list_", "get_"))}
        assert operations <= set(ARGUMENT_MODELS), operations - set(ARGUMENT_MODELS)


def test_registration_is_stable():
    registry = MCPRegistry()
    register_guidance(registry)
    register_guidance(registry)


async def test_prompts_are_listed_and_delivered():
    pytest.importorskip("mcp")
    from types import SimpleNamespace

    list_prompts, get_prompt = guidance_prompt_handlers()
    listed = await list_prompts(None, None)
    assert [prompt.name for prompt in listed.prompts] == [prompt.name for prompt in GUIDANCE]
    delivered = await get_prompt(None, SimpleNamespace(name=GUIDANCE[0].name))
    assert delivered.messages[0].content.text == GUIDANCE[0].text
    with pytest.raises(ValueError):
        await get_prompt(None, SimpleNamespace(name="unknown"))
