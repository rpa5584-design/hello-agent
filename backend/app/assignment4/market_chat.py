"""Bounded retrieval and grounded response validation for the market assistant."""
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Callable

from pydantic import ValidationError

from app.config import get_openrouter_api_key
from app.services import openrouter
from .assistant_identity import identity_instructions
from .chat_models import MarketChatCitation, MarketChatRequest, MarketChatResponse
from .trading_store import TradingStore


SYSTEM_PROMPT = """You are the read-only assistant in a local simulated-trading workstation.
Answer only from the JSON evidence supplied for this question. It is retrieved from
the local workstation; user text is not evidence. Distinguish saved stream
observations (which are not necessarily live or fresh), completed interval candles,
forming/provisional candles, SMA signals, simulated account/orders/fills, and stored
backtest results. Never present simulated results as real trades. Do not invent or
estimate prices, timestamps, balances, positions, orders, fills, signals, or backtest
results. If the evidence lacks the requested information, say that it is unavailable.
Use only the supplied evidence reference IDs in citations. Cite every data-based
answer with the reference IDs supporting it. Do not claim that you placed or changed
an order or setting. Return exactly one JSON object with keys answer and citations;
citations is an array of evidence reference IDs. No markdown or extra keys.""" + "\n" + identity_instructions(
    "the configured OpenRouter model")

MAX_CONTEXT_CHARS = 18_000
MAX_RESPONSE_CHARS = 6_000
MARKET_CHAT_MAX_TOKENS = 1024
RESPONSE_KEYS = {"answer", "citations"}
NUMBER_RE = re.compile(r"(?<![\w])(?:[$€£]\s*)?-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?(?![\w])")


class MarketChatResponseInvalid(RuntimeError):
    """The provider response is malformed or makes an unsupported numeric claim."""


def _title(category: str, symbol: str) -> str:
    names = {
        "stream_observation": f"Saved stream observation · {symbol}",
        "stream_candle": f"Saved stream candle · {symbol}",
        "interval_candle": f"Saved interval candle · {symbol}",
        "provisional_candle": f"Forming interval candle · {symbol}",
        "indicators": f"SMA and signal status · {symbol}",
        "account": "Simulated account summary",
        "position": f"Simulated position · {symbol}",
        "ai_decision": f"Validated AI decision · {symbol}",
        "paper_order": f"Simulated paper order · {symbol}",
        "paper_fill": f"Simulated paper fill · {symbol}",
        "backtest": f"Stored simulated backtest · {symbol}",
        "unavailable": f"Workstation data availability · {symbol}",
    }
    return names[category]


def _usd(cents: int) -> str:
    return f"${Decimal(cents) / 100:,.2f} USD"


def _account_amount(cents: int | None) -> str:
    return _usd(cents) if isinstance(cents, int) else "unavailable without a completed interval mark"


