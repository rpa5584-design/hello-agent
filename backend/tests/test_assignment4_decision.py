"""The decision endpoint uses saved fixtures and mocked model outputs only."""
from datetime import datetime, timezone
import json

import pytest
from fastapi.testclient import TestClient

from app.assignment4 import database
from app.assignment4.__init__ import create_app
from app.assignment4.dashboard_store import DashboardStore, DEFAULT_USAGE, EMPTY_CONTROL
from app.services import openrouter


BASE = 1_760_000_000 - (1_760_000_000 % 60)


def prepared_app(path, *, with_market=True, completed_count=25, include_forming=True):
    database.initialize(path)
    if with_market:
        market = DashboardStore(path)
        closes = ([100.0] * 20 + [120.0] * 5)[:completed_count]
        if include_forming:
            closes.append(500.0)
        rows = []
        for index, close in enumerate(closes):
            rows.append({"source_time_s": BASE + index * 60, "open": close,
                         "high": close + 1, "low": close - 1, "close": close,
                         "volume": None})
        retrieved_at = datetime.fromtimestamp(BASE + completed_count * 60 + 30, timezone.utc)
        market.record_bars("BTC-USD", rows, retrieved_at, {"interval": "1m"},
                           "yahoo_interval", dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))
        with database.connect(path) as connection:
            connection.execute("""INSERT INTO paper_account
                (singleton,initial_cash_cents,cash_cents,realized_pnl_cents,created_at)
                VALUES (1,1000000,800000,5000,'2026-01-01T00:00:00+00:00')""")
            connection.execute("INSERT INTO paper_positions VALUES ('BTC-USD','1.00000000',20000)")
            connection.execute("""INSERT INTO paper_orders
                (symbol,side,status,signal_time_s,created_at)
                VALUES ('BTC-USD','SELL','PENDING',?, '2026-01-01T00:00:00+00:00')""",
                (BASE + 20 * 60,))
    return create_app(path, offline=True)


@pytest.fixture
def client(tmp_path):
    app = prepared_app(tmp_path / "decision.sqlite3")
    with TestClient(app) as test_client:
        yield test_client


def response_text(decision="HOLD", *, symbol="BTC-USD", confidence=0.75,
                  explanation="The saved crossover and account context support waiting."):
    return json.dumps({"decision": decision, "explanation": explanation,
                       "confidence": confidence, "symbol": symbol})


@pytest.mark.parametrize("decision", ["BUY", "SELL", "HOLD"])
def test_valid_decisions_use_saved_completed_context_and_do_not_trade(client, monkeypatch, decision):
    calls = []
    limits = []

    def provider(messages, **kwargs):
        calls.append(messages)
        limits.append(kwargs.get("max_tokens"))
        return response_text(decision)

    monkeypatch.setattr(openrouter, "complete_messages", provider)
    before = client.get("/api/assignment4/paper/account").json()
    result = client.post("/api/assignment4/decision", json={"symbol": "BTC-USD"})
    after = client.get("/api/assignment4/paper/account").json()

    assert result.status_code == 200
    assert result.json() == {"decision": decision,
        "explanation": "The saved crossover and account context support waiting.",
        "confidence": 0.75, "symbol": "BTC-USD"}
    assert set(result.json()) == {"decision", "explanation", "confidence", "symbol"}
    assert len(calls) == 1
    assert limits == [256]
    assert calls[0][0]["role"] == "system"
    context = json.loads(calls[0][1]["content"])["context"]
    assert context["symbol"] == "BTC-USD"
    assert len(context["recent_completed_candles"]) == 20
    assert all(row["app_completion"] == "interval_elapsed_by_app" for row in context["recent_completed_candles"])
    assert context["recent_completed_candles"][-1]["source_time_s"] == BASE + 24 * 60
    assert context["sma_5"] == 120
    assert context["sma_20"] == 105
    assert context["latest_confirmed_crossover_signal"]["signal"] == "UP"
    assert context["account"]["cash_cents"] == 800000
    assert context["account"]["positions"][0]["quantity"] == "1.00000000"
    assert context["account"]["positions"][0]["mark_price"] == 120
    assert context["account"]["positions"][0]["mark_time_s"] == BASE + 24 * 60
    assert context["account"]["pending_orders"] == [
        {"symbol": "BTC-USD", "side": "SELL", "status": "PENDING"}]
    assert before == after  # the AI endpoint reads state; it never syncs or places trades


