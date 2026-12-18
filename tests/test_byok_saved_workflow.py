"""Exercise actual saved PLS steps through both local chat transports."""

import json
from pathlib import Path

import httpx
import pytest
import yaml

from spectra_sherpa.app.core import security
from spectra_sherpa.app.db import session as database
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_edge import WorkflowEdge
from spectra_sherpa.app.models.workflow_node import WorkflowNode
from spectra_sherpa.app.services import basic_chat, byok_reply
from spectra_sherpa.app.services.chat_providers import ChatEndpointConfig
from spectra_sherpa.core.target_authority import TargetAuthority
from tests.test_byok_context import events, local  # noqa: F401
from tests.test_inspection_readers import facts  # noqa: F401


@pytest.mark.parametrize("provider", ["ollama", "anthropic"])
@pytest.mark.parametrize("verbose", [True, False])
async def test_saved_pls_budget_at_transport(facts, local, monkeypatch, provider, verbose):  # noqa: F811
    sessions, issued, _, _, user = facts
    project = issued.identity.project_id
    monkeypatch.setattr(database, "async_session", sessions)
    monkeypatch.setattr(security, "is_egress_enabled", lambda: False)
    monkeypatch.delenv("EGRESS_ENABLED", raising=False)
    config = ChatEndpointConfig(provider, local.url, "fixture", "fixture", True)
    monkeypatch.setattr(basic_chat, "get_config", lambda: config)
    template = Path(__file__).parents[1] / "src/spectra_sherpa/data/templates/pub-peng-2021-walnut-moisture.yaml"
    graph = yaml.safe_load(template.read_text())["template_data"]
    async with sessions() as session:
        sheet = Workflow(name="Test PLS", user_id=user.id, project_id=project)
        session.add(sheet)
        await session.flush()
        for node in graph["nodes"]:
            params = node["parameters"]
            if node["node_type"] == "data.file_load":
                params["target_authority"] = TargetAuthority(
                    column="Moisture", units="%", target_type="continuous", source_digest="b" * 64
                ).model_dump()
                params["file_path"] = "/private/unshared.csv"
            session.add(
                WorkflowNode(
                    workflow_id=sheet.id,
                    node_id=node["node_id"],
                    node_type=node["node_type"],
                    label=node["label"],
                    parameters=params,
                )
            )
        for edge in graph["edges"]:
            session.add(WorkflowEdge(workflow_id=sheet.id, **edge))
        await session.commit()
    sent = []

    async def handler(request):
        sent.append(json.loads(request.content))
        delta = (
            {"type": "content_block_delta", "delta": {"text": "Moisture is in %."}}
            if provider == "anthropic"
            else {"choices": [{"delta": {"content": "Moisture is in %."}}]}
        )
        return httpx.Response(200, text=f"data: {json.dumps(delta)}\n\n")

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    body = dict(
        message="解释模型的预测误差和单位。",
        interactive=True,
        verbose=verbose,
        max_paragraphs=1,
        workbench_view=dict(screen="workflow", project_id=project, workflow_id=sheet.id),
    )
    result = await events(body, user.id)
    assert len(sent) == 1, result
    assert result[-2] == dict(type="chunk", text="Moisture is in %.")

    def size(payload):
        return (
            sum(len(m["content"].encode()) for m in payload["messages"])
            + len(payload.get("system", "").encode())
            + payload["max_tokens"]
            + byok_reply._CONTEXT_OVERHEAD
        )

    full = size(sent[-1])
    assert len(graph["nodes"]) == 8

    def verify(payload):
        system = payload.get("system") or payload["messages"][0]["content"]
        assert all(step["node_id"] + " · " + step["node_type"] in system for step in graph["nodes"])
        assert all(item in system for item in ("← partition_1", "Moisture", "%", "n_components=3", "get_run_settings"))
        assert "unshared.csv" not in str(payload)
        assert "b" * 64 not in str(payload)
        assert payload["messages"][-1]["content"] == body["message"]
        assert ("plain language" in system) is verbose
        if not verbose:
            assert "1 short paragraph" in system

    verify(sent[-1])
    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", str(full - 1))
    await events(body, user.id)
    assert len(sent) == 2
    compact = size(sent[-1])
    assert compact < full
    verify(sent[-1])
    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", str(compact))
    await events(body, user.id)
    assert len(sent) == 3 and size(sent[-1]) == compact
    for limit in (str(compact - 1), "bad", "0"):
        monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", limit)
        refusal = await events(body, user.id)
        assert refusal[1]["text"] == byok_reply.CONTEXT_TOO_SMALL
        assert len(sent) == 3

    # Keep this selection and question intact when a prior answer no longer fits.
    total = full + len((body["message"] + "Moisture is in %.").encode())
    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", str(total))
    followup = await events(dict(body, continuation=result[-1]["continuation"]), user.id)
    assert len(sent) == 4 and size(sent[-1]) == total
    assert sent[-1]["messages"][-2] == dict(role="assistant", content="Moisture is in %.")
    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", str(total - 1))
    await events(dict(body, continuation=followup[-1]["continuation"]), user.id)
    assert len(sent) == 5 and size(sent[-1]) == full
    assert all(m["role"] != "assistant" for m in sent[-1]["messages"])
    verify(sent[-1])
    monkeypatch.setenv("EGRESS_ENABLED", "false")
    refused = await events(body, user.id)
    assert refused[0]["text"] == byok_reply.PRIVACY_BLOCKED and len(sent) == 5
