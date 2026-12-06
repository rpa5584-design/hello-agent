"""Separate request/response contract for the instructor Activity 3 exercise."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


SignalChoice = Literal["long", "short", "wait"]
ChartCandleNumber = Literal[1, 2]
Timestamp = Annotated[int, Field(strict=True, ge=946684800)]


class Activity3CandleEvidence(BaseModel):
    """Metadata identifying a displayed candle; deliberately contains no prices."""

    model_config = ConfigDict(strict=True, extra="forbid")

    number: ChartCandleNumber
    start_time_s: Timestamp
    completed: bool
    readable: bool


class Activity3AssessmentRequest(BaseModel):
    """A marked chart image and minimal timing/quality metadata only."""

    model_config = ConfigDict(strict=True, extra="forbid")

    symbol: Literal["BTC-USD", "ETH-USD"]
    interval: Literal["1m"]
    time_source: Literal["replay", "capture", "saved"]
    chart_time_s: Timestamp
    signal_minute_s: Timestamp
    stale: bool
    candles: list[Activity3CandleEvidence] = Field(max_length=2)
    limitations: list[Annotated[str, Field(strict=True, min_length=1, max_length=180)]] = Field(max_length=8)
    image_mime: Literal["image/png", "image/jpeg", "image/webp"]
    image_base64: str = Field(strict=True, min_length=1, max_length=5_600_000)

    @field_validator("chart_time_s", "signal_minute_s")
    @classmethod
    def minute_aligned(cls, value: int) -> int:
        if value % 60:
            raise ValueError("chart and signal timestamps must be rounded down to a minute")
        return value

    @model_validator(mode="after")
    def evidence_is_ordered(self):
        if self.signal_minute_s != self.chart_time_s:
            raise ValueError("signal minute must use the rounded chart time")
        if [item.number for item in self.candles] != sorted({item.number for item in self.candles}):
            raise ValueError("candle labels must be unique and oldest first")
        if any(item.start_time_s % 60 for item in self.candles):
            raise ValueError("candle start times must be aligned to one-minute intervals")
        return self


class Activity3AssessmentResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    status: Literal["assessed", "evidence_wait", "refused"]
    choice: SignalChoice | None
    probability: float | None
    signal_minute_s: Timestamp
    marker_time_s: Timestamp | None
    model: Literal["gpt-6-luna"]
    message: str | None

    @field_validator("probability")
    @classmethod
    def finite_probability(cls, value):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                  or not 0 <= value <= 1):
            raise ValueError("probability must be between 0 and 1")
        return float(value) if value is not None else None

    @model_validator(mode="after")
    def status_matches_result(self):
        if self.status == "assessed" and self.choice is None:
            raise ValueError("an assessment must contain a choice")
        if self.status == "evidence_wait" and (self.choice != "wait" or self.probability is not None):
            raise ValueError("evidence wait must be a local WAIT without model probability")
        if self.status == "refused" and (self.choice is not None or self.probability is not None):
            raise ValueError("a refusal is not a valid choice")
        return self
