"""Thin local controls and complete-state WebSocket transport. No source starts on connect."""
import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from .dashboard_models import StartBody, HistoryBody
from .decision_models import AITradingModeRequest, DecisionRequest, DecisionResponse
from .chat_models import MarketChatRequest, MarketChatResponse
from .vision_models import ChartVisionRequest, ChartVisionResponse
from .voice_models import VoiceSessionRequest
from .babybot_models import BabyBotChatRequest, BabyBotChatResponse, BabyBotConversationResponse

from .dashboard import ControlError
from .market_chat import MarketChatResponseInvalid, answer_market_question
from .vision_service import (ChartContextUnavailable, ChartImageInvalid,
                             ChartVisionResponseInvalid, analyze_chart)
from .decision_service import (DecisionContextUnavailable, DecisionResponseInvalid,
                               make_decision)
from .voice_service import (VoiceConfigurationMissing, VoiceProviderUnavailable,
                            build_voice_snapshot, create_ephemeral_token)
from .activity3_models import Activity3AssessmentRequest, Activity3AssessmentResponse
from .activity3_decision import (Activity3ConfigurationMissing, Activity3ImageInvalid,
                                 Activity3ProviderUnavailable, Activity3ResponseInvalid,
                                 assess_chart)
from app.services import openrouter
from app.config import get_gemini_api_key
from .babybot import (BabyBotConfigurationMissing, BabyBotUnavailable, ConversationMissing,
                      chat as babybot_chat, create_conversation as create_babybot_conversation)

router = APIRouter(prefix="/api/assignment4")
ORIGINS = {"http://127.0.0.1:5174", "http://localhost:5174",
           "http://127.0.0.1:8001", "http://localhost:8001"}


def local_control(request: Request):
    if request.headers.get("origin") not in ORIGINS | {None}:
        raise HTTPException(403, "Local dashboard origin required")
    return request.app.state.dashboard


@router.get("/health")
def health(request: Request) -> dict:
    return {"status": "ok", "application": "assignment4", "stage": "integrated",
            "feed_status": request.app.state.dashboard.control["feed"],
            "live_task_running": request.app.state.dashboard.control["running"]}


@router.get("/candles")
def candles(request: Request) -> dict:
    return request.app.state.market_service.snapshot()


