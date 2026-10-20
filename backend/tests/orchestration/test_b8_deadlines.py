from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.llm.contracts import (
    GenerationRequest,
    GenerationResponse,
    ThinkingPolicy,
    ToolCall,
)
from app.llm.errors import ProviderTimeoutError
from app.services.llm_service import LLMService
from app.tools.context import ToolExecutionContext
from app.tools.interface import AcademicTool
from app.tools.registry import ToolRegistry
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.orchestrator import (
    AdvisorGenerationPhase,
    AdvisorOrchestrationLimits,
    AdvisorOrchestrator,
)


class EligibilityArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    course_code: str = Field(min_length=1)


class AuditArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecordingAuditTool(AcademicTool[AuditArguments]):
    name = "degree_audit"
    description = "Audit trusted degree requirements."
    arguments_model = AuditArguments

    def __init__(self) -> None:
        self.calls = 0

    def _execute(
        self,
        arguments: AuditArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments, trusted_context
        self.calls += 1
        return {
            "status": "INDETERMINATE",
            "requirement_set_status": "COMPLETE",
            "authoritative": False,
            "credits": {"completed": 84, "remaining": 60},
            "requirements": {
                "satisfied_count": 4,
                "total_count": 8,
                "details": [],
            },
            "reasons": [],
            "mandatory_missing_courses": [],
            "elective_progress": [],
            "warnings": [],
            "citations": [],
            "requires_human_review": True,
        }


class RecordingEligibilityTool(AcademicTool[EligibilityArguments]):
    name = "check_course_eligibility"
    description = "Check one course against trusted academic state."
    arguments_model = EligibilityArguments

    def __init__(self) -> None:
        self.calls: list[ToolExecutionContext] = []

    def _execute(
        self,
        arguments: EligibilityArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments
        self.calls.append(trusted_context)
        return {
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


class QueueProvider:
    def __init__(self, responses: list[GenerationResponse | Exception]) -> None:
        self.responses = list(responses)
        self.requests: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("provider ran out of scripted responses")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def generate_structured(
        self, request: GenerationRequest, response_model: Any
    ) -> Any:
        raise AssertionError("structured generation is not used by this suite")


class SequenceClock:
    def __init__(self, values: list[float]) -> None:
        self.values = list(values)
        self.calls = 0

    def __call__(self) -> float:
        self.calls += 1
        if not self.values:
            return 0.0
        return self.values.pop(0)


def _call(call_id: str = "call-1") -> ToolCall:
    return ToolCall(
        call_id=call_id,
        name="check_course_eligibility",
        arguments={"course_code": "CSE341"},
    )


def _orchestrator(
    provider: QueueProvider,
    *,
    clock: Callable[[], float] | None = None,
    limits: AdvisorOrchestrationLimits | None = None,
    tool: RecordingEligibilityTool | None = None,
) -> tuple[AdvisorOrchestrator, RecordingEligibilityTool]:
    eligibility = tool or RecordingEligibilityTool()
    return (
        AdvisorOrchestrator(
            LLMService(provider),
            ToolRegistry([eligibility]),
            limits=limits,
            clock=clock,
        ),
        eligibility,
    )


def _request(message: str = "Can I take CSE341?") -> AdvisorRequest:
    return AdvisorRequest(user_message=message, student_id="student-001")


def test_deadline_before_first_generation_is_localized_and_starts_no_generation() -> (
    None
):
    provider = QueueProvider([GenerationResponse(content="unsafe academic answer")])
    clock = SequenceClock([0.0, 2.0])
    orchestrator, _ = _orchestrator(
        provider,
        clock=clock,
        limits=AdvisorOrchestrationLimits(turn_timeout_seconds=1.0),
    )

    response = orchestrator.respond(_request("هو أنا أقدر أسجل CSE341؟"))

    assert provider.requests == []
    assert "الوقت" in response.text or "المهلة" in response.text
    assert response.rendered_verdicts == []


@pytest.mark.parametrize(
    "question",
    [
        "Can I take CSE341?",
        "هو أنا أقدر أسجل CSE341؟",
        "Can I أسجل CSE341؟",
    ],
)
def test_deadline_fallback_uses_the_original_question_language(question: str) -> None:
    provider = QueueProvider([GenerationResponse(content="unsafe answer")])
    orchestrator, _ = _orchestrator(
        provider,
        clock=SequenceClock([0.0, 2.0]),
        limits=AdvisorOrchestrationLimits(turn_timeout_seconds=1.0),
    )

    response = orchestrator.respond(_request(question))

    assert provider.requests == []
    assert response.text
    if question.startswith("Can I أسجل"):
        assert " / " in response.text
    elif question.startswith("Can I"):
        assert "deadline" in response.text.lower()
    else:
        assert "المهلة" in response.text or "الوقت" in response.text


def test_deadline_after_successful_planning_preserves_verdict_and_no_next_generation() -> (
    None
):
    provider = QueueProvider([GenerationResponse(tool_calls=[_call()])])
    clock = SequenceClock([0.0, 0.0, 0.0, 2.0])
    orchestrator, tool = _orchestrator(
        provider,
        clock=clock,
        limits=AdvisorOrchestrationLimits(
            turn_timeout_seconds=1.0,
            max_tool_executions=1,
        ),
    )

    response = orchestrator.respond(_request())

    assert len(tool.calls) == 1
    assert len(provider.requests) == 1
    assert response.rendered_verdicts[0].academic_decision == "ELIGIBLE"
    assert "eligible to register for CSE341" in response.text
    assert "deadline" in response.text.lower()


def test_deadline_after_successful_degree_audit_preserves_review_metadata() -> None:
    audit = RecordingAuditTool()
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[
                    ToolCall(
                        call_id="audit-1",
                        name="degree_audit",
                        arguments={},
                    )
                ]
            )
        ]
    )
    clock = SequenceClock([0.0, 0.0, 0.0, 2.0])
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        ToolRegistry([audit]),
        clock=clock,
        limits=AdvisorOrchestrationLimits(
            turn_timeout_seconds=1.0,
            max_tool_executions=1,
        ),
    )

    response = orchestrator.respond(_request("How much of my degree is complete?"))

    assert audit.calls == 1
    assert response.academic_facts.degree_audit
    assert response.requires_human_review is True
    assert "deadline" in response.text.lower()
    assert len(provider.requests) == 1


