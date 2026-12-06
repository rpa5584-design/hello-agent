"""AI-assisted simulated order tests use offline candles and fake providers."""
from datetime import datetime, timezone
import json

import pytest
from fastapi.testclient import TestClient

from app.assignment4 import database
from app.assignment4 import create_app
from app.assignment4.dashboard_store import DashboardStore, DEFAULT_USAGE, EMPTY_CONTROL
from app.assignment4.trading_store import TradingStore
from app.services import openrouter

BASE = 1_760_000_000 - (1_760_000_000 % 60)


def candle(index, close, *, opened=None):
    opened = close if opened is None else opened
    return {"source_time_s": BASE + index * 60, "open": opened,
            "high": max(opened, close) + 1, "low": min(opened, close) - 1,
            "close": close, "volume": None}


def prepare(tmp_path, *, seed_account=True):
    path = tmp_path / "automated.sqlite3"
    database.initialize(path)
    market = DashboardStore(path)
    rows = [candle(index, 100) for index in range(20)]
    market.record_bars("BTC-USD", rows,
        datetime.fromtimestamp(BASE + 20 * 60 + 30, timezone.utc), {"interval": "1m"},
        "yahoo_interval", dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))
    with database.connect(path) as connection:
        if seed_account:
            connection.execute("""INSERT INTO paper_account
                (singleton,initial_cash_cents,cash_cents,realized_pnl_cents,created_at)
                VALUES (1,1000000,1000000,0,'2026-01-01T00:00:00+00:00')""")
    store = TradingStore(path)
    store.set_ai_trading_mode(True)
    return path, market, store


def add_completed(market, index, close, *, opened=None):
    market.record_bars("BTC-USD", [candle(index, close, opened=opened)],
        datetime.fromtimestamp(BASE + (index + 1) * 60 + 30, timezone.utc),
        {"interval": "1m"}, "yahoo_interval", dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))


def raw(decision, symbol="BTC-USD"):
    return json.dumps({"decision": decision,
        "explanation": "The completed crossover supports this simulated action.",
        "confidence": 0.8, "symbol": symbol})


def test_agreeing_ai_and_bullish_sma_places_pending_order_then_existing_sync_fills(tmp_path):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 120)
    calls = []
    provider = lambda messages: calls.append(messages) or raw("BUY")

    account = store.sync(decision_provider=provider)
    status = store.ai_trading_status()
    record = status["latest_decision"]
    assert account["orders"][-1]["side"] == "BUY"
    assert account["orders"][-1]["status"] == "PENDING"
    assert record["sma_signal"] == "UP"
    assert record["eligible"] and record["response_validated"]
    assert record["outcome"] == "ORDER_PLACED"
    assert len(calls) == 1

    add_completed(market, 21, 121, opened=125)
    filled = store.sync(decision_provider=lambda _messages: raw("HOLD"))
    buy = next(order for order in filled["orders"] if order["side"] == "BUY")
    assert buy["status"] == "FILLED"
    assert buy["fill_time_s"] == BASE + 21 * 60
    assert buy["fill_price"] == 125
    assert filled["cash_cents"] < 1_000_000
    audit = next(item for item in store.ai_trading_status()["decisions"]
                 if item["candle_time_s"] == BASE + 20 * 60)
    assert "filled at the next completed candle open" in audit["reason"]
    assert audit["account_state"]["cash_cents"] == filled["cash_cents"]


@pytest.mark.parametrize(("decision", "expected_reason"), [
    ("SELL", "disagreed"), ("HOLD", "HOLD"),
])
def test_disagreement_and_hold_skip_without_order(tmp_path, decision, expected_reason):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 120)
    account = store.sync(decision_provider=lambda _messages: raw(decision))
    record = store.ai_trading_status()["latest_decision"]
    assert not [order for order in account["orders"] if order["signal_time_s"] == BASE + 20 * 60]
    assert record["outcome"] == "TRADE_SKIPPED"
    assert expected_reason.lower() in record["reason"].lower()


def test_sell_agreement_without_position_is_safely_skipped(tmp_path):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 80)
    account = store.sync(decision_provider=lambda _messages: raw("SELL"))
    record = store.ai_trading_status()["latest_decision"]
    assert not account["orders"]
    assert "no open position" in record["reason"].lower()
    assert record["sma_signal"] == "DOWN"


def test_insufficient_cash_skips_buy_without_order(tmp_path):
    path, market, store = prepare(tmp_path)
    with database.connect(path) as connection:
        connection.execute("UPDATE paper_account SET cash_cents=0 WHERE singleton=1")
    add_completed(market, 20, 120)
    account = store.sync(decision_provider=lambda _messages: raw("BUY"))
    assert not account["orders"]
    assert "insufficient available cash" in store.ai_trading_status()["latest_decision"]["reason"].lower()


