"""BabyBot tests mock Runner and Activity 3; no model/provider requests are made."""
import base64
import asyncio
import json
from types import SimpleNamespace

import pytest
from agents import RunContextWrapper
from agents.items import ToolCallItem, ToolCallOutputItem
from agents.tool_context import ToolContext

from app.assignment4 import babybot
from app.assignment4.activity3_models import Activity3AssessmentRequest


SIGNAL = 1_800_000_000 - (1_800_000_000 % 60)
PNG = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000b49444154789c636000020000050001a5f645400000000049454e44ae426082"
)).decode("ascii")


def run_coro(coro):
    try:
        coro.send(None)
    except StopIteration as complete:
        return complete.value
    raise AssertionError("mocked async flow unexpectedly suspended")


def chart_snapshot(symbol="BTC-USD", signal_minute=SIGNAL):
    return Activity3AssessmentRequest.model_validate({
        "symbol": symbol, "interval": "1m", "time_source": "saved",
        "chart_time_s": signal_minute, "signal_minute_s": signal_minute, "stale": False,
        "candles": [
            {"number": 1, "start_time_s": signal_minute - 120, "completed": True, "readable": True},
            {"number": 2, "start_time_s": signal_minute - 60, "completed": True, "readable": True},
        ], "limitations": ["Only the two numbered bodies count."],
        "image_mime": "image/png", "image_base64": PNG,
    })


class FakeResult:
    def __init__(self, agent, history, output, tool_name=None, tool_output=None):
        self.final_output = output
        self.new_items = []
        self.history = list(history)
        if tool_name:
            call_id = f"call-{len(history)}"
            self.new_items = [
                ToolCallItem(agent=agent, raw_item={"type": "function_call", "name": tool_name,
                                                    "arguments": "{}", "call_id": call_id}),
                ToolCallOutputItem(agent=agent, raw_item={"type": "function_call_output",
                                                         "call_id": call_id, "output": tool_output},
                                   output=tool_output),
            ]
            self.history.extend([
                {"type": "function_call", "name": tool_name, "arguments": "{}", "call_id": call_id},
                {"type": "function_call_output", "call_id": call_id, "output": tool_output},
            ])
        self.history.append({"role": "assistant", "content": output})

    def to_input_list(self):
        return self.history


def tool(agent, name):
    return next(item for item in agent.tools if item.name == name)


def invoke_context(name, context, agent):
    return ToolContext(context=context, tool_name=name, tool_call_id="mock-call",
                       tool_arguments="{}", agent=agent)


@pytest.fixture(autouse=True)
def fresh_memory(monkeypatch):
    babybot.reset_conversations_for_test()
    monkeypatch.setattr(babybot, "get_openai_api_key", lambda: "mock-key")
    async def inline_to_thread(func, *args, **kwargs):
        return func(*args, **kwargs)
    monkeypatch.setattr(babybot.asyncio, "to_thread", inline_to_thread)
    yield
    babybot.reset_conversations_for_test()


def test_wait_definition_uses_rules_tool_and_cannot_assess(monkeypatch):
    calls = []

    async def fake_run(agent, input_items, *, context, run_config, **_kwargs):
        assert run_config.model_settings.tool_choice == "required"
        read = tool(agent, "read_decision_rules")
        assess = tool(agent, "assess_chart")
        assert {item.name for item in agent.tools} == {"read_decision_rules", "assess_chart"}
        wrapper = RunContextWrapper(context=context)
        assert read.is_enabled(wrapper, agent) is True
        assert assess.is_enabled(wrapper, agent) is False
        output = await read.on_invoke_tool(invoke_context("read_decision_rules", context, agent), "{}")
        calls.append("read_decision_rules")
        return FakeResult(agent, input_items, "WAIT means the evidence is mixed or incomplete.",
                          "read_decision_rules", output)

    monkeypatch.setattr(babybot.Runner, "run", staticmethod(fake_run))
    conversation_id = babybot.create_conversation()
    response = run_coro(babybot.chat(babybot.BabyBotChatRequest(
        conversation_id=conversation_id, message="What does WAIT mean in this app?")))
    assert calls == ["read_decision_rules"]
    assert [entry.name for entry in response.tool_calls] == ["read_decision_rules"]
    assert response.assessment is None


