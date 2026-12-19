import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from spectra_sherpa.app.api.v1.routes import chat
from spectra_sherpa.app.core.config import app_config
from spectra_sherpa.app.services import basic_chat, byok_reply
from spectra_sherpa.app.services.byok_evidence import InspectionRefused, WorkbenchView
from spectra_sherpa.app.services.chat_providers import ChatEndpointConfig
from tests.test_inspection_runs import run_facts  # noqa: F401


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(app_config, "mode", "local")
    config = ChatEndpointConfig("ollama", "http://127.0.0.1:11434/v1", "", "fixture", True)
    monkeypatch.setattr(basic_chat, "get_config", lambda: config)
    monkeypatch.setattr(chat._chat_limiter, "allow", lambda *_: True)
    monkeypatch.delenv("SPECTRA_BYOK_CONTEXT_TOKENS", raising=False)
    return config


async def events(body, user_id=77):
    async def receive():
        return {"type": "http.request", "body": json.dumps(body).encode()}

    request = Request({"type": "http"}, receive)
    response = await chat.chat_stream(request, SimpleNamespace(id=user_id))
    return [json.loads(chunk.removeprefix("data: ")) async for chunk in response.body_iterator]


def reading(screen, **selection):
    return {"screen": screen, "project_id": 10, **selection}


async def test_missing_pair_and_privacy_refuse_without_provider(local, monkeypatch):
    monkeypatch.setattr(basic_chat, "stream_chat", AsyncMock(side_effect=AssertionError("provider called")))
    read = AsyncMock(side_effect=InspectionRefused("privacy_denied"))
    monkeypatch.setattr(chat, "read_workbench_evidence", read)
    missing = await events(
        {"message": "Can I compare this with my previous run?", "workbench_view": reading("results", run_id=42)}
    )
    assert missing[0] == {"type": "notice", "text": byok_reply.CHOOSE_PAIR}
    unselected = await events({"message": "Explain the dataset", "workbench_view": reading("dataset")})
    assert unselected[0] == {"type": "notice", "text": byok_reply.DATASET_NOT_READY}
    read.assert_not_awaited()
    blocked = await events(
        {"message": "Compare absorbance and transmittance", "workbench_view": reading("dataset", dataset_id="data")}
    )
    assert blocked[0] == {"type": "notice", "text": byok_reply.PRIVACY_BLOCKED}
    assert read.await_args.args[1] == 77


