"""Advisor workspace: assigned students and their review cases only."""

from typing import Any

from fastapi import APIRouter, Response

from app.api.deps import CurrentAdvisorDependency, ReviewCaseServiceDependency
from app.schemas.cases import (
    AdvisorCaseDetail,
    AdvisorNoteRequest,
    AdvisorReplyRequest,
    AdvisorStudentDetail,
    AdvisorStudentItem,
    MarkReviewedRequest,
)
from app.schemas.common import ErrorResponse

router = APIRouter(prefix="/advisor", tags=["advisor"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid token"},
    403: {"model": ErrorResponse, "description": "Not an advisor account"},
    404: {"model": ErrorResponse, "description": "Not found or not assigned to this advisor"},
}


@router.get("/cases", response_model=list[AdvisorCaseDetail], responses=_ERRORS,
            summary="Cases of my assigned students, newest first")
def list_cases(advisor: CurrentAdvisorDependency, service: ReviewCaseServiceDependency) -> Any:
    return service.list_cases(advisor)


@router.get("/cases/{case_id}", response_model=AdvisorCaseDetail, responses=_ERRORS,
            summary="One case (the first open moves it to IN_REVIEW)")
def get_case(case_id: str, advisor: CurrentAdvisorDependency,
             service: ReviewCaseServiceDependency) -> Any:
    return service.open_case(advisor, case_id)


@router.post("/cases/{case_id}/reviewed", response_model=AdvisorCaseDetail, responses=_ERRORS,
             summary="Mark a case reviewed (or reopen it)")
def mark_reviewed(case_id: str, body: MarkReviewedRequest, advisor: CurrentAdvisorDependency,
                  service: ReviewCaseServiceDependency) -> Any:
    return service.set_reviewed(advisor, case_id, body.reviewed)


@router.post("/cases/{case_id}/reply", response_model=AdvisorCaseDetail, responses=_ERRORS,
             summary="Send a reply to the student")
def reply(case_id: str, body: AdvisorReplyRequest, advisor: CurrentAdvisorDependency,
          service: ReviewCaseServiceDependency) -> Any:
    return service.reply(advisor, case_id, body.text)


@router.put("/cases/{case_id}/note", status_code=204, response_class=Response,
            responses=_ERRORS, summary="Save my private note (never shown to the student)")
def put_note(case_id: str, body: AdvisorNoteRequest, advisor: CurrentAdvisorDependency,
             service: ReviewCaseServiceDependency) -> Response:
    service.set_note(advisor, case_id, body.note)
    return Response(status_code=204)


@router.get("/students", response_model=list[AdvisorStudentItem], responses=_ERRORS,
            summary="My assigned students")
def list_students(advisor: CurrentAdvisorDependency, service: ReviewCaseServiceDependency) -> Any:
    return service.list_students(advisor)


@router.get("/students/{student_id}", response_model=AdvisorStudentDetail, responses=_ERRORS,
            summary="One assigned student and their cases")
def get_student(student_id: str, advisor: CurrentAdvisorDependency,
                service: ReviewCaseServiceDependency) -> Any:
    return service.student_detail(advisor, student_id)
