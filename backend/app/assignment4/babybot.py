"""Single-Agent BabyBot; the only tools are the Activity 3 rule and chart tools."""
import asyncio
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import RLock
from typing import Any
from uuid import UUID, uuid4

from agents import Agent, RunConfig, RunContextWrapper, Runner, function_tool
from agents.items import ToolCallItem, ToolCallOutputItem
from agents.model_settings import ModelSettings

from app.config import get_openai_api_key
from . import activity3_decision
from .assistant_identity import identity_instructions
from .activity3_models import Activity3AssessmentRequest
from .babybot_models import (
    BabyBotAssessment, BabyBotChatRequest, BabyBotChatResponse, BabyBotToolTrace,
)


AGENT_MODEL = "gpt-6-luna"
ASSESSMENT_INTENT = re.compile(
    r"\b(assess(?:ment)?|analy[sz]e|evaluate|interpret|read)\b.{0,60}\b(chart|candles?|signal)\b"
    r"|\b(chart|candles?|signal)\b.{0,60}\b(assess(?:ment)?|analy[sz]e|evaluate|interpret)\b"
    r"|\bcompare\b.{0,60}\b(?:previous|prior|that|old)?\s*assessments?\b"
    r"|\bwhat\s+(?:does|do|is)\b.{0,60}\b(chart|candles?)\b.{0,25}\b(show|say|indicate)\b",
    re.IGNORECASE,
)
RULE_INTENT = re.compile(
    r"\b(what\s+does\s+(?:long|short|wait)\s+mean|what\s+is\s+the\s+(?:long|short|wait)\s+rule|"
    r"define\s+(?:long|short|wait)|(?:explain|describe)\s+(?:the\s+)?(?:long|short|wait)\s+rule|"
    r"(?:what\s+(?:are|is)|explain|describe|define|list|show|tell\s+me)\b"
    r".{0,50}\b(?:activity\s*3\s+)?(?:two[- ]candle\s+)?(?:decision\s+)?rules?\b)",
    re.IGNORECASE,
)
COMPARISON_INTENT = re.compile(r"\b(compare|comparison|compared)\b.{0,70}\b(assessment|result|chart)\b", re.IGNORECASE)

DECISION_RULES = {
    "choices": activity3_decision.CHOICES,
    "instructions": activity3_decision.QUESTION["instructions"],
}

INSTRUCTIONS = """You are BabyBot in a market workstation. You have exactly two read-only tools.
Use read_decision_rules for questions defining LONG, SHORT, or WAIT; never assess a chart just to explain a rule.
Use assess_chart only when the user explicitly asks you to assess, analyze, evaluate, interpret, read, or describe the current chart/signal. A request such as 'Should I wait?' is ambiguous: ask what they mean and do not call assess_chart.
If the user asks to compare assessments, use assess_chart for the new assessment and compare only with assessment results present in this conversation history.
Never invent ticker, timestamp, choice, probability, chart evidence, prices, trades, account facts, or tool outcomes. Report unavailable evidence and tool errors plainly. The tools cannot trade or change workstation state.
For an assessment, use the tool result as the source of truth and state ticker, chart time, choice and returned matching probability when available. Preserve the Activity 3 two-candle rule.""" + "\n" + identity_instructions(
    "the OpenAI model gpt-6-luna")


@dataclass
class BabyBotContext:
    assessment_requested: bool
    rule_question: bool
    chart_snapshot: Activity3AssessmentRequest | None


def _rules_tool_enabled(ctx: RunContextWrapper[BabyBotContext], _agent: Any) -> bool:
    return bool(ctx.context and ctx.context.rule_question)


@function_tool(name_override="read_decision_rules", description_override="Read the current Activity 3 LONG, SHORT, and WAIT definitions. This does not assess a chart.", is_enabled=_rules_tool_enabled)
async def read_decision_rules(_ctx: RunContextWrapper[BabyBotContext]) -> str:
    """Return the exact current Activity 3 chart decision rules."""
    return json.dumps(DECISION_RULES, ensure_ascii=False)


def _assess_tool_enabled(ctx: RunContextWrapper[BabyBotContext], _agent: Any) -> bool:
    return bool(ctx.context and ctx.context.assessment_requested)


