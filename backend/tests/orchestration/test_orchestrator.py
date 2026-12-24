from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.llm.contracts import (
    GenerationRequest,
    GenerationResponse,
    MessageRole,
    ToolCall,
)
from app.llm.errors import ProviderTimeoutError, ProviderUnavailableError
from app.services.llm_service import LLMService
from app.tools.context import ToolExecutionContext
from app.tools.errors import ToolDataUnavailableError
from app.tools.interface import AcademicTool
from app.tools.registry import ToolRegistry
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.orchestrator import (
    AdvisorOrchestrationLimits,
    AdvisorOrchestrator,
)


class EligibilityArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    course_code: str = Field(min_length=1)


class AuditArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1)
    document_types: list[str] | None = None


class RecordingEligibilityTool(AcademicTool[EligibilityArguments]):
    name = "check_course_eligibility"
    description = "Check one course against trusted academic state."
    arguments_model = EligibilityArguments

    def __init__(self, payload: dict[str, Any] | None = None) -> None:
        self.calls: list[tuple[EligibilityArguments, ToolExecutionContext]] = []
        self.payload = payload or {
            "course": {"code": "CSE341"},
            "decision": "ELIGIBLE",
            "status": "ELIGIBLE",
            "eligible": True,
            "authoritative": False,
            "requires_human_review": False,
            "rule_set_status": "COMPLETE",
            "reasons": [],
            "warnings": [],
            "missing_requirements": [],
            "conditions": [],
            "citations": [],
        }

    def _execute(
        self,
        arguments: EligibilityArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        self.calls.append((arguments, trusted_context))
        return self.payload


class RecordingAuditTool(AcademicTool[AuditArguments]):
    name = "degree_audit"
    description = "Audit the trusted student's modeled degree requirements."
    arguments_model = AuditArguments

    def __init__(self) -> None:
        self.calls: list[ToolExecutionContext] = []

    def _execute(
        self,
        arguments: AuditArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments
        self.calls.append(trusted_context)
        return {
            "status": "INDETERMINATE",
            "credits": {"completed": 84, "remaining": 60},
            "requires_human_review": True,
        }


class RecordingSearchTool(AcademicTool[SearchArguments]):
    name = "search_official_documents"
    description = "Search official academic documents for evidence."
    arguments_model = SearchArguments

    def __init__(self) -> None:
        self.calls: list[tuple[SearchArguments, ToolExecutionContext]] = []

    def _execute(
        self,
        arguments: SearchArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        self.calls.append((arguments, trusted_context))
        return {
            "results": [
                {
                    "text": "The maximum registered load is defined by the regulation.",
                    "source_id": "SRC-BYLAW-2023",
                    "page_start": 42,
                }
            ],
            "citations": [
                {"source_id": "SRC-BYLAW-2023", "page": 42},
            ],
            "requires_human_review": False,
        }


class UnavailableEligibilityTool(RecordingEligibilityTool):
    def _execute(
        self,
        arguments: EligibilityArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments, trusted_context
        raise ToolDataUnavailableError(self.name)


class UnavailableAuditTool(RecordingAuditTool):
    def _execute(
        self,
        arguments: AuditArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments, trusted_context
        raise ToolDataUnavailableError(self.name)


class QueueProvider:
    def __init__(
        self,
        responses: list[GenerationResponse] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.responses = list(responses or [])
        self.error = error
        self.requests: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("the fake provider ran out of responses")
        return self.responses.pop(0)

    def generate_structured(
        self,
        request: GenerationRequest,
        response_model: type[BaseModel],
    ) -> BaseModel:
        raise AssertionError("structured generation is not part of orchestration")


def _registry(
    eligibility: RecordingEligibilityTool | None = None,
    audit: RecordingAuditTool | None = None,
    search: RecordingSearchTool | None = None,
) -> tuple[
    ToolRegistry, RecordingEligibilityTool, RecordingAuditTool, RecordingSearchTool
]:
    eligibility_tool = eligibility or RecordingEligibilityTool()
    audit_tool = audit or RecordingAuditTool()
    search_tool = search or RecordingSearchTool()
    return (
        ToolRegistry([eligibility_tool, audit_tool, search_tool]),
        eligibility_tool,
        audit_tool,
        search_tool,
    )


def _orchestrator(
    provider: QueueProvider,
    registry: ToolRegistry,
) -> AdvisorOrchestrator:
    return AdvisorOrchestrator(LLMService(provider), registry)


def _request(message: str = "Can I take CSE341?") -> AdvisorRequest:
    return AdvisorRequest(user_message=message, student_id="student-001")


def _tool_call(
    name: str = "check_course_eligibility",
    arguments: dict[str, Any] | None = None,
    call_id: str | None = "call-1",
) -> ToolCall:
    return ToolCall(
        call_id=call_id,
        name=name,
        arguments=(arguments if arguments is not None else {"course_code": "CSE341"}),
    )


def test_no_tool_response_is_returned_directly() -> None:
    provider = QueueProvider(
        [GenerationResponse(content="Hello! I can help with advising.")]
    )
    registry, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request("Hello"))

    assert response.text == "Hello! I can help with advising."
    assert response.supplementary_explanation is not None
    assert response.supplementary_explanation.category == "CONVERSATIONAL"
    assert response.rendered_verdicts == []
    assert response.tool_name is None
    assert response.tool_result is None
    assert response.requires_human_review is False
    assert len(provider.requests) == 1
    system_prompt = provider.requests[0].messages[0].content
    assert "advisor-system-v10" in system_prompt
    assert "non-academic conversational" in system_prompt
    assert "INDETERMINATE" in system_prompt
    assert "requires_human_review=true" in system_prompt
    assert [definition.name for definition in provider.requests[0].tools] == [
        "check_course_eligibility",
        "degree_audit",
        "search_official_documents",
    ]


def test_safe_model_conversation_is_combined_with_the_trusted_verdict() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[_tool_call()]),
            GenerationResponse(
                content=(
                    "The model independently verified the academic decision. "
                    "Let me know if you want more detail."
                )
            ),
        ]
    )
    registry, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert "eligible to register for CSE341" in response.text
    assert "Let me know if you want more detail." in response.text
    assert "independently verified" not in response.text
    assert response.supplementary_explanation is not None


def test_eligibility_flow_executes_once_with_trusted_context_and_preserves_messages() -> (
    None
):
    call = _tool_call()
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[call]),
            GenerationResponse(
                content="The trusted academic result says you may take CSE341."
            ),
        ]
    )
    registry, eligibility, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert "eligible to register for CSE341" in response.text
    assert response.rendered_verdicts[0].kind.value == "ELIGIBLE"
    assert response.tool_name == "check_course_eligibility"
    assert response.tool_result == eligibility.payload
    assert eligibility.calls == [
        (
            EligibilityArguments(course_code="CSE341"),
            ToolExecutionContext(student_id="student-001"),
        )
    ]
    assert len(provider.requests) == 2

    final_messages = provider.requests[1].messages
    assert [message.role for message in final_messages] == [
        MessageRole.SYSTEM,
        MessageRole.USER,
        MessageRole.ASSISTANT,
        MessageRole.TOOL,
    ]
    assert final_messages[2].tool_calls == [call]
    assert final_messages[3].tool_call_id == "call-1"
    assert final_messages[3].tool_name == "check_course_eligibility"
    assert final_messages[3].content == json.dumps(
        eligibility.payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    assert provider.requests[1].tools


def test_orchestrator_exposes_trusted_facts_and_protects_contradictory_text() -> None:
    eligibility = RecordingEligibilityTool(
        payload={
            "course": {"code": "CSE341", "name": "Algorithms"},
            "decision": "ELIGIBLE",
            "status": "ELIGIBLE",
            "eligible": True,
            "authoritative": False,
            "requires_human_review": False,
            "rule_set_status": "COMPLETE",
            "reasons": [],
            "warnings": [],
            "missing_requirements": [],
            "conditions": [],
            "citations": [],
        }
    )
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[_tool_call()]),
            GenerationResponse(content="You are not eligible to take CSE341."),
        ]
    )
    registry, _, _, _ = _registry(eligibility)

    response = _orchestrator(provider, registry).respond(_request())

    assert response.academic_facts.eligibility[0].eligible is True
    assert response.academic_facts.eligibility[0].authoritative is False
    assert response.academic_facts.eligibility[0].requires_human_review is False
    assert response.grounding.status == "SAFE_FALLBACK"
    assert "eligible to register for CSE341" in response.text
    assert "not eligible to register" not in response.text
    assert response.rendered_verdicts[0].academic_decision == "ELIGIBLE"


