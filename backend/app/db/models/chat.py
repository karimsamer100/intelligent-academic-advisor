"""Chat session persistence models (structure only).

``chat_sessions`` is owned by exactly one backend-bound student; ``chat_turns``
holds the full UI history.  JSON columns use JSONB on PostgreSQL and plain JSON
elsewhere so the repository logic can be exercised on an ephemeral engine.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")
_BigIntPk = BigInteger().with_variant(Integer(), "sqlite")


class ChatSessionRow(Base):
    __tablename__ = "chat_sessions"

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    regulation: Mapped[str | None] = mapped_column(String(20))
    program: Mapped[str | None] = mapped_column(String(100))
    title: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    turns: Mapped[list["ChatTurnRow"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatTurnRow.turn_index",
    )


class ChatTurnRow(Base):
    __tablename__ = "chat_turns"
    __table_args__ = (
        UniqueConstraint("session_id", "turn_index", name="uq_chat_turns_session_id_turn_index"),
    )

    id: Mapped[int] = mapped_column(_BigIntPk, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("chat_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    user_message: Mapped[str] = mapped_column(Text, nullable=False)
    assistant_answer: Mapped[str] = mapped_column(Text, nullable=False)
    tool_notes_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    session: Mapped[ChatSessionRow] = relationship(back_populates="turns")
