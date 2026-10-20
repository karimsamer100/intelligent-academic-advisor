from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.llm.contracts import GenerationRequest, GenerationResponse, ToolCall
from app.llm.errors import ProviderTimeoutError
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.facts import build_advisor_academic_facts
from app.orchestration.orchestrator import AdvisorOrchestrator
from app.orchestration.verdicts import ToolErrorContext, render_advisor_response
from app.services.llm_service import LLMService
from app.tools.context import ToolExecutionContext
from app.tools.errors import (
    ToolAcademicDataIncompleteError,
    ToolCourseNotFoundError,
    ToolExecutionError,
)
from app.tools.interface import AcademicTool
from app.tools.registry import ToolRegistry


class CourseArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    course_code: str = Field(min_length=1)


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1)


class AuditArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EligibilityTool(AcademicTool[CourseArguments]):
    name = "check_course_eligibility"
    description = "Check course eligibility."
    arguments_model = CourseArguments

    def _execute(
        self,
        arguments: CourseArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del trusted_context
        return {
            "course": {"code": arguments.course_code, "name": "Test course"},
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


class UnknownCourseTool(AcademicTool[CourseArguments]):
    name = "check_course_eligibility"
    description = "Check course eligibility."
    arguments_model = CourseArguments

    def _execute(
        self,
        arguments: CourseArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del trusted_context
        raise ToolCourseNotFoundError(self.name, arguments.course_code)


class IncompleteCourseTool(AcademicTool[CourseArguments]):
    name = "get_course_information"
    description = "Get course information."
    arguments_model = CourseArguments

    def _execute(
        self,
        arguments: CourseArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments, trusted_context
        raise ToolAcademicDataIncompleteError(self.name)


class FailingRAGTool(AcademicTool[SearchArguments]):
    name = "search_official_documents"
    description = "Search official documents."
    arguments_model = SearchArguments

    def _execute(
        self,
        arguments: SearchArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments, trusted_context
        raise ToolExecutionError(self.name)


class BenignSearchTool(AcademicTool[SearchArguments]):
    name = "search_official_documents"
    description = "Search official documents."
    arguments_model = SearchArguments

    def __init__(self) -> None:
        self.calls: list[str] = []

    def _execute(
        self,
        arguments: SearchArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del trusted_context
        self.calls.append(arguments.query)
        return {"results": []}


class RecordingAuditTool(AcademicTool[AuditArguments]):
    name = "degree_audit"
    description = "Audit the trusted student."
    arguments_model = AuditArguments

    def _execute(
        self,
        arguments: AuditArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments, trusted_context
        return {
            "status": "INDETERMINATE",
            "requirement_set_status": "INCOMPLETE",
            "authoritative": False,
            "requires_human_review": True,
            "reasons": ["MISSING_REQUIRED_DATA"],
            "credits": {"completed": 84, "required": 144, "remaining": 60},
            "requirements": {
                "satisfied_count": 0,
                "total_count": 1,
                "satisfied_ids": [],
                "remaining_ids": ["REQ-1"],
                "review_ids": ["REQ-1"],
                "details": [],
                "details_truncated": False,
            },
            "mandatory_missing_courses": [],
            "elective_progress": [],
            "warnings": [],
            "citations": [],
        }


class QueueProvider:
    def __init__(self, responses: list[GenerationResponse]) -> None:
        self.responses = list(responses)
        self.requests: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("provider response queue is empty")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def generate_structured(
        self,
        request: GenerationRequest,
        response_model: type[BaseModel],
    ) -> BaseModel:
        raise AssertionError("structured generation is not used by this test")


def _call(name: str, arguments: dict[str, Any], call_id: str = "call-1") -> ToolCall:
    return ToolCall(call_id=call_id, name=name, arguments=arguments)


def _request(message: str = "Can I take CSE221?") -> AdvisorRequest:
    return AdvisorRequest(user_message=message, student_id="student-001")


def _orchestrator(
    provider: QueueProvider,
    *tools: AcademicTool[Any],
) -> AdvisorOrchestrator:
    return AdvisorOrchestrator(LLMService(provider), ToolRegistry(tools))


def _eligibility_result(course_code: str = "CSE221") -> dict[str, Any]:
    return {
        "course": {"code": course_code, "name": "Test course"},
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


def test_unknown_course_is_a_localized_clarification_not_ineligibility() -> None:
    rendered = render_advisor_response(
        build_advisor_academic_facts([]),
        question="هو أنا أقدر أسجل CSE999؟",
        tool_errors=(
            ToolErrorContext(
                tool_name="check_course_eligibility",
                code="COURSE_NOT_FOUND",
                course_code="CSE999",
            ),
        ),
    )

    assert "CSE999" in rendered.text
    assert "not eligible" not in rendered.text.casefold()
    assert "COURSE_NOT_FOUND" not in rendered.text
    assert "\u0645\u0634 \u0644\u0627\u0642\u064a" in rendered.text


def test_english_and_mixed_unknown_course_clarifications_keep_the_code() -> None:
    english = render_advisor_response(
        build_advisor_academic_facts([]),
        question="Can I take CSE999?",
        tool_errors=(
            ToolErrorContext(
                tool_name="check_course_eligibility",
                code="COURSE_NOT_FOUND",
                course_code="CSE999",
            ),
        ),
    )
    mixed = render_advisor_response(
        build_advisor_academic_facts([]),
        question="Can I أسجل CSE999?",
        tool_errors=(
            ToolErrorContext(
                tool_name="check_course_eligibility",
                code="COURSE_NOT_FOUND",
                course_code="CSE999",
            ),
        ),
    )

    assert "I couldn't find CSE999" in english.text
    assert "CSE999" in mixed.text
    assert "couldn't find" in mixed.text.casefold()
    assert any("\u0600" <= character <= "\u06ff" for character in mixed.text)


def test_orchestrated_unknown_course_does_not_leak_internal_error_text() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "CSE999"},
                    )
                ]
            )
        ]
    )
    response = _orchestrator(provider, UnknownCourseTool()).respond(
        _request("هو أنا أقدر أسجل CSE999؟")
    )

    assert "CSE999" in response.text
    assert "COURSE_NOT_FOUND" not in response.text
    assert "The requested course was not found" not in response.text
    assert "not eligible" not in response.text.casefold()
    assert any("\u0600" <= character <= "\u06ff" for character in response.text)


def test_error_renderer_distinguishes_malformed_and_incomplete_data() -> None:
    malformed = render_advisor_response(
        build_advisor_academic_facts([]),
        question="Can I take the course?",
        tool_errors=(
            ToolErrorContext(
                tool_name="check_course_eligibility",
                code="MALFORMED_COURSE_CODE",
            ),
        ),
    )
    incomplete = render_advisor_response(
        build_advisor_academic_facts([]),
        question="What are the facts for CSE221?",
        tool_errors=(
            ToolErrorContext(
                tool_name="get_course_information",
                code="ACADEMIC_DATA_INCOMPLETE",
            ),
        ),
    )

    assert "valid course code" in malformed.text.casefold()
    assert "incomplete" in incomplete.text.casefold()
    assert "not eligible" not in incomplete.text.casefold()


def test_empty_rag_evidence_is_not_rendered_as_policy_absence() -> None:
    facts = build_advisor_academic_facts(
        [
            type(
                "Execution",
                (),
                {
                    "tool_name": "search_official_documents",
                    "call_id": "rag-1",
                    "status": "executed",
                    "result": {"results": []},
                },
            )()
        ]
    )
    rendered = render_advisor_response(
        facts,
        question="What is the registration policy?",
    )

    assert "no official-document evidence" in rendered.text.casefold()
    assert "does not prove" in rendered.text.casefold()
    assert "policy is absent" not in rendered.text.casefold()


def test_partial_success_keeps_planning_verdict_and_localizes_rag_failure() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call("check_course_eligibility", {"course_code": "CSE221"}),
                    _call(
                        "search_official_documents",
                        {"query": "registration"},
                        "rag-1",
                    ),
                ]
            ),
            GenerationResponse(content="The documentary search failed."),
        ]
    )
    response = _orchestrator(provider, EligibilityTool(), FailingRAGTool()).respond(
        _request()
    )

    assert [record.status for record in response.tool_executions] == [
        "executed",
        "failed",
    ]
    assert response.rendered_verdicts[0].academic_decision == "ELIGIBLE"
    assert "eligible to register for CSE221" in response.text
    assert "official-document search" in response.text.casefold()
    assert "does not show that the policy" in response.text.casefold()
    assert "not eligible" not in response.text.casefold()