@pytest.mark.parametrize(("question", "answer"), [
    ("Who owns this website?", "The owner of this website and project is Rayan Alanazi."),
    ("Who made this website?", "The owner of this website and project is Rayan Alanazi."),
    ("Who created this project?", "The owner of this website and project is Rayan Alanazi."),
    ("Who is the owner?", "The owner of this website and project is Rayan Alanazi."),
    ("من صاحب الموقع؟", "مالك هذا الموقع والمشروع هو Rayan Alanazi."),
    ("من سواك؟", "مالك هذا الموقع والمشروع هو Rayan Alanazi."),
    ("من صاحب المشروع؟", "مالك هذا الموقع والمشروع هو Rayan Alanazi."),
])
def test_project_owner_questions_use_backend_attribution_without_tools(monkeypatch, question, answer):
    async def fake_run(agent, input_items, *, context, run_config, **_kwargs):
        assert "The owner of this website and project is Rayan Alanazi." in agent.instructions
        assert "مالك هذا الموقع والمشروع هو Rayan Alanazi." in agent.instructions
        assert "OpenAI model gpt-6-luna" in agent.instructions
        assert "Never claim that Rayan Alanazi created, owns, or made Google's Gemini model." in agent.instructions
        assert {item.name for item in agent.tools} == {"read_decision_rules", "assess_chart"}
        assert run_config.model_settings.tool_choice == "none"
        return FakeResult(agent, input_items, answer)

    monkeypatch.setattr(babybot.Runner, "run", staticmethod(fake_run))
    response = run_coro(babybot.chat(babybot.BabyBotChatRequest(
        conversation_id=babybot.create_conversation(), message=question)))
    assert response.response == answer
    assert response.tool_calls == []
    assert response.assessment is None


def test_babybot_provider_identity_is_separate_from_project_ownership(monkeypatch):
    answer = ("I'm powered by the OpenAI model gpt-6-luna. The owner of this website "
              "and project is Rayan Alanazi.")

    async def fake_run(agent, input_items, *, context, run_config, **_kwargs):
        assert "I'm powered by the OpenAI model gpt-6-luna. The owner of this website and project is Rayan Alanazi." in agent.instructions
        assert "The owner of this website and project is Rayan Alanazi." in agent.instructions
        assert {item.name for item in agent.tools} == {"read_decision_rules", "assess_chart"}
        assert run_config.model_settings.tool_choice == "none"
        return FakeResult(agent, input_items, answer)

    monkeypatch.setattr(babybot.Runner, "run", staticmethod(fake_run))
    response = run_coro(babybot.chat(babybot.BabyBotChatRequest(
        conversation_id=babybot.create_conversation(),
        message="Who powers you, and who owns this project?")))
    assert response.response == answer
    assert response.tool_calls == []


def test_ambiguous_should_i_wait_asks_clarification_without_assessment(monkeypatch):
    async def fake_run(agent, input_items, *, context, run_config, **_kwargs):
        assert run_config.model_settings.tool_choice == "none"
        assert {item.name for item in agent.tools} == {"read_decision_rules", "assess_chart"}
        wrapper = RunContextWrapper(context=context)
        assert tool(agent, "assess_chart").is_enabled(wrapper, agent) is False
        assert tool(agent, "read_decision_rules").is_enabled(wrapper, agent) is False
        return FakeResult(agent, input_items, "Do you mean the WAIT rule, or would you like me to assess the current chart?")

    monkeypatch.setattr(babybot.Runner, "run", staticmethod(fake_run))
    response = run_coro(babybot.chat(babybot.BabyBotChatRequest(
        conversation_id=babybot.create_conversation(), message="Should I wait?")))
    assert "Do you mean" in response.response
    assert response.tool_calls == []
    assert response.assessment is None


