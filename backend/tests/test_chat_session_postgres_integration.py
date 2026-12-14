"""Real PostgreSQL chat persistence (needs `alembic upgrade head` applied)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.db.models.chat import ChatTurnRow
from app.db.session import get_session_factory
from app.repositories.chat_session_store import PostgresSessionStore
from app.services.chat_service import StoredTurn

pytestmark = pytest.mark.integration


def _turn(i: int) -> StoredTurn:
    return StoredTurn(
        turn_index=i, user_message=f"q{i}", assistant_answer=f"a{i}",
        created_at=datetime.now(timezone.utc),
        tool_notes={"assistant_note": "n"}, metadata={"citations": [], "tools_used": []},
    )


def test_postgres_persistence_cascade_and_isolation(db_engine) -> None:
    # db_engine: skip (or fail under REQUIRE_DB_TESTS=1) when PostgreSQL is unreachable.
    student, other = f"it-{uuid.uuid4()}", f"it-{uuid.uuid4()}"
    first = PostgresSessionStore(get_session_factory(), idle_seconds=600)
    session = first.create(student, regulation="R23", program="CAIE")
    first.append_turn(session, _turn(1))
    first.append_turn(session, _turn(2))

    second = PostgresSessionStore(get_session_factory(), idle_seconds=600)  # re-instantiated
    detail = second.get_detail(session.session_id, student)
    assert detail is not None and [t.turn_index for t in detail.turns] == [1, 2]
    assert detail.turns[0].metadata == {"citations": [], "tools_used": []}

    assert second.get_detail(session.session_id, other) is None
    assert second.delete(session.session_id, other) is False
    assert second.list_sessions(other, 20) == []

    assert second.delete(session.session_id, student) is True
    with get_session_factory()() as db:
        left = db.execute(
            select(func.count()).select_from(ChatTurnRow).where(
                ChatTurnRow.session_id == session.session_id
            )
        ).scalar_one()
    assert left == 0
