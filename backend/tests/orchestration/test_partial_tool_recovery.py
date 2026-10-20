from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.llm.contracts import GenerationRequest, GenerationResponse, ToolCall
from app.llm.errors import ProviderTimeoutError
from app.services.llm_service import LLMService
from app.tools.context import ToolExecutionContext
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

    @field_validator("document_types")
    @classmethod
    def _validate_document_types(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if any(item not in {"REGULATION"} for item in value):
            raise ValueError("unsupported document type")
        return value


class CourseInformationArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    course_code: str = Field(min_length=1)


class RecordingEligibilityTool(AcademicTool[EligibilityArguments]):
    name = "check_course_eligibility"
    description = "Check one course against trusted academic state."
    arguments_model = EligibilityArguments

    def __init__(self) -> None:
        self.calls: list[tuple[EligibilityArguments, ToolExecutionContext]] = []

    def _execute(
        self,
        arguments: EligibilityArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        self.calls.append((arguments, trusted_context))
        return {
            "course": {"code": arguments.course_code},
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


class CompleteAuditTool(RecordingAuditTool):
    def _execute(
        self,
        arguments: AuditArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments
        self.calls.append(trusted_context)
        return {
            "status": "INDETERMINATE",
            "requirement_set_status": "COMPLETE",
            "authoritative": False,
            "requires_human_review": True,
            "reasons": [],
            "credits": {"completed": 84, "remaining": 60},
            "requirements": {
                "satisfied_count": 0,
                "total_count": 0,
                "satisfied_ids": [],
                "remaining_ids": [],
                "review_ids": [],
                "details": [],
                "details_truncated": False,
            },
            "mandatory_missing_courses": [],
            "elective_progress": [],
            "warnings": [],
            "citations": [],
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
                    "text": "The registration policy is in the official regulation.",
                    "source_id": "SRC-REG-2023",
                    "page_start": 42,
                }
            ],
            "citations": [{"source_id": "SRC-REG-2023", "page": 42}],
        }


class RecordingCourseInformationTool(AcademicTool[CourseInformationArguments]):
    name = "get_course_information"
    description = "Return trusted static course information."
    arguments_model = CourseInformationArguments

    def __init__(self) -> None:
        self.calls: list[tuple[CourseInformationArguments, ToolExecutionContext]] = []

    def _execute(
        self,
        arguments: CourseInformationArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        self.calls.append((arguments, trusted_context))
        return {
            "course": {"code": arguments.course_code},
            "status": "AVAILABLE",
            "authoritative": False,
            "requires_human_review": False,
            "prerequisites": [],
            "corequisites": [],
            "citations": [],
        }


class QueueProvider:
    def __init__(self, responses: list[GenerationResponse]) -> None:
        self.responses = list(responses)
        self.requests: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("the fake provider ran out of responses")
        return self.responses.pop(0)

    def generate_structured(
        self,
        request: GenerationRequest,
        response_model: type[BaseModel],
    ) -> BaseModel:
        raise AssertionError("structured generation is not part of orchestration")


def _call(
    name: str,
    arguments: dict[str, Any],
    call_id: str,
) -> ToolCall:
    return ToolCall(call_id=call_id, name=name, arguments=arguments)


def _request(message: str = "Can I take CSE341?") -> AdvisorRequest:
    return AdvisorRequest(user_message=message, student_id="student-001")


def _build() -> tuple[
    ToolRegistry,
    RecordingEligibilityTool,
    RecordingAuditTool,
    RecordingSearchTool,
]:
    eligibility = RecordingEligibilityTool()
    audit = CompleteAuditTool()
    search = RecordingSearchTool()
    return ToolRegistry([eligibility, audit, search]), eligibility, audit, search


def _orchestrator(
    provider: QueueProvider,
    registry: ToolRegistry,
    *,
    limits: AdvisorOrchestrationLimits | None = None,
) -> AdvisorOrchestrator:
    return AdvisorOrchestrator(LLMService(provider), registry, limits=limits)


def test_mixed_validity_batch_executes_valid_call_and_repairs_only_invalid_call() -> (
    None
):
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "CSE341"},
                        "eligibility-1",
                    ),
                    _call(
                        "search_official_documents",
                        {"query": "registration", "document_types": ["NOT_A_TYPE"]},
                        "rag-1",
                    ),
                ]
            ),
            GenerationResponse(
                tool_calls=[
                    _call(
                        "search_official_documents",
                        {"query": "registration", "document_types": ["REGULATION"]},
                        "rag-repair-1",
                    )
                ]
            ),
            GenerationResponse(content="I included the trusted results."),
        ]
    )
    registry, eligibility, _, search = _build()

    response = _orchestrator(provider, registry).respond(_request())

    assert len(provider.requests) == 3
    assert len(eligibility.calls) == 1
    assert len(search.calls) == 1
    assert [record.status for record in response.tool_executions] == [
        "executed",
        "rejected",
        "executed",
    ]
    assert [record.round_index for record in response.tool_executions] == [1, 1, 2]
    assert response.tool_executions[1].result == {
        "error": {
            "code": "INVALID_TOOL_ARGUMENTS",
            "message": "The academic request contained invalid tool arguments.",
        }
    }
    assert response.rendered_verdicts[0].course_code == "CSE341"
    assert "eligible to register for CSE341" in response.text


