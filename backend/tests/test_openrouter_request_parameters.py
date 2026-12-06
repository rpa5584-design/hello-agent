"""OpenRouter requests include bounded outputs and disable model reasoning."""
import json

import httpx

from app.assignment4.decision_models import DecisionRequest
from app.assignment4.decision_service import make_decision
from app.assignment4.market_chat import answer_market_question
from app.assignment4.chat_models import MarketChatRequest
from app.services import openrouter


def test_text_completion_sends_selected_limit_and_disabled_reasoning(monkeypatch):
    requests = []

    class Transport:
        def __init__(self, retries=0):
            assert retries == 0

        def __enter__(self): return self
        def __exit__(self, *_): pass

        def handle_request(self, request):
            requests.append(request)
            return httpx.Response(200, json={"choices": [{"message": {
                "role": "assistant", "content": "ok"}}]}, request=request)

    monkeypatch.setattr(openrouter.httpx, "HTTPTransport", Transport)
    monkeypatch.setattr(openrouter, "get_openrouter_api_key", lambda: "test-secret")
    monkeypatch.setattr(openrouter, "get_openrouter_model", lambda: "nvidia/nemotron-3.5-super-vl:free")

    assert openrouter.complete_messages([{"role": "user", "content": "hello"}],
                                        max_tokens=120) == "ok"
    assert len(requests) == 1
    payload = json.loads(requests[0].content)
    assert payload["model"] == "nvidia/nemotron-3.5-super-vl:free"
    assert payload["messages"] == [{"role": "user", "content": "hello"}]
    assert payload["reasoning"] == {"enabled": False}
    assert payload["max_tokens"] == 120


def test_text_completion_has_a_bounded_default_and_rejects_invalid_limits(monkeypatch):
    requests = []

    class Transport:
        def __init__(self, retries=0): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def handle_request(self, request):
            requests.append(request)
            return httpx.Response(200, json={"choices": [{"message": {
                "role": "assistant", "content": "ok"}}]}, request=request)

    monkeypatch.setattr(openrouter.httpx, "HTTPTransport", Transport)
    monkeypatch.setattr(openrouter, "get_openrouter_api_key", lambda: "test-secret")
    monkeypatch.setattr(openrouter, "get_openrouter_model", lambda: "test/text")
    assert openrouter.complete_messages([{"role": "user", "content": "hello"}]) == "ok"
    assert json.loads(requests[0].content)["max_tokens"] == openrouter.DEFAULT_MAX_TOKENS
    for invalid in (0, -1, 1.5, True, 8193):
        try:
            openrouter.complete_messages([], max_tokens=invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid token limit should be rejected")
    assert len(requests) == 1


def test_decision_service_selects_short_bounded_output(monkeypatch):
    captured = []

    class Store:
        def decision_context(self, symbol, **_kwargs):
            return {
                "symbol": symbol,
                "recent_completed_candles": [{"symbol": symbol, "source_time_s": 1760000000,
                    "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
                    "volume": None, "provenance": "yahoo_interval",
                    "app_completion": "interval_elapsed_by_app"}],
                "sma_5": 100.0, "sma_20": 100.0,
                "latest_confirmed_crossover_signal": None,
                "account": {"initial_cash_cents": 1000000, "cash_cents": 1000000,
                    "realized_pnl_cents": 0, "unrealized_pnl_cents": 0,
                    "equity_cents": 1000000, "positions": [], "pending_orders": []},
            }

    def completion(messages, **kwargs):
        captured.append((messages, kwargs))
        return json.dumps({"decision": "HOLD", "explanation": "Waiting is reasonable.",
                           "confidence": 0.5, "symbol": "BTC-USD"})

    monkeypatch.setattr(openrouter, "complete_messages", completion)
    result = make_decision(DecisionRequest(symbol="BTC-USD"), Store())
    assert result.decision == "HOLD"
    assert captured[0][1] == {"max_tokens": 256}


def test_market_chat_service_selects_bounded_answer_output(monkeypatch):
    captured = []

    class Store:
        def account(self):
            return {"initial_cash_cents": 1000000, "cash_cents": 1000000,
                "realized_pnl_cents": 0, "unrealized_pnl_cents": None,
                "equity_cents": None, "positions": [], "indicators": {},
                "orders": [], "fills": []}

        def decision_context(self, _symbol): return None
        def ai_trading_status(self): return {"enabled": False, "decisions": []}
        def latest_backtest(self, _symbol): return None

    def completion(messages, **kwargs):
        captured.append((messages, kwargs))
        return json.dumps({"answer": "APPLICATION-OPENROUTER-OK", "citations": []})

    monkeypatch.setattr(openrouter, "complete_messages", completion)
    result = answer_market_question(
        MarketChatRequest(symbol="BTC-USD", question="Reply with exactly: APPLICATION-OPENROUTER-OK"),
        {"quotes": {}, "stream_candles": [], "interval_bars": []}, Store())
    assert result.answer == "APPLICATION-OPENROUTER-OK"
    assert captured[0][1] == {"max_tokens": 1024}
