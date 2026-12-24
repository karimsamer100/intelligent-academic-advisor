"""Review case storage (memory or SQL).  Cases are copies, never the chat."""

from __future__ import annotations

import copy
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import AppError
from app.db.models.review_case import ReviewCaseRow


class ReviewCaseStorageUnavailableError(AppError):
    status_code = 503
    code = "REVIEW_CASE_STORE_UNAVAILABLE"
    message = "The review case store is unavailable."


class ReviewCaseAlreadyExistsError(AppError):
    status_code = 409
    code = "REVIEW_CASE_ALREADY_EXISTS"
    message = "This answer has already been sent for review."


@dataclass(frozen=True, slots=True)
class CaseRecord:
    case_id: str
    student_id: str
    advisor_id: str | None
    status: str
    created_at: datetime
    snapshot: dict[str, Any]
    issue: str
    assistant_answer: str
    answer_language: str | None
    review_reasons: list[str]
    results: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    student_note: str | None
    source_session_id: str
    source_turn_index: int
    opened_at: datetime | None = None
    reviewed_at: datetime | None = None
    advisor_reply: dict[str, Any] | None = None
    # Every reply, oldest first. advisor_reply is always the last one.
    advisor_replies: list[dict[str, Any]] = field(default_factory=list)
    private_note: str = ""
    # ANSWER: a flagged chat answer. QUESTION: asked directly, no chat answer.
    kind: str = "ANSWER"
    # What the answer was based on (dates and data version), copied from the turn.
    receipt: dict[str, Any] | None = None
    # The student's saved plan as the server checked it when it was sent.
    plan: dict[str, Any] | None = None


# What an advisor action may change; everything else in a case is a fixed copy.
_MUTABLE = ("status", "opened_at", "reviewed_at", "advisor_reply", "advisor_replies", "private_note")


# Looks at the student's cases before a new one is added; raises to refuse it.
AddGuard = Callable[[list[CaseRecord]], None]


class ReviewCaseStore(Protocol):
    def add(self, record: CaseRecord, guard: AddGuard | None = None) -> None:
        """Add a case. ``guard`` sees the student's cases with no other add in between."""
        ...

    def get(self, case_id: str) -> CaseRecord | None: ...

    def change(
        self, case_id: str, edit: Callable[[CaseRecord], CaseRecord]
    ) -> CaseRecord | None:
        """Apply ``edit`` to the latest version of the case, one edit at a time.

        ``edit`` sees every change already saved, so two actions at the same
        moment (a reply and a private note) never erase each other.
        """
        ...

    def list_for_student(self, student_id: str) -> list[CaseRecord]: ...

    def list_for_students(self, student_ids: frozenset[str]) -> list[CaseRecord]: ...


def _newest_first(records: list[CaseRecord]) -> list[CaseRecord]:
    return sorted(records, key=lambda r: (r.created_at, r.case_id), reverse=True)


class InMemoryReviewCaseStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cases: dict[str, CaseRecord] = {}

    def add(self, record: CaseRecord, guard: AddGuard | None = None) -> None:
        with self._lock:
            if guard is not None:
                guard([r for r in self._cases.values() if r.student_id == record.student_id])
            for other in self._cases.values():
                if (other.student_id, other.source_session_id, other.source_turn_index) == (
                    record.student_id, record.source_session_id, record.source_turn_index,
                ):
                    raise ReviewCaseAlreadyExistsError()
            self._cases[record.case_id] = copy.deepcopy(record)

    def get(self, case_id: str) -> CaseRecord | None:
        with self._lock:
            found = self._cases.get(case_id)
            return copy.deepcopy(found) if found is not None else None

    def change(
        self, case_id: str, edit: Callable[[CaseRecord], CaseRecord]
    ) -> CaseRecord | None:
        with self._lock:
            found = self._cases.get(case_id)
            if found is None:
                return None
            edited = edit(copy.deepcopy(found))
            self._cases[case_id] = replace(
                found, **{name: copy.deepcopy(getattr(edited, name)) for name in _MUTABLE}
            )
            return copy.deepcopy(self._cases[case_id])

    def list_for_student(self, student_id: str) -> list[CaseRecord]:
        with self._lock:
            return _newest_first(
                [copy.deepcopy(r) for r in self._cases.values() if r.student_id == student_id]
            )

    def list_for_students(self, student_ids: frozenset[str]) -> list[CaseRecord]:
        with self._lock:
            return _newest_first(
                [copy.deepcopy(r) for r in self._cases.values() if r.student_id in student_ids]
            )