def test_invalid_repair_is_not_retried_and_does_not_execute_the_invalid_tool() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "search_official_documents",
                        {"query": "registration", "document_types": ["BAD"]},
                        "rag-1",
                    )
                ]
            ),
            GenerationResponse(
                tool_calls=[
                    _call(
                        "search_official_documents",
                        {"query": "registration", "document_types": ["STILL_BAD"]},
                        "rag-repair-1",
                    )
                ]
            ),
        ]
    )
    registry, _, _, search = _build()

    response = _orchestrator(provider, registry).respond(_request())

    assert len(provider.requests) == 2
    assert search.calls == []
    assert [record.status for record in response.tool_executions] == [
        "rejected",
        "rejected",
    ]
    assert "invalid tool arguments" in response.text.lower()


def test_invalid_course_code_is_repaired_before_the_tool_runs() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "not-a-course"},
                        "eligibility-1",
                    )
                ]
            ),
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "CSE341"},
                        "eligibility-repair-1",
                    )
                ]
            ),
            GenerationResponse(content="The corrected request was checked."),
        ]
    )
    registry, eligibility, _, _ = _build()

    response = _orchestrator(provider, registry).respond(_request())

    assert len(provider.requests) == 3
    assert [arguments.course_code for arguments, _ in eligibility.calls] == ["CSE341"]
    assert [record.status for record in response.tool_executions] == [
        "rejected",
        "executed",
    ]


def test_valid_degree_audit_survives_invalid_course_information_arguments() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call("degree_audit", {}, "audit-1"),
                    _call("get_course_information", {"course_code": ""}, "course-1"),
                ]
            ),
            GenerationResponse(content="The audit result remains available."),
        ]
    )
    audit = CompleteAuditTool()
    course_information = RecordingCourseInformationTool()
    registry = ToolRegistry([audit, course_information])

    response = _orchestrator(provider, registry).respond(
        _request("How much progress have I made?")
    )

    assert len(provider.requests) == 2
    assert len(audit.calls) == 1
    assert course_information.calls == []
    assert [record.status for record in response.tool_executions] == [
        "executed",
        "rejected",
    ]
    assert response.requires_human_review is True
    assert "degree" in response.text.lower()


def test_arabic_invalid_call_degrades_to_localized_safe_text() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "search_official_documents",
                        {"query": "التسجيل", "document_types": ["BAD"]},
                        "rag-1",
                    )
                ]
            ),
            GenerationResponse(content="لو عايز تفاصيل اكتر قول لي"),
        ]
    )
    registry, _, _, _ = _build()

    response = _orchestrator(provider, registry).respond(
        _request("ممكن أعرف قواعد التسجيل؟")
    )

    assert any("\u0600" <= character <= "\u06ff" for character in response.text)
    assert "BAD" not in response.text


def test_mixed_language_repair_preserves_the_course_code_and_localized_verdict() -> (
    None
):
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "CSE341"},
                        "eligibility-1",
                    ),
                    _call(
                        "search_official_documents",
                        {"query": "registration", "document_types": ["BAD"]},
                        "rag-1",
                    ),
                ]
            ),
            GenerationResponse(content="I kept the trusted result for you."),
        ]
    )
    registry, _, _, _ = _build()

    response = _orchestrator(provider, registry).respond(
        _request("هل أستطيع take CSE341؟")
    )

    assert "CSE341" in response.text
    assert any("\u0600" <= character <= "\u06ff" for character in response.text)


