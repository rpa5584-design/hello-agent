"""Validated, read-only chart image interpretation."""
import base64
import binascii
import json
import struct
from typing import Callable

from pydantic import ValidationError

from app.config import get_openrouter_api_key
from app.services import openrouter
from .vision_models import ChartVisionRequest, ChartVisionResponse

MAX_IMAGE_BYTES = 4 * 1024 * 1024
VISION_MAX_TOKENS = 768
RESPONSE_KEYS = {"trend", "visible_patterns", "notable_levels", "sma_observations",
                 "contextual_market_data", "uncertainties", "explanation"}
SYSTEM = """You interpret a supplied real screenshot of a market chart. Describe only visual
features you can actually see. Separate visual observations from the accompanying
saved market context. Never invent prices, levels, candles, indicators, trades, or
account facts. If a feature is unclear, say so in uncertainties. Do not predict with
certainty, give trading instructions, execute trades, or change data. Return only a
JSON object with exactly these keys: trend (string), visible_patterns (array of
strings), notable_levels (array of strings), sma_observations (string), uncertainties
(nonempty array of strings), contextual_market_data (string limited to supplied
metadata), explanation (string). Keep the explanation concise."""


class ChartImageInvalid(ValueError):
    pass


class ChartContextUnavailable(ValueError):
    pass


class ChartVisionResponseInvalid(ValueError):
    pass


def decode_image(request: ChartVisionRequest) -> bytes:
    try:
        image = base64.b64decode(request.image_base64, validate=True)
    except (binascii.Error, ValueError):
        raise ChartImageInvalid("Image encoding is invalid.") from None
    if not image or len(image) > MAX_IMAGE_BYTES:
        raise ChartImageInvalid("Image must be no larger than 4 MB.")
    png = (image.startswith(b"\x89PNG\r\n\x1a\n") and len(image) >= 33
           and image[12:16] == b"IHDR" and image[-8:-4] == b"IEND")
    if png:
        width, height = struct.unpack(">II", image[16:24])
        png = 0 < width <= 10000 and 0 < height <= 10000 and width * height <= 16_000_000
    jpeg = image.startswith(b"\xff\xd8\xff") and image.endswith(b"\xff\xd9") and len(image) >= 20
    webp = (len(image) >= 30 and image[:4] == b"RIFF" and image[8:12] == b"WEBP"
            and struct.unpack("<I", image[4:8])[0] == len(image) - 8)
    valid = {"image/png": png, "image/jpeg": jpeg, "image/webp": webp}
    if not valid[request.image_mime]:
        raise ChartImageInvalid("Image content does not match its supported MIME type.")
    return image


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate key")
        value[key] = item
    return value


def validate_vision_response(raw: str, *, api_key: str | None = None) -> ChartVisionResponse:
    try:
        if not isinstance(raw, str) or not raw or len(raw) > 8000 or (api_key and api_key in raw):
            raise ValueError("invalid response")
        value = json.loads(raw, object_pairs_hook=_unique_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(value, dict) or set(value) != RESPONSE_KEYS:
            raise ValueError("invalid response shape")
        return ChartVisionResponse.model_validate(value)
    except (ValueError, TypeError, json.JSONDecodeError, ValidationError):
        raise ChartVisionResponseInvalid("Vision response failed validation.") from None


def analyze_chart(request: ChartVisionRequest,
                  provider: Callable[[list[dict]], str] | None = None) -> ChartVisionResponse:
    image = decode_image(request)
    if not request.candles:
        raise ChartContextUnavailable("Displayed chart candle context is unavailable.")
    metadata = {
        "symbol": request.symbol, "timeframe": request.timeframe,
        "candles": [item.model_dump() for item in request.candles],
        "sma_5": request.sma_5, "sma_20": request.sma_20,
        "interpretation_rule": "Metadata is saved chart context, not a visual observation.",
    }
    data_url = f"data:{request.image_mime};base64,{base64.b64encode(image).decode('ascii')}"
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze the actual displayed chart image. Saved chart context: " +
             json.dumps(metadata, separators=(",", ":"), allow_nan=False)},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]},
    ]
    raw = (provider(messages) if provider else
           openrouter.complete_vision(messages, max_tokens=VISION_MAX_TOKENS))
    return validate_vision_response(raw, api_key=get_openrouter_api_key())