@router.get("/receipts")
def receipts(request: Request, after: Annotated[int, Query(ge=0)] = 0,
             limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict:
    rows = request.app.state.market_service.receipts(after, limit)
    return {"receipts": rows, "next_after": rows[-1]["receipt_seq"] if rows else after}


@router.get("/replay")
def replay(request: Request, through: Annotated[int | None, Query(ge=0)] = None) -> dict:
    return request.app.state.market_service.replay(through)


@router.get("/dashboard")
async def dashboard_state(request: Request) -> dict:
    return await request.app.state.dashboard.snapshot()


@router.post("/live/start")
async def start_live(body: StartBody, request: Request) -> dict:
    dashboard = local_control(request)
    try:
        await dashboard.start(body.symbols, body.seconds)
    except ControlError as exc:
        raise HTTPException(409, str(exc)) from None
    return {"started": True, "duration_seconds": body.seconds}


@router.post("/live/stop")
async def stop_live(request: Request) -> dict:
    await local_control(request).stop()
    return {"stopped": True}


@router.post("/interval/fetch")
async def fetch_interval(body: HistoryBody, request: Request) -> dict:
    try:
        return await local_control(request).fetch_history(body.symbol)
    except ControlError as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/demo/unavailable")
async def unavailable_demo(request: Request) -> dict:
    await local_control(request).simulate_unavailable()
    return {"simulated": True, "source_requests": 0}


@router.post("/paper/sync")
def sync_paper_account(request: Request) -> dict:
    return request.app.state.trading_store.sync()


@router.get("/ai-trading")
def ai_trading_state(request: Request) -> dict:
    local_control(request)
    return request.app.state.trading_store.ai_trading_status()


@router.post("/ai-trading/mode")
def set_ai_trading_mode(body: AITradingModeRequest, request: Request) -> dict:
    local_control(request)
    return request.app.state.trading_store.set_ai_trading_mode(body.enabled)


@router.post("/chat", response_model=MarketChatResponse)
def market_chat(body: MarketChatRequest, request: Request) -> MarketChatResponse:
    local_control(request)
    try:
        dashboard_snapshot = request.app.state.dashboard.store.snapshot()
        return answer_market_question(body, dashboard_snapshot,
                                      request.app.state.trading_store)
    except openrouter.ChatConfigurationError:
        raise HTTPException(503, "Market assistant is not configured.") from None
    except openrouter.ChatProviderError:
        raise HTTPException(502, "Market assistant is unavailable or returned no usable answer.") from None
    except MarketChatResponseInvalid:
        raise HTTPException(502, "Market assistant response failed validation.") from None
    except Exception:
        raise HTTPException(502, "Market assistant could not answer from saved workstation data.") from None


@router.post("/chart/analysis", response_model=ChartVisionResponse)
def analyze_displayed_chart(body: ChartVisionRequest, request: Request) -> ChartVisionResponse:
    local_control(request)
    try:
        return analyze_chart(body)
    except ChartImageInvalid as exc:
        raise HTTPException(422, str(exc)) from None
    except ChartContextUnavailable as exc:
        raise HTTPException(409, str(exc)) from None
    except openrouter.ChatConfigurationError:
        raise HTTPException(503, "Chart analysis is not configured.") from None
    except openrouter.ChatProviderError:
        raise HTTPException(502, "Chart analysis service is unavailable or the model does not support images.") from None
    except ChartVisionResponseInvalid:
        raise HTTPException(502, "Chart analysis response failed validation.") from None
    except Exception:
        raise HTTPException(502, "Chart analysis could not be completed safely.") from None


@router.post("/voice/session")
def create_voice_session(body: VoiceSessionRequest, request: Request):
    local_control(request)
    headers = {"Cache-Control": "no-store"}
    try:
        snapshot = build_voice_snapshot(body, request.app.state.trading_store)
        result = create_ephemeral_token(snapshot)
        return JSONResponse(result, headers=headers)
    except VoiceConfigurationMissing:
        return JSONResponse({"detail": "Live voice is not configured. Set GEMINI_API_KEY in the backend environment."},
                            status_code=503, headers=headers)
    except VoiceProviderUnavailable:
        return JSONResponse({"detail": "Gemini Live token creation failed. Check model/account access and provider availability."},
                            status_code=502, headers=headers)
    except Exception:
        return JSONResponse({"detail": "Gemini Live session could not be created safely."},
                            status_code=502, headers=headers)


@router.get("/voice/status")
def voice_status():
    return JSONResponse({"configured": get_gemini_api_key() is not None},
                        headers={"Cache-Control": "no-store"})


@router.post("/decision", response_model=DecisionResponse)
def ai_decision(body: DecisionRequest, request: Request) -> DecisionResponse:
    local_control(request)
    try:
        return make_decision(body, request.app.state.trading_store)
    except DecisionContextUnavailable:
        raise HTTPException(409, "Saved completed market context is unavailable.") from None
    except openrouter.ChatConfigurationError:
        raise HTTPException(503, "AI decision service is not configured.") from None
    except openrouter.ChatProviderError:
        raise HTTPException(502, "AI decision service is unavailable or returned no usable response.") from None
    except DecisionResponseInvalid:
        raise HTTPException(502, "AI decision response failed application validation.") from None
    except Exception:
        # Keep provider and parsing details, including credentials, out of API responses.
        raise HTTPException(502, "AI decision could not be validated.") from None


@router.post("/activity3/decision", response_model=Activity3AssessmentResponse)
def activity3_chart_decision(body: Activity3AssessmentRequest, request: Request) -> Activity3AssessmentResponse:
    """Assess the marked chart only; this route has no paper-trading side effects."""
    local_control(request)
    try:
        return assess_chart(body)
    except Activity3ImageInvalid as exc:
        raise HTTPException(422, str(exc)) from None
    except Activity3ConfigurationMissing:
        raise HTTPException(503, "Activity 3 chart assessment is not configured.") from None
    except Activity3ProviderUnavailable:
        raise HTTPException(502, "Activity 3 chart assessment service is unavailable.") from None
    except Activity3ResponseInvalid:
        raise HTTPException(502, "Activity 3 chart assessment response failed validation.") from None


@router.post("/babybot/conversations", response_model=BabyBotConversationResponse)
def babybot_new_conversation(request: Request) -> BabyBotConversationResponse:
    local_control(request)
    return BabyBotConversationResponse(conversation_id=create_babybot_conversation())


@router.post("/babybot/chat", response_model=BabyBotChatResponse)
async def babybot_message(body: BabyBotChatRequest, request: Request) -> BabyBotChatResponse:
    local_control(request)
    try:
        return await babybot_chat(body)
    except BabyBotConfigurationMissing:
        raise HTTPException(503, "BabyBot is not configured. Set the backend OPENAI_API_KEY.") from None
    except ConversationMissing:
        raise HTTPException(404, "BabyBot conversation was not found. Start a new chat.") from None
    except BabyBotUnavailable as exc:
        raise HTTPException(502, str(exc)) from None
    except Exception:
        raise HTTPException(502, "BabyBot could not complete the request safely.") from None


@router.get("/paper/account")
def paper_account(request: Request) -> dict:
    return request.app.state.trading_store.account()


@router.post("/backtest")
def run_backtest(body: HistoryBody, request: Request) -> dict:
    try:
        return request.app.state.trading_store.run_backtest(body.symbol)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/backtest/{symbol}")
def latest_backtest(symbol: str, request: Request) -> dict:
    if symbol not in ("BTC-USD", "ETH-USD"):
        raise HTTPException(422, "unsupported symbol")
    result = request.app.state.trading_store.latest_backtest(symbol)
    if result is None:
        raise HTTPException(404, "No backtest has been run for this symbol")
    return result


@router.websocket("/ws")
async def socket(websocket: WebSocket) -> None:
    if websocket.headers.get("origin") not in ORIGINS | {None}:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    dashboard = websocket.app.state.dashboard
    queue = None
    receiver = queued = None
    mode, through, replay_end = "live", None, None
    request_id = 0
    try:
        hello = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        if hello.get("type") != "hello":
            await websocket.close(code=1008)
            return
        queue, initial = await dashboard.subscribe()
        mode = "replay" if hello.get("mode") == "replay" else "live"
        request_id = int(hello.get("request_id", 0))
        if mode == "replay":
            replay_end = min(initial["payload"]["max_cursor"],
                             max(0, int(hello.get("end", initial["payload"]["max_cursor"]))))
            through = min(replay_end, max(0, int(hello.get("cursor", 0))))
            initial = await dashboard.snapshot(mode, through)
            initial["payload"]["max_cursor"] = replay_end
        initial["request_id"] = request_id
        await websocket.send_json(initial)
        receiver = asyncio.create_task(websocket.receive_json())
        queued = asyncio.create_task(queue.get())
        while True:
            done, _ = await asyncio.wait({receiver, queued}, timeout=5,
                                         return_when=asyncio.FIRST_COMPLETED)
            kind = "heartbeat"
            if receiver in done:
                command = receiver.result()
                receiver = asyncio.create_task(websocket.receive_json())
                request_id = int(command.get("request_id", request_id))
                if command.get("type") == "replay":
                    if mode != "replay":
                        current = await dashboard.snapshot()
                        replay_end = current["payload"]["max_cursor"]
                    mode = "replay"
                    through = min(replay_end, max(0, int(command.get("cursor", 0))))
                elif command.get("type") == "live":
                    mode, through, replay_end = "live", None, None
                else:
                    await websocket.close(code=1008)
                    return
                kind = "snapshot"
            if queued in done:
                signal = queued.result()
                queued = asyncio.create_task(queue.get())
                if kind == "heartbeat" and mode == "live":
                    kind = "resync" if signal == "resync" else "update"
                elif kind == "heartbeat" and mode == "replay":
                    continue  # Live publications never advance a frozen replay.
            frame = await dashboard.snapshot(mode, through)
            frame["message_type"], frame["request_id"] = kind, request_id
            if mode == "replay":
                frame["payload"]["max_cursor"] = replay_end
            await websocket.send_json(frame)
    except (WebSocketDisconnect, TimeoutError, ValueError, TypeError, KeyError, asyncio.CancelledError):
        pass
    finally:
        for task in (receiver, queued):
            if task:
                task.cancel()
        try:
            await asyncio.gather(*(t for t in (receiver, queued) if t), return_exceptions=True)
        except asyncio.CancelledError:
            pass
        if queue:
            dashboard.clients.discard(queue)
