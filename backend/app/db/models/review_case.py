"""Advisor review cases: a copy of ONE flagged answer, never the chat."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


class ReviewCaseRow(Base):
    __tablename__ = "review_cases"
    __table_args__ = (
        # One case per flagged answer.
        UniqueConstraint(
            "student_id", "source_session_id", "source_turn_index",
            name="uq_review_cases_student_turn",
        ),
        Index("ix_review_cases_student_id", "student_id"),
        Index("ix_review_cases_advisor_id", "advisor_id"),
    )

    case_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(120), nullable=False)
    advisor_id: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    issue: Mapped[str] = mapped_column(Text, nullable=False)
    assistant_answer: Mapped[str] = mapped_column(Text, nullable=False)
    answer_language: Mapped[str | None] = mapped_column(String(20))
    review_reasons: Mapped[list[Any]] = mapped_column(JSONType, nullable=False)
    results: Mapped[list[Any]] = mapped_column(JSONType, nullable=False)
    citations: Mapped[list[Any]] = mapped_column(JSONType, nullable=False)
    student_note: Mapped[str | None] = mapped_column(Text)
    # Latest reply (kept for older clients); the whole thread is advisor_replies.
    advisor_reply: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    advisor_replies: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, server_default="[]", default=list)
    private_note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    kind: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ANSWER", default="ANSWER")
    receipt: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    # Where the copy came from (never returned by the API).
    source_session_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