async def test_facts_sources_and_provider_body_are_separate(local, monkeypatch):
    facts = {
        "get_run": {},
        "get_results": {
            "regression_results": [
                {
                    "role": "held_out_test",
                    "node_id": "eval",
                    "target": "protein",
                    "unit_context": {"value": "%", "state": "recorded"},
                    "metrics": {"rmse": 0.42, "r2": 0.93},
                }
            ],
            "classification_results": [],
        },
    }
    evidence = SimpleNamespace(
        view=WorkbenchView.model_validate(reading("results", run_id=42)),
        facts=facts,
        prediction={},
        settings={
            42: {
                "limitations": ["Saved definition incomplete."],
                "steps": [
                    {
                        "node_id": "split",
                        "node_type": "data.train_test_split",
                        "label": "Train/Test Split",
                        "inputs": [],
                        "settings": {"split_method": "kennard_stone", "test_size": 0.25, "asset_id": ""},
                        "settings_source": "effective",
                    },
                    {
                        "node_id": "model",
                        "node_type": "model.fitted_pls",
                        "label": None,
                        "inputs": ["split"],
                        "settings": {"n_components": 9},
                        "settings_source": "effective",
                    },
                ],
            }
        },
        revalidate=AsyncMock(),
    )
    monkeypatch.setattr(chat, "read_workbench_evidence", AsyncMock(return_value=evidence))
    captured = []

    async def handler(request):
        captured.append(json.loads(request.content))
        output = {"choices": [{"delta": {"content": "The other run is better."}}]}
        return httpx.Response(200, text=f"data: {json.dumps(output)}\n\ndata: [DONE]\n\n")

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    body = {
        "message": "Explain what this means",
        "workbench_view": reading("results", run_id=42),
        "metadata": {"workflow_context": {"workflow_name": "Earlier private turn"}},
        "history": [{"role": "user", "content": "This must not be forwarded"}],
    }
    reply = await events(body)
    assert reply[0]["lines"] == ["Based on Run #42", "Held-out test · protein · RMSE 0.42 %, R² 0.93"]
    assert reply[0]["provider"] == "ollama" and reply[0]["model"] == "fixture"
    assert reply[1] == {"type": "chunk", "text": "The other run is better."}
    assert len(captured) == 1
    assert "Earlier private turn" not in str(captured)
    assert "This must not be forwarded" not in str(captured)
    assert "Based on Run #42" in captured[0]["messages"][0]["content"]
    system = captured[0]["messages"][0]["content"]
    assert "split · data.train_test_split · Train/Test Split: split_method=kennard_stone; test_size=0.25" in system
    assert "model · model.fitted_pls ← split: n_components=9" in system
    assert "asset_id" not in system
    assert "Saved definition incomplete." in system
    assert captured[0]["messages"][-1] == {"role": "user", "content": body["message"]}
    assert evidence.revalidate.await_count == 2

    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", "256")
    captured.clear()
    reply = await events(body)
    assert reply[1] == {"type": "notice", "text": byok_reply.CONTEXT_TOO_SMALL}
    assert not captured


async def test_destination_change_prevents_dispatch(local, monkeypatch):
    altered = ChatEndpointConfig("ollama", "http://127.0.0.1:11435/v1", "", "fixture", True)
    current = local

    async def revalidate(_sessions):
        nonlocal current
        if evidence.revalidate.await_count == 2:
            current = altered

    evidence = SimpleNamespace(
        view=WorkbenchView.model_validate(reading("dataset", dataset_id="dataset")),
        facts={"describe_dataset": {"structured": {"n_samples": 20}}},
        prediction={},
        settings={},
        revalidate=AsyncMock(side_effect=revalidate),
    )
    monkeypatch.setattr(basic_chat, "get_config", lambda: current)
    monkeypatch.setattr(chat, "read_workbench_evidence", AsyncMock(return_value=evidence))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: pytest.fail("provider called after endpoint change"))
    reply = await events({"message": "Explain the dataset", "workbench_view": reading("dataset", dataset_id="dataset")})
    assert {"type": "notice", "text": byok_reply.CONFIG_CHANGED} in reply


async def test_hosted_route_does_not_process_view(local, monkeypatch):
    monkeypatch.setattr(app_config, "mode", "enterprise")
    read = AsyncMock()
    monkeypatch.setattr(chat, "read_workbench_evidence", read)
    with pytest.raises(HTTPException) as exc:
        await events({"message": "What is this?", "workbench_view": reading("results", run_id=42)})
    assert exc.value.status_code == 404
    read.assert_not_awaited()


async def test_fixed_pair_and_prediction_use_mcp_evidence_unchanged(run_facts):  # noqa: F811
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.services.byok_evidence import read_workbench_evidence
    from tests.test_inspection_runs import call

    sessions, grant, runs, actor = run_facts
    prediction = {
        "role": "prediction_only",
        "instrument_relation": "different",
        "calibration_instrument": "M5",
        "prediction_instrument": "MP5",
        "transfer_correction": "none",
        "held_out_accuracy_applies": False,
    }
    async with sessions() as session:
        run = await session.get(ExecutionRun, runs[0].id)
        run.source_metadata = {"prediction_context": prediction, "internal": "PRIVATE"}
        await session.commit()
    selected = [item.id for item in runs[:2]]
    view = WorkbenchView(screen="compare", project_id=grant.identity.project_id, run_ids=selected)
    pair = await read_workbench_evidence(sessions, actor.id, view)
    await pair.revalidate(sessions)
    expected = await call(run_facts, "compare_runs", {"run_ids": selected})
    assert pair.facts == {"compare_runs": expected}
    assert pair.prediction == {selected[0]: prediction}
    lines = byok_reply.reply_facts(pair)
    assert lines[0] == f"Based on Run #{selected[0]} and Run #{selected[1]}"
    assert any("different instrument" in line and "MP5" in line for line in lines)
    assert "PRIVATE" not in str(pair.facts)


