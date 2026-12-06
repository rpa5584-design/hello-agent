"""Strict request contract for a read-only workstation voice session."""
from typing import Literal

from pydantic import BaseModel, ConfigDict


class VoiceSessionRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    symbol: Literal["BTC-USD", "ETH-USD"]
    timeframe: Literal["1m"]