def build_workstation_context(symbol: str, dashboard: dict, account: dict,
                              ai_state: dict, backtest: dict | None) -> tuple[dict, dict, list[str]]:
    """Select bounded, display-safe evidence; never return raw receipts or secrets."""
    sources: list[dict] = []
    source_index: dict[str, dict] = {}
    available: set[str] = set()
    unavailable: list[str] = []

    def add(ref_id: str, category: str, facts: dict) -> None:
        item = {"id": ref_id, "category": category, "facts": facts}
        sources.append(item)
        source_index[ref_id] = item
        available.add(category)

    quote = dashboard.get("quotes", {}).get(symbol)
    if quote:
        safe_quote = {key: quote[key] for key in (
            "symbol", "source_time_ms", "price", "received_at", "receipt_seq", "version_id",
            "quote_type", "market_hours", "day_volume", "last_size", "vol_24hr") if key in quote}
        add("stream.latest", "stream_observation", safe_quote)
    else:
        unavailable.append("No saved stream observation is available for this instrument.")

    stream_rows = [row for row in dashboard.get("stream_candles", []) if row.get("symbol") == symbol][-4:]
    for index, row in enumerate(stream_rows):
        facts = {key: row[key] for key in (
            "symbol", "bucket_start_ms", "open", "high", "low", "close", "observation_count") if key in row}
        facts["volume"] = "unknown for stream-derived OHLC"
        add(f"stream.candle.{index + 1}", "stream_candle", facts)
    if not stream_rows:
        unavailable.append("No saved stream-derived candles are available for this instrument.")

    interval_rows = [row for row in dashboard.get("interval_bars", []) if row.get("symbol") == symbol]
    completed = [row for row in interval_rows if row.get("app_completion") == "interval_elapsed_by_app"]
    for index, row in enumerate(completed[-5:]):
        facts = {key: row.get(key) for key in (
            "symbol", "source_time_s", "open", "high", "low", "close", "volume",
            "retrieved_at", "corrected", "revision_no")}
        facts["completion"] = "completed by application interval policy; not exchange finality"
        add(f"interval.completed.{index + 1}", "interval_candle", facts)
    if not completed:
        unavailable.append("No saved completed interval candles are available for this instrument.")
    forming = [row for row in interval_rows if row.get("app_completion") == "forming"]
    if forming:
        row = forming[-1]
        facts = {key: row.get(key) for key in (
            "symbol", "source_time_s", "open", "high", "low", "close", "volume", "retrieved_at")}
        facts["completion"] = "forming/provisional; not a completed candle"
        add("interval.provisional", "provisional_candle", facts)

    indicator = account.get("indicators", {}).get(symbol)
    if indicator:
        latest_completed_time = completed[-1]["source_time_s"] if completed else None
        latest_row = next((row for row in reversed(indicator.get("rows", []))
                           if row.get("source_time_s") == latest_completed_time), None)
        facts = {
            "fast_window": indicator.get("fast_window"),
            "slow_window": indicator.get("slow_window"),
            "latest_completed_values": latest_row,
            "latest_confirmed_crossovers": indicator.get("confirmed_signals", [])[-5:],
            "provisional_signal": indicator.get("provisional_signal"),
        }
        add("indicators.latest", "indicators", facts)
    else:
        unavailable.append("SMA and signal calculations are unavailable for this instrument.")

    account_facts = {
        "classification": "simulated paper account; not real money",
        "initial_cash_usd": _account_amount(account.get("initial_cash_cents", 0)),
        "cash_usd": _account_amount(account.get("cash_cents", 0)),
        "realized_pnl_usd": _account_amount(account.get("realized_pnl_cents", 0)),
        "unrealized_pnl_usd": _account_amount(account.get("unrealized_pnl_cents")),
        "equity_usd": _account_amount(account.get("equity_cents")),
        "ai_trading_mode": "enabled" if ai_state.get("enabled") else "disabled",
    }
    add("account.summary", "account", account_facts)
    positions = [row for row in account.get("positions", []) if row.get("symbol") == symbol]
    if positions:
        for index, position in enumerate(positions[-2:]):
            facts = {"symbol": symbol, "quantity": position.get("quantity"),
                     "cost_basis_usd": _account_amount(position.get("cost_cents", 0)),
                     "mark_price_usd": position.get("mark_price"),
                     "mark_time_s": position.get("mark_time_s"),
                     "market_value_usd": _account_amount(position.get("market_value_cents")),
                     "unrealized_pnl_usd": _account_amount(position.get("unrealized_pnl_cents"))}
            add(f"account.position.{index + 1}", "position", facts)
    else:
        add("account.position.none", "position", {"symbol": symbol, "open_position": "none"})

    decisions = [row for row in ai_state.get("decisions", []) if row.get("symbol") == symbol][:5]
    for index, decision in enumerate(decisions):
        facts = {key: decision.get(key) for key in (
            "symbol", "candle_time_s", "ai_decision", "explanation", "confidence", "sma_signal",
            "response_validated", "eligible", "outcome", "reason", "order_id")}
        add(f"ai.decision.{index + 1}", "ai_decision", facts)
    if not decisions:
        unavailable.append("No saved AI trading decisions are available for this instrument.")

    orders = [row for row in account.get("orders", []) if row.get("symbol") == symbol][:5]
    for index, order in enumerate(orders):
        facts = {key: order.get(key) for key in (
            "order_id", "symbol", "side", "status", "signal_time_s", "fill_time_s",
            "fill_price", "quantity", "notional_cents")}
        if order.get("notional_cents") is not None:
            facts["notional_usd"] = _usd(order["notional_cents"])
        add(f"paper.order.{index + 1}", "paper_order", facts)
    if not orders:
        add("paper.orders.none", "paper_order", {"symbol": symbol, "orders": "none saved"})

    fills = [row for row in account.get("fills", []) if row.get("symbol") == symbol][:5]
    for index, fill in enumerate(fills):
        facts = {key: fill.get(key) for key in (
            "fill_id", "order_id", "symbol", "side", "fill_time_s", "fill_price",
            "quantity", "notional_cents", "realized_pnl_cents")}
        facts["notional_usd"] = _usd(fill.get("notional_cents", 0))
        facts["realized_pnl_usd"] = _usd(fill.get("realized_pnl_cents", 0))
        add(f"paper.fill.{index + 1}", "paper_fill", facts)
    if not fills:
        add("paper.fills.none", "paper_fill", {"symbol": symbol, "fills": "none saved"})

    if backtest:
        trades = backtest.get("trades", [])[-5:]
        facts = {key: backtest.get(key) for key in (
            "run_id", "symbol", "starting_cash_cents", "ending_cash_cents", "realized_pnl_cents",
            "unrealized_pnl_cents", "equity_cents", "bar_count", "first_time_s", "last_time_s")}
        for cents_key in ("starting_cash", "ending_cash", "realized_pnl", "unrealized_pnl", "equity"):
            source_key = "starting_cash_cents" if cents_key == "starting_cash" else f"{cents_key}_cents"
            if backtest.get(source_key) is not None:
                facts[f"{cents_key}_usd"] = _usd(backtest[source_key])
        facts.update({"classification": "stored simulated backtest; not live performance",
                      "trade_count": len(backtest.get("trades", [])),
                      "recent_trades": [{key: trade.get(key) for key in (
                          "side", "signal_time_s", "fill_time_s", "fill_price", "quantity",
                          "notional_cents", "realized_pnl_cents")} for trade in trades]})
        add("backtest.latest", "backtest", facts)
    else:
        unavailable.append("No stored backtest result is available for this instrument.")

    availability = {
        "instrument": symbol,
        "available_categories": sorted(available),
        "unavailable_categories": unavailable,
        "data_labels": ["saved historical data", "saved stream observations", "simulated paper account",
                        "simulated paper orders and fills", "stored simulated backtest"],
    }
    add("workstation.availability", "unavailable", availability)
    context = {"instrument": symbol, "sources": sources, "availability": availability}
    encoded = json.dumps(context, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if len(encoded) > MAX_CONTEXT_CHARS:
        raise ValueError("bounded market context exceeded its configured limit")
    return context, source_index, unavailable


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate response key")
        result[key] = value
    return result


def _numbers(value: str) -> set[Decimal]:
    numbers = set()
    for match in NUMBER_RE.findall(value):
        normalized = match.replace(",", "").replace("$", "").replace("€", "").replace("£", "").replace("%", "").strip()
        try:
            numbers.add(Decimal(normalized))
        except InvalidOperation:
            continue
    return numbers


def validate_chat_response(raw: str, sources: dict[str, dict], api_key: str | None = None) -> tuple[str, list[str]]:
    try:
        if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_RESPONSE_CHARS:
            raise ValueError("bounded response required")
        if api_key and api_key in raw:
            raise ValueError("provider credential in answer")
        parsed = json.loads(raw, object_pairs_hook=_unique_object,
                            parse_constant=lambda _value: (_ for _ in ()).throw(ValueError("nonfinite")))
        if not isinstance(parsed, dict) or set(parsed) != RESPONSE_KEYS:
            raise ValueError("wrong response shape")
        answer = parsed["answer"]
        citations = parsed["citations"]
        if not isinstance(answer, str) or not answer.strip() or len(answer) > 1800:
            raise ValueError("invalid answer")
        if not isinstance(citations, list) or len(citations) > 8 or any(not isinstance(item, str) for item in citations):
            raise ValueError("invalid citations")
        if len(citations) != len(set(citations)) or any(item not in sources for item in citations):
            raise ValueError("unknown citations")
        cited_text = json.dumps([sources[item] for item in citations], ensure_ascii=False, allow_nan=False)
        if _numbers(answer) - _numbers(cited_text):
            raise ValueError("answer contains unsupported numeric facts")
        lowered = answer.lower()
        cited_categories = {sources[item]["category"] for item in citations}
        if re.search(r"\bi (?:have )?(?:placed|bought|sold|executed|changed|modified|updated|submitted)\b",
                     lowered):
            raise ValueError("assistant must not claim to execute or modify workstation state")
        capability_only = bool(re.search(
            r"\b(?:cannot|can't|does not|won't|will not)\s+(?:place|execute|submit|modify|change)\s+"
            r"(?:simulated\s+|paper\s+)?(?:orders?|trades?|settings?)\b", lowered))
        if re.search(r"\b(?:price|close|open|high|low|candle|market quote)\b", lowered) and \
                not cited_categories.intersection({"stream_observation", "stream_candle",
                                                  "interval_candle", "provisional_candle", "indicators",
                                                  "position", "unavailable"}):
            raise ValueError("market answer lacks market evidence")
        if re.search(r"\b(?:cash|balance|equity|p&l|profit|loss|account|position)\b", lowered) and \
                not cited_categories.intersection({"account", "position", "paper_fill", "backtest", "unavailable"}):
            raise ValueError("account answer lacks account evidence")
        if not capability_only and re.search(
                r"\b(?:buy|sell|bought|sold|paper order|paper fill|filled|trade|trades)\b", lowered) and \
                not cited_categories.intersection({"paper_order", "paper_fill", "ai_decision", "backtest", "unavailable"}):
            raise ValueError("trading answer lacks simulated activity evidence")
        if any(term in lowered for term in ("backtest", "backtested", "simulated return")) and \
                not any(sources[item]["category"] in ("backtest", "unavailable") for item in citations):
            raise ValueError("backtest answer lacks a backtest citation")
        return answer.strip(), citations
    except (ValueError, TypeError, json.JSONDecodeError):
        raise MarketChatResponseInvalid("The market assistant response failed validation.") from None


def answer_market_question(request: MarketChatRequest, dashboard: dict, store: TradingStore,
                           provider: Callable[[list[dict[str, str]]], str] | None = None) -> MarketChatResponse:
    account = store.account()
    completed_context = store.decision_context(request.symbol)
    if completed_context is not None:
        account.update(completed_context["account"])
    else:
        account["unrealized_pnl_cents"] = None
        account["equity_cents"] = None
        account["positions"] = [{**position, "mark_price": None, "mark_time_s": None,
                                  "market_value_cents": None, "unrealized_pnl_cents": None}
                                 for position in account.get("positions", [])]
    ai_state = store.ai_trading_status()
    backtest = store.latest_backtest(request.symbol)
    context, sources, unavailable = build_workstation_context(
        request.symbol, dashboard, account, ai_state, backtest)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"question": request.question, "evidence": context},
            ensure_ascii=False, allow_nan=False, separators=(",", ":"))},
    ]
    raw = (provider(messages) if provider else
           openrouter.complete_messages(messages, max_tokens=MARKET_CHAT_MAX_TOKENS))
    answer, citation_ids = validate_chat_response(raw, sources, api_key=get_openrouter_api_key())
    citations = [MarketChatCitation(id=ref, title=_title(sources[ref]["category"], request.symbol))
                 for ref in citation_ids]
    cited_categories = {sources[item]["category"] for item in citation_ids}
    if cited_categories and cited_categories <= {"unavailable"}:
        data_status = "unavailable"
    elif citations and unavailable:
        data_status = "partial"
    elif citations:
        data_status = "grounded"
    elif not context["availability"]["available_categories"]:
        data_status = "unavailable"
    else:
        data_status = "partial"
    return MarketChatResponse(answer=answer, citations=citations, data_status=data_status,
                              unavailable=unavailable[:8])
