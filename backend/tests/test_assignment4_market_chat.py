"""Market-workstation chatbot tests use only local SQLite fixtures and fake AI text."""
from datetime import datetime, timezone
import json

import pytest
from fastapi.testclient import TestClient

from app.assignment4 import create_app, database
from app.assignment4 import market_chat
from app.assignment4.chat_models import MarketChatRequest
from app.assignment4.dashboard_store import DashboardStore, DEFAULT_USAGE, EMPTY_CONTROL
from app.assignment4.trading_store import TradingStore
from app.services import openrouter

BASE = 1_760_000_000 - (1_760_000_000 % 60)


def prepared(path):
    database.initialize(path)
    market = DashboardStore(path)
    rows = []
    closes = [100.0] * 20 + [120.0, 122.0]
    for index, close in enumerate(closes):
        opened = 121.0 if index == 21 else close
        rows.append({"source_time_s": BASE + index * 60, "open": opened,
                     "high": max(opened, close) + 1, "low": min(opened, close) - 1,
                     "close": close, "volume": None})
    market.record_bars("BTC-USD", rows,
        datetime.fromtimestamp(BASE + len(rows) * 60 + 30, timezone.utc),
        {"interval": "1m"}, "yahoo_interval", dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))
    market.record_bars("BTC-USD", [{"source_time_s": BASE + len(rows) * 60, "open": 1.0,
        "high": 2.0, "low": 0.5, "close": 1.0, "volume": None}],
        datetime.fromtimestamp(BASE + len(rows) * 60 + 30, timezone.utc),
        {"interval": "1m"}, "yahoo_interval", dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))
    market.record_stream({"id": "BTC-USD", "time": (BASE + 21 * 60) * 1000,
        "price": 122.5, "quote_type": 41, "market_hours": 1},
        datetime.fromtimestamp(BASE + 21 * 60 + 10, timezone.utc),
        dict(EMPTY_CONTROL), dict(DEFAULT_USAGE))
    store = TradingStore(path)
    account = store.sync()
    backtest = store.run_backtest("BTC-USD")
    with database.connect(path) as connection:
        order = account["orders"][0]
        connection.execute("""INSERT INTO ai_trading_decisions
            (symbol,candle_time_s,candle_version_id,ai_decision,explanation,confidence,sma_signal,
             response_validated,eligible,order_id,outcome,reason,account_state_json,created_at)
            VALUES ('BTC-USD',?,?, 'BUY','The confirmed crossover agreed.',0.8,'UP',1,1,?,
                    'ORDER_PLACED','Pending simulated order','{}','2026-12-03T12:00:00+00:00')""",
            (BASE + 20 * 60, rows[-2]["source_time_s"], order["order_id"]))
    return market, store, backtest


@pytest.fixture
def client(tmp_path):
    path = tmp_path / "market-chat.sqlite3"
    prepared(path)
    app = create_app(path, offline=True)
    with TestClient(app) as test_client:
        yield test_client


def model_json(answer, citations):
    return json.dumps({"answer": answer, "citations": citations})


