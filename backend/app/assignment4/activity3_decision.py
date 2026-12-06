"""Read-only Activity 3 chart choice through OpenAI's Decisions API."""
import base64
import binascii
import json
import math
import struct
from typing import Callable

import httpx

from app.config import get_openai_api_key
from .activity3_models import Activity3AssessmentRequest, Activity3AssessmentResponse


DECISIONS_URL = "https://api.openai.com/v1/decisions"
MODEL = "gpt-6-luna"
MAX_IMAGE_BYTES = 4 * 1024 * 1024
CHOICES = [
    {"value": "long", "description": "Both completed candle bodies close above their own opens."},
    {"value": "short", "description": "Both completed candle bodies close below their own opens."},
    {"value": "wait", "description": "Mixed colors, flat candle, missing minute, unreadable candle, insufficient evidence, or stale chart."},
]
QUESTION = {
    "type": "choice",
    "name": "chart_signal",
    "instructions": (
        "Use only the two numbered one-minute candle bodies in the supplied marked chart image: "
        "1 is the older candle and 2 is the newer candle. Return long only when both completed bodies "
        "close above their own opens; return short only when both completed bodies close below their "
        "own opens. Return wait for mixed colors, a flat body, missing minute, unreadable candle, "
        "insufficient evidence, or stale chart. Never skip a missing minute. Ignore candle 3, all wicks, "
        "volume, and broader market trend. Use the limited metadata only to check timing and evidence quality."
    ),
    "choices": CHOICES,
}
LIMITATIONS = [
    "Only numbered candle bodies 1 and 2 determine this signal.",
    "Ignore candle 3, wicks, volume, and broader market trend.",
    "Candle labels are oldest first; times are one-minute candle start times.",
]


class Activity3ConfigurationMissing(RuntimeError):
    pass


class Activity3ProviderUnavailable(RuntimeError):
    pass


class Activity3ImageInvalid(ValueError):
    pass


class Activity3ResponseInvalid(RuntimeError):
    pass


def _decode_image(request: Activity3AssessmentRequest) -> bytes:
    try:
        image = base64.b64decode(request.image_base64, validate=True)
    except (binascii.Error, ValueError):
        raise Activity3ImageInvalid("Chart image is invalid.") from None
    if not image or len(image) > MAX_IMAGE_BYTES:
        raise Activity3ImageInvalid("Chart image is invalid.")
    is_png = (image.startswith(b"\x89PNG\r\n\x1a\n") and len(image) >= 33
              and image[12:16] == b"IHDR" and image[-8:-4] == b"IEND")
    is_jpeg = image.startswith(b"\xff\xd8\xff") and image.endswith(b"\xff\xd9") and len(image) >= 20
    is_webp = (len(image) >= 30 and image[:4] == b"RIFF" and image[8:12] == b"WEBP"
              and struct.unpack("<I", image[4:8])[0] == len(image) - 8)
    if not {"image/png": is_png, "image/jpeg": is_jpeg, "image/webp": is_webp}[request.image_mime]:
        raise Activity3ImageInvalid("Chart image is invalid.")
    return image


def _local_evidence_wait(request: Activity3AssessmentRequest, image_valid: bool) -> str | None:
    if not image_valid:
        return "The captured chart image is unreadable."
    if request.stale:
        return "The chart evidence is stale for the signal minute."
    expected = [request.signal_minute_s - 120, request.signal_minute_s - 60]
    by_number = {item.number: item for item in request.candles}
    if len(by_number) != 2 or any(by_number.get(i) is None for i in (1, 2)):
        return "Both immediately preceding one-minute candles are required."
    if [by_number[1].start_time_s, by_number[2].start_time_s] != expected:
        return "A preceding one-minute timestamp is missing; minute gaps are never skipped."
    if any(not item.completed for item in by_number.values()):
        return "Both preceding candles must be completed."
    if any(not item.readable for item in by_number.values()):
        return "A preceding candle body is unreadable."
    return None


