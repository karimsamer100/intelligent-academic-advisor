from __future__ import annotations

from typing import Any

from app.llm.context_budget import (
    ContextBudgetMode,
    ContextBudgetPolicy,
    ContextBudgetStatus,
)
from app.llm.contracts import GenerationRequest, GenerationResponse
from app.services.llm_service import LLMService
from app.tools.registry import ToolRegistry
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.orchestrator import AdvisorOrchestrator


class RecordingProvider:
    def __init__(self, response: GenerationResponse) -> None:
        self.response = response
        self.requests: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self.requests.append(request)
        return self.response

    def generate_structured(self, request: Any, response_model: Any) -> Any:
        raise AssertionError("structured generation is not used")


def test_diagnostic_context_policy_records_estimate_without_changing_default_request() -> (
    None
):
    provider = RecordingProvider(GenerationResponse(content="A conversational answer."))
    decisions = []
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        ToolRegistry([]),
        context_policy=ContextBudgetPolicy(
            mode=ContextBudgetMode.DIAGNOSTIC,
            context_limit_tokens=32,
            reserved_output_tokens=8,
        ),
        context_observer=decisions.append,
    )

    response = orchestrator.respond(
        AdvisorRequest(user_message="What does this mean?", student_id="student-1")
    )

    assert response.text
    assert "unsafe" not in response.text.casefold()
    assert len(provider.requests) == 1
    assert decisions[0].status is ContextBudgetStatus.DIAGNOSTIC_ONLY
    assert decisions[0].overflow_fallback is False


def test_enforced_essential_context_overflow_returns_safe_fallback_without_generation() -> (
    None
):
    provider = RecordingProvider(GenerationResponse(content="unsafe answer"))
    decisions = []
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        ToolRegistry([]),
        system_prompt="Security instructions " * 300,
        context_policy=ContextBudgetPolicy(
            mode=ContextBudgetMode.ENFORCE,
            context_limit_tokens=64,
            reserved_output_tokens=32,
        ),
        context_observer=decisions.append,
    )

    response = orchestrator.respond(
        AdvisorRequest(user_message="Can I take CSE341?", student_id="student-1")
    )

    assert provider.requests == []
    assert decisions[0].status is ContextBudgetStatus.ESSENTIAL_OVERFLOW
    assert decisions[0].overflow_fallback is True
    assert "context" in response.text.casefold()
    assert "unsafe answer" not in response.text


def test_context_policy_off_preserves_existing_generation_path() -> None:
    provider = RecordingProvider(GenerationResponse(content="Hello."))
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        ToolRegistry([]),
        context_policy=ContextBudgetPolicy(),
    )

    response = orchestrator.respond(
        AdvisorRequest(user_message="Hello", student_id="student-1")
    )

    assert response.text == "Hello."
    assert len(provider.requests) == 1
