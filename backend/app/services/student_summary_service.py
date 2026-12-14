"""Deterministic student sidebar summary (no LLM): student state + degree audit."""

from __future__ import annotations

from typing import Any

from app.core.exceptions import AppError, StudentDataUnavailableError
from app.planning.repositories.student_repository import StudentRepositoryError
from app.tools.context import ToolExecutionContext
from app.tools.degree_audit import DegreeAuditTool

NON_AUTHORITATIVE_NOTICE = (
    "This summary comes from the modeled academic data and is not an official "
    "graduation or degree approval. Please confirm with your academic advisor."
)


class StudentNotFoundError(AppError):
    status_code = 404
    code = "STUDENT_NOT_FOUND"
    message = "Student record not found."


class StudentSummaryService:
    def __init__(self, *, student_repository: Any, audit_tool: DegreeAuditTool) -> None:
        self._students = student_repository
        self._audit = audit_tool

    def summarize(self, student_id: str) -> dict[str, Any]:
        try:
            state = self._students.get_student_state(student_id)
        except StudentRepositoryError:
            # The store failed (database or data file): an outage, not a missing student.
            raise StudentDataUnavailableError() from None
        if state is None:
            raise StudentNotFoundError()

        passed = sorted(c.course_code for c in (state.passed_courses or ()))
        current = sorted(c.course_code for c in state.current_courses)

        audit: dict[str, Any] | None
        try:
            audit = self._audit.execute({}, ToolExecutionContext(student_id=student_id))
        except Exception:  # noqa: BLE001 - audit data may be unavailable
            audit = None

        if audit is None:
            credits = {
                "completed": state.earned_credit_hours,
                "required": None,
                "remaining": None,
            }
            audit_block = {
                "status": "UNAVAILABLE",
                "satisfied_requirements_count": None,
                "total_requirements_count": None,
                "requirement_set_status": "UNAVAILABLE",
            }
            review = True
        else:
            audit_credits = audit.get("credits") or {}
            requirements = audit.get("requirements") or {}
            credits = {
                "completed": audit_credits.get("completed"),
                "required": audit_credits.get("required"),
                "remaining": audit_credits.get("remaining"),
            }
            audit_block = {
                "status": audit.get("status"),
                "satisfied_requirements_count": requirements.get("satisfied_count"),
                "total_requirements_count": requirements.get("total_count"),
                "requirement_set_status": audit.get("requirement_set_status"),
            }
            review = bool(audit.get("requires_human_review", True))

        return {
            "student_id": state.student_id,
            "regulation": state.regulation.value,
            "program": state.program.value,
            "passed_courses_count": len(passed),
            "passed_courses": passed,
            "current_courses": current,
            "credits": credits,
            "degree_audit": audit_block,
            "authoritative": False,
            "requires_human_review": review,
            "notice": NON_AUTHORITATIVE_NOTICE,
        }


__all__ = ["NON_AUTHORITATIVE_NOTICE", "StudentNotFoundError", "StudentSummaryService"]
