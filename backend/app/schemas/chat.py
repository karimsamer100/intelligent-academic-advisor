"""Request/response contract for ``POST /api/v1/chat``.

The request never carries a student identity: it is bound by the backend.
The response never carries the transcript, tool arguments, raw tool results,
or the student identifier.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import get_settings
from app.orchestration.verdicts import RenderedVerdict


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: UUID | None = Field(
        default=None,
        description="Omit to start a new session; reuse the returned id for follow-ups.",
    )
    message: str = Field(min_length=1)
    request_id: UUID | None = Field(
        default=None,
        description="Client-made id of this send. Sending the same id again returns the "
        "answer already made instead of asking twice.",
    )

    @field_validator("message")
    @classmethod
    def _bounded_message(cls, value: str) -> str:
        limit = get_settings().chat_message_max_chars
        if len(value) > limit:
            raise ValueError(f"message must be at most {limit} characters")
        return value


class AnswerReceipt(BaseModel):
    """What an answer was based on, fixed at the time it was given."""

    answered_at: datetime
    record_date: datetime | None = None
    data_version: str | None = None


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    turn_index: int = Field(ge=1)
    turn_status: Literal["completed", "failed"]
    answer: str
    language: Literal["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC", "MIXED"]
    requires_human_review: bool
    verdicts: list[RenderedVerdict] = Field(default_factory=list)
    grounding_status: Literal["NO_TRUSTED_FACTS", "GROUNDED", "SAFE_FALLBACK"]
    receipt: AnswerReceipt | None = None
    # Official-document summary attempt (mode/status/fallback reason); not persisted.
    rag_summary: dict[str, Any] | None = None
    # Why composition fell back to the template text (only when it did); not persisted.
    composition_fallback_reason: str | None = None


class SessionSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    title: str
    turn_count: int
    created_at: datetime
    updated_at: datetime
    last_message_preview: str


class SessionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sessions: list[SessionSummaryItem]


class TurnMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requires_human_review: bool = True
    authoritative: bool = False
    response_mode: str = "template"
    composition_status: str | None = None
    tools_used: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    provenance_attached: bool = False
    # Turns stored before 2026-12-22 have none of these.
    language: Literal["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC", "MIXED"] | None = None
    grounding_status: str | None = None
    verdicts: list[RenderedVerdict] = Field(default_factory=list)
    receipt: AnswerReceipt | None = None


class SessionTurnItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_index: int
    user_message: str
    assistant_answer: str
    created_at: datetime
    requires_human_review: bool
    authoritative: bool
    response_mode: str
    composition_status: str | None
    tools_used: list[str]
    citations: list[dict[str, Any]]
    provenance_attached: bool
    language: Literal["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC", "MIXED"] | None = None
    grounding_status: str | None = None
    verdicts: list[RenderedVerdict] = Field(default_factory=list)
    receipt: AnswerReceipt | None = None


class SessionDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    turns: list[SessionTurnItem]


__all__ = [
    "AnswerReceipt",
    "ChatRequest",
    "ChatResponse",
    "SessionDetailResponse",
    "SessionListResponse",
    "SessionSummaryItem",
    "SessionTurnItem",
    "TurnMetadata",
]
