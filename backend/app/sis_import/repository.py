"""Student repository overlay: a confirmed SIS import replaces the JSON fixture.

Students without an import fall back to the wrapped repository (today's JSON
fixtures).  Eligibility is still decided only by the planning engine.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.planning.builders.student_state_builder import (
    StudentStateBuildInput,
    StudentStateBuilder,
)
from app.planning.domain.academic_state import AcademicHistoryCoverage, RegistrationCoverage
from app.planning.domain.course import CourseIdentity, Program, Regulation
from app.planning.domain.student import StudentState
from app.planning.domain.student_history import (
    AcademicSnapshot,
    AttemptOutcome,
    CourseAttempt,
)
from app.planning.repositories.adapters.student_json_repository import (
    StudentRepositoryDataError,
)
from app.planning.repositories.student_repository import StudentRepository
from app.sis_import.errors import RecordStoreUnavailableError
from app.sis_import.parser import term_sort_key
from app.sis_import.store import ImportedRecordStore


def build_student_state(student_id: str, record: dict[str, Any]) -> StudentState:
    regulation = Regulation(record["regulation"])
    program = Program(record["program"])
    attempts: list[CourseAttempt] = []
    for course in record.get("courses", []):
        season, year = course["term"].split()
        hours = course.get("hours")
        attempts.append(
            CourseAttempt(
                student_id=student_id,
                course=CourseIdentity(regulation, program, course["code"]),
                attempt_number=1,
                term=season,
                academic_year=int(year),
                status="recorded",
                grade=None,  # the SIS paste has no letter grades
                credits_earned=hours,
                passed=True,
                failed=False,
                withdrawn=False,
                repeated=False,
                outcome=AttemptOutcome.PASSED,
                source="sis_paste",
            )
        )
    terms = record.get("terms", [])
    latest = max(terms, key=lambda t: term_sort_key(t["term"], t["study_year"]), default=None)
    snapshot = (
        AcademicSnapshot(
            student_id=student_id,
            regulation=regulation,
            program=program,
            gpa=latest["cumulative_gpa"],
            earned_credit_hours=latest["cumulative_hours"],
            registered_credit_hours=None,
            academic_level=latest["level"],
            academic_standing=None,
        )
        if latest
        else None
    )
    result = StudentStateBuilder().build(
        StudentStateBuildInput(
            student_id=student_id,
            regulation=regulation,
            program=program,
            course_attempts=tuple(attempts),
            current_registrations=(),
            academic_snapshot=snapshot,
            history_coverage=AcademicHistoryCoverage(record["history_coverage"]),
            # The SIS paste does not show current registrations: never COMPLETE.
            registration_coverage=RegistrationCoverage.UNAVAILABLE,
        )
    )
    if result.student_state is None:
        raise StudentRepositoryDataError()
    return result.student_state


class ImportedRecordStudentRepository:
    """Implements the ``StudentRepository`` protocol."""

    def __init__(self, base: StudentRepository, store: ImportedRecordStore) -> None:
        self._base = base
        self._store = store

    @property
    def store(self) -> ImportedRecordStore:
        return self._store

    def get_student_state(self, student_id: str) -> StudentState | None:
        if not isinstance(student_id, str) or not student_id.strip():
            raise StudentRepositoryDataError()
        try:
            stored = self._store.get_active(student_id)
        except (RecordStoreUnavailableError, SQLAlchemyError):
            raise StudentRepositoryDataError() from None  # fail closed, no silent fallback
        if stored is None:
            return self._base.get_student_state(student_id)
        try:
            return build_student_state(student_id, stored.record)
        except (KeyError, TypeError, ValueError):
            raise StudentRepositoryDataError() from None