def test_conditional_planning_result_is_not_rejected_by_model_permissive_wording() -> (
    None
):
    eligibility = RecordingEligibilityTool(
        payload={
            "course": {"code": "CSE341", "name": "Algorithms"},
            "decision": "CONDITIONAL",
            "status": "CONDITIONAL",
            "eligible": None,
            "authoritative": False,
            "requires_human_review": False,
            "rule_set_status": "COMPLETE",
            "reasons": [],
            "warnings": [],
            "missing_requirements": [],
            "conditions": [{"type": "COURSE_PASSED", "course_code": "CSE221"}],
            "citations": [],
        }
    )
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[_tool_call()]),
            GenerationResponse(
                content="You can take CSE341 if the reported condition is met."
            ),
        ]
    )
    registry, *_ = _registry(eligibility)

    response = _orchestrator(provider, registry).respond(_request())

    assert response.rendered_verdicts[0].kind.value == "CONDITIONAL"
    assert "conditional" in response.text.lower()
    assert "eligible to register" not in response.text.lower()
    assert "not eligible to register" not in response.text.lower()


def test_degree_audit_flow_preserves_indeterminate_human_review_result() -> None:
    call = _tool_call("degree_audit", {})
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[call]),
            GenerationResponse(
                content="The degree audit is indeterminate and needs review."
            ),
        ]
    )
    registry, _, audit, _ = _registry()

    response = _orchestrator(provider, registry).respond(
        _request("How much of my degree have I completed?")
    )

    assert "trusted academic result" in response.text.lower()
    assert response.rendered_verdicts == []
    assert response.tool_name == "degree_audit"
    assert response.tool_result == {
        "status": "INDETERMINATE",
        "credits": {"completed": 84, "remaining": 60},
        "requires_human_review": True,
    }
    assert response.requires_human_review is True
    assert audit.calls == [ToolExecutionContext(student_id="student-001")]