@pytest.mark.parametrize("state", byok_reply.COMPARISON_LINES)
def test_each_comparison_state_has_fixed_copy(state):
    evidence = SimpleNamespace(
        view=WorkbenchView(screen="compare", project_id=1, run_ids=[1, 2]),
        facts={"compare_runs": {"sections": [{"role": "held_out", "state": state, "metric_values": {}}]}},
        prediction={},
    )
    assert byok_reply.reply_facts(evidence)[1] == f"Held-out · {byok_reply.COMPARISON_LINES[state]}"


def test_haiku_bounded_explanations_reserve_tokens_for_visible_text():
    from spectra_sherpa.app.services.chat_providers import ChatRequest
    from spectra_sherpa.app.services.chat_providers.anthropic import AnthropicMessagesProvider

    config = ChatEndpointConfig("anthropic", "https://api.anthropic.com/v1", "", "claude-haiku-5-5")
    compact = ChatRequest("Explain this result.", True, 1, None, max_tokens=256, bounded_explanation=True)
    plain = ChatRequest("Explain this result.", True, 1, None)
    assert AnthropicMessagesProvider._body(config, compact, stream=True)["thinking"] == {"type": "disabled"}
    assert "thinking" not in AnthropicMessagesProvider._body(config, plain, stream=True)


