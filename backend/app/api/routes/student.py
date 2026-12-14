"""``GET /student/summary``: deterministic sidebar summary (no LLM call)."""

from typing import Any

from fastapi import APIRouter, Response

from app.api.deps import (
    CurrentStudentIdDependency,
    ExpectedUniversityIdDependency,
    SisImportServiceDependency,
    StudentPlanServiceDependency,
    StudentSummaryServiceDependency,
)
from app.schemas.plan import PlanCheckRequest, PlanCheckResponse, PlanOptionsResponse
from app.schemas.common import ErrorResponse
from app.schemas.student import StudentSummaryResponse
from app.schemas.student_record import (
    CourseHistoryTerm,
    ImportPreview,
    SisPasteRequest,
    StudentProfileExtras,
)

router = APIRouter(tags=["student"])


@router.get(
    "/student/summary",
    response_model=StudentSummaryResponse,
    summary="Deterministic academic summary for the bound student",
    responses={
        403: {"model": ErrorResponse, "description": "No backend-bound student identity"},
        404: {"model": ErrorResponse, "description": "Student not found"},
    },
)
def student_summary(
    student_id: CurrentStudentIdDependency,
    service: StudentSummaryServiceDependency,
) -> Any:
    return service.summarize(student_id)


_RECORD_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid token (demo mode)"},
    403: {"model": ErrorResponse, "description": "Not a student account"},
    413: {"model": ErrorResponse, "description": "Pasted text larger than 100 KB"},
    422: {"model": ErrorResponse, "description": "Not a supported SIS profile page"},
}


@router.post(
    "/student/record/preview",
    response_model=ImportPreview,
    summary="Parse and validate a pasted SIS profile page (nothing is saved)",
    responses=_RECORD_ERRORS,
)
def preview_record(
    body: SisPasteRequest,
    student_id: CurrentStudentIdDependency,
    expected_university_id: ExpectedUniversityIdDependency,
    service: SisImportServiceDependency,
) -> Any:
    return service.preview(body.text, expected_university_id=expected_university_id)


@router.post(
    "/student/record/confirm",
    status_code=204,
    response_class=Response,
    summary="Re-parse the pasted SIS page on the server and store the whitelisted record",
    responses=_RECORD_ERRORS,
)
def confirm_record(
    body: SisPasteRequest,
    student_id: CurrentStudentIdDependency,
    expected_university_id: ExpectedUniversityIdDependency,
    service: SisImportServiceDependency,
) -> Response:
    service.confirm(student_id, body.text, expected_university_id=expected_university_id)
    return Response(status_code=204)


@router.get(
    "/student/profile",
    response_model=StudentProfileExtras,
    summary="Profile fields from the confirmed SIS import",
    responses={404: {"model": ErrorResponse, "description": "No confirmed import"}},
)
def student_profile(
    student_id: CurrentStudentIdDependency,
    service: SisImportServiceDependency,
) -> Any:
    return service.profile(student_id)


@router.get(
    "/student/course-history",
    response_model=list[CourseHistoryTerm],
    summary="Passed courses grouped by term, newest first",
    responses={404: {"model": ErrorResponse, "description": "No confirmed import"}},
)
def student_course_history(
    student_id: CurrentStudentIdDependency,
    service: SisImportServiceDependency,
) -> Any:
    return service.course_history(student_id)


_PLAN_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid token (demo mode)"},
    403: {"model": ErrorResponse, "description": "Not a student account"},
    404: {"model": ErrorResponse, "description": "Student not found"},
    503: {"model": ErrorResponse, "description": "Academic data unavailable"},
}


@router.get(
    "/student/plan/options",
    response_model=PlanOptionsResponse,
    summary="Courses for the next-term plan board, with deterministic eligibility",
    responses=_PLAN_ERRORS,
)
def plan_options(
    student_id: CurrentStudentIdDependency,
    service: StudentPlanServiceDependency,
) -> Any:
    return service.options(student_id)


@router.post(
    "/student/plan/check",
    response_model=PlanCheckResponse,
    summary="Check a set of courses for one main semester (never a registration approval)",
    responses={**_PLAN_ERRORS, 422: {"model": ErrorResponse, "description": "Unknown, repeated or malformed course code"}},
)
def plan_check(
    body: PlanCheckRequest,
    student_id: CurrentStudentIdDependency,
    service: StudentPlanServiceDependency,
) -> Any:
    return service.check(student_id, body.course_codes)
