from __future__ import annotations

import json

from app.llm.context_budget import (
    ContextBudgetMode,
    ContextBudgetPolicy,
    ContextBudgetStatus,
    prepare_generation_request,
    estimate_generation_context,
)
from app.llm.contracts import (
    GenerationRequest,
    LLMMessage,
    MessageRole,
    ToolDefinition,
)


def _tool() -> ToolDefinition:
    return ToolDefinition(
        name="search_official_documents",
        description="Search official academic documents.",
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    )


def _request(*, evidence_text: str = "") -> GenerationRequest:
    messages = [
        LLMMessage(role=MessageRole.SYSTEM, content="You are a trusted advisor."),
        LLMMessage(
            role=MessageRole.USER,
            content="Can I take CSE341? هو أنا أقدر أسجل CSE341؟",
        ),
    ]
    if evidence_text:
        messages.extend(
            [
                LLMMessage(
                    role=MessageRole.ASSISTANT,
                    content="I will search the official documents.",
                ),
                LLMMessage(
                    role=MessageRole.TOOL,
                    tool_name="search_official_documents",
                    content=json.dumps(
                        {
                            "results": [
                                {
                                    "source_id": "regulation-2023",
                                    "page_start": 7,
                                    "page_end": 8,
                                    "text": evidence_text,
                                }
                            ],
                            "evidence_available": True,
                        },
                        ensure_ascii=False,
                    ),
                ),
            ]
        )
    return GenerationRequest(messages=messages, tools=[_tool()], max_tokens=128)


def test_estimator_reports_components_and_heuristic_uncertainty() -> None:
    estimate = estimate_generation_context(
        _request(evidence_text="Official policy text."),
        context_limit_tokens=8192,
        reserved_output_tokens=128,
    )

    assert estimate.tokenizer_available is False
    assert estimate.estimate_method == "character_heuristic"
    assert estimate.estimated_input_tokens > 0
    assert estimate.reserved_output_tokens == 128
    assert estimate.estimated_total_tokens is not None
    assert estimate.context_limit_tokens == 8192
    assert estimate.component_characters["system_instructions"] > 0
    assert estimate.component_characters["user_messages"] > 0
    assert estimate.component_characters["tool_definitions"] > 0
    assert estimate.component_characters["tool_results"] > 0
    assert estimate.component_characters["retrieved_evidence"] > 0
    assert "exact tokenizer" in estimate.uncertainty.casefold()


def test_diagnostic_policy_does_not_change_the_generation_request() -> None:
    request = _request(evidence_text="long evidence " * 100)
    prepared = prepare_generation_request(
        request,
        ContextBudgetPolicy(
            mode=ContextBudgetMode.DIAGNOSTIC,
            context_limit_tokens=32,
            reserved_output_tokens=8,
        ),
    )

    assert prepared.request == request
    assert prepared.decision.status is ContextBudgetStatus.DIAGNOSTIC_ONLY
    assert prepared.decision.compaction_attempted is False
    assert prepared.decision.overflow_fallback is False


def test_enforced_policy_compacts_rag_evidence_without_losing_attribution() -> None:
    request = _request(evidence_text="Official documentary wording. " * 100)
    prepared = prepare_generation_request(
        request,
        ContextBudgetPolicy(
            mode=ContextBudgetMode.ENFORCE,
            context_limit_tokens=600,
            reserved_output_tokens=64,
            max_evidence_chars=60,
        ),
    )

    assert prepared.request is not None
    assert prepared.decision.status is ContextBudgetStatus.COMPACTED
    assert prepared.decision.compaction_attempted is True
    assert prepared.decision.evidence_truncated is True
    assert prepared.decision.history_compacted is True
    tool_message = prepared.request.messages[-1]
    payload = json.loads(tool_message.content or "{}")
    evidence = payload["results"][0]
    assert evidence["source_id"] == "regulation-2023"
    assert evidence["page_start"] == 7
    assert evidence["truncated"] is True
    assert len(evidence["text"]) <= 60
    assert payload["evidence_truncated"] is True


def test_enforced_policy_falls_back_when_essential_context_cannot_fit() -> None:
    request = GenerationRequest(
        messages=[
            LLMMessage(role=MessageRole.SYSTEM, content="Security instructions " * 200),
            LLMMessage(role=MessageRole.USER, content="Can I take CSE341?"),
        ],
        tools=[_tool()],
        max_tokens=128,
    )
    prepared = prepare_generation_request(
        request,
        ContextBudgetPolicy(
            mode=ContextBudgetMode.ENFORCE,
            context_limit_tokens=64,
            reserved_output_tokens=32,
        ),
    )

    assert prepared.request is None
    assert prepared.decision.status is ContextBudgetStatus.ESSENTIAL_OVERFLOW
    assert prepared.decision.overflow_fallback is True
    assert prepared.decision.evidence_truncated is False


def test_enforcement_requires_an_explicit_output_reserve() -> None:
    request = _request()
    request = GenerationRequest(messages=request.messages, tools=request.tools)
    prepared = prepare_generation_request(
        request,
        ContextBudgetPolicy(
            mode=ContextBudgetMode.ENFORCE,
            context_limit_tokens=8192,
        ),
    )

    assert prepared.request is None
    assert prepared.decision.status is ContextBudgetStatus.UNAVAILABLE
    assert prepared.decision.reason == "output_reserve_unavailable"
    assert prepared.decision.overflow_fallback is True


def test_structured_academic_tool_result_is_never_lossily_compacted() -> None:
    request = GenerationRequest(
        messages=[
            LLMMessage(role=MessageRole.SYSTEM, content="Trusted advisor."),
            LLMMessage(role=MessageRole.USER, content="Can I take CSE341?"),
            LLMMessage(
                role=MessageRole.TOOL,
                tool_name="check_course_eligibility",
                content=json.dumps(
                    {
                        "course": {"code": "CSE341"},
                        "decision": "ELIGIBLE",
                        "requires_human_review": True,
                        "conditions": [{"expression": "A AND (B OR NOT C)"}],
                    }
                ),
            ),
        ],
        tools=[_tool()],
        max_tokens=64,
    )
    prepared = prepare_generation_request(
        request,
        ContextBudgetPolicy(
            mode=ContextBudgetMode.ENFORCE,
            context_limit_tokens=64,
            reserved_output_tokens=32,
        ),
    )

    assert prepared.request is None
    assert prepared.decision.status is ContextBudgetStatus.ESSENTIAL_OVERFLOW
    assert prepared.decision.evidence_truncated is False


def test_estimate_distinguishes_configuration_from_actual_usage() -> None:
    estimate = estimate_generation_context(
        _request(),
        context_limit_tokens=8192,
        reserved_output_tokens=128,
    )

    assert estimate.actual_prompt_tokens is None
    assert estimate.estimated_input_tokens is not None
    assert estimate.estimated_input_tokens != estimate.actual_prompt_tokens
