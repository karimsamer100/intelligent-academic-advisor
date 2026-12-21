"""Student side of advisor review cases (``/cases``)."""

from typing import Any

from fastapi import APIRouter

from app.api.deps import CurrentStudentIdDependency, ReviewCaseServiceDependency
from app.schemas.cases import CreateReviewCaseRequest, ReviewCase
from app.schemas.common import ErrorResponse

router = APIRouter(tags=["cases"])


@router.post(
    "/cases",
    response_model=ReviewCase,
    status_code=201,
    summary="Flag one stored answer of my own session for advisor review",
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token (demo mode)"},
        403: {"model": ErrorResponse, "description": "Not a student account"},
        404: {"model": ErrorResponse, "description": "Not my session or turn"},
        409: {"model": ErrorResponse, "description": "This answer was already sent, or no advisor is assigned yet (NO_ADVISOR_ASSIGNED)"},
    },
)
def create_case(
    body: CreateReviewCaseRequest,
    student_id: CurrentStudentIdDependency,
    service: ReviewCaseServiceDependency,
) -> Any:
    return service.create(
        student_id,
        session_id=body.session_id,
        turn_index=body.turn_index,
        student_note=body.student_note,
    )


@router.get(
    "/cases/mine",
    response_model=list[ReviewCase],
    summary="My review cases, newest first (never the advisor's private note)",
)
def my_cases(student_id: CurrentStudentIdDependency, service: ReviewCaseServiceDependency) -> Any:
    return service.list_mine(student_id)
