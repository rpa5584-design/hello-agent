"""Offline chart vision tests; provider metadata and completions are mocked."""
import base64
import json
import struct
import zlib
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.assignment4.vision_models import ChartVisionRequest
from app.assignment4.vision_service import analyze_chart, validate_vision_response
from app.assignment4.routes import analyze_displayed_chart
from app.services import openrouter


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


PNG = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">II5B", 1, 1, 8, 6, 0, 0, 0)) +
       chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00")) + chunk(b"IEND", b""))
PNG_B64 = base64.b64encode(PNG).decode()
RESULT = {"trend": "The visible candles slope upward.", "visible_patterns": [],
          "notable_levels": [], "sma_observations": "Two lines are visible.",
          "contextual_market_data": "Metadata lists the 1m candles and SMA values.",
          "uncertainties": ["Exact levels are not readable."],
          "explanation": "The screenshot appears to show a rising chart; this is not a prediction."}


def request(**overrides):
    values = {"symbol": "BTC-USD", "timeframe": "1m",
              "candles": [{"timestamp_s": 1760000000, "completion": "completed"}],
              "sma_5": 101.0, "sma_20": 99.0, "image_mime": "image/png",
              "image_base64": PNG_B64}
    values.update(overrides)
    return ChartVisionRequest.model_validate(values)


def test_valid_image_request_sends_actual_image_and_bounded_context():
    prompts = []
    result = analyze_chart(request(), lambda messages: prompts.append(messages) or json.dumps(RESULT))
    assert result.trend == RESULT["trend"]
    prompt = prompts[0][1]["content"]
    assert prompt[1]["type"] == "image_url"
    assert prompt[1]["image_url"]["url"] == "data:image/png;base64," + PNG_B64
    metadata = json.loads(prompt[0]["text"].split("Saved chart context: ", 1)[1])
    assert metadata["symbol"] == "BTC-USD" and metadata["timeframe"] == "1m"
    assert metadata["candles"] == [{"timestamp_s": 1760000000, "completion": "completed"}]
    assert metadata["sma_5"] == 101.0 and metadata["sma_20"] == 99.0


@pytest.mark.parametrize("mime,payload", [
    ("image/jpeg", PNG), ("image/webp", PNG), ("image/png", b"not-an-image"),
])
def test_unsupported_or_mismatched_image_rejected(mime, payload):
    from app.assignment4.vision_service import ChartImageInvalid
    value = request(image_mime=mime, image_base64=base64.b64encode(payload).decode())
    with pytest.raises(ChartImageInvalid):
        analyze_chart(value, lambda _: json.dumps(RESULT))


def test_oversized_image_rejected_before_provider_call():
    from app.assignment4.vision_service import ChartImageInvalid, MAX_IMAGE_BYTES
    value = request(image_base64=base64.b64encode(b"x" * (MAX_IMAGE_BYTES + 1)).decode())
    called = False
    def provider(_):
        nonlocal called
        called = True
        return json.dumps(RESULT)
    with pytest.raises(ChartImageInvalid):
        analyze_chart(value, provider)
    assert not called


def test_missing_chart_context_does_not_call_provider():
    from app.assignment4.vision_service import ChartContextUnavailable
    called = False
    def provider(_):
        nonlocal called
        called = True
        return json.dumps(RESULT)
    with pytest.raises(ChartContextUnavailable):
        analyze_chart(request(candles=[]), provider)
    assert not called


def test_malformed_or_incomplete_model_response_rejected():
    with pytest.raises(Exception):
        validate_vision_response("{bad json")
    with pytest.raises(Exception):
        validate_vision_response(json.dumps({**RESULT, "extra": "trade now"}))


def test_provider_failure_is_safely_propagated():
    with pytest.raises(openrouter.ChatProviderError):
        analyze_chart(request(), lambda _: (_ for _ in ()).throw(
            openrouter.ChatProviderError("private provider details")))