def test_deadline_during_batch_preserves_completed_sibling_and_rejects_remaining_call() -> (
    None
):
    second_call = ToolCall(
        call_id="call-2",
        name="check_course_eligibility",
        arguments={"course_code": "CSE342"},
    )
    provider = QueueProvider([GenerationResponse(tool_calls=[_call(), second_call])])
    clock = SequenceClock([0.0, 0.0, 0.0, 2.0])
    orchestrator, tool = _orchestrator(
        provider,
        clock=clock,
        limits=AdvisorOrchestrationLimits(turn_timeout_seconds=1.0),
    )

    response = orchestrator.respond(_request())

    assert len(tool.calls) == 1
    assert [execution.status for execution in response.tool_executions] == [
        "executed",
        "rejected",
    ]
    assert response.rendered_verdicts[0].academic_decision == "ELIGIBLE"
    assert "deadline" in response.text.lower()


def test_deadline_prevents_b6_repair_generation() -> None:
    invalid_call = ToolCall(
        call_id="bad-call",
        name="check_course_eligibility",
        arguments={"course_code": "not-a-course"},
    )
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[invalid_call]),
            GenerationResponse(tool_calls=[_call("repaired-call")]),
        ]
    )
    clock = SequenceClock([0.0, 0.0, 2.0])
    orchestrator, tool = _orchestrator(
        provider,
        clock=clock,
        limits=AdvisorOrchestrationLimits(turn_timeout_seconds=1.0),
    )

    response = orchestrator.respond(_request())

    assert provider.requests.__len__() == 1
    assert tool.calls == []
    assert response.tool_executions[0].status == "rejected"
    assert "deadline" in response.text.lower()


