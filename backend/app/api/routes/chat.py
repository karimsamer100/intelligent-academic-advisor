"""``POST /chat``: one grounded advisor turn inside a bounded session."""

from fastapi import APIRouter, Query, Response

from app.api.deps import (
    ChatOrchestrationDependency,
    ChatServiceDependency,
    CurrentStudentIdDependency,
)
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    SessionDetailResponse,
    SessionListResponse,
    SessionSummaryItem,
    SessionTurnItem,
    TurnMetadata,
)
from app.schemas.common import ErrorResponse

router = APIRouter(tags=["chat"])


@router.post(
    "/chat",
    response_model=ChatResponse,
    response_model_exclude_unset=True,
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
        request_id=str(payload.request_id) if payload.request_id else None,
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
        **({"receipt": result.receipt} if result.receipt else {}),
        # Only present on official-document turns (response_model_exclude_unset).
        **(
            {"rag_summary": response.rag_summary.model_dump(exclude_none=True)}
            if response.rag_summary
            else {}
        ),
        **(
            {"composition_fallback_reason": response.composition.fallback_reason}
            if response.composition
            and response.composition.composition_status == "FALLBACK"
            and response.composition.fallback_reason
            else {}
        ),
    )


_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Unknown, expired or foreign session"}}


@router.get("/chat/sessions", response_model=SessionListResponse, summary="List my chat sessions")
def list_sessions(
    student_id: CurrentStudentIdDependency,
    service: ChatServiceDependency,
    limit: int = Query(default=20, ge=1, le=100),
) -> SessionListResponse:
    return SessionListResponse(
        sessions=[
            SessionSummaryItem(
                session_id=s.session_id,
                title=s.title,
                turn_count=s.turn_count,
                created_at=s.created_at,
                updated_at=s.updated_at,
                last_message_preview=s.last_message_preview,
            )
            for s in service.list_sessions(student_id, limit)
        ]
    )


@router.get(
    "/chat/sessions/{session_id}",
    response_model=SessionDetailResponse,
    summary="Full history of one of my chat sessions",
    responses=_NOT_FOUND,
)
def get_session(
    session_id: str,
    student_id: CurrentStudentIdDependency,
    service: ChatServiceDependency,
) -> SessionDetailResponse:
    detail = service.get_session(session_id, student_id)
    return SessionDetailResponse(
        session_id=detail.session_id,
        title=detail.title,
        created_at=detail.created_at,
        updated_at=detail.updated_at,
        turns=[
            SessionTurnItem(
                turn_index=t.turn_index,
                user_message=t.user_message,
                assistant_answer=t.assistant_answer,
                created_at=t.created_at,
                **TurnMetadata.model_validate(t.metadata).model_dump(),
            )
            for t in detail.turns
        ],
    )


@router.delete(
    "/chat/sessions/{session_id}",
    status_code=204,
    summary="Delete one of my chat sessions",
    responses=_NOT_FOUND,
)
def delete_session(
    session_id: str,
    student_id: CurrentStudentIdDependency,
    service: ChatServiceDependency,
) -> Response:
    service.delete_session(session_id, student_id)
    return Response(status_code=204)
