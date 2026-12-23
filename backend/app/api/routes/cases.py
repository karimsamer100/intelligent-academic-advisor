"""Student side of advisor review cases (``/cases``)."""

from typing import Any

from fastapi import APIRouter

from app.api.deps import CurrentStudentIdDependency, ReviewCaseServiceDependency
from app.schemas.cases import AskAdvisorRequest, CreateReviewCaseRequest, ReviewCase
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


@router.post(
    "/cases/question",
    response_model=ReviewCase,
    status_code=201,
    summary="Ask my advisor directly, optionally with my saved plan",
    responses={
        409: {"model": ErrorResponse, "description": "NO_ADVISOR_ASSIGNED, OPEN_QUESTION_LIMIT, PLAN_NOT_SAVED, PLAN_CHANGED or REQUEST_ID_REUSED"},
    },
)
def ask_advisor(
    body: AskAdvisorRequest,
    student_id: CurrentStudentIdDependency,
    service: ReviewCaseServiceDependency,
) -> Any:
    return service.ask(
        student_id,
        question=body.question,
        include_plan=body.include_plan,
        plan_course_codes=body.plan_course_codes,
        request_id=str(body.request_id) if body.request_id else None,
    )


@router.get(
    "/cases/mine",
    response_model=list[ReviewCase],
    summary="My review cases, newest first (never the advisor's private note)",
)
def my_cases(student_id: CurrentStudentIdDependency, service: ReviewCaseServiceDependency) -> Any:
    return service.list_mine(student_id)
