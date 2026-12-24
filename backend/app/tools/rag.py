"""Read-only official-document search tool adapter."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import get_settings
from app.rag.metadata.taxonomy import (
    COURSE_SPEC_DOCUMENT_TYPE,
    SUPPORTED_DOCUMENT_TYPES,
    canonical_document_type_filters,
)
from app.rag.topics import topics_in
from app.schemas.rag import RAGRequest, RAGResponse, RAGResult
from app.services.rag_service import RAGService
from app.planning.repositories.student_repository import StudentRepository
from app.tools.context import ToolExecutionContext, resolve_student_state
from app.tools.interface import AcademicTool


REGULATION_DOCUMENT_TYPE = "REGULATION"
# The model often guesses the category: the rule is in the bylaw whichever it picks.
_POLICY_TYPES = {REGULATION_DOCUMENT_TYPE, "PROCEDURE", "TRAINING_HANDBOOK", "COURSE_HANDBOOK"}
_RESULTS_PER_TOPIC = 4


class SearchOfficialDocumentsArguments(BaseModel):
    """LLM-controlled search text and non-trusted narrowing filters."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1)
    document_types: list[str] | None = Field(
        default=None,
        description=(
            "Optional canonical document categories. Supported values: "
            + ", ".join(sorted(SUPPORTED_DOCUMENT_TYPES))
            + ". Omit when no category is known."
        ),
    )

    @field_validator("document_types")
    @classmethod
    def _reject_blank_document_types(
        cls, value: list[str] | None
    ) -> list[str] | None:
        if value is None:
            return None
        if any(not item.strip() for item in value):
            raise ValueError("document_types must not contain blank values")
        return canonical_document_type_filters(value)


class SearchOfficialDocumentsTool(AcademicTool[SearchOfficialDocumentsArguments]):
    name = "search_official_documents"
    description = (
        "Search official academic documents for policy wording, procedures, "
        "and document evidence: fees, attendance and absence, withdrawal, "
        "transfer between programs, honours, dismissal, incomplete grades, "
        "grade points, graduation project and training rules. Do not use this for structured course facts, "
        "prerequisites, eligibility, or degree calculations. "
        "document_types is optional; use only canonical values from the input "
        "schema or omit it when uncertain."
    )
    arguments_model = SearchOfficialDocumentsArguments

    def __init__(
        self,
        student_repository: StudentRepository,
        rag_service: RAGService,
    ) -> None:
        self._student_repository = student_repository
        self._rag_service = rag_service

    def _execute(
        self,
        arguments: SearchOfficialDocumentsArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        student_id = None
        regulation = None
        program = None
        if trusted_context.student_id is not None:
            student = resolve_student_state(
                trusted_context,
                self._student_repository,
                self.name,
            )
            student_id = student.student_id
            regulation = student.regulation.year
            program = str(student.program)

        # Policy/procedure questions never receive per-course specification sheets
        # unless the model explicitly asked for a category (e.g. MODULE_SPEC).
        exclude = (
            None
            if arguments.document_types
            else [COURSE_SPEC_DOCUMENT_TYPE]
        )
        request = RAGRequest(
            query=arguments.query,
            student_id=student_id,
            regulation=regulation,
            program=program,
            document_types=arguments.document_types,
            exclude_document_types=exclude,
            top_k=get_settings().rag_candidate_top_k,
        )
        response = self._rag_service.search(request)
        if arguments.document_types is None or _POLICY_TYPES & set(arguments.document_types):
            response = self._with_official_wording(request, response)
        return response.model_dump(mode="json")

    def _with_official_wording(self, request: RAGRequest, response: RAGResponse) -> RAGResponse:
        """Search known topics again in the words of the bylaw, and put those first."""

        found: list[RAGResult] = []
        for topic in topics_in(request.query):
            again = request.model_copy(
                update={
                    "query": topic.official_wording,
                    "document_types": [REGULATION_DOCUMENT_TYPE],
                    "exclude_document_types": None,
                }
            )
            found += self._rag_service.search(again).results[:_RESULTS_PER_TOPIC]
        if not found:
            return response
        unique = {result.chunk_id: result for result in [*found, *response.results]}
        return RAGResponse(results=list(unique.values())[: request.top_k])


__all__ = [
    "SearchOfficialDocumentsArguments",
    "SearchOfficialDocumentsTool",
]