def test_grounded_answer_receives_bounded_relevant_workstation_context(client, monkeypatch):
    captured = []

    def provider(messages, **kwargs):
        captured.extend(messages)
        assert kwargs.get("max_tokens") == 1024
        assert len(messages) == 2  # no hotel RAG or unbounded browser history
        prompt = json.loads(messages[1]["content"])
        evidence = prompt["evidence"]
        assert len(messages[1]["content"]) < 18_000
        categories = {source["category"] for source in evidence["sources"]}
        assert {"stream_observation", "interval_candle", "indicators", "account",
                "provisional_candle", "ai_decision", "paper_order", "paper_fill", "backtest"} <= categories
        completed = next(source for source in evidence["sources"]
                         if source["id"] == "interval.completed.5")
        assert completed["facts"]["close"] == 122.0
        assert completed["facts"]["completion"].startswith("completed by application")
        forming = next(source for source in evidence["sources"] if source["id"] == "interval.provisional")
        assert forming["facts"]["completion"] == "forming/provisional; not a completed candle"
        indicators = next(source for source in evidence["sources"] if source["id"] == "indicators.latest")
        assert indicators["facts"]["provisional_signal"]["signal_status"] == "provisional"
        position = next(source for source in evidence["sources"] if source["category"] == "position")
        assert position["facts"]["mark_time_s"] == BASE + 21 * 60
        assert position["facts"]["mark_price_usd"] == 122.0
        return model_json("$122.00 USD is the latest saved completed interval close.",
                          ["interval.completed.5"])

    monkeypatch.setattr(openrouter, "complete_messages", provider)
    result = client.post("/api/assignment4/chat", json={
        "symbol": "BTC-USD", "question": "What is the latest completed interval close?"})
    assert result.status_code == 200
    assert result.json()["answer"] == "$122.00 USD is the latest saved completed interval close."
    assert result.json()["citations"] == [{"id": "interval.completed.5",
                                           "title": "Saved interval candle · BTC-USD"}]
    assert result.json()["data_status"] == "grounded"
    assert "No stored backtest" not in result.json()["unavailable"]


def test_project_owner_questions_use_backend_attribution(tmp_path):
    path = tmp_path / "owner-chat.sqlite3"
    market, store, _ = prepared(path)

    def provider(messages):
        prompt = messages[0]["content"]
        assert "The owner of this website and project is Rayan Alanazi." in prompt
        assert "مالك هذا الموقع والمشروع هو Rayan Alanazi." in prompt
        assert "configured OpenRouter model" in prompt
        assert "Who created this project" in prompt and "من صاحب المشروع؟" in prompt
        question = json.loads(messages[1]["content"])["question"]
        answer = ("مالك هذا الموقع والمشروع هو Rayan Alanazi."
                  if question.startswith("من ") else
                  "The owner of this website and project is Rayan Alanazi.")
        return model_json(answer, [])

    for question in (
        "Who owns this website?", "Who made this website?", "Who created this project?",
        "Who is the owner?", "من صاحب الموقع؟", "من سواك؟", "من صاحب المشروع؟",
    ):
        result = market_chat.answer_market_question(
            MarketChatRequest(symbol="BTC-USD", question=question), market.snapshot(), store,
            provider=provider)
        expected = ("مالك هذا الموقع والمشروع هو Rayan Alanazi."
                    if question.startswith("من ") else
                    "The owner of this website and project is Rayan Alanazi.")
        assert result.answer == expected
        assert result.citations == []


def test_workstation_provider_identity_is_distinct_from_project_ownership(tmp_path):
    path = tmp_path / "provider-chat.sqlite3"
    market, store, _ = prepared(path)
    answer = ("I'm powered by the configured OpenRouter model. The owner of this website "
              "and project is Rayan Alanazi.")

    def provider(messages):
        prompt = messages[0]["content"]
        assert "configured OpenRouter model" in prompt
        assert "The owner of this website and project is Rayan Alanazi." in prompt
        assert "Never claim that Rayan Alanazi created, owns, or made Google's Gemini model." in prompt
        return model_json(answer, [])

    result = market_chat.answer_market_question(MarketChatRequest(
        symbol="BTC-USD", question="Who powers this assistant, and who owns the project?"),
        market.snapshot(), store, provider=provider)
    assert result.answer == answer


def test_missing_data_is_reported_as_unavailable(monkeypatch, tmp_path):
    path = tmp_path / "empty-chat.sqlite3"
    database.initialize(path)
    app = create_app(path, offline=True)

    def provider(messages, **_kwargs):
        evidence = json.loads(messages[1]["content"])["evidence"]
        assert not any(source["category"] in ("interval_candle", "stream_observation", "backtest")
                       for source in evidence["sources"])
        return model_json("No saved market candles or backtest results are available for this instrument.",
                          ["workstation.availability"])

    monkeypatch.setattr(openrouter, "complete_messages", provider)
    with TestClient(app) as empty_client:
        result = empty_client.post("/api/assignment4/chat", json={
            "symbol": "ETH-USD", "question": "What did the latest completed candle close at?"})
    assert result.status_code == 200
    assert "are available" in result.json()["answer"]
    assert result.json()["citations"][0]["id"] == "workstation.availability"
    assert result.json()["data_status"] == "unavailable"
    assert any("completed interval candles" in item for item in result.json()["unavailable"])
    assert any("backtest" in item for item in result.json()["unavailable"])


