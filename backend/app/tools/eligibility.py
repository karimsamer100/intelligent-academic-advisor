"""Read-only course-eligibility tool adapter."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.planning.domain.context import (
    EligibilityContext,
    EvaluationHorizon,
    ProposedTermContext,
)
from app.planning.domain.course import CourseIdentity
from app.planning.domain.eligibility import (
    EligibilityRequest,
    RuleSetStatus,
)
from app.planning.domain.student import StudentState
from app.planning.domain.student_history import STUDENT_DECLARED
from app.planning.repositories.adapters.academic_data_source import (
    AcademicEligibilityDataSource,
)
from app.planning.repositories.student_repository import StudentRepository
from app.services.planning_service import PlanningService
from app.tools.context import ToolExecutionContext, resolve_student_state
from app.tools.course_codes import normalize_course_code
from app.tools.errors import (
    ToolAcademicDataIncompleteError,
    ToolCourseNotFoundError,
    ToolMalformedCourseCodeError,
)
from app.tools.interface import AcademicTool
from app.tools.projections import project_eligibility
from app.tools.registered_hours import with_registered_hours


class CheckCourseEligibilityArguments(BaseModel):
    """Only the course code is controlled by the LLM."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    course_code: str = Field(min_length=1)


class CheckCourseEligibilityTool(AcademicTool[CheckCourseEligibilityArguments]):
    name = "check_course_eligibility"
    description = (
        "Check whether the trusted student may take one course. Use this for "
        "student-specific registration eligibility, not standalone course facts. "
        "The result is self-contained (decision, reasons, authority and "
        "human-review flag); do not pair it with get_course_information unless "
        "the student separately asks for static course facts."
    )
    arguments_model = CheckCourseEligibilityArguments

    def __init__(
        self,
        *,
        student_repository: StudentRepository,
        academic_data: AcademicEligibilityDataSource,
        planning_service: PlanningService,
    ) -> None:
        self._student_repository = student_repository
        self._academic_data = academic_data
        self._planning_service = planning_service

    def for_student(self, student: StudentState) -> CheckCourseEligibilityTool:
        """The same check over one already-loaded record, for many courses in a row."""

        return CheckCourseEligibilityTool(
            student_repository=_LoadedStudent(student),
            academic_data=self._academic_data,
            planning_service=self._planning_service,
        )

    def _execute(
        self,
        arguments: CheckCourseEligibilityArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        student = resolve_student_state(
            trusted_context,
            self._student_repository,
            self.name,
        )

        available_courses = self._academic_data.list_courses(
            regulation=student.regulation,
            program=student.program,
        )
        available_codes = tuple(
            course.identity.course_code for course in available_courses
        )

        try:
            course_code = normalize_course_code(
                arguments.course_code,
                available_codes=available_codes,
            )
            identity = CourseIdentity(
                regulation=student.regulation,
                program=student.program,
                course_code=course_code,
            )
        except (TypeError, ValueError):
            raise ToolMalformedCourseCodeError(self.name) from None

        course_lookup = self._academic_data.get_course(identity)
        course = course_lookup.value
        if course is None:
            raise ToolCourseNotFoundError(self.name, course_code)
        if course.identity != identity:
            raise ToolAcademicDataIncompleteError(self.name)

        rule_lookup = self._academic_data.get_eligibility_rules(identity)
        rule_set = rule_lookup.value
        if (
            rule_set is None
            or rule_set.status is RuleSetStatus.UNAVAILABLE
            or rule_set.target_course != identity
        ):
            raise ToolAcademicDataIncompleteError(self.name)

        # A student who told us this term's courses is asking about the next term, so a
        # prerequisite they are taking now gives "allowed if you pass it", not "no".
        declared = any(
            r.registration_status == STUDENT_DECLARED for r in student.current_registrations
        )
        request = EligibilityRequest(
            student=with_registered_hours(student, available_courses),
            course=course,
            rule_set=rule_set,
            context=EligibilityContext(
                horizon=EvaluationHorizon.PROJECTED if declared else EvaluationHorizon.CURRENT,
                # The question is about this course alone, so nothing else is proposed
                # for the same term. Saying so gives "take them together or pass it
                # first", the same answer as the plan check, not "data missing".
                proposed_term=ProposedTermContext(
                    target_course=identity, proposed_courses=(identity,)
                ),
            ),
        )

        result = self._planning_service.check_eligibility(request)
        return project_eligibility(
            result,
            course=course,
            coverage_statements=rule_lookup.coverage,
        )


class _LoadedStudent:
    """Repository view of one record that was read a moment ago."""

    def __init__(self, student: StudentState) -> None:
        self._student = student

    def get_student_state(self, student_id: str) -> StudentState | None:
        return self._student if student_id == self._student.student_id else None


__all__ = [
    "CheckCourseEligibilityArguments",
    "CheckCourseEligibilityTool",
]
