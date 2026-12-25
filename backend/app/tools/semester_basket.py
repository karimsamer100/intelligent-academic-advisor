"""Read-only validation of an explicit basket of courses for one semester."""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.planning.domain.course import Course, CourseIdentity, Program, Regulation
from app.planning.domain.semester import (
    ProposedCourse,
    ProposedSemester,
    SemesterValidationRequest,
    TermType,
)
from app.planning.repositories.adapters.academic_data_source import (
    AcademicEligibilityDataSource,
)
from app.planning.repositories.adapters.semester_load_policy_adapter import (
    SemesterLoadPolicyResolution,
)
from app.planning.repositories.student_repository import StudentRepository
from app.services.planning_service import PlanningService
from app.tools.context import ToolExecutionContext, resolve_student_state
from app.tools.course_codes import normalize_course_code
from app.tools.errors import (
    ToolAcademicDataIncompleteError,
    ToolArgumentValidationError,
    ToolCourseNotFoundError,
    ToolMalformedCourseCodeError,
)
from app.tools.interface import AcademicTool
from app.tools.projections import project_semester_basket
from app.tools.registered_hours import with_registered_hours

MAX_BASKET_COURSES = 8


class SemesterLoadPolicySource(Protocol):
    def resolve(
        self,
        *,
        regulation: Regulation,
        program: Program,
        term_type: TermType = TermType.MAIN,
    ) -> SemesterLoadPolicyResolution: ...


class CheckSemesterBasketArguments(BaseModel):
    """Only the proposed course codes are controlled by the LLM."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    course_codes: list[str] = Field(min_length=1, max_length=MAX_BASKET_COURSES)

    @field_validator("course_codes")
    @classmethod
    def _non_empty_unique(cls, values: list[str]) -> list[str]:
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("course codes must be non-empty strings")
        keys = [_formatting_key(value) for value in values]
        if len(set(keys)) != len(keys):
            raise ValueError("course codes must be unique")
        return values


class CheckSemesterBasketTool(AcademicTool[CheckSemesterBasketArguments]):
    name = "check_semester_basket"
    description = (
        "Check whether the trusted student may take a set of courses (up to 8 "
        "course codes) together in one main semester. Returns each course's "
        "eligibility, the "
        "credit-load check, authority, and human-review flags. Use it only when "
        "the student names several courses to take together; use "
        "check_course_eligibility for a single course. It does not check course "
        "offering or timetable availability."
    )
    arguments_model = CheckSemesterBasketArguments

    def __init__(
        self,
        *,
        student_repository: StudentRepository,
        academic_data: AcademicEligibilityDataSource,
        planning_service: PlanningService,
        load_policy: SemesterLoadPolicySource,
    ) -> None:
        self._student_repository = student_repository
        self._academic_data = academic_data
        self._planning_service = planning_service
        self._load_policy = load_policy

    def _execute(
        self,
        arguments: CheckSemesterBasketArguments,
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

        identities: list[CourseIdentity] = []
        for raw_code in arguments.course_codes:
            try:
                course_code = normalize_course_code(
                    raw_code, available_codes=available_codes
                )
                identities.append(
                    CourseIdentity(
                        regulation=student.regulation,
                        program=student.program,
                        course_code=course_code,
                    )
                )
            except (TypeError, ValueError):
                raise ToolMalformedCourseCodeError(self.name) from None
        if len(set(identities)) != len(identities):
            raise ToolArgumentValidationError(self.name)

        missing = [
            i.course_code for i in identities if self._academic_data.get_course(i).value is None
        ]
        if missing:
            raise ToolCourseNotFoundError(self.name, *missing)

        courses: list[Course] = []
        rule_sets = []
        for identity in identities:
            course = self._academic_data.get_course(identity).value
            if course is None:
                raise ToolCourseNotFoundError(self.name, identity.course_code)
            if course.identity != identity:
                raise ToolAcademicDataIncompleteError(self.name)
            courses.append(course)
            # A missing rule set is left to the validator, which evaluates the
            # course against an UNAVAILABLE rule set and fails closed.
            rule_set = self._academic_data.get_eligibility_rules(identity).value
            if rule_set is not None and rule_set.target_course == identity:
                rule_sets.append(rule_set)

        resolution = self._load_policy.resolve(
            regulation=student.regulation,
            program=student.program,
            term_type=TermType.MAIN,
        )
        request = SemesterValidationRequest(
            student=with_registered_hours(student, available_courses),
            semester=ProposedSemester(
                term_type=TermType.MAIN,
                courses=tuple(
                    ProposedCourse(
                        course,
                        credit_hours_known=course.credit_hours is not None,
                    )
                    for course in courses
                ),
            ),
            rule_sets=tuple(rule_sets),
            load_policy=resolution.policy,
        )
        result = self._planning_service.validate_semester(request)
        return project_semester_basket(
            result,
            courses=courses,
            load_policy_status=resolution.status.value,
            load_policy_reasons=resolution.reason_codes,
            load_policy_citations=resolution.citations,
            limit_combination=resolution.limit_combination,
        )


def _formatting_key(value: str) -> str:
    return "".join(value.split()).replace("-", "").casefold()


__all__ = [
    "CheckSemesterBasketArguments",
    "CheckSemesterBasketTool",
    "MAX_BASKET_COURSES",
    "SemesterLoadPolicySource",
]
