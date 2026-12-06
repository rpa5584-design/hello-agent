"""Strict request, trusted context, and response models for AI decisions."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


SupportedSymbol = Literal["BTC-USD", "ETH-USD"]
DecisionAction = Literal["BUY", "SELL", "HOLD"]
FiniteNumber = Annotated[float, Field(strict=True, allow_inf_nan=False)]
PositivePrice = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
ShortExplanation = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=280,
                      pattern=r"^[^\r\n\x00-\x1f\x7f]+$"),
]


class DecisionRequest(BaseModel):
    """The client selects a symbol; the server supplies its own saved context."""

    model_config = ConfigDict(strict=True, extra="forbid")

    symbol: SupportedSymbol


class AITradingModeRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    enabled: bool


class DecisionCandle(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    symbol: SupportedSymbol
    source_time_s: int = Field(strict=True, ge=946684800)
    open: PositivePrice
    high: PositivePrice
    low: PositivePrice
    close: PositivePrice
    volume: FiniteNumber | None
    provenance: Literal["yahoo_interval"]
    app_completion: Literal["interval_elapsed_by_app"]

    @model_validator(mode="after")
    def valid_ohlc_range(self):
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("candle OHLC range is inconsistent")
        if self.volume is not None and self.volume < 0:
            raise ValueError("candle volume cannot be negative")
        return self


class ConfirmedCrossover(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    source_time_s: int = Field(strict=True, ge=946684800)
    signal: Literal["UP", "DOWN"]
    fast_sma: PositivePrice
    slow_sma: PositivePrice
    signal_status: Literal["confirmed"]


class DecisionPosition(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    symbol: SupportedSymbol
    quantity: Annotated[str, StringConstraints(strict=True, pattern=r"^\d+(\.\d+)?$")]
    cost_cents: int = Field(strict=True, ge=0)
    mark_price: PositivePrice | None
    mark_time_s: int | None = Field(default=None, strict=True, ge=946684800)
    market_value_cents: int = Field(strict=True, ge=0)
    unrealized_pnl_cents: int


class PendingOrder(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    symbol: SupportedSymbol
    side: Literal["BUY", "SELL"]
    status: Literal["PENDING"]


class DecisionAccount(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    initial_cash_cents: int = Field(strict=True, ge=0)
    cash_cents: int = Field(strict=True, ge=0)
    realized_pnl_cents: int
    unrealized_pnl_cents: int
    equity_cents: int = Field(strict=True, ge=0)
    positions: list[DecisionPosition]
    pending_orders: list[PendingOrder]


class DecisionContext(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    symbol: SupportedSymbol
    recent_completed_candles: list[DecisionCandle] = Field(min_length=1, max_length=20)
    sma_5: PositivePrice | None
    sma_20: PositivePrice | None
    latest_confirmed_crossover_signal: ConfirmedCrossover | None
    account: DecisionAccount

    @model_validator(mode="after")
    def context_is_consistent(self):
        times = [candle.source_time_s for candle in self.recent_completed_candles]
        if any(candle.symbol != self.symbol for candle in self.recent_completed_candles):
            raise ValueError("candle symbol does not match context symbol")
        if times != sorted(set(times)):
            raise ValueError("candles must have unique ascending source times")
        signal = self.latest_confirmed_crossover_signal
        if signal is not None and signal.source_time_s > times[-1]:
            raise ValueError("confirmed signal cannot be newer than the supplied candles")
        if any(position.mark_time_s is not None and position.mark_time_s > times[-1]
               for position in self.account.positions):
            raise ValueError("account mark cannot be newer than the supplied completed candles")
        return self


class DecisionResponse(BaseModel):
    """Only a validated recommendation; this response never places an order."""

    model_config = ConfigDict(strict=True, extra="forbid")

    decision: DecisionAction
    explanation: ShortExplanation
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    symbol: SupportedSymbol

    @field_validator("confidence", mode="before")
    @classmethod
    def finite_numeric_confidence(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("confidence must be a finite number")
        return float(value)

    @field_validator("explanation")
    @classmethod
    def explanation_does_not_assert_new_numbers(cls, value: str) -> str:
        # Numbers and currency figures in a free-form explanation cannot be
        # independently checked against the saved context. Keep those facts
        # in the server-generated context, never in model-authored prose.
        if any(character.isdigit() for character in value) or any(mark in value for mark in ("$", "€", "£", "%")):
            raise ValueError("explanation cannot introduce numeric market or account facts")
        return value
