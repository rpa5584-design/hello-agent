"""Gemini Live ephemeral credentials and trusted workstation context."""
from datetime import datetime, timedelta, timezone
import json

import httpx

from app.config import get_gemini_api_key
from .voice_models import VoiceSessionRequest

GEMINI_LIVE_MODEL = "gemini-4-live"
GEMINI_TOKEN_URL = "https://generativelanguage.googleapis.com/v1beta/auth_tokens"


class VoiceConfigurationMissing(RuntimeError):
    pass


class VoiceProviderUnavailable(RuntimeError):
    pass


def build_voice_snapshot(request: VoiceSessionRequest, trading_store, *, now=None) -> dict:
    """Read a small selected-instrument snapshot, never syncing or mutating data."""
    context = trading_store.decision_context(request.symbol, candle_limit=1)
    account = trading_store.account()
    trading = trading_store.ai_trading_status()
    latest_decision = next((item for item in trading.get("decisions", [])
                            if item.get("symbol") == request.symbol), None)
    latest_candle = context["recent_completed_candles"][-1] if context and context["recent_completed_candles"] else None
    return {
        "snapshot_at": (now or datetime.now(timezone.utc)).isoformat(),
        "symbol": request.symbol,
        "timeframe": request.timeframe,
        "latest_saved_completed_candle": ({key: latest_candle[key] for key in
            ("source_time_s", "open", "high", "low", "close", "provenance", "app_completion")}
            if latest_candle else None),
        "sma_5": context["sma_5"] if context else None,
        "sma_20": context["sma_20"] if context else None,
        "latest_confirmed_signal": context["latest_confirmed_crossover_signal"] if context else None,
        "simulated_account": {
            "cash_cents": account["cash_cents"],
            "realized_pnl_cents": account["realized_pnl_cents"],
            "unrealized_pnl_cents": account["unrealized_pnl_cents"],
            "equity_cents": account["equity_cents"],
            "positions": [{key: position[key] for key in (
                "symbol", "quantity", "cost_cents", "mark_price", "mark_time_s",
                "unrealized_pnl_cents")} for position in account["positions"]],
        },
        "latest_ai_decision": ({key: latest_decision.get(key) for key in (
            "symbol", "candle_time_s", "ai_decision", "explanation", "sma_signal",
            "outcome", "reason")} if latest_decision else None),
        "automated_simulated_trading_enabled": bool(trading.get("enabled", False)),
    }


def session_config(snapshot: dict, model: str = GEMINI_LIVE_MODEL) -> dict:
    """Return the locked Live setup; it has no tools or write capabilities."""
    instructions = (
        "You are a live, read-only voice assistant for the local market workstation. "
        "Answer using only this trusted workstation snapshot. Never invent prices, candle "
        "values, account balances, positions, P&L, decisions, or trades. If a value is null "
        "or absent, say the saved information is unavailable. Clearly say this is a "
        "timestamped snapshot and may be stale, not guaranteed live data. All account "
        "activity is simulated. You have no tools and cannot place orders, change settings, "
        "or trigger trading. Explain facts plainly; do not give trading instructions or "
        "promise future results. For identity questions, use these separate trusted "
        "intents. They take priority over the workstation snapshot; do not answer identity "
        "questions with market or workstation data. CREATOR / DEVELOPMENT questions "
        "include exactly \"Who made you?\", \"Who created you?\", \"Who programmed you?\", "
        "and \"Who built this assistant?\". Answer: \"ChatGPT and Codex helped build and "
        "program me. ChatGPT assisted with my design, instructions, and development, while "
        "Codex implemented the code. Rayan Alanazi directed the project.\" The Arabic "
        "creator/development question intent includes \"من صنعك؟\", \"من برمجك؟\", "
        "and \"من بنى هذا المساعد؟\". Answer in Arabic: \"ساعد ChatGPT وCodex في بناء "
        "وبرمجتي. ساهم ChatGPT في التصميم والتعليمات والتطوير، بينما نفّذ Codex الكود. "
        "وجّه Rayan Alanazi المشروع.\" OWNERSHIP questions include exactly \"Who owns "
        "this website?\", \"Who owns this project?\", and \"Who is the owner?\". Answer: "
        "\"Rayan Alanazi is the owner of this website and project.\" The Arabic ownership "
        "intent includes \"من صاحب الموقع؟\", \"من صاحب المشروع؟\", and \"من المالك؟\". "
        "Answer in Arabic: \"Rayan Alanazi هو مالك هذا الموقع والمشروع.\" Do not merge "
        "creator and ownership answers or answer every identity question only with Rayan's "
        "name. If asked who powers the live voice, say Google Gemini. Do not claim ChatGPT "
        "independently wrote every line of code or that Rayan created Gemini. Do not invent "
        "personal details about Rayan. "
        "Workstation snapshot JSON: " +
        json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")) +
        "\n"
    )
    return {
        "model": f"models/{model}",
        "generationConfig": {"responseModalities": ["AUDIO"]},
        "systemInstruction": {"parts": [{"text": instructions}]},
        "sessionResumption": {},
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
    }


