"""Request/response contract for ``POST /api/v1/chat``.

The request never carries a student identity: it is bound by the backend.
The response never carries the transcript, tool arguments, raw tool results,
or the student identifier.
"""

from __future__ import annotations

from typing import Literal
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

    @field_validator("message")
    @classmethod
    def _bounded_message(cls, value: str) -> str:
        limit = get_settings().chat_message_max_chars
        if len(value) > limit:
            raise ValueError(f"message must be at most {limit} characters")
        return value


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


__all__ = ["ChatRequest", "ChatResponse"]