def build_provider_payload(request: Activity3AssessmentRequest, image: bytes) -> dict:
    data_url = f"{request.image_mime};base64,{base64.b64encode(image).decode('ascii')}"
    metadata = {
        "ticker": request.symbol,
        "interval": request.interval,
        "stale_status": "stale" if request.stale else "not_marked_stale",
        "chart_time_s": request.chart_time_s,
        "signal_minute_s": request.signal_minute_s,
        "time_source": request.time_source,
        "candles": [
            {"number": item.number, "start_time_s": item.start_time_s,
             "completed": item.completed, "readable": item.readable}
            for item in request.candles
        ],
        "limitations": request.limitations or LIMITATIONS,
    }
    return {
        "model": MODEL,
        "input": [{"role": "user", "content": [
            {"type": "input_text", "text": "Assess the marked chart with the chart_signal question."},
            {"type": "input_image", "image_url": f"data:{data_url}", "detail": "high"},
            {"type": "input_json", "data": metadata},
        ]}],
        "questions": [QUESTION],
    }


def parse_provider_response(raw: object, *, signal_minute_s: int,
                            marker_time_s: int) -> Activity3AssessmentResponse:
    try:
        if not isinstance(raw, dict) or not isinstance(raw.get("answers"), list):
            raise ValueError("missing answers")
        answers = [answer for answer in raw["answers"]
                   if isinstance(answer, dict) and answer.get("name") == "chart_signal"]
        if len(answers) != 1:
            raise ValueError("missing or duplicate chart_signal answer")
        answer = answers[0]
        if answer.get("type") == "refusal":
            return Activity3AssessmentResponse(
                status="refused", choice=None, probability=None,
                signal_minute_s=signal_minute_s, marker_time_s=None,
                model=MODEL, message="The Decisions API refused this chart assessment.",
            )
        if answer.get("type") != "choice" or answer.get("choice") not in {"long", "short", "wait"}:
            raise ValueError("unsupported answer")
        choice = answer["choice"]
        probabilities = answer.get("probabilities")
        probability = None
        if isinstance(probabilities, list):
            matches = [item for item in probabilities if isinstance(item, dict) and item.get("value") == choice]
            if len(matches) == 1:
                value = matches[0].get("probability")
                if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1:
                    probability = float(value)
        return Activity3AssessmentResponse(
            status="assessed", choice=choice, probability=probability,
            signal_minute_s=signal_minute_s, marker_time_s=marker_time_s,
            model=MODEL, message=None,
        )
    except (TypeError, ValueError):
        raise Activity3ResponseInvalid("Decision response could not be validated.") from None


def assess_chart(request: Activity3AssessmentRequest, *, transport_factory: Callable | None = None) -> Activity3AssessmentResponse:
    image = _decode_image(request)
    marker_time = request.signal_minute_s - 60
    reason = _local_evidence_wait(request, image_valid=True)
    if reason:
        return Activity3AssessmentResponse(
            status="evidence_wait", choice="wait", probability=None,
            signal_minute_s=request.signal_minute_s,
            marker_time_s=marker_time if any(item.start_time_s == marker_time for item in request.candles) else None,
            model=MODEL, message=reason,
        )
    key = get_openai_api_key()
    if not key:
        raise Activity3ConfigurationMissing("The Activity 3 Decisions API is not configured.")
    payload = build_provider_payload(request, image)
    outgoing = httpx.Request(
        "POST", DECISIONS_URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=payload,
        extensions={"timeout": httpx.Timeout(30.0).as_dict()},
    )
    try:
        factory = transport_factory or (lambda: httpx.HTTPTransport(retries=0))
        with factory() as transport:
            response = transport.handle_request(outgoing)
            try:
                response.read()
                if not 200 <= response.status_code < 300:
                    raise Activity3ProviderUnavailable("The Decisions API is unavailable.")
                raw = response.json()
            finally:
                response.close()
    except Activity3ProviderUnavailable:
        raise
    except (httpx.HTTPError, ValueError, TypeError):
        raise Activity3ProviderUnavailable("The Decisions API is unavailable.") from None
    return parse_provider_response(raw, signal_minute_s=request.signal_minute_s,
                                   marker_time_s=marker_time)
