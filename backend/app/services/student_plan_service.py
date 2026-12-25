"""Deterministic next-term plan board for the bound student (no LLM).

``options`` runs the eligibility tool over every course of the student's
program; ``check`` runs the explicit-basket validator. Both reuse the same
tools the advisor chat uses, so the board and the chat never disagree.
Nothing here is authoritative: offering, timetable and (often) the load policy
are not modeled, and the academic data is still a development dataset.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.exceptions import AppError, StudentDataUnavailableError
from app.planning.domain.expressions import (
    AndExpression,
    CourseCompletedExpression,
    CoursePassedExpression,
)
from app.planning.repositories.student_repository import StudentRepositoryError
from app.sis_import.errors import PlanCoursesInvalidError
from app.services.student_summary_service import StudentNotFoundError
from app.tools.context import ToolExecutionContext
from app.tools.eligibility import CheckCourseEligibilityTool
from app.tools.errors import ToolArgumentValidationError, ToolCourseNotFoundError, ToolError
from app.tools.semester_basket import MAX_BASKET_COURSES, CheckSemesterBasketTool

logger = logging.getLogger(__name__)

PLAN_NOTICE = (
    "These results come from the modeled academic data. They are not a "
    "registration approval: course offering, timetable and some load rules are "
    "not checked. Please confirm your plan with your academic advisor."
)

# Courses the student already has, so the board never offers them.
_HIDDEN_STATUSES = {"ALREADY_COMPLETED", "CURRENTLY_REGISTERED"}


class PlanDataUnavailableError(AppError):
    status_code = 503
    code = "PLAN_DATA_UNAVAILABLE"
    message = "The academic data needed to check this plan is not available right now."


class StudentPlanService:
    def __init__(
        self,
        *,
        student_repository: Any,
        academic_data: Any,
        eligibility_tool: CheckCourseEligibilityTool,
        basket_tool: CheckSemesterBasketTool | None,
    ) -> None:
        self._students = student_repository
        self._academic_data = academic_data
        self._eligibility = eligibility_tool
        self._basket = basket_tool

    def _state(self, student_id: str) -> Any:
        try:
            state = self._students.get_student_state(student_id)
        except StudentRepositoryError:
            raise StudentDataUnavailableError() from None
        if state is None:
            raise StudentNotFoundError()
        return state

    def options(self, student_id: str) -> dict[str, Any]:
        state = self._state(student_id)
        context = ToolExecutionContext(student_id=student_id)
        courses = self._academic_data.list_courses(
            regulation=state.regulation, program=state.program
        )
        # A passed course can still come back as "needs review" when its rule is
        # blocked in the data, so the student's own record is the filter too.
        have = {c.course_code for c in (state.passed_courses or ())} | {
            c.course_code for c in (state.current_courses or ())
        }
        opens = self._opens(courses, have)
        # One record read for the whole page, not one per course.
        eligibility = self._eligibility.for_student(state)
        items: list[dict[str, Any]] = []
        for course in courses:
            code = course.identity.course_code
            if code in have:
                continue
            try:
                result = eligibility.execute({"course_code": code}, context)
            except ToolError as exc:
                # One course with broken data must not hide the rest: show it as
                # needing review (fail closed), never as eligible.
                logger.warning("plan option unavailable", extra={"course_code": code, "error": type(exc).__name__})
                result = {"status": "HUMAN_REVIEW_REQUIRED", "requires_human_review": True, "missing_requirements": []}
            status = str(result.get("status"))
            if status in _HIDDEN_STATUSES:
                continue
            items.append(
                {
                    "code": code,
                    "name": course.course_name,
                    "credit_hours": course.credit_hours,
                    "status": status,
                    "requires_human_review": bool(result.get("requires_human_review", True)),
                    "missing": _codes(result.get("missing_requirements")),
                    "with_same_term": _same_term_codes(result),
                    "if_passed": _codes(result.get("conditions")),
                    **_hour_condition(result),
                    "reasons": _reasons(result),
                    "opens": opens.get(code, []),
                }
            )
        items.sort(key=lambda i: (_status_rank(i["status"]), i["code"]))
        return {
            "regulation": state.regulation.value,
            "program": state.program.value,
            "max_courses": MAX_BASKET_COURSES,
            "authoritative": False,
            "notice": PLAN_NOTICE,
            "courses": items,
        }

    def _opens(self, courses: Any, have: set[str]) -> dict[str, list[str]]:
        """Courses still ahead that name each course as a direct prerequisite."""

        found: dict[str, list[str]] = {}
        for course in courses:
            target = course.identity.course_code
            if target in have:
                continue
            rules = self._academic_data.get_eligibility_rules(course.identity).value
            if rules is None:
                continue
            for code in sorted({c for rule in rules.rules for c in _required_codes(rule.expression)}):
                if code != target:
                    found.setdefault(code, []).append(target)
        return found

    def check(self, student_id: str, course_codes: list[str]) -> dict[str, Any]:
        self._state(student_id)
        if self._basket is None:
            raise PlanDataUnavailableError()
        try:
            result = self._basket.execute(
                {"course_codes": course_codes}, ToolExecutionContext(student_id=student_id)
            )
        except (ToolArgumentValidationError, ToolCourseNotFoundError):
            raise PlanCoursesInvalidError() from None
        except ToolError:
            raise PlanDataUnavailableError() from None
        return {
            "status": result["status"],
            "authoritative": False,
            "requires_human_review": bool(result.get("requires_human_review", True)),
            "load": result["load"],
            "courses": [
                {
                    "code": c["course_code"],
                    "name": c.get("course_name"),
                    "credit_hours": c.get("credit_hours"),
                    "status": c["status"],
                    "requires_human_review": bool(c.get("requires_human_review", True)),
                    "missing": _codes(c.get("missing_requirements")),
                    "with_same_term": _same_term_codes(c),
                    "if_passed": _codes(c.get("conditions")),
                    **_hour_condition(c),
                    "reasons": _reasons(c),
                }
                for c in result.get("courses") or []
            ],
            "reasons": list(result.get("reasons") or []),
            "notice": PLAN_NOTICE,
        }


# Data-status notes that are true for every course; the page notice already says so.
_GENERAL_REASONS = {"UNAPPROVED_RULE", "UNVERIFIED_RULE"}


def _required_codes(expression: Any) -> set[str]:
    """Courses that must be passed; an either/or prerequisite names none of them."""

    if isinstance(expression, AndExpression):
        return {c for part in expression.children for c in _required_codes(part)}
    if isinstance(expression, (CoursePassedExpression, CourseCompletedExpression)):
        return {expression.course.course_code}
    return set()


def _codes(items: Any) -> list[str]:
    found = [i["course_code"] for i in items or [] if isinstance(i, dict) and i.get("course_code")]
    return list(dict.fromkeys(found))


def _hour_condition(result: dict[str, Any]) -> dict[str, int | float | None]:
    """The passed hours a course needs and the student has; null when it is met."""

    for item in (*(result.get("missing_requirements") or []), *(result.get("conditions") or [])):
        if item.get("minimum_hours"):
            return {"needs_hours": _number(item["minimum_hours"]), "has_hours": _number(item.get("earned_hours"))}
    return {"needs_hours": None, "has_hours": None}


def _number(value: str | None) -> int | float | None:
    if value is None:
        return None
    number = float(value)
    return int(number) if number.is_integer() else number


def _same_term_codes(result: dict[str, Any]) -> list[str]:
    """Missing courses that may also be taken in the same term as this one."""

    return _codes(
        m for m in result.get("missing_requirements") or [] if m.get("type") == "COURSE_CONCURRENT"
    )


def _reasons(result: dict[str, Any]) -> list[str]:
    return [r for r in result.get("reasons") or [] if r not in _GENERAL_REASONS]


def _status_rank(status: str) -> int:
    order = ("ELIGIBLE", "CONDITIONAL", "HUMAN_REVIEW_REQUIRED", "BLOCKED_BY_UNVERIFIED_RULE", "NOT_ELIGIBLE", "UNSUPPORTED")
    return order.index(status) if status in order else len(order)


__all__ = [
    "PLAN_NOTICE",
    "PlanCoursesInvalidError",
    "PlanDataUnavailableError",
    "StudentPlanService",
]