def test_route_maps_provider_and_malformed_response_to_safe_errors(monkeypatch):
    route_request = SimpleNamespace(headers={}, app=SimpleNamespace(
        state=SimpleNamespace(dashboard=object())))
    with pytest.raises(HTTPException) as unavailable:
        monkeypatch.setattr(openrouter, "complete_vision", lambda _, **_kwargs: (_ for _ in ()).throw(
            openrouter.ChatProviderError("private provider details")))
        analyze_displayed_chart(request(), route_request)
    assert getattr(unavailable.value, "status_code", None) == 502
    assert "private" not in str(unavailable.value.detail)

    monkeypatch.setattr(openrouter, "complete_vision", lambda _, **_kwargs: "{invalid")
    with pytest.raises(HTTPException) as malformed:
        analyze_displayed_chart(request(), route_request)
    assert getattr(malformed.value, "status_code", None) == 502
    assert "invalid" not in str(malformed.value.detail)


def test_unsupported_image_mime_rejected_at_request_validation():
    with pytest.raises(ValidationError):
        request(image_mime="image/bmp")


def test_missing_provider_configuration_does_not_make_http_request(monkeypatch):
    monkeypatch.setattr(openrouter, "get_openrouter_api_key", lambda: None)
    monkeypatch.setattr(openrouter, "get_openrouter_model", lambda: "test/vision")
    with pytest.raises(openrouter.ChatConfigurationError):
        openrouter.complete_vision([])


def test_provider_timeout_is_mapped_to_safe_provider_error(monkeypatch):
    class TimeoutTransport:
        def __init__(self, retries=0): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def handle_request(self, req):
            if req.method == "GET":
                return httpx.Response(200, json={"data": {"architecture": {"input_modalities": ["image"]}}}, request=req)
            raise httpx.ReadTimeout("private timeout detail", request=req)
    monkeypatch.setattr(openrouter.httpx, "HTTPTransport", TimeoutTransport)
    monkeypatch.setattr(openrouter, "get_openrouter_api_key", lambda: "test-secret")
    monkeypatch.setattr(openrouter, "get_openrouter_model", lambda: "test/vision")
    with pytest.raises(openrouter.ChatProviderError) as error:
        openrouter.complete_vision([])
    assert "private" not in str(error.value)


def test_http_model_capability_check_gates_image_completion(monkeypatch):
    calls = []
    class Transport:
        def __init__(self, retries=0): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def handle_request(self, req):
            calls.append(req)
            if req.method == "GET":
                modalities = ["text", "image"] if len(calls) == 1 else ["text"]
                return httpx.Response(200, json={"data": {"architecture": {"input_modalities": modalities}}}, request=req)
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": json.dumps(RESULT)}}]}, request=req)
    monkeypatch.setattr(openrouter.httpx, "HTTPTransport", Transport)
    monkeypatch.setattr(openrouter, "get_openrouter_api_key", lambda: "test-secret")
    monkeypatch.setattr(openrouter, "get_openrouter_model", lambda: "test/vision")
    text = openrouter.complete_vision([{"role": "user", "content": []}])
    assert json.loads(text)["trend"] == RESULT["trend"]
    assert [item.method for item in calls] == ["GET", "POST"]
    assert "/models/test/vision/endpoints" in str(calls[0].url)
    request_payload = json.loads(calls[1].content)
    assert request_payload["reasoning"] == {"enabled": False}
    assert request_payload["max_tokens"] == 2048

    calls.clear()
    class TextOnlyTransport(Transport):
        def handle_request(self, req):
            calls.append(req)
            return httpx.Response(200, json={"data": {"architecture": {"input_modalities": ["text"]}}}, request=req)
    monkeypatch.setattr(openrouter.httpx, "HTTPTransport", TextOnlyTransport)
    with pytest.raises(openrouter.ChatProviderError):
        openrouter.complete_vision([{"role": "user", "content": []}])
    assert [item.method for item in calls] == ["GET"]


def test_chart_analysis_uses_bounded_vision_token_limit(monkeypatch):
    captured = []

    def completion(messages, **kwargs):
        captured.append((messages, kwargs))
        return json.dumps(RESULT)

    monkeypatch.setattr(openrouter, "complete_vision", completion)
    result = analyze_chart(request())
    assert result.trend == RESULT["trend"]
    assert captured[0][1] == {"max_tokens": 768}
