"""Storage for confirmed SIS imports (memory or SQL; never the raw paste).

Only the parsed, whitelisted record is stored.  A re-import marks the previous
row ``superseded``; nothing is ever deleted.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models.student_record import StudentImportedRecordRow
from app.sis_import.errors import RecordStoreUnavailableError

# Builds the record to store from the active one (or None), inside the write lock.
Merge = Callable[[dict[str, Any] | None], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class StoredImport:
    record: dict[str, Any]
    parser_version: str
    imported_at: datetime


@runtime_checkable
class ImportedRecordStore(Protocol):
    def get_active(self, student_id: str) -> StoredImport | None: ...

    def save(
        self, student_id: str, record: dict[str, Any] | Merge, parser_version: str
    ) -> bool:
        """Store ``record`` as the active import.  False when it is identical to the active one.

        A callable gets the active record and returns the new one, with no other write
        to this student in between.
        """
        ...

    def has_active(self, student_id: str) -> bool: ...

    def change(
        self, student_id: str, edit: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> StoredImport | None:
        """Edit what the student added by hand, keeping the import and its date."""
        ...


def _canonical(record: dict[str, Any]) -> str:
    return json.dumps(record, sort_keys=True, ensure_ascii=False)


class InMemoryImportedRecordStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: dict[str, StoredImport] = {}
        self.superseded_count = 0

    def get_active(self, student_id: str) -> StoredImport | None:
        with self._lock:
            found = self._active.get(student_id)
            return None if found is None else StoredImport(
                json.loads(_canonical(found.record)), found.parser_version, found.imported_at
            )

    def save(
        self, student_id: str, record: dict[str, Any] | Merge, parser_version: str
    ) -> bool:
        with self._lock:
            current = self._active.get(student_id)
            if callable(record):
                record = record(json.loads(_canonical(current.record)) if current else None)
            if current is not None:
                if _canonical(current.record) == _canonical(record):
                    return False
                self.superseded_count += 1
            self._active[student_id] = StoredImport(
                json.loads(_canonical(record)), parser_version, datetime.now(timezone.utc)
            )
            return True

    def has_active(self, student_id: str) -> bool:
        with self._lock:
            return student_id in self._active

    def change(
        self, student_id: str, edit: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> StoredImport | None:
        with self._lock:
            found = self._active.get(student_id)
            if found is None:
                return None
            record = json.loads(_canonical(edit(json.loads(_canonical(found.record)))))
            self._active[student_id] = StoredImport(record, found.parser_version, found.imported_at)
            return self._active[student_id]


class SqlImportedRecordStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory

    @staticmethod
    def _lock_student(db: Session, student_id: str) -> None:
        """One write at a time per student, also before the first import exists."""

        if db.get_bind().dialect.name == "postgresql":
            db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(student_id, 1))))

    def _active_row(
        self, db: Session, student_id: str, *, lock: bool = False
    ) -> StudentImportedRecordRow | None:
        stmt = (
            select(StudentImportedRecordRow)
            .where(
                StudentImportedRecordRow.student_id == student_id,
                StudentImportedRecordRow.superseded.is_(False),
            )
            .order_by(StudentImportedRecordRow.id.desc())
            .limit(1)
        )
        return db.execute(stmt.with_for_update() if lock else stmt).scalar_one_or_none()

    def get_active(self, student_id: str) -> StoredImport | None:
        try:
            with self._factory() as db:
                row = self._active_row(db, student_id)
                if row is None:
                    return None
                return StoredImport(dict(row.parsed), row.parser_version, row.imported_at)
        except SQLAlchemyError:
            raise RecordStoreUnavailableError() from None

    def has_active(self, student_id: str) -> bool:
        return self.get_active(student_id) is not None

    def change(
        self, student_id: str, edit: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> StoredImport | None:
        try:
            with self._factory() as db:
                self._lock_student(db, student_id)
                row = self._active_row(db, student_id, lock=True)
                if row is None:
                    return None
                row.parsed = json.loads(_canonical(edit(json.loads(_canonical(dict(row.parsed))))))
                db.commit()
                return StoredImport(dict(row.parsed), row.parser_version, row.imported_at)
        except SQLAlchemyError:
            raise RecordStoreUnavailableError() from None

    def save(
        self, student_id: str, record: dict[str, Any] | Merge, parser_version: str
    ) -> bool:
        try:
            with self._factory() as db:
                self._lock_student(db, student_id)
                current = self._active_row(db, student_id, lock=True)
                if callable(record):
                    record = record(
                        json.loads(_canonical(dict(current.parsed))) if current else None
                    )
                if current is not None and _canonical(dict(current.parsed)) == _canonical(record):
                    return False
                db.execute(
                    update(StudentImportedRecordRow)
                    .where(
                        StudentImportedRecordRow.student_id == student_id,
                        StudentImportedRecordRow.superseded.is_(False),
                    )
                    .values(superseded=True)
                )
                db.add(
                    StudentImportedRecordRow(
                        student_id=student_id,
                        imported_at=datetime.now(timezone.utc),
                        parsed=json.loads(_canonical(record)),
                        parser_version=parser_version,
                        superseded=False,
                    )
                )
                db.commit()
                return True
        except SQLAlchemyError:
            raise RecordStoreUnavailableError() from None
