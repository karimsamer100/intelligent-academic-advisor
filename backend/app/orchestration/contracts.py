"""Provider-neutral contracts for one grounded advisor turn."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.llm.contracts import LLMMessage
from app.orchestration.facts import AdvisorAcademicFacts, AdvisorGroundingAssessment
from app.orchestration.verdicts import (
    AcceptedSupplementaryExplanation,
    RenderedVerdict,
)


class _AdvisorModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class AdvisorHistoryTurn(_AdvisorModel):
    """One earlier turn supplied by the backend for reference resolution only.

    ``user_message`` is the earlier (untrusted) student text.
    ``assistant_note`` is a backend-written note naming the tools that ran and
    their course codes.  It never contains earlier verdicts, tool results, or
    model prose, so nothing from history can become a trusted fact.
    """

    user_message: str = Field(min_length=1)
    assistant_note: str = Field(min_length=1)


class AdvisorRequest(_AdvisorModel):
    """Trusted input for one advisor request.

    ``student_id`` is always backend-bound.  ``history`` is optional; when it
    is empty the request is identical to the original single-turn flow.
    """

    user_message: str = Field(min_length=1)
    student_id: str = Field(min_length=1)
    history: list[AdvisorHistoryTurn] = Field(default_factory=list)


class AdvisorToolExecution(_AdvisorModel):
    """One ordered tool-call outcome from an advisor turn."""

    call_id: str = Field(min_length=1)
    tool_name: str = Field(min_length=1)
    arguments: dict[str, Any]
    status: Literal["executed", "failed", "rejected"]
    round_index: int = Field(ge=1)
    result: dict[str, Any] | None = None


class CompositionMetadata(_AdvisorModel):
    """Record of one F3 structured-composition attempt (metadata only).

    ``served`` says which text the student actually received.  In
    ``composed_shadow`` mode ``composed_text`` is recorded but never served.
    """

    response_mode: Literal["template", "composed_shadow", "composed"]
    applicable: bool
    composition_status: Literal["COMPOSED", "FALLBACK"] | None = None
    fallback_reason: str | None = None
    served: Literal["template", "composed"] = "template"
    composition_register: str | None = None
    composed_text: str | None = None
    plan: dict[str, Any] | None = None


class RagSummaryMetadata(_AdvisorModel):
    """Record of one official-document summary attempt (reported, not persisted)."""

    mode: Literal["off", "shadow", "on"]
    status: Literal["SERVED", "SHADOW_VALID", "FALLBACK"] | None = None
    fallback_reason: str | None = None
    summary_text: str | None = None


class AdvisorResponse(_AdvisorModel):
    """The stateless result of one bounded advisor turn.

    ``tool_name`` and ``tool_result`` remain for single-tool consumers.  They
    are populated only when the outcome can be represented without hiding
    multiple execution records; callers handling multi-tool turns should use
    ``tool_executions`` and ``transcript``.
    """

    text: str = Field(min_length=1)
    tool_name: str | None = Field(default=None, min_length=1)
    tool_result: dict[str, Any] | None = None
    requires_human_review: bool = False
    tool_executions: list[AdvisorToolExecution] = Field(default_factory=list)
    transcript: list[LLMMessage] = Field(default_factory=list)
    academic_facts: AdvisorAcademicFacts = Field(default_factory=AdvisorAcademicFacts)
    rendered_verdicts: list[RenderedVerdict] = Field(default_factory=list)
    supplementary_explanation: AcceptedSupplementaryExplanation | None = None
    grounding: AdvisorGroundingAssessment = Field(
        default_factory=AdvisorGroundingAssessment
    )
    # True when the turn ended because the LLM provider (or the orchestrator
    # itself) failed.  Callers that keep conversation history must not store
    # such a turn.
    provider_failure: bool = False
    # None unless ADVISOR_RESPONSE_MODE is composed_shadow / composed.
    composition: CompositionMetadata | None = None
    rag_summary: RagSummaryMetadata | None = None


__all__ = [
    "AdvisorAcademicFacts",
    "AdvisorGroundingAssessment",
    "AdvisorHistoryTurn",
    "AdvisorRequest",
    "AdvisorResponse",
    "AdvisorToolExecution",
    "CompositionMetadata",
    "AcceptedSupplementaryExplanation",
    "RenderedVerdict",
]
