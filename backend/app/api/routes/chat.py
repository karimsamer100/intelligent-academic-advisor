"""``POST /chat``: one grounded advisor turn inside a bounded session."""

from fastapi import APIRouter

from app.api.deps import (
    ChatOrchestrationDependency,
    ChatServiceDependency,
    CurrentStudentIdDependency,
)
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.common import ErrorResponse

router = APIRouter(tags=["chat"])


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Send one message in a chat session",
    responses={
        403: {"model": ErrorResponse, "description": "No backend-bound student identity"},
        404: {"model": ErrorResponse, "description": "Unknown or expired session"},
        409: {"model": ErrorResponse, "description": "Session busy or turn limit reached"},
        422: {"model": ErrorResponse, "description": "Invalid request body"},
    },
)
def chat(
    payload: ChatRequest,
    student_id: CurrentStudentIdDependency,
    service: ChatServiceDependency,
    orchestration: ChatOrchestrationDependency,
) -> ChatResponse:
    result = service.respond(
        student_id=student_id,
        session_id=str(payload.session_id) if payload.session_id else None,
        message=payload.message,
        orchestration=orchestration,
    )
    response = result.response
    return ChatResponse(
        session_id=result.session_id,
        turn_index=result.turn_index,
        turn_status=result.turn_status,
        answer=response.text,
        language=result.language,
        requires_human_review=response.requires_human_review,
        verdicts=list(response.rendered_verdicts),
        grounding_status=response.grounding.status,
    )
