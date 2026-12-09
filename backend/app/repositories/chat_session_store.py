"""PostgreSQL-backed chat session store (SQLAlchemy, dialect-neutral queries).

Every read/write/delete filters by the backend-bound ``student_id``; a missing,
expired or foreign session is indistinguishable.  Database failures raise
``ChatStorageUnavailableError`` - there is never a silent fallback to memory.
"""

from __future__ import annotations

import threading
import uuid
import weakref
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any, TypeVar

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models.chat import ChatSessionRow, ChatTurnRow
from app.services.chat_service import (
    ChatSession,
    ChatSessionTurnLimitError,
    ChatStorageUnavailableError,
    ChatTurnRecord,
    SessionDetail,
    SessionSummary,
    StoredTurn,
    make_preview,
    make_title,
    sanitize_user_text,
    utc_now,
)

T = TypeVar("T")


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class PostgresSessionStore:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        idle_seconds: float,
        wall_clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if idle_seconds <= 0:
            raise ValueError("idle_seconds must be positive")
        self._factory = session_factory
        self._ttl = timedelta(seconds=idle_seconds)
        self._now = wall_clock
        # Process-local "busy" locks; cross-process safety comes from the row
        # lock + unique (session_id, turn_index) in append_turn.
        self._locks: weakref.WeakValueDictionary[str, threading.Lock] = (
            weakref.WeakValueDictionary()
        )
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------- helpers
    def _run(self, work: Callable[[Session], T]) -> T:
        try:
            with self._factory() as db:
                try:
                    result = work(db)
                    db.commit()
                    return result
                except BaseException:
                    db.rollback()
                    raise
        except SQLAlchemyError:
            raise ChatStorageUnavailableError() from None

    def _lock_for(self, session_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._locks.get(session_id)
            if lock is None:
                lock = threading.Lock()
                self._locks[session_id] = lock
            return lock

    def _owned_live(
        self, db: Session, session_id: str, student_id: str, now: datetime, *, lock: bool = False
    ) -> ChatSessionRow | None:
        stmt = select(ChatSessionRow).where(
            ChatSessionRow.session_id == session_id,
            ChatSessionRow.student_id == student_id,
            ChatSessionRow.expires_at > now,
        )
        if lock:
            stmt = stmt.with_for_update()
        return db.execute(stmt).scalar_one_or_none()

    # ------------------------------------------------------------ protocol
    def create(
        self,
        student_id: str,
        *,
        regulation: str | None = None,
        program: str | None = None,
    ) -> ChatSession:
        now = self._now()
        session_id = str(uuid.uuid4())

        def work(db: Session) -> None:
            # Opportunistic cleanup of expired rows (cascades to turns).
            db.execute(delete(ChatSessionRow).where(ChatSessionRow.expires_at <= now))
            db.add(
                ChatSessionRow(
                    session_id=session_id,
                    student_id=student_id,
                    regulation=regulation,
                    program=program,
                    title=None,
                    created_at=now,
                    updated_at=now,
                    expires_at=now + self._ttl,
                )
            )

        self._run(work)
        return ChatSession(
            session_id=session_id,
            student_id=student_id,
            created_at=0.0,
            last_seen=0.0,
            lock=self._lock_for(session_id),
        )

    def get(self, session_id: str, student_id: str) -> ChatSession | None:
        now = self._now()

        def work(db: Session) -> list[ChatTurnRecord] | None:
            row = self._owned_live(db, session_id, student_id, now)
            if row is None:
                return None
            row.expires_at = now + self._ttl  # sliding idle expiry
            turns = db.execute(
                select(ChatTurnRow.user_message, ChatTurnRow.tool_notes_json)
                .where(ChatTurnRow.session_id == session_id)
                .order_by(ChatTurnRow.turn_index)
            ).all()
            return [
                ChatTurnRecord(
                    user_message=user_message,
                    assistant_note=str((notes or {}).get("assistant_note", "")),
                )
                for user_message, notes in turns
            ]

        records = self._run(work)
        if records is None:
            return None
        return ChatSession(
            session_id=session_id,
            student_id=student_id,
            created_at=0.0,
            last_seen=0.0,
            turns=records,
            lock=self._lock_for(session_id),
        )

    def append_turn(self, session: ChatSession, turn: StoredTurn) -> None:
        now = self._now()

        def work(db: Session) -> None:
            row = self._owned_live(
                db, session.session_id, session.student_id, now, lock=True
            )
            if row is None:
                raise ChatStorageUnavailableError()
            count = db.execute(
                select(func.count())
                .select_from(ChatTurnRow)
                .where(ChatTurnRow.session_id == session.session_id)
            ).scalar_one()
            if count + 1 != turn.turn_index:
                # Another process appended concurrently.
                raise ChatSessionTurnLimitError()
            db.add(
                ChatTurnRow(
                    session_id=session.session_id,
                    turn_index=turn.turn_index,
                    user_message=turn.user_message,
                    assistant_answer=turn.assistant_answer,
                    tool_notes_json=turn.tool_notes,
                    metadata_json=turn.metadata,
                    created_at=turn.created_at,
                )
            )
            if row.title is None:
                row.title = make_title(turn.user_message)
            row.updated_at = now
            row.expires_at = now + self._ttl

        self._run(work)
        session.turns.append(
            ChatTurnRecord(
                user_message=sanitize_user_text(turn.user_message),
                assistant_note=str(turn.tool_notes.get("assistant_note", "")),
            )
        )

    def list_sessions(self, student_id: str, limit: int) -> list[SessionSummary]:
        now = self._now()

        def work(db: Session) -> list[SessionSummary]:
            rows = db.execute(
                select(ChatSessionRow)
                .where(
                    ChatSessionRow.student_id == student_id,
                    ChatSessionRow.expires_at > now,
                    select(ChatTurnRow.id)
                    .where(ChatTurnRow.session_id == ChatSessionRow.session_id)
                    .exists(),
                )
                .order_by(ChatSessionRow.updated_at.desc())
                .limit(limit)
            ).scalars().all()
            summaries: list[SessionSummary] = []
            for row in rows:
                count = db.execute(
                    select(func.count())
                    .select_from(ChatTurnRow)
                    .where(ChatTurnRow.session_id == row.session_id)
                ).scalar_one()
                last = db.execute(
                    select(ChatTurnRow.user_message)
                    .where(ChatTurnRow.session_id == row.session_id)
                    .order_by(ChatTurnRow.turn_index.desc())
                    .limit(1)
                ).scalar_one()
                summaries.append(
                    SessionSummary(
                        session_id=row.session_id,
                        title=row.title or "",
                        turn_count=count,
                        created_at=_aware(row.created_at),
                        updated_at=_aware(row.updated_at),
                        last_message_preview=make_preview(last),
                    )
                )
            return summaries

        return self._run(work)

    def get_detail(self, session_id: str, student_id: str) -> SessionDetail | None:
        now = self._now()

        def work(db: Session) -> SessionDetail | None:
            row = self._owned_live(db, session_id, student_id, now)
            if row is None:
                return None
            turns = db.execute(
                select(ChatTurnRow)
                .where(ChatTurnRow.session_id == session_id)
                .order_by(ChatTurnRow.turn_index)
            ).scalars().all()
            return SessionDetail(
                session_id=row.session_id,
                title=row.title or "",
                created_at=_aware(row.created_at),
                updated_at=_aware(row.updated_at),
                turns=tuple(
                    StoredTurn(
                        turn_index=t.turn_index,
                        user_message=t.user_message,
                        assistant_answer=t.assistant_answer,
                        created_at=_aware(t.created_at),
                        tool_notes=dict(t.tool_notes_json or {}),
                        metadata=dict(t.metadata_json or {}),
                    )
                    for t in turns
                ),
            )

        return self._run(work)

    def delete(self, session_id: str, student_id: str) -> bool:
        now = self._now()

        def work(db: Session) -> bool:
            row = self._owned_live(db, session_id, student_id, now)
            if row is None:
                return False
            # Explicit turn delete keeps cascade behaviour on engines (SQLite)
            # that do not enforce foreign keys by default.
            db.execute(delete(ChatTurnRow).where(ChatTurnRow.session_id == session_id))
            db.delete(row)
            return True

        return self._run(work)


__all__ = ["PostgresSessionStore"]