def test_explicit_assessment_uses_existing_activity3_tool_result(monkeypatch):
    calls = []

    def fake_assess(snapshot):
        calls.append(snapshot.symbol)
        return SimpleNamespace(model="gpt-6-luna", status="assessed", signal_minute_s=SIGNAL, choice="long",
                               probability=0.83, message=None)

    monkeypatch.setattr(babybot.activity3_decision, "assess_chart", fake_assess)

    async def fake_run(agent, input_items, *, context, run_config, **_kwargs):
        assert run_config.model_settings.tool_choice == "required"
        assessment_tool = tool(agent, "assess_chart")
        wrapper = RunContextWrapper(context=context)
        assert assessment_tool.is_enabled(wrapper, agent) is True
        assert tool(agent, "read_decision_rules").is_enabled(wrapper, agent) is False
        assert context.assessment_requested is True
        assert context.rule_question is False
        output = await assessment_tool.on_invoke_tool(
            invoke_context("assess_chart", context, agent), "{}")
        calls.append("assess_chart")
        return FakeResult(agent, input_items, "The marked bodies return LONG.", "assess_chart", output)

    monkeypatch.setattr(babybot.Runner, "run", staticmethod(fake_run))
    response = run_coro(babybot.chat(babybot.BabyBotChatRequest(
        conversation_id=babybot.create_conversation(),
        message="Please assess the current BTC-USD chart using the Activity 3 two-candle rule.",
        chart_snapshot=chart_snapshot())))
    assert calls == ["BTC-USD", "assess_chart"]
    assert response.assessment.model_dump() == {
        "status": "assessed", "model": "gpt-6-luna", "ticker": "BTC-USD", "chart_time_s": SIGNAL,
        "choice": "long", "probability": 0.83, "message": None,
    }
    assert "BTC-USD" in response.response and "LONG" in response.response and "83.0%" in response.response
    assert response.tool_calls[0].result["choice"] == "long"
    assert response.tool_calls[0].result["chart_time_s"] == SIGNAL


def test_conversation_keeps_assessment_history_but_new_chat_is_isolated(monkeypatch):
    seen = []

    async def fake_run(agent, input_items, *, context, **_kwargs):
        seen.append((list(input_items), context.assessment_requested))
        if context.rule_question:
            read = tool(agent, "read_decision_rules")
            assert read.is_enabled(RunContextWrapper(context=context), agent) is True
            output = await read.on_invoke_tool(
                invoke_context("read_decision_rules", context, agent), "{}")
            return FakeResult(agent, input_items, "These are the current chart rules.",
                              "read_decision_rules", output)
        output = json.dumps({"status": "assessed", "model": "gpt-6-luna",
                             "ticker": context.chart_snapshot.symbol,
                             "chart_time_s": context.chart_snapshot.signal_minute_s,
                             "choice": "long", "probability": 0.83, "message": None})
        return FakeResult(agent, input_items, "Assessment recorded.", "assess_chart", output)

    monkeypatch.setattr(babybot.Runner, "run", staticmethod(fake_run))
    first_id = babybot.create_conversation()
    second_id = babybot.create_conversation()
    run_coro(babybot.chat(babybot.BabyBotChatRequest(conversation_id=first_id,
        message="Assess chart.", chart_snapshot=chart_snapshot())))
    comparison = run_coro(babybot.chat(babybot.BabyBotChatRequest(conversation_id=first_id,
        message="Compare that assessment with this one.", chart_snapshot=chart_snapshot("ETH-USD"))))
    run_coro(babybot.chat(babybot.BabyBotChatRequest(conversation_id=second_id,
        message="Explain the current rules.")))
    assert len(seen[1][0]) > len(seen[0][0])
    assert any("function_call_output" == item.get("type") for item in seen[1][0] if isinstance(item, dict))
    assert "Previous assessment" in comparison.response
    assert "BTC-USD" in comparison.response and "ETH-USD" in comparison.response
    assert len(seen[2][0]) == 1
    assert "BTC-USD" not in json.dumps(seen[2][0])


def test_tool_failure_is_visible_and_never_fabricates_assessment(monkeypatch):
    def unavailable(_snapshot):
        raise babybot.activity3_decision.Activity3ProviderUnavailable

    monkeypatch.setattr(babybot.activity3_decision, "assess_chart", unavailable)

    async def fake_run(agent, input_items, *, context, **_kwargs):
        assessment_tool = tool(agent, "assess_chart")
        output = await assessment_tool.on_invoke_tool(
            invoke_context("assess_chart", context, agent), "{}")
        return FakeResult(agent, input_items, "Provider is unavailable.", "assess_chart", output)

    monkeypatch.setattr(babybot.Runner, "run", staticmethod(fake_run))
    response = run_coro(babybot.chat(babybot.BabyBotChatRequest(
        conversation_id=babybot.create_conversation(), message="Assess this chart.",
        chart_snapshot=chart_snapshot())))
    assert response.assessment.status == "error"
    assert response.assessment.choice is None and response.assessment.probability is None
    assert response.tool_calls[0].result["status"] == "error"
    assert "unavailable" in response.response.lower()


def test_unknown_conversation_cannot_read_prior_chat():
    existing = babybot.create_conversation()
    with pytest.raises(babybot.ConversationMissing):
        run_coro(babybot.chat(babybot.BabyBotChatRequest(
            conversation_id=existing.__class__("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
            message="What did I assess?")))

