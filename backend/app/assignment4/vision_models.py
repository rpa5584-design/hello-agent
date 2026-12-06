"""Bounded image-analysis request and structured response contracts."""
from typing import Literal
import math

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ChartCandleMetadata(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    timestamp_s: int = Field(ge=946684800)
    completion: Literal["completed", "provisional"]


class ChartVisionRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    symbol: Literal["BTC-USD", "ETH-USD"]
    timeframe: Literal["1m"]
    candles: list[ChartCandleMetadata] = Field(max_length=120)
    sma_5: float | None
    sma_20: float | None
    image_mime: Literal["image/png", "image/jpeg", "image/webp"]
    image_base64: str = Field(min_length=1, max_length=5_600_000)

    @model_validator(mode="after")
    def ordered_metadata(self):
        times = [item.timestamp_s for item in self.candles]
        if times != sorted(set(times)):
            raise ValueError("chart candle times must be strictly increasing")
        for value in (self.sma_5, self.sma_20):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError("SMA values must be finite and positive")
        return self


class ChartVisionResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    trend: str = Field(min_length=1, max_length=500)
    visible_patterns: list[str] = Field(max_length=8)
    notable_levels: list[str] = Field(max_length=8)
    sma_observations: str = Field(min_length=1, max_length=500)
    contextual_market_data: str = Field(min_length=1, max_length=800)
    uncertainties: list[str] = Field(min_length=1, max_length=8)
    explanation: str = Field(min_length=1, max_length=1200)