def test_chat_openapi_uses_runtime_workbench_view_schema():
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(chat.router, prefix="/api/v1")
    request_schema = app.openapi()["paths"]["/api/v1/chat/stream"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    assert request_schema["required"] == ["message"]
    expected_view = WorkbenchView.model_json_schema()
    # FastAPI omits null defaults when serializing the OpenAPI document.
    for field in expected_view["properties"].values():
        if field.get("default") is None:
            field.pop("default", None)
    assert request_schema["properties"]["workbench_view"]["anyOf"] == [expected_view, {"type": "null"}]


async def test_plain_chat_remains_valid_without_workbench_view(local, monkeypatch):
    read = AsyncMock()
    monkeypatch.setattr(chat, "read_workbench_evidence", read)

    async def stream(message, **kwargs):
        assert message == "Explain PCA"
        assert "evidence_prompt" not in kwargs
        yield "Synthetic plain reply."

    monkeypatch.setattr(basic_chat, "stream_chat", stream)
    assert await events({"message": "Explain PCA"}) == [
        {"type": "chunk", "text": "Synthetic plain reply."},
        {"type": "done"},
    ]
    read.assert_not_awaited()


@pytest.mark.parametrize(
    ("screen", "selected"),
    [
        ("dataset", {"dataset_id": "dataset-a"}),
        ("workflow", {"workflow_id": 3}),
        ("results", {"run_id": 7}),
        ("compare", {"run_ids": [7, 8]}),
    ],
)
async def test_chat_accepts_each_workbench_view_and_rejects_cross_screen_selection(
    local, monkeypatch, screen, selected
):
    read = AsyncMock(side_effect=InspectionRefused("privacy_denied"))
    monkeypatch.setattr(chat, "read_workbench_evidence", read)
    valid = reading(screen, **selected)
    reply = await events({"message": "Explain this", "workbench_view": valid})
    assert reply[0] == {"type": "notice", "text": byok_reply.PRIVACY_BLOCKED}
    assert read.await_args.args[2] == WorkbenchView.model_validate(valid)

    foreign_field = {"workflow_id": 3} if screen == "dataset" else {"dataset_id": "dataset-a"}
    with pytest.raises(HTTPException) as exc:
        await events({"message": "Explain this", "workbench_view": {**valid, **foreign_field}})
    assert exc.value.status_code == 422
    assert read.await_count == 1


def test_comparison_lists_only_the_settings_that_differ():
    def run(scale):
        return {
            "steps": [
                {"node_id": "model", "node_type": "model.fitted_pls", "settings": {"n_components": 3, "scale": scale}},
                {
                    "node_id": "split",
                    "node_type": "data.train_test_split",
                    "settings": {"split_method": "kennard_stone"},
                },
            ]
        }

    assert byok_reply.setting_differences(run(False), run(True), 1, 2) == ["model.scale: Run #1 false · Run #2 true"]
    assert byok_reply.setting_differences(run(False), run(False), 1, 2) == ["The recorded step settings match."]


def test_followup_is_short_single_use_and_bound_to_selection_and_destination(local, monkeypatch):
    from spectra_sherpa.app.services import byok_followup as memory

    scope = memory.scope(77, 10, local, "run 42")
    token = memory.remember(scope, "Q" * 800, "A" * 800)
    assert memory.recall(token, scope) == ("Q" * memory.MAX_CHARS, "A" * memory.MAX_CHARS)
    assert memory.recall(token, scope) is None
    for mismatch in (
        memory.scope(78, 10, local, "run 42"),
        memory.scope(77, 11, local, "run 42"),
        memory.scope(77, 10, local, "changed"),
        memory.scope(77, 10, ChatEndpointConfig("ollama", "another", "", "fixture", True), "run 42"),
    ):
        assert memory.recall(memory.remember(scope, "Q", "A"), mismatch) is None
    token = memory.remember(scope, "Q", "A")
    now = memory.monotonic()
    monkeypatch.setattr(memory, "monotonic", lambda: now + memory.TTL_SECONDS + 1)
    assert memory.recall(token, scope) is None


async def test_interactive_followup_rechecks_access_and_uses_only_previous_completed_exchange(local, monkeypatch):
    from spectra_sherpa.app.services import inspection_grants
    from spectra_sherpa.app.services.chat_providers.openai_compatible import OpenAICompatibleProvider

    access = AsyncMock()
    monkeypatch.setattr(inspection_grants, "_require_live_access", access)
    monkeypatch.setattr(chat, "require_local_chat_access", AsyncMock())
    sent = []

    async def stream(self, config, request, request_url):
        sent.append(request)
        yield "First explanation"

    monkeypatch.setattr(OpenAICompatibleProvider, "stream", stream)
    body = {"message": "Explain RMSE", "interactive": True, "project_id": 10}
    first = await events(body)
    assert sent[0].max_tokens == 600
    assert "plain language" in sent[0].system_prompt
    next_body = {**body, "verbose": False, "message": "What does that mean?", "continuation": first[-1]["continuation"]}
    second = await events(next_body)
    assert sent[1].max_tokens == 256
    assert sent[1].user_messages() == [
        {"role": "user", "content": "Explain RMSE"},
        {"role": "assistant", "content": "First explanation"},
        {"role": "user", "content": "What does that mean?"},
    ]
    access.side_effect = chat.InspectionAccessDenied("denied")
    refused = await events({**next_body, "continuation": second[-1]["continuation"]})
    assert refused[0]["type"] == "notice" and len(sent) == 2


@pytest.mark.parametrize("verbose", [True, False])
async def test_eight_step_workflow_keeps_scientific_context_with_unknown_capacity(local, monkeypatch, verbose):
    nodes = [
        (
            "source",
            "data.source",
            [],
            {
                "role": "calibration",
                "unit": "mg/L",
                "target": "aqueous concentration",
                "sample_id_column": "specimen",
                "spectral_axis": "wavenumber",
            },
        ),
        ("range", "selection.range", ["source"], {"unit": "cm⁻¹", "lower": 900, "upper": 1800}),
        (
            "split",
            "data.train_test_split",
            ["range"],
            {"test_size": 0.2, "split_method": "kennard_stone", "group_column": "specimen", "random_state": 42},
        ),
        (
            "smooth",
            "preprocess.smooth",
            ["split"],
            {"window": 11, "polynomial_order": 2, "derivative": 1, "boundary": "interpolate"},
        ),
        ("scale", "preprocess.scale", ["smooth"], {"method": "center"}),
        (
            "model",
            "model.fitted_pls",
            ["scale"],
            {"n_components": 5, "max_iter": 500, "scale": False, "tolerance": 1e-6, "algorithm": "nipals"},
        ),
        (
            "cv",
            "validation.cross_validation",
            ["model", "scale"],
            {"folds": 7, "validation_method": "group_k_fold", "group_column": "specimen", "refit_preprocessing": True},
        ),
        (
            "predict",
            "model.predict",
            ["model", "split"],
            {"role": "held-out test", "target": "aqueous concentration", "response_units": "mg/L"},
        ),
    ]
    steps = [
        dict(
            node_id=node,
            node_type=kind,
            inputs=inputs,
            settings=settings,
            label=f"Step {i} of the synthetic concentration calibration for aqueous samples",
        )
        for i, (node, kind, inputs, settings) in enumerate(nodes)
    ]
    view = reading("workflow", workflow_id=3)
    workflow = {"steps": steps, "limitations": ["No external validation recorded."]}
    evidence = SimpleNamespace(
        view=WorkbenchView.model_validate(view),
        facts={"inspect_workflow": workflow},
        prediction={},
        settings={},
        revalidate=AsyncMock(),
    )
    monkeypatch.setattr(chat, "read_workbench_evidence", AsyncMock(return_value=evidence))
    captured = []

    async def handler(request):
        captured.append(json.loads(request.content))
        return httpx.Response(
            200, text='data: {"choices":[{"delta":{"content":"Check validation."}}]}\n\ndata: [DONE]\n\n'
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    question = "How can I improve this PLS workflow? 请说明交叉验证和预测误差的区别。"
    body = dict(workbench_view=view, message=question, verbose=verbose)
    await events(body)
    assert len(captured) == 1
    sent = captured[0]
    prompt = sent["messages"][0]["content"]
    assert sent["messages"][-1]["content"] == question
    assert ("plain language" in prompt) is verbose
    assert "predict · model.predict" in prompt and "← model, split" in prompt
    assert all(
        x in prompt
        for x in ("n_components=5", "folds=7", "held-out test", "mg/L", "cm⁻¹", "No external validation recorded.")
    )
    if verbose:
        assert len((prompt + question).encode()) + 600 + 128 > 4096
    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", "256")
    assert (await events(body))[1]["text"] == byok_reply.CONTEXT_TOO_SMALL
    assert len(captured) == 1


@pytest.mark.parametrize(
    "status, error",
    [
        (400, {"code": "context_length_exceeded", "message": "private payload"}),
        (200, {"type": "invalid_request_error", "message": "prompt is too long: private payload"}),
        (401, {"message": "private payload"}),
    ],
)
@pytest.mark.parametrize("provider", ["ollama", "anthropic"])
async def test_context_rejection_is_distinct_and_redacted(local, monkeypatch, status, error, provider):
    config = ChatEndpointConfig(provider, local.url, "test-only", "fixture", True)
    monkeypatch.setattr(basic_chat, "get_config", lambda: config)

    async def handler(request):
        if status == 200:
            return httpx.Response(status, text="data: " + json.dumps({"error": error}) + "\n\n")
        return httpx.Response(status, json={"error": error})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    reply = await events({"message": "Explain calibration"})
    assert reply[-1]["type"] == "error"
    assert (reply[-1]["detail"] == byok_reply.PROVIDER_CONTEXT_EXCEEDED) is (status != 401)
    assert "private payload" not in str(reply)


def test_incomplete_settings_do_not_imply_equality_or_hide_known_changes():
    def run(count):
        return {
            "steps": [
                {
                    "node_id": "load",
                    "node_type": "data.file_load",
                    "settings": {"source": {"path": {"omitted": "location"}}, "count": count},
                }
            ]
        }

    assert "incomplete" in byok_reply.setting_differences(run(1), run(1), 1, 2)[0]
    lines = byok_reply.setting_differences(run(1), run(2), 1, 2)
    assert "load.count" in lines[0] and "incomplete" in lines[-1]
    missing = {"steps": [], "limitations": ["The run's saved workflow definition is unavailable."]}
    assert "incomplete" in byok_reply.setting_differences(missing, missing, 1, 2)[0]


@pytest.mark.parametrize("right_unit", ["mg", None])
def test_comparison_uses_each_run_and_role_without_borrowing_units(right_unit):
    def run(run_id, unit):
        return {
            "run_id": run_id,
            "sections": [
                {"role": "calibration", "population": {"response": "CalibrationOnly", "units": "g"}},
                {"role": "held_out", "population": {"response": "Water", "units": unit}},
            ],
        }

    values = {"left": 0.5, "right": 0.25}
    comparison = {
        "runs": [run(2, right_unit), run(1, "%")],
        "sections": [
            {
                "role": "held_out",
                "state": "descriptive_only",
                "metric_values": {key: values for key in ("rmse", "mae", "sep", "bias", "r2", "rer")},
            },
            {"role": "outlier_challenge", "state": "unavailable", "metric_values": {}},
        ],
        "limitations": ["Retained comparison limitation."],
    }
    evidence = SimpleNamespace(
        view=WorkbenchView(screen="compare", project_id=1, run_ids=[1, 2]),
        facts={"compare_runs": comparison},
        prediction={},
        settings={},
    )
    lines = byok_reply.reply_facts(evidence)
    assert "Water" in lines[1] and "side by side" in lines[1]
    for label in ("RMSE", "MAE", "SEP", "BIAS"):
        assert f"{label} · Run #1 0.5 % · Run #2 0.25" + (" mg" if right_unit else "") in lines
    for label in ("R²", "RER"):
        assert f"{label} · Run #1 0.5 · Run #2 0.25" in lines
    assert lines[-1].startswith("Outlier challenge · ")
    for short in (True, False):
        prompt = byok_reply._prompt(evidence, lines, short=short, style="")
        assert "Retained comparison limitation." in prompt
        assert "CalibrationOnly" not in prompt
    comparison["runs"][0]["sections"][1]["population"]["response"] = "Sugar"
    assert "Run #1 Water · Run #2 Sugar" in byok_reply.reply_facts(evidence)[1]


def test_nested_digests_are_local_even_when_they_are_the_only_difference():
    def step(digest):
        return dict(
            node_id="data",
            node_type="data.file_load",
            inputs=[],
            label="Fruit",
            settings={
                "target_authority": {"column": "Water", "units": "%", "source_digest": digest},
                "sources": [{"id": "sha256:" + digest}, 42],
                "file_digest": digest,
            },
        )

    left, right = step("a" * 64), step("B" * 64)
    for short in (True, False):
        (line,) = byok_reply.step_lines([left], short=short)
        assert "a" * 64 not in line and "file_digest" not in line
        assert "Water" in line and "%" in line and "42" in line
    changes = byok_reply.setting_differences({"steps": [left]}, {"steps": [right]}, 1, 2)
    assert len(changes) == 3
    assert all("differ" in line and "a" * 64 not in line and "B" * 64 not in line for line in changes)
    right["settings"]["target_authority"]["units"] = "mg"
    changed = byok_reply.setting_differences({"steps": [left]}, {"steps": [right]}, 1, 2)
    assert any("mg" in line and "%" in line for line in changed)
    assert "a" * 64 not in str(changed) and "B" * 64 not in str(changed)
    assert left == step("a" * 64)


def study_evidence(**results):
    return SimpleNamespace(
        view=WorkbenchView.model_validate(reading("results", run_id=42)),
        prediction={},
        settings={},
        revalidate=AsyncMock(),
        facts={"get_results": {"regression_results": [], "classification_results": [], **results}},
    )


async def test_study_scores_survive_budget_refusal_without_dispatch(local, monkeypatch):
    evidence = study_evidence(
        study_metrics=[
            dict(
                node_id="cv",
                metric="Q²",
                target=None,
                units=None,
                value=0.907827,
                count=102,
                population="calibration samples",
            )
        ],
        study_read_gaps=[dict(node_id="cv", reason="Response units unavailable or ambiguous.")],
        limitations=["Cross-validation is not an external held-out test."],
    )
    monkeypatch.setattr(chat, "read_workbench_evidence", AsyncMock(return_value=evidence))
    monkeypatch.setattr(basic_chat, "stream_chat", AsyncMock(side_effect=AssertionError("provider called")))
    monkeypatch.setenv("SPECTRA_BYOK_CONTEXT_TOKENS", "128")
    response = await events({"message": "Explain the score", "workbench_view": reading("results", run_id=42)})
    assert response[1]["text"] == byok_reply.CONTEXT_TOO_SMALL
    lines = response[0]["lines"]
    assert "Q² (cv) · 0.907827 · 102 calibration samples" in lines
    assert any("Response units unavailable" in line for line in lines)
    monkeypatch.delenv("SPECTRA_BYOK_CONTEXT_TOKENS")
    prompt = byok_reply.explanation_prompt(evidence, lines, "Explain the score", 256)
    assert "0.907827" in prompt and "not an external held-out test" in prompt


def test_pca_explanation_uses_saved_status_and_separates_paper_from_run():
    report = dict(
        status="Partly reproduced",
        reason=None,
        expected=dict(
            scope="Species modelling remains untested.",
            status="Partly reproduced",
            components=[dict(published_value="99.9")],
        ),
        pca={"plot_order_sha256": "a" * 64},
        components=[
            dict(
                component=1,
                published_value="65.5",
                observed_percent=65.48488675,
                absolute_tolerance="0.05",
                within_tolerance=True,
            )
        ],
    )
    evidence = study_evidence(reproduction=report)
    lines = byok_reply.reply_facts(evidence)
    prompt = byok_reply.explanation_prompt(evidence, lines, "Explain PC1", 256)
    assert "Partly reproduced" in prompt and "Species modelling remains untested" in prompt
    assert "PC1 · published 65.5% · observed 65.484887%" in prompt
    assert "99.9" not in prompt and "a" * 64 not in prompt
    report.update(status="Unverified", reason="source_mismatch", components=[])
    lines = byok_reply.reply_facts(evidence)
    assert any("Unverified" in line and "source mismatch" in line for line in lines)
    assert not any("65.5" in line or "Species modelling" in line or "reproduced" in line for line in lines)


def test_fruit_explanation_preserves_unresolved_formula_and_provider_attribution():
    item = dict(printed="0.82", observed=0.82497, outcome="printed_match")
    fruit = dict(
        publication_doi="fixture",
        claim_revision=1,
        prediction_r2=item,
        rmsep_percent=item,
        sample_sd_over_rmsep=dict(item, outcome="formula_unresolved"),
        provider_correlation=item,
        source_sha256="b" * 64,
        partition_digest="c" * 64,
    )
    evidence = study_evidence(fruit_comparison=fruit)
    prompt = byok_reply.explanation_prompt(evidence, byok_reply.reply_facts(evidence), "Explain PCR", 256)
    assert "paper formula unresolved" in prompt
    assert "Provider project 0.824970" in prompt and "Saved run 0.824970" in prompt
    assert "b" * 64 not in prompt and "c" * 64 not in prompt
