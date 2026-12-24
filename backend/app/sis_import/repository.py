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
    STUDENT_DECLARED,
    AcademicSnapshot,
    AttemptOutcome,
    AttemptPurpose,
    CourseAttempt,
    CurrentRegistration,
)
from app.planning.repositories.adapters.student_json_repository import (
    StudentRepositoryDataError,
)
from app.planning.repositories.student_repository import StudentRepository
from app.sis_import.errors import RecordStoreUnavailableError
from app.sis_import.parser import WITHDRAWN_GRADE, term_sort_key
from app.sis_import.store import ImportedRecordStore


def _purpose(earlier: list[dict[str, Any]]) -> AttemptPurpose:
    """Taking a course again after passing it is an improvement, not a repeat."""

    if not earlier:
        return AttemptPurpose.INITIAL
    if any(past["grade"] not in {"F", WITHDRAWN_GRADE} for past in earlier):
        return AttemptPurpose.IMPROVEMENT
    return AttemptPurpose.REPEAT


def build_student_state(student_id: str, record: dict[str, Any]) -> StudentState:
    regulation = Regulation(record["regulation"])
    program = Program(record["program"])
    attempts: list[CourseAttempt] = []
    for course in record.get("courses", []):
        identity = CourseIdentity(regulation, program, course["code"])
        # Earlier attempts are stored newest first; chronology = attempt_number.
        earlier = list(reversed(course.get("attempts") or []))
        for number, past in enumerate(earlier, start=1):
            season, year = past["term"].split()
            failed = past["grade"] == "F"
            withdrawn = past["grade"] == WITHDRAWN_GRADE
            attempts.append(
                CourseAttempt(
                    student_id=student_id,
                    course=identity,
                    attempt_number=number,
                    term=season,
                    academic_year=int(year),
                    status="recorded",
                    grade=past["grade"],
                    grade_points=past.get("gpa"),
                    credits_attempted=past.get("hours"),
                    credits_earned=0,  # credits count once, on the final attempt
                    passed=not failed and not withdrawn,
                    failed=failed,
                    withdrawn=withdrawn,
                    repeated=number > 1,
                    outcome=(
                        AttemptOutcome.WITHDRAWN
                        if withdrawn
                        else AttemptOutcome.FAILED if failed else AttemptOutcome.PASSED
                    ),
                    purpose=_purpose(earlier[: number - 1]),
                    source="sis_paste",
                )
            )
        season, year = course["term"].split()
        hours = course.get("hours")
        attempts.append(
            CourseAttempt(
                student_id=student_id,
                course=identity,
                attempt_number=len(earlier) + 1,
                term=season,
                academic_year=int(year),
                status="recorded",
                grade=course.get("grade"),  # null when the paste had no grade sub-table
                credits_attempted=hours,
                credits_earned=hours,
                passed=True,
                failed=False,
                withdrawn=False,
                repeated=bool(earlier),
                outcome=AttemptOutcome.PASSED,
                purpose=_purpose(earlier),
                source="sis_paste",
            )
        )
    terms = record.get("terms", [])
    latest = max(terms, key=lambda t: term_sort_key(t["term"], t["study_year"]), default=None)
    # A newer term that could not be read: its GPA is unknown, not the older one.
    readable = None if record.get("latest_term_unreadable") else latest
    snapshot = (
        AcademicSnapshot(
            student_id=student_id,
            regulation=regulation,
            program=program,
            gpa=readable["cumulative_gpa"],
            earned_credit_hours=readable["cumulative_hours"],
            registered_credit_hours=None,
            academic_level=readable["level"],
            academic_standing=None,
        )
        if readable
        else None
    )
    registrations = tuple(
        CurrentRegistration(
            student_id=student_id,
            course=CourseIdentity(regulation, program, code),
            term="Current",
            academic_year=int(latest["term"].split()[1]) if latest else 0,
            registration_status=STUDENT_DECLARED,
        )
        for code in record.get("current_courses") or []
    )
    result = StudentStateBuilder().build(
        StudentStateBuildInput(
            student_id=student_id,
            regulation=regulation,
            program=program,
            course_attempts=tuple(attempts),
            current_registrations=registrations,
            academic_snapshot=snapshot,
            history_coverage=AcademicHistoryCoverage(record["history_coverage"]),
            # The SIS paste does not show current registrations; the student can add
            # them by hand, so the list is never COMPLETE.
            registration_coverage=(
                RegistrationCoverage.PARTIAL if registrations else RegistrationCoverage.UNAVAILABLE
            ),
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