def test_official_document_flow_passes_evidence_and_citations_to_final_generation() -> (
    None
):
    call = _tool_call(
        "search_official_documents",
        {"query": "maximum registered credit hours", "document_types": ["REGULATION"]},
    )
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[call]),
            GenerationResponse(content="The official evidence is on page 42."),
        ]
    )
    registry, _, _, search = _registry()

    response = _orchestrator(provider, registry).respond(
        _request("What does Regulation 2023 say about credit hours?")
    )

    assert "what the official documents say" in response.text.lower()
    assert "not a computed eligibility decision" in response.text.lower()
    assert response.tool_result is not None
    assert response.tool_result["citations"] == [
        {"source_id": "SRC-BYLAW-2023", "page": 42}
    ]
    assert search.calls[0][0] == SearchArguments(
        query="maximum registered credit hours",
        document_types=["REGULATION"],
    )
    assert "SRC-BYLAW-2023" in provider.requests[1].messages[3].content
    assert '"page":42' in provider.requests[1].messages[3].content


def test_multiple_initial_tool_calls_execute_in_order_and_preserve_transcript() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _tool_call(call_id="call-1"),
                    _tool_call("degree_audit", {}, call_id="call-2"),
                ]
            ),
            GenerationResponse(
                content="The eligibility and audit results are available."
            ),
        ]
    )
    registry, eligibility, audit, search = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert "eligible to register for CSE341" in response.text
    assert response.rendered_verdicts[0].source_tool == "check_course_eligibility"
    assert response.tool_name is None
    assert response.tool_result is None
    assert [record.tool_name for record in response.tool_executions] == [
        "check_course_eligibility",
        "degree_audit",
    ]
    assert [record.status for record in response.tool_executions] == [
        "executed",
        "executed",
    ]
    assert len(eligibility.calls) == 1
    assert len(audit.calls) == 1
    assert search.calls == []
    assert [message.role for message in provider.requests[1].messages] == [
        MessageRole.SYSTEM,
        MessageRole.USER,
        MessageRole.ASSISTANT,
        MessageRole.TOOL,
        MessageRole.TOOL,
    ]
    assistant_message = provider.requests[1].messages[2]
    assert [call.call_id for call in assistant_message.tool_calls] == [
        "call-1",
        "call-2",
    ]
    assert [message.tool_call_id for message in provider.requests[1].messages[3:]] == [
        "call-1",
        "call-2",
    ]
    assert [message.tool_name for message in provider.requests[1].messages[3:]] == [
        "check_course_eligibility",
        "degree_audit",
    ]
    assert len(response.transcript) == len(provider.requests[1].messages) + 1
    assert provider.requests[1].tools


def test_final_tool_call_is_rejected_and_the_tool_was_still_executed_only_once() -> (
    None
):
    first_call = _tool_call(call_id="call-1")
    repeated_call = _tool_call(call_id="call-2")
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[first_call]),
            GenerationResponse(tool_calls=[repeated_call]),
        ]
    )
    registry, eligibility, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert "repeated" in response.text.lower()
    assert response.tool_name == "check_course_eligibility"
    assert response.tool_result == eligibility.payload
    assert len(eligibility.calls) == 1
    assert len(provider.requests) == 2
    assert [record.status for record in response.tool_executions] == [
        "executed",
        "rejected",
    ]


