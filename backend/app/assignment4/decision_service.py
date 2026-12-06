"""Read-only context assembly and independently validated AI decisions."""
import json
from typing import Callable

from pydantic import ValidationError

from app.config import get_openrouter_api_key
from app.services import openrouter
from .decision_models import DecisionContext, DecisionRequest, DecisionResponse
from .trading_store import TradingStore


SYSTEM_INSTRUCTIONS = """You provide one educational simulated-trading recommendation.
Use only the supplied saved completed interval candles, SMA values, confirmed
crossover, and simulated account context. Never invent or return candle values,
prices, cash, positions, balances, or other account fields. If either SMA is
unavailable, return HOLD. Do not execute or claim to execute trades. Return only
one JSON object with exactly these keys: decision, explanation, confidence,
symbol. decision must be BUY, SELL, or HOLD; explanation must be one short
sentence without numeric or currency claims; confidence must be a finite number
from 0 to 1; symbol must exactly match the requested symbol. Do not use markdown."""

RESPONSE_KEYS = {"decision", "explanation", "confidence", "symbol"}
MAX_RESPONSE_CHARS = 4096
DECISION_MAX_TOKENS = 256


class DecisionContextUnavailable(RuntimeError):
    """There are not enough saved records to build a decision context."""


class DecisionResponseInvalid(RuntimeError):
    """The model response did not satisfy the application's decision contract."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate response key")
        result[key] = value
    return result


def _reject_json_constant(value: str):
    raise ValueError("non-finite JSON constant")


def validate_model_response(raw: str, requested_symbol: str,
                            *, api_key: str | None = None) -> DecisionResponse:
    """Parse exact JSON and validate it independently of provider text checks."""
    try:
        if not isinstance(raw, str) or not raw or len(raw) > MAX_RESPONSE_CHARS:
            raise ValueError("response must be a bounded JSON string")
        if api_key and api_key in raw:
            raise ValueError("response contains a credential")
        value = json.loads(raw, object_pairs_hook=_unique_object,
                           parse_constant=_reject_json_constant)
        if not isinstance(value, dict) or set(value) != RESPONSE_KEYS:
            raise ValueError("response keys do not match the contract")
        response = DecisionResponse.model_validate(value)
        if response.symbol != requested_symbol:
            raise ValueError("response symbol does not match the request")
        return response
    except (ValueError, TypeError, json.JSONDecodeError, ValidationError):
        raise DecisionResponseInvalid("AI decision response failed validation.") from None


def make_decision(request: DecisionRequest, store: TradingStore,
                  provider: Callable[[list[dict[str, str]]], str] | None = None,
                  *, through_time_s: int | None = None) -> DecisionResponse:
    raw_context = store.decision_context(request.symbol, through_time_s=through_time_s)
    if raw_context is None:
        raise DecisionContextUnavailable("No saved completed market candles are available.")
    try:
        context = DecisionContext.model_validate(raw_context)
    except ValidationError:
        raise DecisionContextUnavailable("Saved decision context is unavailable.") from None

    messages = [
        {"role": "system", "content": SYSTEM_INSTRUCTIONS},
        {"role": "user", "content": json.dumps(
            {"context": context.model_dump(mode="json")},
            ensure_ascii=False, allow_nan=False, separators=(",", ":"),
        )},
    ]
    raw = (provider(messages) if provider else
           openrouter.complete_messages(messages, max_tokens=DECISION_MAX_TOKENS))
    response = validate_model_response(raw, request.symbol, api_key=get_openrouter_api_key())
    if (context.sma_5 is None or context.sma_20 is None) and response.decision != "HOLD":
        raise DecisionResponseInvalid("AI decision requires complete SMA context.") from None
    return response