@function_tool(
    name_override="assess_chart",
    description_override="Assess the exact chart snapshot captured for this message through the existing official Activity 3 Decisions API. Use only for an explicit chart-assessment request.",
    is_enabled=_assess_tool_enabled,
)
async def assess_chart(ctx: RunContextWrapper[BabyBotContext]) -> str:
    """Run the existing read-only Activity 3 assessment on this request's chart."""
    snapshot = ctx.context.chart_snapshot if ctx.context else None
    if snapshot is None:
        return json.dumps({"status": "unavailable", "model": activity3_decision.MODEL,
                           "ticker": None, "chart_time_s": None,
                           "choice": None, "probability": None,
                           "message": "No current chart snapshot was supplied for this request."})
    try:
        result = await asyncio.to_thread(activity3_decision.assess_chart, snapshot)
    except activity3_decision.Activity3ConfigurationMissing:
        result = None
        payload = {"status": "unavailable", "ticker": snapshot.symbol,
                   "model": activity3_decision.MODEL, "chart_time_s": snapshot.chart_time_s,
                   "choice": None, "probability": None,
                   "message": "The Activity 3 Decisions API is not configured."}
    except activity3_decision.Activity3ProviderUnavailable:
        result = None
        payload = {"status": "error", "ticker": snapshot.symbol,
                   "model": activity3_decision.MODEL, "chart_time_s": snapshot.chart_time_s,
                   "choice": None, "probability": None,
                   "message": "The Activity 3 Decisions API is unavailable."}
    except activity3_decision.Activity3ImageInvalid:
        result = None
        payload = {"status": "unavailable", "ticker": snapshot.symbol,
                   "model": activity3_decision.MODEL, "chart_time_s": snapshot.chart_time_s,
                   "choice": None, "probability": None,
                   "message": "The captured chart image is invalid."}
    except activity3_decision.Activity3ResponseInvalid:
        result = None
        payload = {"status": "error", "ticker": snapshot.symbol,
                   "model": activity3_decision.MODEL, "chart_time_s": snapshot.chart_time_s,
                   "choice": None, "probability": None,
                   "message": "The Activity 3 Decisions API returned an invalid response."}
    except Exception:
        result = None
        payload = {"status": "error", "ticker": snapshot.symbol,
                   "model": activity3_decision.MODEL, "chart_time_s": snapshot.chart_time_s,
                   "choice": None, "probability": None,
                   "message": "The Activity 3 chart assessment could not be completed."}
    else:
        payload = {"status": result.status, "model": result.model, "ticker": snapshot.symbol,
                   "chart_time_s": result.signal_minute_s, "choice": result.choice,
                   "probability": result.probability, "message": result.message}
    return json.dumps(payload, ensure_ascii=False)


BABYBOT_AGENT = Agent[BabyBotContext](
    name="BabyBot",
    model=AGENT_MODEL,
    instructions=INSTRUCTIONS,
    tools=[read_decision_rules, assess_chart],
)


class ConversationMissing(LookupError):
    pass


class BabyBotConfigurationMissing(RuntimeError):
    pass


class BabyBotUnavailable(RuntimeError):
    pass


class _Conversation:
    def __init__(self):
        self.input_items: list[dict] = []
        self.busy = False


_conversations: dict[UUID, _Conversation] = {}
_conversation_lock = RLock()


def create_conversation() -> UUID:
    conversation_id = uuid4()
    with _conversation_lock:
        _conversations[conversation_id] = _Conversation()
    return conversation_id


def reset_conversations_for_test() -> None:
    """Clear RAM state for isolated automated tests only."""
    with _conversation_lock:
        _conversations.clear()


def _tool_trace(result: Any) -> tuple[list[BabyBotToolTrace], BabyBotAssessment | None]:
    calls: list[BabyBotToolTrace] = []
    by_call_id: dict[str, BabyBotToolTrace] = {}
    assessment: BabyBotAssessment | None = None
    for item in getattr(result, "new_items", []):
        if isinstance(item, ToolCallItem):
            raw = item.raw_item
            try:
                raw_arguments = raw.get("arguments", "{}") if isinstance(raw, dict) else raw.arguments
                arguments = json.loads(raw_arguments or "{}")
            except (TypeError, ValueError):
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            tool_name = item.tool_name or "unknown"
            trace = BabyBotToolTrace(name=tool_name, arguments=arguments)
            calls.append(trace)
            by_call_id[item.call_id or ""] = trace
        elif isinstance(item, ToolCallOutputItem):
            raw = item.raw_item
            call_id = raw.get("call_id", "") if isinstance(raw, dict) else getattr(raw, "call_id", "")
            trace = by_call_id.get(call_id)
            output = item.output
            try:
                parsed = json.loads(output) if isinstance(output, str) else output
            except (TypeError, ValueError):
                parsed = {"result": str(output)}
            if trace is not None:
                trace.result = parsed
                if trace.name == "assess_chart" and isinstance(parsed, dict):
                    try:
                        assessment = BabyBotAssessment.model_validate(parsed)
                    except Exception:
                        assessment = BabyBotAssessment(
                            status="error", message="The chart assessment tool result was invalid.")
    return calls, assessment


