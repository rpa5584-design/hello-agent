"""Request and response contracts for the in-memory BabyBot chat."""
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .activity3_models import Activity3AssessmentRequest


class BabyBotChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    message: Annotated[str, Field(min_length=1, max_length=2000)]
    chart_snapshot: Activity3AssessmentRequest | None = None


class BabyBotConversationResponse(BaseModel):
    conversation_id: UUID


class BabyBotToolTrace(BaseModel):
    name: str
    arguments: dict
    result: object | None = None


class BabyBotAssessment(BaseModel):
    status: str
    model: str | None = None
    ticker: str | None = None
    chart_time_s: int | None = None
    choice: str | None = None
    probability: float | None = None
    message: str | None = None


class BabyBotChatResponse(BaseModel):
    conversation_id: UUID
    response: str
    tool_calls: list[BabyBotToolTrace]
    assessment: BabyBotAssessment | None = None