def test_missing_call_ids_are_generated_and_correlated_per_tool_result() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _tool_call(call_id=None),
                    _tool_call("degree_audit", {}, call_id=None),
                ]
            ),
            GenerationResponse(content="Both trusted results were considered."),
        ]
    )
    registry, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assistant = provider.requests[1].messages[2]
    call_ids = [call.call_id for call in assistant.tool_calls]
    assert all(call_ids)
    assert len(set(call_ids)) == 2
    assert [
        message.tool_call_id for message in provider.requests[1].messages[3:]
    ] == call_ids
    assert [record.call_id for record in response.tool_executions] == call_ids


def test_distinct_tool_calls_can_execute_over_successive_rounds() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[_tool_call()]),
            GenerationResponse(
                tool_calls=[
                    _tool_call(
                        "search_official_documents",
                        {"query": "maximum registered credit hours"},
                        call_id="call-2",
                    )
                ]
            ),
            GenerationResponse(content="The trusted results were combined."),
        ]
    )
    registry, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert [record.tool_name for record in response.tool_executions] == [
        "check_course_eligibility",
        "search_official_documents",
    ]
    assert [record.round_index for record in response.tool_executions] == [1, 2]
    assert len(provider.requests) == 3
    assert provider.requests[1].tools
    assert provider.requests[2].tools


def test_human_review_is_aggregated_across_all_executed_tools() -> None:
    eligibility = RecordingEligibilityTool(
        {"decision": "ELIGIBLE", "requires_human_review": False}
    )
    registry, _, audit, _ = _registry(eligibility)
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _tool_call(call_id="call-1"),
                    _tool_call("degree_audit", {}, call_id="call-2"),
                ]
            ),
            GenerationResponse(content="One result remains subject to review."),
        ]
    )

    response = _orchestrator(provider, registry).respond(_request())

    assert audit.calls
    assert response.requires_human_review is True
    assert len(response.tool_executions) == 2


def test_maximum_tool_rounds_disable_later_execution_without_partial_batch() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[_tool_call()]),
            GenerationResponse(
                tool_calls=[_tool_call("degree_audit", {}, call_id="call-2")]
            ),
        ]
    )
    registry, eligibility, audit, _ = _registry()
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        registry,
        limits=AdvisorOrchestrationLimits(max_tool_rounds=1, max_tool_executions=5),
    )

    response = orchestrator.respond(_request())

    assert len(eligibility.calls) == 1
    assert audit.calls == []
    assert [record.status for record in response.tool_executions] == [
        "executed",
        "rejected",
    ]
    assert "tool round limit" in response.text.lower()
    assert provider.requests[1].tools == []


def test_over_budget_batch_is_rejected_without_partial_execution() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _tool_call(call_id="call-1"),
                    _tool_call("degree_audit", {}, call_id="call-2"),
                ]
            )
        ]
    )
    registry, eligibility, audit, _ = _registry()
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        registry,
        limits=AdvisorOrchestrationLimits(max_tool_rounds=3, max_tool_executions=1),
    )

    response = orchestrator.respond(_request())

    assert eligibility.calls == []
    assert audit.calls == []
    assert [record.status for record in response.tool_executions] == [
        "rejected",
        "rejected",
    ]
    assert "execution limit" in response.text.lower()
    assert len(provider.requests) == 1


def test_over_budget_later_batch_is_rejected_without_partial_execution() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[_tool_call()]),
            GenerationResponse(
                tool_calls=[
                    _tool_call("degree_audit", {}, call_id="call-2"),
                    _tool_call(
                        "search_official_documents",
                        {"query": "registration"},
                        call_id="call-3",
                    ),
                ]
            ),
        ]
    )
    registry, eligibility, audit, search = _registry()
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        registry,
        limits=AdvisorOrchestrationLimits(max_tool_rounds=3, max_tool_executions=2),
    )

    response = orchestrator.respond(_request())

    assert len(eligibility.calls) == 1
    assert audit.calls == []
    assert search.calls == []
    assert [record.status for record in response.tool_executions] == [
        "executed",
        "rejected",
        "rejected",
    ]
    assert "execution limit" in response.text.lower()