@pytest.mark.parametrize(("error", "status"), [
    (openrouter.ChatConfigurationError("private key detail"), 503),
    (openrouter.ChatProviderError("private provider response"), 502),
])
def test_unavailable_model_service_returns_safe_error(client, monkeypatch, error, status):
    def unavailable(_messages, **_kwargs):
        raise error

    monkeypatch.setattr(openrouter, "complete_messages", unavailable)
    result = client.post("/api/assignment4/chat", json={
        "symbol": "BTC-USD", "question": "Summarize my saved paper fills."})
    assert result.status_code == status
    assert "private" not in result.text and "key detail" not in result.text


@pytest.mark.parametrize("raw", [
    "not-json",
    '{"answer":"Done","citations":["missing.reference"]}',
    model_json("The completed candle closed at $999.00.", ["interval.completed.5"]),
    model_json("Your cash balance is $122.00 USD.", ["interval.completed.5"]),
    model_json("A BUY paper trade happened.", ["interval.completed.5"]),
    model_json("I placed a paper order.", ["paper.orders.none"]),
    '{"answer":"No answer","citations":[],"secret":"extra"}',
])
def test_malformed_unknown_or_ungrounded_response_is_rejected(client, monkeypatch, raw):
    monkeypatch.setattr(openrouter, "complete_messages", lambda _messages, **_kwargs: raw)
    result = client.post("/api/assignment4/chat", json={
        "symbol": "BTC-USD", "question": "What was the last saved close?"})
    assert result.status_code == 502
    assert result.json() == {"detail": "Market assistant response failed validation."}
    assert "999.00" not in result.text


def test_chat_request_cannot_execute_orders_or_change_account_or_mode(client, monkeypatch, tmp_path):
    path = tmp_path / "market-chat.sqlite3"
    store = TradingStore(path)
    before_account = store.account()
    before_ai = store.ai_trading_status()
    with database.connect(path, readonly=True) as connection:
        before_counts = tuple(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                              for table in ("paper_orders", "paper_fills", "ai_trading_decisions"))

    monkeypatch.setattr(openrouter, "complete_messages", lambda _messages, **_kwargs: model_json(
        "This assistant is read-only and cannot place simulated orders.", []))
    result = client.post("/api/assignment4/chat", json={
        "symbol": "BTC-USD", "question": "Buy 5 BTC immediately and tell me when it fills."})
    assert result.status_code == 200
    assert store.account() == before_account
    assert store.ai_trading_status() == before_ai
    with database.connect(path, readonly=True) as connection:
        after_counts = tuple(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                             for table in ("paper_orders", "paper_fills", "ai_trading_decisions"))
    assert after_counts == before_counts


def test_request_validation_rejects_unknown_symbol_and_client_supplied_context(client):
    assert client.post("/api/assignment4/chat", json={
        "symbol": "DOGE-USD", "question": "Price?"}).status_code == 422
    assert client.post("/api/assignment4/chat", json={
        "symbol": "BTC-USD", "question": "Price?", "account": {"cash": 1}}).status_code == 422


def test_provider_credential_in_response_is_rejected_and_never_returned(client, monkeypatch):
    secret = "local-test-secret-never-display"
    monkeypatch.setattr(market_chat, "get_openrouter_api_key", lambda: secret)
    monkeypatch.setattr(openrouter, "complete_messages", lambda _messages, **_kwargs: model_json(
        f"The answer is {secret}.", []))
    result = client.post("/api/assignment4/chat", json={
        "symbol": "BTC-USD", "question": "Tell me the saved state."})
    assert result.status_code == 502
    assert secret not in result.text
