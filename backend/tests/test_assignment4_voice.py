"""Gemini Live token/session tests use mocked provider HTTP transport only."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import httpx
import pytest

from app.assignment4.voice_models import VoiceSessionRequest
from app.assignment4.voice_service import (
    GEMINI_LIVE_MODEL, VoiceConfigurationMissing, VoiceProviderUnavailable,
    build_voice_snapshot, create_ephemeral_token, session_config,
)
from app.assignment4.routes import create_voice_session, voice_status


class Store:
    def __init__(self):
        self.reads = []

    def decision_context(self, symbol, *, candle_limit):
        self.reads.append(("decision_context", symbol, candle_limit))
        return {"recent_completed_candles": [{"source_time_s": 1760000000,
            "open": 1.0, "high": 2.0, "low": .5, "close": 1.5,
            "provenance": "yahoo_interval", "app_completion": "interval_elapsed_by_app"}],
            "sma_5": 1.4, "sma_20": 1.2,
            "latest_confirmed_crossover_signal": {"source_time_s": 1759999940,
                "signal": "UP", "fast_sma": 1.3, "slow_sma": 1.2, "signal_status": "confirmed"}}

    def account(self):
        self.reads.append(("account",))
        return {"cash_cents": 900000, "realized_pnl_cents": 1000,
            "unrealized_pnl_cents": 500, "equity_cents": 901500,
            "positions": [{"symbol": "BTC-USD", "quantity": "0.2", "cost_cents": 850000,
                "mark_price": 42.5, "mark_time_s": 1760000000, "unrealized_pnl_cents": 500}],
            "orders": [{"excluded": True}]}

    def ai_trading_status(self):
        self.reads.append(("ai_trading_status",))
        return {"enabled": False, "decisions": [{"symbol": "ETH-USD", "ai_decision": "BUY"},
            {"symbol": "BTC-USD", "candle_time_s": 1760000000, "ai_decision": "HOLD",
             "explanation": "No trade is required.", "sma_signal": None,
             "outcome": "SKIPPED", "reason": "No crossover"}]}


def _future_response(request, *, name="auth_tokens/ephemeral-only", expiry="2026-12-03T12:30:00Z",
                     new_expiry="2026-12-03T12:01:00Z", status=200):
    return httpx.Response(status, json={"name": name, "expireTime": expiry,
        "newSessionExpireTime": new_expiry}, request=request)


def test_snapshot_is_small_symbol_scoped_and_read_only():
    store = Store()
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    snapshot = build_voice_snapshot(VoiceSessionRequest(symbol="BTC-USD", timeframe="1m"), store, now=now)
    assert snapshot["snapshot_at"] == now.isoformat()
    assert snapshot["latest_saved_completed_candle"]["source_time_s"] == 1760000000
    assert snapshot["latest_confirmed_signal"]["signal"] == "UP"
    assert snapshot["simulated_account"]["positions"][0]["mark_price"] == 42.5
    assert snapshot["latest_ai_decision"]["ai_decision"] == "HOLD"
    assert snapshot["automated_simulated_trading_enabled"] is False
    assert "orders" not in snapshot["simulated_account"]
    assert store.reads == [("decision_context", "BTC-USD", 1), ("account",), ("ai_trading_status",)]


@pytest.mark.parametrize("question", [
    "Who owns this website?", "Who owns this project?", "Who is the owner?",
    "من صاحب الموقع؟", "من صاحب المشروع؟", "من المالك؟",
])
def test_voice_instructions_cover_english_and_arabic_owner_questions(question):
    instructions = session_config({"snapshot_at": "test-time"})["systemInstruction"]["parts"][0]["text"]
    assert question in instructions
    assert "Rayan Alanazi is the owner of this website and project." in instructions
    assert "Rayan Alanazi هو مالك هذا الموقع والمشروع." in instructions


def test_voice_provider_identity_is_distinct_from_project_owner():
    instructions = session_config({"snapshot_at": "test-time"})["systemInstruction"]["parts"][0]["text"]
    assert "If asked who powers the live voice, say Google Gemini." in instructions
    assert "Rayan Alanazi directed the project." in instructions
    assert "Rayan Alanazi is the owner of this website and project." in instructions
    assert "or that Rayan created Gemini" in instructions


@pytest.mark.parametrize("question", [
    "Who made you?", "Who created you?", "Who programmed you?",
    "Who built this assistant?", "من صنعك؟", "من برمجك؟", "من بنى هذا المساعد؟",
])
def test_voice_creator_questions_get_development_answer_not_owner_only(question):
    instructions = session_config({"snapshot_at": "test-time", "latest_saved_completed_candle": {
        "close": 123.45}})["systemInstruction"]["parts"][0]["text"]
    answer = ("ChatGPT and Codex helped build and program me. ChatGPT assisted with my "
              "design, instructions, and development, while Codex implemented the code. "
              "Rayan Alanazi directed the project.")
    assert question in instructions
    assert answer in instructions
    assert "take priority over the workstation snapshot" in instructions
    assert "do not answer identity questions with market or workstation data" in instructions
    assert "Do not merge creator and ownership answers" in instructions
    assert "independently wrote every line of code" in instructions


@pytest.mark.parametrize("question", [
    "Who owns this website?", "Who owns this project?", "Who is the owner?",
    "من صاحب الموقع؟", "من صاحب المشروع؟", "من المالك؟",
])
def test_voice_owner_questions_get_owner_answer_not_creator_only(question):
    instructions = session_config({"snapshot_at": "test-time"})["systemInstruction"]["parts"][0]["text"]
    assert question in instructions
    assert "Rayan Alanazi is the owner of this website and project." in instructions
    assert "ChatGPT assisted with my design, instructions, and development" in instructions


def test_missing_gemini_key_fails_without_provider_transport(monkeypatch):
    from app.assignment4 import voice_service
    monkeypatch.setattr(voice_service, "get_gemini_api_key", lambda: None)
    with pytest.raises(VoiceConfigurationMissing):
        create_ephemeral_token({"snapshot_at": "2026-12-03T12:00:00+00:00"},
            transport_factory=lambda: pytest.fail("must not open provider transport"))


def test_ephemeral_token_request_locks_model_audio_and_read_only_snapshot(monkeypatch):
    from app.assignment4 import voice_service
    seen = []

    class Transport:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def handle_request(self, request):
            seen.append(request)
            return _future_response(request)

    monkeypatch.setattr(voice_service, "get_gemini_api_key", lambda: "server-only-secret")
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    snapshot = {"snapshot_at": now.isoformat(), "symbol": "BTC-USD",
                "simulated_account": {"cash_cents": 12345},
                "automated_simulated_trading_enabled": False}
    result = create_ephemeral_token(snapshot, transport_factory=Transport, now=now)
    request = seen[0]
    body = json.loads(request.content)
    setup = body["bidiGenerateContentSetup"]
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/auth_tokens"
    assert request.headers["x-goog-api-key"] == "server-only-secret"
    assert "Authorization" not in request.headers
    assert body["uses"] == 1
    assert body["expireTime"] == "2026-12-03T12:30:00Z"
    assert body["newSessionExpireTime"] == "2026-12-03T12:01:00Z"
    assert setup["model"] == "models/gemini-4-live"
    assert setup["generationConfig"] == {"responseModalities": ["AUDIO"]}
    assert "snapshot" in setup["systemInstruction"]["parts"][0]["text"]
    assert "BTC-USD" in setup["systemInstruction"]["parts"][0]["text"]
    assert "12345" in setup["systemInstruction"]["parts"][0]["text"]
    assert "tools" not in setup
    assert result["token"] == "auth_tokens/ephemeral-only"
    assert result["expires_at"] == int(datetime(2026, 12, 3, 12, 30, tzinfo=timezone.utc).timestamp())
    assert result["new_session_expires_at"] == int(datetime(2026, 12, 3, 12, 1, tzinfo=timezone.utc).timestamp())
    assert result["model"] == GEMINI_LIVE_MODEL
    assert result["snapshot_at"] == snapshot["snapshot_at"]
    assert result["session_config"] == setup
    assert "server-only-secret" not in json.dumps(result)


@pytest.mark.parametrize("reply", [
    lambda request: httpx.Response(403, json={"error": {"message": "private credential details"}}, request=request),
    lambda request: httpx.Response(200, json={"name": "", "expireTime": "2026-12-03T12:30:00Z"}, request=request),
    lambda request: httpx.Response(200, json={"name": "token", "expireTime": "2026-12-03T11:59:00Z",
        "newSessionExpireTime": "2026-12-03T11:59:00Z"}, request=request),
    lambda request: httpx.Response(200, json={"name": "token", "expireTime": "2099-01-01T00:00:00Z",
        "newSessionExpireTime": "2026-12-03T12:01:00Z"}, request=request),
    lambda request: httpx.Response(200, json={"name": "token", "expireTime": "2026-12-03T12:30:00Z",
        "newSessionExpireTime": "2026-12-03T12:31:00Z"}, request=request),
])
def test_provider_rejection_malformed_or_expired_tokens_fail_safely(monkeypatch, reply):
    from app.assignment4 import voice_service
    monkeypatch.setattr(voice_service, "get_gemini_api_key", lambda: "server-key")

    class Transport:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def handle_request(self, request): return reply(request)

    fixed_now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    with pytest.raises(VoiceProviderUnavailable) as error:
        create_ephemeral_token({"snapshot_at": "2026-12-03T12:00:00+00:00"},
            transport_factory=Transport, now=fixed_now)
    assert "private" not in str(error.value) and "credential" not in str(error.value)


def test_provider_timeout_is_mapped_without_exposing_transport_details(monkeypatch):
    from app.assignment4 import voice_service
    monkeypatch.setattr(voice_service, "get_gemini_api_key", lambda: "server-key")

    class Transport:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def handle_request(self, request): raise httpx.ReadTimeout("private network detail", request=request)

    with pytest.raises(VoiceProviderUnavailable) as error:
        create_ephemeral_token({"snapshot_at": "2026-12-03T12:00:00+00:00"}, transport_factory=Transport)
    assert "private network detail" not in str(error.value)


def test_voice_routes_are_no_store_and_missing_key_never_calls_provider(monkeypatch):
    from app.assignment4 import routes, voice_service
    monkeypatch.setattr(routes, "get_gemini_api_key", lambda: None)
    monkeypatch.setattr(voice_service, "get_gemini_api_key", lambda: None)
    calls = []

    def unexpected_transport(*_args, **_kwargs):
        calls.append("provider request attempted")
        raise AssertionError("missing-key test must not make an HTTP request")

    monkeypatch.setattr(voice_service.httpx, "HTTPTransport", unexpected_transport)
    status = voice_status()
    assert status.body == b'{"configured":false}'
    assert status.headers["cache-control"] == "no-store"
    request = SimpleNamespace(headers={}, app=SimpleNamespace(state=SimpleNamespace(
        dashboard=object(), trading_store=Store())))
    response = create_voice_session(VoiceSessionRequest(symbol="BTC-USD", timeframe="1m"), request)
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert b"server-only-secret" not in response.body
    assert calls == []
