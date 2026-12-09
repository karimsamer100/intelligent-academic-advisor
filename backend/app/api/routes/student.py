"""``GET /student/summary``: deterministic sidebar summary (no LLM call)."""

from typing import Any

from fastapi import APIRouter

from app.api.deps import CurrentStudentIdDependency, StudentSummaryServiceDependency
from app.schemas.common import ErrorResponse
from app.schemas.student import StudentSummaryResponse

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