def test_forming_candle_is_not_evaluated_until_it_becomes_completed(tmp_path):
    _, market, store = prepare(tmp_path)
    market.record_bars("BTC-USD", [candle(20, 120)],
        datetime.fromtimestamp(BASE + 20 * 60 + 30, timezone.utc), {"interval": "1m"},
        "yahoo_interval", dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))
    calls = []
    store.sync(decision_provider=lambda messages: calls.append(messages) or raw("BUY"))
    assert not calls
    assert store.ai_trading_status()["latest_decision"] is None
    market.record_bars("BTC-USD", [candle(20, 120)],
        datetime.fromtimestamp(BASE + 21 * 60 + 1, timezone.utc), {"interval": "1m"},
        "yahoo_interval", dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))
    store.sync(decision_provider=lambda messages: calls.append(messages) or raw("BUY"))
    assert len(calls) == 1
    assert store.ai_trading_status()["latest_decision"]["candle_time_s"] == BASE + 20 * 60


def test_duplicate_sync_refresh_or_reconnect_does_not_repeat_decision_or_order(tmp_path):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 120)
    calls = []
    provider = lambda messages: calls.append(messages) or raw("BUY")
    store.sync(decision_provider=provider)
    TradingStore(store.path).sync(decision_provider=provider)  # simulates a refreshed client/reconnected worker
    assert len(calls) == 1
    assert len(store.account()["orders"]) == 1
    with database.connect(store.path, readonly=True) as connection:
        assert connection.execute("SELECT count(*) FROM ai_trading_decisions").fetchone()[0] == 1


def test_provider_failure_is_audited_and_never_places_trade(tmp_path):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 120)

    def unavailable(_messages):
        raise RuntimeError("private provider detail")

    account = store.sync(decision_provider=unavailable)
    record = store.ai_trading_status()["latest_decision"]
    assert account["orders"] == []
    assert record["outcome"] == "TRADE_SKIPPED"
    assert not record["response_validated"]
    assert "private" not in record["reason"]


def test_invalid_validated_decision_response_is_audited_and_never_places_trade(tmp_path):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 120)
    account = store.sync(decision_provider=lambda _messages: '{"decision":"BUY"}')
    record = store.ai_trading_status()["latest_decision"]
    assert account["orders"] == []
    assert record["outcome"] == "TRADE_SKIPPED"
    assert not record["response_validated"]
    assert record["ai_decision"] is None


def test_newer_candle_arriving_during_provider_call_makes_decision_stale(tmp_path):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 120)

    def provider(_messages):
        add_completed(market, 21, 121)
        return raw("BUY")

    account = store.sync(decision_provider=provider)
    assert account["orders"] == []
    record = store.ai_trading_status()["latest_decision"]
    assert record["outcome"] == "TRADE_SKIPPED"
    assert "newer completed candle" in record["reason"].lower()


def test_automated_decision_uses_bounded_tokens_and_hold_stays_orderless(tmp_path, monkeypatch):
    _, market, store = prepare(tmp_path)
    add_completed(market, 20, 100)
    limits = []

    def completion(_messages, **kwargs):
        limits.append(kwargs.get("max_tokens"))
        return raw("HOLD")

    monkeypatch.setattr(openrouter, "complete_messages", completion)
    account = store.sync()
    record = store.ai_trading_status()["latest_decision"]
    assert limits == [256]
    assert record["response_validated"]
    assert record["outcome"] == "TRADE_SKIPPED"
    assert account["orders"] == []


def test_mode_is_disabled_by_default_and_enable_baseline_avoids_historical_orders(tmp_path):
    untouched_path = tmp_path / "default-off.sqlite3"
    database.initialize(untouched_path)
    assert TradingStore(untouched_path).ai_trading_status()["enabled"] is False

    path, market, store = prepare(tmp_path)
    store.set_ai_trading_mode(False)
    assert store.ai_trading_status()["enabled"] is False
    store.set_ai_trading_mode(True)
    account = store.sync(decision_provider=lambda _messages: pytest.fail("no old candle may call AI"))
    assert account["orders"] == []


def test_mode_http_controls_are_explicit_and_persisted(tmp_path):
    path, _, _ = prepare(tmp_path)
    app = create_app(path, offline=True)
    with TestClient(app) as client:
        initial = client.get("/api/assignment4/ai-trading")
        assert initial.status_code == 200 and initial.json()["enabled"] is True
        disabled = client.post("/api/assignment4/ai-trading/mode", json={"enabled": False})
        assert disabled.status_code == 200 and disabled.json()["enabled"] is False
        assert client.get("/api/assignment4/ai-trading").json()["enabled"] is False
        enabled = client.post("/api/assignment4/ai-trading/mode", json={"enabled": True})
        assert enabled.status_code == 200 and enabled.json()["enabled"] is True
        assert client.post("/api/assignment4/ai-trading/mode", json={"enabled": 1}).status_code == 422