@pytest.mark.parametrize("raw", [
    "not json",
    response_text("SHORT"),
    response_text(confidence=1.01),
    response_text(confidence=-0.01),
    response_text(confidence=True),
    response_text(symbol="DOGE-USD"),
    '{"decision":"HOLD","explanation":"Wait","confidence":0.5}',
    response_text()[:-1] + ',"cash_cents":999999}',
    '{"decision":"HOLD","decision":"BUY","explanation":"Wait","confidence":0.5,"symbol":"BTC-USD"}',
    response_text(explanation="The balance is $999999."),
])
def test_invalid_model_response_is_rejected_without_leaking_payload(client, monkeypatch, raw):
    monkeypatch.setattr(openrouter, "complete_messages", lambda _messages, **_kwargs: raw)
    result = client.post("/api/assignment4/decision", json={"symbol": "BTC-USD"})
    assert result.status_code == 502
    assert result.json() == {"detail": "AI decision response failed application validation."}
    assert "999999" not in result.text


def test_response_for_another_supported_symbol_is_rejected(client, monkeypatch):
    monkeypatch.setattr(openrouter, "complete_messages",
                        lambda _messages, **_kwargs: response_text(symbol="ETH-USD"))
    result = client.post("/api/assignment4/decision", json={"symbol": "BTC-USD"})
    assert result.status_code == 502
    assert result.json() == {"detail": "AI decision response failed application validation."}


@pytest.mark.parametrize("body", [{}, {"symbol": "DOGE-USD"},
                                    {"symbol": "BTC-USD", "account": {"cash_cents": 1}}])
def test_invalid_or_unknown_request_fails_before_provider(client, monkeypatch, body):
    calls = []
    monkeypatch.setattr(openrouter, "complete_messages", lambda messages, **_kwargs: calls.append(messages))
    result = client.post("/api/assignment4/decision", json=body)
    assert result.status_code == 422
    assert calls == []


def test_missing_saved_market_context_returns_safe_conflict_without_provider(tmp_path, monkeypatch):
    app = prepared_app(tmp_path / "empty.sqlite3", with_market=False)
    calls = []
    monkeypatch.setattr(openrouter, "complete_messages", lambda messages, **_kwargs: calls.append(messages))
    with TestClient(app) as client:
        result = client.post("/api/assignment4/decision", json={"symbol": "BTC-USD"})
    assert result.status_code == 409
    assert result.json() == {"detail": "Saved completed market context is unavailable."}
    assert calls == []


def test_incomplete_sma_context_allows_only_hold(tmp_path, monkeypatch):
    app = prepared_app(tmp_path / "short-history.sqlite3", completed_count=10,
                       include_forming=False)
    monkeypatch.setattr(openrouter, "complete_messages", lambda _messages, **_kwargs: response_text("BUY"))
    with TestClient(app) as client:
        result = client.post("/api/assignment4/decision", json={"symbol": "BTC-USD"})
    assert result.status_code == 502
    assert result.json() == {"detail": "AI decision response failed application validation."}


@pytest.mark.parametrize(("error", "status", "message"), [
    (openrouter.ChatConfigurationError("private configuration"), 503,
     "AI decision service is not configured."),
    (openrouter.ChatProviderError("private provider detail"), 502,
     "AI decision service is unavailable or returned no usable response."),
])
def test_unavailable_ai_service_is_safe(client, monkeypatch, error, status, message):
    def unavailable(_messages, **_kwargs):
        raise error

    monkeypatch.setattr(openrouter, "complete_messages", unavailable)
    result = client.post("/api/assignment4/decision", json={"symbol": "BTC-USD"})
    assert result.status_code == status
    assert result.json() == {"detail": message}
    assert "private" not in result.text
