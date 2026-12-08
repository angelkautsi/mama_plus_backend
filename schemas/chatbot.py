from typing import Annotated, Literal

from pydantic import Field

from backend.schemas.clinical import ClinicalSchema

ShortText = Annotated[str, Field(max_length=150)]


class ChatHistoryMessage(ClinicalSchema):
    role: Literal["user", "model"]
    text: str = Field(min_length=1, max_length=4000)


class ChatContext(ClinicalSchema):
    gestation_week: int | None = Field(default=None, ge=1, le=45)
    trimester: int | None = Field(default=None, ge=1, le=3)
    due_date: str | None = Field(default=None, max_length=50)
    recent_symptoms: list[ShortText] = Field(default_factory=list, max_length=20)
    medical_conditions: list[ShortText] = Field(default_factory=list, max_length=20)
    current_medications: list[ShortText] = Field(default_factory=list, max_length=20)


class ChatRequest(ClinicalSchema):
    message: str = Field(min_length=1, max_length=4000)
    context: ChatContext | None = None
    history: list[ChatHistoryMessage] = Field(default_factory=list, max_length=12)


class ChatModelResponse(ClinicalSchema):
    reply: str = Field(min_length=1)
    urgency: Literal["routine", "urgent"]
    sources: list[str] = Field(default_factory=list)


class ChatCitation(ClinicalSchema):
    source: str
    page_number: int | None = None
    kind: Literal["page", "slide", "website"]
    url: str | None = None


class ChatResponse(ClinicalSchema):
    reply: str = Field(min_length=1)
    urgency: Literal["routine", "urgent"]
    sources: list[ChatCitation] = Field(default_factory=list)