def test_phase_specific_budgets_thinking_and_remaining_timeout_reach_requests() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                tool_calls=[_call()],
            ),
            GenerationResponse(content="Let me know if you want more detail."),
        ]
    )
    clock = SequenceClock([0.0] * 20)
    limits = AdvisorOrchestrationLimits(
        turn_timeout_seconds=10.0,
        max_tool_executions=1,
        tool_selection_max_tokens=101,
        repair_max_tokens=202,
        final_max_tokens=303,
        tool_selection_thinking=ThinkingPolicy.DISABLED,
        repair_thinking=ThinkingPolicy.ENABLED,
        final_thinking=ThinkingPolicy.ENABLED,
    )
    orchestrator, _ = _orchestrator(provider, clock=clock, limits=limits)

    response = orchestrator.respond(_request())

    assert response.rendered_verdicts
    assert [request.max_tokens for request in provider.requests] == [101, 303]
    assert [request.thinking for request in provider.requests] == [False, True]
    assert all(
        request.timeout_seconds == pytest.approx(10.0) for request in provider.requests
    )


def test_repair_generation_uses_its_own_budget_once() -> None:
    invalid_call = ToolCall(
        call_id="bad-call",
        name="check_course_eligibility",
        arguments={"course_code": "not-a-course"},
    )
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[invalid_call]),
            GenerationResponse(tool_calls=[_call("repaired-call")]),
            GenerationResponse(content="Let me know if you want more detail."),
        ]
    )
    clock = SequenceClock([0.0] * 30)
    limits = AdvisorOrchestrationLimits(
        turn_timeout_seconds=10.0,
        max_tool_executions=1,
        repair_max_tokens=202,
        final_max_tokens=303,
        tool_selection_max_tokens=101,
    )
    orchestrator, tool = _orchestrator(provider, clock=clock, limits=limits)

    orchestrator.respond(_request())

    assert len(tool.calls) == 1
    assert [request.max_tokens for request in provider.requests] == [101, 202, 303]


def test_provider_timeout_preserves_prior_planning_result() -> None:
    provider = QueueProvider(
        [GenerationResponse(tool_calls=[_call()]), ProviderTimeoutError()]
    )
    orchestrator, _ = _orchestrator(provider)

    response = orchestrator.respond(_request())

    assert response.rendered_verdicts[0].academic_decision == "ELIGIBLE"
    assert "eligible to register for CSE341" in response.text
    assert "timed out" in response.text.lower()


def test_incomplete_final_generation_uses_safe_deterministic_fallback() -> None:
    provider = QueueProvider(
        [
            GenerationResponse(
                content="A partial unsupported answer", finish_reason="length"
            )
        ]
    )
    orchestrator, _ = _orchestrator(provider)

    response = orchestrator.respond(_request("What can you help me with?"))

    assert "partial unsupported answer" not in response.text
    assert "ended before it was complete" in response.text.lower()


def test_incomplete_tool_generation_does_not_execute_a_partial_academic_request() -> (
    None
):
    provider = QueueProvider(
        [GenerationResponse(tool_calls=[_call()], finish_reason="length")]
    )
    orchestrator, tool = _orchestrator(provider)

    response = orchestrator.respond(_request())

    assert tool.calls == []
    assert response.rendered_verdicts == []
    assert response.tool_executions[0].status == "rejected"
    assert "incomplete" in response.text.lower()


def test_deadline_clock_is_soft_for_already_running_synchronous_generation() -> None:
    clock = SequenceClock([0.0, 0.0])

    class BlockingSimulationProvider(QueueProvider):
        def generate(self, request: GenerationRequest) -> GenerationResponse:
            self.requests.append(request)
            clock.values[:] = [2.0]
            return GenerationResponse(content="unsafe provider prose")

    provider = BlockingSimulationProvider([])
    orchestrator, _ = _orchestrator(
        provider,
        clock=clock,
        limits=AdvisorOrchestrationLimits(turn_timeout_seconds=1.0),
    )

    response = orchestrator.respond(_request("What can you help me with?"))

    assert len(provider.requests) == 1
    assert "deadline" in response.text.lower()


def test_invalid_b8_limit_configuration_is_rejected() -> None:
    with pytest.raises(ValueError):
        AdvisorOrchestrationLimits(turn_timeout_seconds=0)
    with pytest.raises(ValueError):
        AdvisorOrchestrationLimits(tool_selection_max_tokens=0)
    with pytest.raises(ValueError):
        AdvisorOrchestrationLimits(final_max_tokens=-1)


def test_generation_phase_is_explicit() -> None:
    assert [phase.value for phase in AdvisorGenerationPhase] == [
        "tool_selection",
        "repair",
        "final",
    ]
