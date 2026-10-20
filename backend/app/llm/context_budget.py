"""Conservative, tokenizer-free context budgeting for advisor generations.

The estimator is deliberately not presented as a token count.  It provides a
bounded heuristic for diagnostics and an opt-in safety gate.  Provider usage
reported after generation remains the source of truth for actual prompt and
output token counts.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping

from .contracts import GenerationRequest, LLMMessage, MessageRole


class ContextBudgetMode(StrEnum):
    """How the optional context policy interacts with a generation request."""

    OFF = "off"
    DIAGNOSTIC = "diagnostic"
    ENFORCE = "enforce"


class ContextBudgetStatus(StrEnum):
    """Outcome of one context-budget preparation attempt."""

    OFF = "off"
    DIAGNOSTIC_ONLY = "diagnostic_only"
    WITHIN_ESTIMATE = "within_estimate"
    COMPACTED = "compacted"
    UNAVAILABLE = "unavailable"
    ESSENTIAL_OVERFLOW = "essential_overflow"


_ESTIMATE_CHARS_PER_TOKEN = 3
_CONSERVATIVE_CHARS_PER_TOKEN = 2
_DEFAULT_PROVIDER_OVERHEAD_TOKENS = 32
_EVIDENCE_OMITTED_MARKER = "[documentary excerpt omitted]"


@dataclass(frozen=True, slots=True)
class ContextBudgetPolicy:
    """Optional context policy; ``OFF`` preserves the current runtime path."""

    mode: ContextBudgetMode = ContextBudgetMode.OFF
    context_limit_tokens: int | None = None
    reserved_output_tokens: int | None = None
    max_evidence_chars: int | None = None
    provider_overhead_tokens: int = _DEFAULT_PROVIDER_OVERHEAD_TOKENS

    def __post_init__(self) -> None:
        try:
            mode = ContextBudgetMode(self.mode)
        except (TypeError, ValueError) as exc:
            raise ValueError("mode must be a supported context budget mode") from exc
        object.__setattr__(self, "mode", mode)

        for name in (
            "context_limit_tokens",
            "reserved_output_tokens",
            "max_evidence_chars",
            "provider_overhead_tokens",
        ):
            value = getattr(self, name)
            if value is None:
                continue
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
                or (name != "provider_overhead_tokens" and value == 0)
            ):
                raise ValueError(f"{name} must be a positive integer when configured")

    @classmethod
    def from_settings(cls, settings: Any) -> "ContextBudgetPolicy":
        """Build an optional policy from typed settings without enabling it."""

        return cls(
            mode=getattr(
                settings, "advisor_context_budget_mode", ContextBudgetMode.OFF
            ),
            context_limit_tokens=getattr(settings, "llm_num_ctx", None),
            reserved_output_tokens=getattr(
                settings, "advisor_context_reserved_output_tokens", None
            ),
            max_evidence_chars=getattr(
                settings, "advisor_context_max_evidence_chars", None
            ),
        )

    def metadata(self) -> dict[str, Any]:
        """Return non-secret policy values for diagnostics and evaluation."""

        return {
            "mode": self.mode.value,
            "context_limit_tokens": self.context_limit_tokens,
            "reserved_output_tokens": self.reserved_output_tokens,
            "max_evidence_chars": self.max_evidence_chars,
            "provider_overhead_tokens": self.provider_overhead_tokens,
        }


@dataclass(frozen=True, slots=True)
class ContextEstimate:
    """A pre-generation estimate with explicit uncertainty metadata."""

    estimated_input_tokens: int
    conservative_input_tokens: int
    estimated_total_tokens: int | None
    input_characters: int
    reserved_output_tokens: int | None
    context_limit_tokens: int | None
    provider_overhead_tokens: int
    component_characters: Mapping[str, int]
    tokenizer_available: bool = False
    actual_prompt_tokens: int | None = None
    estimate_method: str = "character_heuristic"
    uncertainty: str = (
        "Estimate only; no exact tokenizer/provider tokenizer is available before "
        "generation."
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "estimated_input_tokens": self.estimated_input_tokens,
            "conservative_input_tokens": self.conservative_input_tokens,
            "estimated_total_tokens": self.estimated_total_tokens,
            "actual_prompt_tokens": self.actual_prompt_tokens,
            "input_characters": self.input_characters,
            "reserved_output_tokens": self.reserved_output_tokens,
            "context_limit_tokens": self.context_limit_tokens,
            "provider_overhead_tokens": self.provider_overhead_tokens,
            "component_characters": dict(self.component_characters),
            "tokenizer_available": self.tokenizer_available,
            "estimate_method": self.estimate_method,
            "uncertainty": self.uncertainty,
        }


@dataclass(frozen=True, slots=True)
class ContextBudgetDecision:
    """Privacy-safe outcome of preparing one provider request."""

    status: ContextBudgetStatus
    estimate: ContextEstimate | None = None
    compaction_attempted: bool = False
    evidence_truncated: bool = False
    evidence_omitted_count: int = 0
    history_compacted: bool = False
    overflow_fallback: bool = False
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "estimate": self.estimate.to_dict() if self.estimate else None,
            "compaction_attempted": self.compaction_attempted,
            "evidence_truncated": self.evidence_truncated,
            "evidence_omitted_count": self.evidence_omitted_count,
            "history_compacted": self.history_compacted,
            "overflow_fallback": self.overflow_fallback,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class PreparedGenerationRequest:
    """Prepared request plus the diagnostics needed by an evaluator."""

    request: GenerationRequest | None
    decision: ContextBudgetDecision


def estimate_generation_context(
    request: GenerationRequest,
    *,
    context_limit_tokens: int | None = None,
    reserved_output_tokens: int | None = None,
    provider_overhead_tokens: int = _DEFAULT_PROVIDER_OVERHEAD_TOKENS,
) -> ContextEstimate:
    """Estimate request context without claiming tokenizer accuracy."""

    if not isinstance(request, GenerationRequest):
        raise TypeError("request must be a GenerationRequest")
    _validate_optional_positive("context_limit_tokens", context_limit_tokens)
    _validate_optional_positive("reserved_output_tokens", reserved_output_tokens)
    if (
        isinstance(provider_overhead_tokens, bool)
        or not isinstance(provider_overhead_tokens, int)
        or provider_overhead_tokens < 0
    ):
        raise ValueError("provider_overhead_tokens must be a non-negative integer")

    message_payloads = [
        message.model_dump(mode="json", exclude_none=True)
        for message in request.messages
    ]
    tool_payloads = [
        tool.model_dump(mode="json", exclude_none=True) for tool in request.tools
    ]
    input_payload = {"messages": message_payloads, "tools": tool_payloads}
    input_characters = len(_canonical_json(input_payload))

    components = {
        "system_instructions": 0,
        "user_messages": 0,
        "conversation_history": 0,
        "tool_definitions": len(_canonical_json(tool_payloads)),
        "tool_results": 0,
        "structured_projections": 0,
        "retrieved_evidence": 0,
    }
    for message in request.messages:
        content_length = len(message.content or "")
        if message.role is MessageRole.SYSTEM:
            components["system_instructions"] += content_length
        elif message.role is MessageRole.USER:
            components["user_messages"] += content_length
        elif message.role is MessageRole.TOOL:
            components["tool_results"] += content_length
            structured, evidence = _tool_content_characteristics(message.content)
            components["structured_projections"] += structured
            components["retrieved_evidence"] += evidence
        else:
            components["conversation_history"] += content_length
            if message.tool_calls:
                components["conversation_history"] += len(
                    _canonical_json(
                        [
                            call.model_dump(mode="json", exclude_none=True)
                            for call in message.tool_calls
                        ]
                    )
                )

    estimated_input_tokens = (
        math.ceil(input_characters / _ESTIMATE_CHARS_PER_TOKEN)
        + provider_overhead_tokens
    )
    conservative_input_tokens = (
        math.ceil(input_characters / _CONSERVATIVE_CHARS_PER_TOKEN)
        + provider_overhead_tokens
    )
    estimated_total_tokens = (
        conservative_input_tokens + reserved_output_tokens
        if reserved_output_tokens is not None
        else None
    )
    return ContextEstimate(
        estimated_input_tokens=estimated_input_tokens,
        conservative_input_tokens=conservative_input_tokens,
        estimated_total_tokens=estimated_total_tokens,
        input_characters=input_characters,
        reserved_output_tokens=reserved_output_tokens,
        context_limit_tokens=context_limit_tokens,
        provider_overhead_tokens=provider_overhead_tokens,
        component_characters=components,
    )


def prepare_generation_request(
    request: GenerationRequest,
    policy: ContextBudgetPolicy,
) -> PreparedGenerationRequest:
    """Apply an optional policy while preserving essential academic context."""

    if not isinstance(request, GenerationRequest):
        raise TypeError("request must be a GenerationRequest")
    if not isinstance(policy, ContextBudgetPolicy):
        raise TypeError("policy must be a ContextBudgetPolicy")

    if policy.mode is ContextBudgetMode.OFF:
        return PreparedGenerationRequest(
            request=request,
            decision=ContextBudgetDecision(status=ContextBudgetStatus.OFF),
        )

    reserved_output_tokens = (
        request.max_tokens
        if request.max_tokens is not None
        else policy.reserved_output_tokens
    )
    estimate = estimate_generation_context(
        request,
        context_limit_tokens=policy.context_limit_tokens,
        reserved_output_tokens=reserved_output_tokens,
        provider_overhead_tokens=policy.provider_overhead_tokens,
    )

    if policy.mode is ContextBudgetMode.DIAGNOSTIC:
        return PreparedGenerationRequest(
            request=request,
            decision=ContextBudgetDecision(
                status=ContextBudgetStatus.DIAGNOSTIC_ONLY,
                estimate=estimate,
            ),
        )

    if policy.context_limit_tokens is None:
        return _fallback_decision(
            estimate,
            reason="context_limit_unavailable",
            status=ContextBudgetStatus.UNAVAILABLE,
        )
    if reserved_output_tokens is None:
        return _fallback_decision(
            estimate,
            reason="output_reserve_unavailable",
            status=ContextBudgetStatus.UNAVAILABLE,
        )

    if (
        estimate.estimated_total_tokens is not None
        and estimate.estimated_total_tokens <= policy.context_limit_tokens
    ):
        return PreparedGenerationRequest(
            request=request,
            decision=ContextBudgetDecision(
                status=ContextBudgetStatus.WITHIN_ESTIMATE,
                estimate=estimate,
            ),
        )

    compacted_request, compacted, evidence_truncated, omitted_count = (
        _compact_optional_evidence(
            request,
            policy=policy,
            estimate=estimate,
        )
    )
    history_compacted = False
    if compacted_request is not None:
        compacted_request, history_compacted = _compact_optional_history(
            compacted_request,
            estimate=estimate,
            policy=policy,
        )

    if compacted_request is not None:
        compacted_estimate = estimate_generation_context(
            compacted_request,
            context_limit_tokens=policy.context_limit_tokens,
            reserved_output_tokens=reserved_output_tokens,
            provider_overhead_tokens=policy.provider_overhead_tokens,
        )
        if (
            compacted_estimate.estimated_total_tokens is not None
            and compacted_estimate.estimated_total_tokens <= policy.context_limit_tokens
        ):
            return PreparedGenerationRequest(
                request=compacted_request,
                decision=ContextBudgetDecision(
                    status=ContextBudgetStatus.COMPACTED,
                    estimate=compacted_estimate,
                    compaction_attempted=True,
                    evidence_truncated=evidence_truncated,
                    evidence_omitted_count=omitted_count,
                    history_compacted=history_compacted,
                    reason="optional_context_compacted",
                ),
            )

    return PreparedGenerationRequest(
        request=None,
        decision=ContextBudgetDecision(
            status=ContextBudgetStatus.ESSENTIAL_OVERFLOW,
            estimate=estimate,
            compaction_attempted=compacted,
            evidence_truncated=evidence_truncated,
            evidence_omitted_count=omitted_count,
            history_compacted=history_compacted,
            overflow_fallback=True,
            reason="essential_context_exceeds_configured_limit",
        ),
    )


def _fallback_decision(
    estimate: ContextEstimate,
    *,
    reason: str,
    status: ContextBudgetStatus,
) -> PreparedGenerationRequest:
    return PreparedGenerationRequest(
        request=None,
        decision=ContextBudgetDecision(
            status=status,
            estimate=estimate,
            overflow_fallback=True,
            reason=reason,
        ),
    )


def _compact_optional_evidence(
    request: GenerationRequest,
    *,
    policy: ContextBudgetPolicy,
    estimate: ContextEstimate,
) -> tuple[GenerationRequest | None, bool, bool, int]:
    evidence_messages: list[tuple[int, int]] = []
    for index, message in enumerate(request.messages):
        if message.role is not MessageRole.TOOL:
            continue
        try:
            payload = json.loads(message.content or "")
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict) or not isinstance(
            payload.get("results"), list
        ):
            continue
        for result_index, result in enumerate(payload["results"]):
            if isinstance(result, dict) and isinstance(result.get("text"), str):
                evidence_messages.append((index, result_index))

    if not evidence_messages:
        return request, False, False, 0

    available_tokens = max(
        0,
        (estimate.context_limit_tokens or 0)
        - (estimate.reserved_output_tokens or 0)
        - estimate.provider_overhead_tokens,
    )
    derived_char_budget = available_tokens * _CONSERVATIVE_CHARS_PER_TOKEN
    per_item_budget = (
        derived_char_budget // max(1, len(evidence_messages))
        if derived_char_budget
        else 0
    )
    if policy.max_evidence_chars is not None:
        per_item_budget = min(per_item_budget, policy.max_evidence_chars)

    updated_messages = list(request.messages)
    changed = False
    truncated = False
    omitted_count = 0
    by_message: dict[int, dict[str, Any]] = {}
    for message_index, result_index in evidence_messages:
        if message_index not in by_message:
            try:
                payload = json.loads(updated_messages[message_index].content or "")
            except (TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            by_message[message_index] = payload
        payload = by_message[message_index]
        results = payload.get("results")
        if not isinstance(results, list) or result_index >= len(results):
            continue
        result = results[result_index]
        if not isinstance(result, dict) or not isinstance(result.get("text"), str):
            continue
        text = result["text"]
        if len(text) <= per_item_budget:
            continue
        if per_item_budget == 0:
            result["text"] = ""
        elif per_item_budget < len(_EVIDENCE_OMITTED_MARKER):
            result["text"] = _EVIDENCE_OMITTED_MARKER[:per_item_budget]
        else:
            result["text"] = text[:per_item_budget]
        result["truncated"] = True
        payload["evidence_truncated"] = True
        payload["evidence_omitted_count"] = (
            int(payload.get("evidence_omitted_count", 0)) + 1
        )
        changed = True
        truncated = True
        omitted_count += 1

    for message_index, payload in by_message.items():
        if changed:
            updated_messages[message_index] = LLMMessage(
                role=MessageRole.TOOL,
                content=_canonical_json(payload),
                tool_call_id=request.messages[message_index].tool_call_id,
                tool_name=request.messages[message_index].tool_name,
            )

    if not changed:
        return request, False, False, 0
    return _copy_request(request, updated_messages), True, truncated, omitted_count


def _compact_optional_history(
    request: GenerationRequest,
    *,
    estimate: ContextEstimate,
    policy: ContextBudgetPolicy,
) -> tuple[GenerationRequest, bool]:
    del estimate, policy
    updated_messages = [
        message
        for message in request.messages
        if not (
            message.role is MessageRole.ASSISTANT
            and not message.tool_calls
            and bool(message.content)
        )
    ]
    if len(updated_messages) == len(request.messages):
        return request, False
    return _copy_request(request, updated_messages), True


def _copy_request(
    request: GenerationRequest,
    messages: list[LLMMessage],
) -> GenerationRequest:
    return GenerationRequest(
        messages=messages,
        tools=list(request.tools),
        temperature=request.temperature,
        max_tokens=request.max_tokens,
        timeout_seconds=request.timeout_seconds,
        thinking=request.thinking,
    )


def _tool_content_characteristics(content: str | None) -> tuple[int, int]:
    if not content:
        return 0, 0
    try:
        payload = json.loads(content)
    except (TypeError, ValueError):
        return len(content), 0
    if not isinstance(payload, dict):
        return len(content), 0
    evidence = 0
    results = payload.get("results")
    if isinstance(results, list):
        for result in results:
            if isinstance(result, Mapping) and isinstance(result.get("text"), str):
                evidence += len(result["text"])
    return max(0, len(content) - evidence), evidence


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _validate_optional_positive(name: str, value: int | None) -> None:
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or value <= 0
    ):
        raise ValueError(f"{name} must be a positive integer when configured")


__all__ = [
    "ContextBudgetDecision",
    "ContextBudgetMode",
    "ContextBudgetPolicy",
    "ContextBudgetStatus",
    "ContextEstimate",
    "PreparedGenerationRequest",
    "estimate_generation_context",
    "prepare_generation_request",
]