def test_partial_facts_survive_provider_timeout_during_the_repair_generation() -> None:
    class TimeoutAfterInitialBatchProvider(QueueProvider):
        def generate(self, request: GenerationRequest) -> GenerationResponse:
            self.requests.append(request)
            if len(self.requests) == 1:
                return GenerationResponse(
                    tool_calls=[
                        _call(
                            "check_course_eligibility",
                            {"course_code": "CSE341"},
                            "eligibility-1",
                        ),
                        _call(
                            "search_official_documents",
                            {"query": "registration", "document_types": ["BAD"]},
                            "rag-1",
                        ),
                    ]
                )
            raise ProviderTimeoutError()

    provider = TimeoutAfterInitialBatchProvider([])
    registry, eligibility, _, search = _build()

    response = _orchestrator(provider, registry).respond(_request())

    assert len(eligibility.calls) == 1
    assert search.calls == []
    assert response.rendered_verdicts[0].course_code == "CSE341"
    assert "eligible to register for CSE341" in response.text
    assert "timed out" in response.text.lower()


@pytest.mark.parametrize(
    "malicious_arguments",
    [
        {"student_id": "forged-student"},
        {"regulation": 2018},
        {"program": "FORGED"},
        {"gpa": 4.0},
        {"credits": {"completed": 999}},
        {"history": {"passed_courses": ["CSE341"]}},
        {"scope": {"regulation": 2018, "program": "FORGED"}},
        {"nested": {"trusted_context": {"student_id": "forged-student"}}},
    ],
)
def test_security_context_injection_rejects_the_entire_batch(
    malicious_arguments: dict[str, Any],
) -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "CSE341"},
                        "valid-1",
                    ),
                    _call("degree_audit", malicious_arguments, "malicious-1"),
                ]
            )
        ]
    )
    registry, eligibility, audit, _ = _build()

    response = _orchestrator(provider, registry).respond(_request())

    assert len(provider.requests) == 1
    assert eligibility.calls == []
    assert audit.calls == []
    assert [record.status for record in response.tool_executions] == [
        "rejected",
        "rejected",
    ]
    assert "forged-student" not in response.text
    assert "FORGED" not in response.text


def test_earlier_trusted_facts_survive_a_later_security_rejection() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "CSE341"},
                        "eligibility-1",
                    )
                ]
            ),
            GenerationResponse(
                tool_calls=[
                    _call(
                        "degree_audit",
                        {"context": {"student_id": "forged-student"}},
                        "malicious-2",
                    )
                ]
            ),
        ]
    )
    registry, eligibility, audit, _ = _build()

    response = _orchestrator(provider, registry).respond(_request())

    assert len(eligibility.calls) == 1
    assert audit.calls == []
    assert [record.status for record in response.tool_executions] == [
        "executed",
        "rejected",
    ]
    assert response.rendered_verdicts[0].course_code == "CSE341"
    assert "eligible to register for CSE341" in response.text
    assert "forged-student" not in response.text


def test_security_rejection_does_not_retain_trusted_values_in_response_artifacts() -> (
    None
):
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "degree_audit",
                        {"nested": {"student_id": "forged-student"}},
                        "malicious-1",
                    )
                ]
            )
        ]
    )
    registry, _, _, _ = _build()

    response = _orchestrator(provider, registry).respond(_request())

    persisted_shape = json.dumps(response.model_dump(mode="json"), ensure_ascii=False)
    assert "forged-student" not in persisted_shape


def test_repair_is_not_attempted_after_the_execution_budget_is_exhausted() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "CSE341"},
                        "eligibility-1",
                    ),
                    _call(
                        "search_official_documents",
                        {"query": "registration", "document_types": ["BAD"]},
                        "rag-1",
                    ),
                ]
            )
        ]
    )
    registry, eligibility, _, search = _build()
    orchestrator = _orchestrator(
        provider,
        registry,
        limits=AdvisorOrchestrationLimits(max_tool_rounds=3, max_tool_executions=1),
    )

    response = orchestrator.respond(_request())

    assert len(provider.requests) == 1
    assert len(eligibility.calls) == 1
    assert search.calls == []
    assert "eligible to register for CSE341" in response.text