def _display_assessment(assessment: BabyBotAssessment) -> str:
    when = (datetime.fromtimestamp(assessment.chart_time_s, timezone.utc).isoformat()
            if assessment.chart_time_s is not None else "unavailable")
    if assessment.status in {"assessed", "evidence_wait"} and assessment.choice:
        probability = (f"{assessment.probability * 100:.1f}%"
                       if assessment.probability is not None else "unavailable")
        detail = f" {assessment.message}" if assessment.message else ""
        return (f"{assessment.ticker or 'unavailable'} at {when}: {assessment.choice.upper()} "
                f"(matching probability: {probability}).{detail}")
    return (f"{assessment.ticker or 'unavailable'} at {when}: {assessment.status}; "
            f"{assessment.message or 'no valid assessment result'}.")


def _previous_assessments(input_items: list[dict]) -> list[BabyBotAssessment]:
    names: dict[str, str] = {}
    results: list[BabyBotAssessment] = []
    for item in input_items:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "function_call" and item.get("name"):
            names[item.get("call_id", "")] = item["name"]
        elif item.get("type") == "function_call_output" and names.get(item.get("call_id", "")) == "assess_chart":
            try:
                value = json.loads(item.get("output", "{}"))
                results.append(BabyBotAssessment.model_validate(value))
            except (TypeError, ValueError):
                continue
    return results


def _display_response(final_output: Any, assessment: BabyBotAssessment | None,
                      tool_calls: list[BabyBotToolTrace], input_items: list[dict],
                      compare_requested: bool) -> str:
    if assessment is not None:
        if compare_requested:
            previous = _previous_assessments(input_items)
            current_text = _display_assessment(assessment)
            if previous:
                return f"Previous assessment: {_display_assessment(previous[-1])} Current assessment: {current_text}"
            return f"No earlier chart assessment exists in this conversation. Current assessment: {current_text}"
        return f"Activity 3 assessment: {_display_assessment(assessment)}"
    rule_call = next((call for call in tool_calls
                      if call.name == "read_decision_rules" and isinstance(call.result, dict)), None)
    if rule_call:
        choices = rule_call.result.get("choices", [])
        descriptions = {item.get("value"): item.get("description")
                       for item in choices if isinstance(item, dict)}
        instructions = rule_call.result.get("instructions", "")
        if all(key in descriptions for key in ("long", "short", "wait")):
            return (f"LONG: {descriptions['long']} SHORT: {descriptions['short']} "
                    f"WAIT: {descriptions['wait']} Scope: {instructions}")
    if assessment is None:
        if isinstance(final_output, str) and final_output.strip():
            return final_output.strip()
        return "BabyBot did not return a usable response."
    return "BabyBot did not return a usable response."


async def chat(request: BabyBotChatRequest) -> BabyBotChatResponse:
    if not get_openai_api_key():
        raise BabyBotConfigurationMissing
    with _conversation_lock:
        conversation = _conversations.get(request.conversation_id)
        if conversation is None:
            raise ConversationMissing
        if conversation.busy:
            raise BabyBotUnavailable("This conversation already has a response in progress.")
        conversation.busy = True
        history = list(conversation.input_items)
    input_items = history + [{"role": "user", "content": request.message}]
    context = BabyBotContext(
        assessment_requested=bool(ASSESSMENT_INTENT.search(request.message)) and
        not bool(RULE_INTENT.search(request.message)),
        rule_question=bool(RULE_INTENT.search(request.message)),
        chart_snapshot=request.chart_snapshot,
    )
    forced_tool = ("assess_chart" if context.assessment_requested else
                   "read_decision_rules" if context.rule_question else None)
    run_config = RunConfig(model_settings=ModelSettings(
        tool_choice="required" if forced_tool else "none",
        parallel_tool_calls=False,
    ))
    try:
        try:
            result = await Runner.run(BABYBOT_AGENT, input_items, context=context,
                                     run_config=run_config, max_turns=6)
        except Exception:
            raise BabyBotUnavailable from None
        trace, assessment = _tool_trace(result)
        try:
            saved_items = result.to_input_list()
        except Exception:
            saved_items = input_items
        with _conversation_lock:
            conversation.input_items = saved_items
        return BabyBotChatResponse(
            conversation_id=request.conversation_id,
            response=_display_response(
                getattr(result, "final_output", None), assessment, trace, input_items,
                bool(COMPARISON_INTENT.search(request.message))),
            tool_calls=trace,
            assessment=assessment,
        )
    finally:
        with _conversation_lock:
            conversation.busy = False

