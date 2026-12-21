from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_rag_service, require_document_search_access
from app.schemas.common import ErrorResponse
from app.schemas.rag import RAGRequest, RAGResponse
from app.services.rag_service import RAGService

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post(
    "/search",
    response_model=RAGResponse,
    summary="Retrieve relevant document chunks",
    responses={
        401: {"model": ErrorResponse, "description": "Not signed in (AUTH_MODE=demo)"},
        403: {"model": ErrorResponse, "description": "Only advisors may call raw document search"},
        501: {"model": ErrorResponse, "description": "No RAG retriever is configured yet"},
    },
    dependencies=[Depends(require_document_search_access)],
)
def search(payload: RAGRequest, service: Annotated[RAGService, Depends(get_rag_service)]) -> RAGResponse:
    return service.search(payload)