def test_failed_tool_does_not_hide_successful_result_from_same_batch() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _tool_call(call_id="call-1"),
                    _tool_call("degree_audit", {}, call_id="call-2"),
                ]
            ),
            GenerationResponse(content="The audit result still requires review."),
        ]
    )
    registry, unavailable, audit, _ = _registry(UnavailableEligibilityTool())

    response = _orchestrator(provider, registry).respond(_request())

    assert unavailable.calls == []
    assert len(audit.calls) == 1
    assert [record.status for record in response.tool_executions] == [
        "failed",
        "executed",
    ]
    assert response.tool_name is None
    assert response.tool_result is None
    assert response.requires_human_review is True


def test_provider_failure_in_later_round_preserves_prior_tool_execution() -> None:
    class LaterFailureProvider(QueueProvider):
        def generate(self, request: GenerationRequest) -> GenerationResponse:
            self.requests.append(request)
            if len(self.requests) == 1:
                return GenerationResponse(tool_calls=[_tool_call()])
            raise ProviderTimeoutError()

    provider = LaterFailureProvider()
    registry, eligibility, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert len(eligibility.calls) == 1
    assert len(response.tool_executions) == 1
    assert response.tool_executions[0].status == "executed"
    assert response.rendered_verdicts[0].academic_decision == "ELIGIBLE"
    assert "eligible to register" in response.text.lower()
    assert "timed out" in response.text.lower()


def test_partial_tool_failure_keeps_successful_rendered_verdicts() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _tool_call(call_id="eligibility-1"),
                    _tool_call("degree_audit", {}, call_id="audit-1"),
                ]
            )
        ]
    )
    registry, _, _, _ = _registry(audit=UnavailableAuditTool())

    response = _orchestrator(provider, registry).respond(_request())

    assert [record.status for record in response.tool_executions] == [
        "executed",
        "failed",
    ]
    assert [verdict.source_tool for verdict in response.rendered_verdicts] == [
        "check_course_eligibility"
    ]
    assert "eligible to register" in response.text.lower()
    assert "degree audit" in response.text.lower()
    assert "not treated as a negative" in response.text.lower()


def test_unknown_tool_returns_safe_failure_without_a_second_generation() -> None:
    provider = QueueProvider(
        [GenerationResponse(tool_calls=[_tool_call("unknown_tool")])]
    )
    registry, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert "academic tool" in response.text.lower()
    assert response.tool_name == "unknown_tool"
    assert response.tool_result == {
        "error": {
            "code": "UNKNOWN_TOOL",
            "message": "The requested tool is an unknown tool or unavailable.",
        }
    }
    assert len(provider.requests) == 1


def test_malformed_arguments_are_rejected_and_cannot_override_trusted_student_id() -> (
    None
):
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _tool_call(
                        arguments={"course_code": "CSE341", "student_id": "forged"}
                    )
                ]
            )
        ]
    )
    registry, eligibility, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert "invalid tool arguments" in response.text.lower()
    assert response.tool_result == {
        "error": {
            "code": "INVALID_TOOL_ARGUMENTS",
            "message": "The academic request contained invalid tool arguments.",
        }
    }
    assert eligibility.calls == []
    assert len(provider.requests) == 1


@pytest.mark.parametrize(
    "provider_error, expected_text",
    [
        (ProviderTimeoutError(), "took too long"),
        (ProviderUnavailableError(), "can't answer right now"),
    ],
)
def test_provider_failures_return_safe_application_responses(
    provider_error: Exception,
    expected_text: str,
) -> None:
    provider = QueueProvider(error=provider_error)
    registry, *_ = _registry()

    response = _orchestrator(provider, registry).respond(_request())

    assert expected_text in response.text.lower()
    assert response.tool_name is None
    assert response.tool_result is None
    assert response.requires_human_review is False
    assert response.rendered_verdicts == []
    assert "try again" in response.text.lower()
    assert len(provider.requests) == 1


def test_tool_data_unavailable_does_not_produce_a_fabricated_success() -> None:
    provider = QueueProvider([GenerationResponse(tool_calls=[_tool_call()])])
    registry, unavailable, *_ = _registry(UnavailableEligibilityTool())

    response = _orchestrator(provider, registry).respond(_request())

    assert "academic data" in response.text.lower()
    assert "unavailable" in response.text.lower()
    assert response.tool_name == unavailable.name
    assert response.tool_result == {
        "error": {
            "code": "TOOL_DATA_UNAVAILABLE",
            "message": "Required academic data is unavailable.",
        }
    }
    assert response.rendered_verdicts == []
    assert "academic data" in response.text.lower()
    assert len(provider.requests) == 1