def _to_record(row: ReviewCaseRow) -> CaseRecord:
    return CaseRecord(
        case_id=row.case_id,
        student_id=row.student_id,
        advisor_id=row.advisor_id,
        status=row.status,
        created_at=row.created_at,
        opened_at=row.opened_at,
        reviewed_at=row.reviewed_at,
        snapshot=dict(row.snapshot),
        issue=row.issue,
        assistant_answer=row.assistant_answer,
        answer_language=row.answer_language,
        review_reasons=list(row.review_reasons),
        results=list(row.results),
        citations=list(row.citations),
        student_note=row.student_note,
        advisor_reply=dict(row.advisor_reply) if row.advisor_reply else None,
        advisor_replies=[dict(r) for r in (row.advisor_replies or [])],
        private_note=row.private_note or "",
        kind=row.kind or "ANSWER",
        receipt=dict(row.receipt) if row.receipt else None,
        plan=dict(row.plan) if row.plan else None,
        source_session_id=row.source_session_id,
        source_turn_index=row.source_turn_index,
    )


class SqlReviewCaseStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory

    def add(self, record: CaseRecord, guard: AddGuard | None = None) -> None:
        try:
            with self._factory() as db:
                if guard is not None:
                    if db.get_bind().dialect.name == "postgresql":
                        key = func.hashtextextended(record.student_id, 2)
                        db.execute(select(func.pg_advisory_xact_lock(key)))
                    rows = db.execute(
                        select(ReviewCaseRow).where(ReviewCaseRow.student_id == record.student_id)
                    ).scalars()
                    guard([_to_record(row) for row in rows])
                db.add(
                    ReviewCaseRow(
                        case_id=record.case_id,
                        student_id=record.student_id,
                        advisor_id=record.advisor_id,
                        status=record.status,
                        created_at=record.created_at,
                        opened_at=record.opened_at,
                        reviewed_at=record.reviewed_at,
                        snapshot=record.snapshot,
                        issue=record.issue,
                        assistant_answer=record.assistant_answer,
                        answer_language=record.answer_language,
                        review_reasons=record.review_reasons,
                        results=record.results,
                        citations=record.citations,
                        student_note=record.student_note,
                        advisor_reply=record.advisor_reply,
                        advisor_replies=record.advisor_replies,
                        private_note=record.private_note,
                        kind=record.kind,
                        receipt=record.receipt,
                        plan=record.plan,
                        source_session_id=record.source_session_id,
                        source_turn_index=record.source_turn_index,
                    )
                )
                db.commit()
        except IntegrityError:
            raise ReviewCaseAlreadyExistsError() from None
        except SQLAlchemyError:
            raise ReviewCaseStorageUnavailableError() from None

    def get(self, case_id: str) -> CaseRecord | None:
        try:
            with self._factory() as db:
                row = db.get(ReviewCaseRow, case_id)
                return _to_record(row) if row is not None else None
        except SQLAlchemyError:
            raise ReviewCaseStorageUnavailableError() from None

    def change(
        self, case_id: str, edit: Callable[[CaseRecord], CaseRecord]
    ) -> CaseRecord | None:
        try:
            with self._factory() as db:
                row = db.get(ReviewCaseRow, case_id, with_for_update=True)
                if row is None:
                    return None
                before = _to_record(row)
                after = edit(before)
                for name in _MUTABLE:
                    if getattr(after, name) != getattr(before, name):
                        setattr(row, name, getattr(after, name))
                db.commit()
                return _to_record(row)
        except SQLAlchemyError:
            raise ReviewCaseStorageUnavailableError() from None

    def _list(self, *conditions: Any) -> list[CaseRecord]:
        try:
            with self._factory() as db:
                rows = db.execute(
                    select(ReviewCaseRow)
                    .where(*conditions)
                    .order_by(ReviewCaseRow.created_at.desc(), ReviewCaseRow.case_id.desc())
                ).scalars().all()
                return [_to_record(r) for r in rows]
        except SQLAlchemyError:
            raise ReviewCaseStorageUnavailableError() from None

    def list_for_student(self, student_id: str) -> list[CaseRecord]:
        return self._list(ReviewCaseRow.student_id == student_id)

    def list_for_students(self, student_ids: frozenset[str]) -> list[CaseRecord]:
        if not student_ids:
            return []
        return self._list(ReviewCaseRow.student_id.in_(sorted(student_ids)))


__all__ = [
    "CaseRecord",
    "InMemoryReviewCaseStore",
    "ReviewCaseAlreadyExistsError",
    "ReviewCaseStorageUnavailableError",
    "ReviewCaseStore",
    "SqlReviewCaseStore",
]