def test_provider_timeout_after_planning_preserves_arabic_verdict_and_notice() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call("check_course_eligibility", {"course_code": "CSE221"})
                ]
            ),
            ProviderTimeoutError(),
        ]
    )
    response = _orchestrator(provider, EligibilityTool()).respond(
        _request("هل أستطيع التسجيل في CSE221؟")
    )

    assert response.rendered_verdicts[0].course_code == "CSE221"
    assert any("\u0600" <= character <= "\u06ff" for character in response.text)
    assert "The advisor service timed out" not in response.text
    assert "CSE221" in response.text


def test_all_tool_failures_are_localized_without_an_academic_decision() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[_call("get_course_information", {"course_code": "CSE221"})]
            )
        ]
    )
    response = _orchestrator(provider, IncompleteCourseTool()).respond(
        _request("ممكن أعرف معلومات CSE221؟")
    )

    assert response.rendered_verdicts == []
    assert any("\u0600" <= character <= "\u06ff" for character in response.text)
    assert "not eligible" not in response.text.casefold()
    assert "ACADEMIC_DATA_INCOMPLETE" not in response.text


def test_benign_query_text_containing_trusted_field_name_is_not_rejected() -> None:
    search = BenignSearchTool()
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "search_official_documents",
                        {"query": "Explain the term student_id in the policy."},
                    )
                ]
            ),
            GenerationResponse(content="I found no matching documentary evidence."),
        ]
    )

    response = _orchestrator(provider, search).respond(
        _request("What does student_id mean in the official document?")
    )

    assert search.calls == ["Explain the term student_id in the policy."]
    assert response.tool_executions[0].status == "executed"
    assert "student_id" not in response.text


def test_malformed_course_code_uses_bounded_b6_repair_and_localized_fallback() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    _call(
                        "check_course_eligibility",
                        {"course_code": "not-a-course"},
                    )
                ]
            ),
            GenerationResponse(content="I could not repair that course request."),
        ]
    )

    response = _orchestrator(provider, EligibilityTool()).respond(
        _request("Can I take the course with this code?")
    )

    assert len(provider.requests) == 2
    assert [record.status for record in response.tool_executions] == ["rejected"]
    assert "valid course code" in response.text.casefold()
    assert "not-a-course" not in response.text


def test_structured_error_codes_are_not_exposed_for_unknown_categories() -> None:
    rendered = render_advisor_response(
        build_advisor_academic_facts([]),
        question="Can I take CSE221?",
        tool_errors=(
            ToolErrorContext(
                tool_name="degree_audit",
                code="FUTURE_INTERNAL_CODE",
            ),
        ),
    )

    assert "FUTURE_INTERNAL_CODE" not in rendered.text
    assert "degree audit" in rendered.text.casefold()
    assert "no trusted academic result" in rendered.text.casefold()