def _parse_expiration(value, *, fallback: datetime, now_epoch: int) -> int:
    if value is None:
        epoch = int(fallback.timestamp())
    elif isinstance(value, int) and not isinstance(value, bool):
        epoch = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            epoch = int(parsed.timestamp())
        except ValueError:
            raise ValueError("Invalid token expiration") from None
    else:
        raise ValueError("Invalid token expiration")
    if epoch <= now_epoch or epoch > int(fallback.timestamp()) + 5:
        raise ValueError("Invalid token expiration")
    return epoch


def create_ephemeral_token(snapshot: dict, *, transport_factory=None, now=None) -> dict:
    """Create a one-use, short-lived token without logging provider data."""
    key = get_gemini_api_key()
    if not key:
        raise VoiceConfigurationMissing("Gemini Live is not configured.")

    current = now or datetime.now(timezone.utc)
    current = current.astimezone(timezone.utc)
    now_epoch = int(current.timestamp())
    new_session_deadline = current + timedelta(minutes=1)
    connection_deadline = current + timedelta(minutes=30)
    setup = session_config(snapshot)
    body = {
        "uses": 1,
        "expireTime": connection_deadline.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "newSessionExpireTime": new_session_deadline.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "bidiGenerateContentSetup": setup,
    }
    request = httpx.Request(
        "POST", GEMINI_TOKEN_URL,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json=body,
        extensions={"timeout": httpx.Timeout(20.0).as_dict()},
    )
    try:
        factory = transport_factory or (lambda: httpx.HTTPTransport(retries=0))
        with factory() as transport:
            response = transport.handle_request(request)
            try:
                response.read()
                if not 200 <= response.status_code < 300:
                    raise VoiceProviderUnavailable("Gemini Live token creation failed.")
                payload = response.json()
            finally:
                response.close()
        token = payload["name"]
        if (not isinstance(token, str) or not token or len(token) > 4096 or
                any(ord(char) < 33 or ord(char) == 127 for char in token)):
            raise ValueError("Invalid ephemeral token")
        expires_at = _parse_expiration(payload.get("expireTime"),
                                       fallback=connection_deadline, now_epoch=now_epoch)
        new_session_expires_at = _parse_expiration(
            payload.get("newSessionExpireTime"), fallback=new_session_deadline,
            now_epoch=now_epoch)
        if new_session_expires_at > expires_at:
            raise ValueError("Invalid token expiration")
        return {
            "token": token,
            "expires_at": expires_at,
            "new_session_expires_at": new_session_expires_at,
            "model": GEMINI_LIVE_MODEL,
            "snapshot_at": snapshot["snapshot_at"],
            "session_config": setup,
        }
    except VoiceProviderUnavailable:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise VoiceProviderUnavailable("Gemini Live token creation failed.") from None
