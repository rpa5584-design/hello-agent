"""Strict request and response contracts for the local market workstation chat."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .decision_models import SupportedSymbol


Question = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
                                              min_length=1, max_length=1000)]
Answer = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
                                            min_length=1, max_length=1800,
                                            pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+$")]
ReferenceId = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=80)]


class MarketChatRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    symbol: SupportedSymbol
    question: Question


class MarketChatCitation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: ReferenceId
    title: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=120)]


class MarketChatResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    answer: Answer
    citations: list[MarketChatCitation] = Field(max_length=8)
    data_status: Literal["grounded", "partial", "unavailable"]
    unavailable: list[Annotated[str, StringConstraints(strict=True, max_length=80)]] = Field(max_length=8)
