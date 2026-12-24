"""Bounded provider-neutral orchestration for grounded advisor responses."""

from __future__ import annotations

import json
import logging
import math
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Callable

from pydantic import BaseModel

from app.llm.contracts import (
    GenerationRequest,
    GenerationResponse,
    LLMMessage,
    MessageRole,
    ThinkingPolicy,
    ToolCall,
)
from app.llm.context_budget import (
    ContextBudgetDecision,
    ContextBudgetPolicy,
    prepare_generation_request,
)
from app.llm.errors import (
    InvalidProviderResponseError,
    LLMProviderError,
    ProviderExecutionError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.orchestration.composer import (
    COMPOSABLE_TOOLS,
    PLAN_SYSTEM_PROMPT,
    CompositionFailure,
    ResponseCompositionPolicy,
    compose_from_plan,
    parse_plan,
    prepare_composition,
    select_register,
)
from app.orchestration.contracts import (
    AdvisorRequest,
    AdvisorResponse,
    AdvisorToolExecution,
    CompositionMetadata,
    RagSummaryMetadata,
)
from app.orchestration.course_names import hinted_courses
from app.orchestration.degree_left import what_is_left_text
from app.orchestration.direct_answers import (
    DirectAnswer,
    detect_distress,
    names_course_code,
    support_response,
)
from app.orchestration.doc_summary import (
    SUMMARY_SYSTEM_PROMPT,
    RagSummaryPolicy,
    SummaryFailure,
    ValidatedSummary,
    build_summary_user_message,
    is_important_topic,
    parse_and_validate_summary,
)
from app.orchestration.document_evidence import select_document_excerpts
from app.orchestration.facts import AdvisorGroundingAssessment, build_advisor_academic_facts
from app.orchestration.grounding import protect_advisor_text
from app.orchestration.prompts import ADVISOR_SYSTEM_PROMPT
from app.orchestration.verdicts import (
    ResponseLanguage,
    ToolErrorContext,
    degree_progress_text,
    detect_official_approval_pressure,
    detect_response_language,
    named_course_codes,
    other_course_name_text,
    refers_to_unspecified_course,
    render_advisor_response,
    scope_boundary_kind,
    skipped_courses_text,
    unspecified_course_text,
)
from app.services.llm_service import LLMService
from app.tools.context import ToolExecutionContext
from app.tools.errors import (
    ToolAcademicDataIncompleteError,
    ToolArgumentValidationError,
    ToolContextRequiredError,
    ToolCourseNotFoundError,
    ToolDataUnavailableError,
    ToolError,
    ToolExecutionError,
    ToolMalformedCourseCodeError,
    UnknownToolError,
)
from app.tools.course_codes import normalize_course_code
from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


_INVALID_ARGUMENT_ERROR = (
    "INVALID_TOOL_ARGUMENTS",
    "The academic request contained invalid tool arguments.",
)
_TURN_DEADLINE_ERROR = (
    "TURN_DEADLINE_EXCEEDED",
    "The advisor turn deadline expired before the request could be completed.",
)
_INCOMPLETE_GENERATION_ERROR = (
    "INCOMPLETE_GENERATION",
    "The advisor generation ended before a complete tool request was available.",
)
_CONTEXT_BUDGET_ERROR = (
    "CONTEXT_BUDGET_EXCEEDED",
    "The advisor could not fit all required context within the configured context limit.",
)
_TRUSTED_CONTEXT_ARGUMENT_KEYS = frozenset(
    {
        "academic_context",
        "academic_history",
        "academic_level",
        "academic_scope",
        "academic_standing",
        "completed_courses",
        "completed_credits",
        "context",
        "course_attempts",
        "course_history",
        "course_records",
        "credits",
        "current_courses",
        "current_registrations",
        "earned_credit_hours",
        "earned_credits",
        "fact_layer",
        "failed_courses",
        "gpa",
        "history",
        "history_coverage",
        "identity",
        "passed_courses",
        "program",
        "program_id",
        "projected_outcomes",
        "projection_assumptions",
        "registered_credit_hours",
        "registration_coverage",
        "regulation",
        "regulation_id",
        "regulation_year",
        "repeated_courses",
        "scope",
        "student",
        "student_context",
        "student_id",
        "student_identifier",
        "student_number",
        "student_scope",
        "student_state",
        "track",
        "trusted_context",
        "unknown_completion_status_courses",
        "unknown_pass_status_courses",
        "withdrawn_courses",
    }
)


class AdvisorGenerationPhase(StrEnum):
    """Bounded generation phases used for opt-in request policies."""

    TOOL_SELECTION = "tool_selection"
    REPAIR = "repair"
    FINAL = "final"


@dataclass(frozen=True, slots=True)
class AdvisorOrchestrationLimits:
    """Explicit per-turn safety limits for tool execution.

    These defaults bound the current orchestration behavior; they are not a
    product-level claim that the limits cannot change in a later decision.
    """

    max_tool_rounds: int = 3
    max_tool_executions: int = 5
    # Optional B8 controls.  ``None`` preserves the current unbounded
    # application-level behavior and lets the provider keep its existing
    # per-request timeout/output defaults.
    turn_timeout_seconds: float | None = None
    tool_selection_max_tokens: int | None = None
    repair_max_tokens: int | None = None
    final_max_tokens: int | None = None
    tool_selection_thinking: ThinkingPolicy = ThinkingPolicy.MODEL_DEFAULT
    repair_thinking: ThinkingPolicy = ThinkingPolicy.MODEL_DEFAULT
    final_thinking: ThinkingPolicy = ThinkingPolicy.MODEL_DEFAULT

    def __post_init__(self) -> None:
        if self.max_tool_rounds < 1:
            raise ValueError("max_tool_rounds must be positive")
        if self.max_tool_executions < 1:
            raise ValueError("max_tool_executions must be positive")
        if self.turn_timeout_seconds is not None and (
            isinstance(self.turn_timeout_seconds, bool)
            or not isinstance(self.turn_timeout_seconds, (int, float))
            or not math.isfinite(self.turn_timeout_seconds)
            or self.turn_timeout_seconds <= 0
        ):
            raise ValueError("turn_timeout_seconds must be finite and positive")
        for field_name in (
            "tool_selection_max_tokens",
            "repair_max_tokens",
            "final_max_tokens",
        ):
            value = getattr(self, field_name)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise ValueError(f"{field_name} must be a positive integer or None")
        for field_name in (
            "tool_selection_thinking",
            "repair_thinking",
            "final_thinking",
        ):
            value = getattr(self, field_name)
            try:
                normalized = ThinkingPolicy(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"{field_name} is not a supported thinking policy"
                ) from exc
            object.__setattr__(self, field_name, normalized)

    @classmethod
    def from_settings(cls, settings: Any) -> "AdvisorOrchestrationLimits":
        """Build opt-in limits from typed settings without adding defaults."""

        return cls(
            turn_timeout_seconds=getattr(
                settings, "advisor_turn_timeout_seconds", None
            ),
            tool_selection_max_tokens=getattr(
                settings, "advisor_tool_selection_max_tokens", None
            ),
            repair_max_tokens=getattr(settings, "advisor_repair_max_tokens", None),
            final_max_tokens=getattr(settings, "advisor_final_max_tokens", None),
            tool_selection_thinking=getattr(
                settings,
                "advisor_tool_selection_thinking",
                ThinkingPolicy.MODEL_DEFAULT,
            ),
            repair_thinking=getattr(
                settings,
                "advisor_repair_thinking",
                ThinkingPolicy.MODEL_DEFAULT,
            ),
            final_thinking=getattr(
                settings,
                "advisor_final_thinking",
                ThinkingPolicy.MODEL_DEFAULT,
            ),
        )

    def max_tokens_for(self, phase: AdvisorGenerationPhase) -> int | None:
        return {
            AdvisorGenerationPhase.TOOL_SELECTION: self.tool_selection_max_tokens,
            AdvisorGenerationPhase.REPAIR: self.repair_max_tokens,
            AdvisorGenerationPhase.FINAL: self.final_max_tokens,
        }[phase]

    def thinking_for(self, phase: AdvisorGenerationPhase) -> bool | None:
        policy = {
            AdvisorGenerationPhase.TOOL_SELECTION: self.tool_selection_thinking,
            AdvisorGenerationPhase.REPAIR: self.repair_thinking,
            AdvisorGenerationPhase.FINAL: self.final_thinking,
        }[phase]
        return {
            ThinkingPolicy.MODEL_DEFAULT: None,
            ThinkingPolicy.ENABLED: True,
            ThinkingPolicy.DISABLED: False,
        }[policy]

    def metadata(self) -> dict[str, Any]:
        """Return non-secret effective policy metadata for diagnostics/evaluation."""

        return {
            "turn_timeout_seconds": self.turn_timeout_seconds,
            "tool_selection_max_tokens": self.tool_selection_max_tokens,
            "repair_max_tokens": self.repair_max_tokens,
            "final_max_tokens": self.final_max_tokens,
            "tool_selection_thinking": self.tool_selection_thinking.value,
            "repair_thinking": self.repair_thinking.value,
            "final_thinking": self.final_thinking.value,
        }


class AdvisorOrchestrator:
    """Coordinate bounded LLM tool rounds with trusted backend context."""

    def __init__(
        self,
        llm_service: LLMService,
        tool_registry: ToolRegistry,
        *,
        system_prompt: str = ADVISOR_SYSTEM_PROMPT,
        limits: AdvisorOrchestrationLimits | None = None,
        clock: Callable[[], float] | None = None,
        context_policy: ContextBudgetPolicy | None = None,
        context_observer: Callable[[ContextBudgetDecision], None] | None = None,
        composition_policy: ResponseCompositionPolicy | None = None,
        rag_summary_policy: RagSummaryPolicy | None = None,
        course_hint_provider: Callable[[str, str], str | None] | None = None,
        direct_answer_provider: Callable[[str, str], DirectAnswer | None] | None = None,
        progress_lookup: Callable[[str], dict[str, Any]] | None = None,
    ) -> None:
        if not isinstance(llm_service, LLMService):
            raise TypeError("llm_service must be an LLMService")
        if not isinstance(tool_registry, ToolRegistry):
            raise TypeError("tool_registry must be a ToolRegistry")
        if not isinstance(system_prompt, str) or not system_prompt.strip():
            raise ValueError("system_prompt must be non-empty")
        self._llm_service = llm_service
        self._tool_registry = tool_registry
        self._system_prompt = system_prompt
        self._limits = limits or AdvisorOrchestrationLimits()
        if context_policy is not None and not isinstance(
            context_policy, ContextBudgetPolicy
        ):
            raise TypeError("context_policy must be a ContextBudgetPolicy")
        if context_observer is not None and not callable(context_observer):
            raise TypeError("context_observer must be callable")
        self._context_policy = context_policy or ContextBudgetPolicy()
        self._context_observer = context_observer
        if composition_policy is not None and not isinstance(
            composition_policy, ResponseCompositionPolicy
        ):
            raise TypeError("composition_policy must be a ResponseCompositionPolicy")
        self._composition_policy = composition_policy or ResponseCompositionPolicy()
        if rag_summary_policy is not None and not isinstance(
            rag_summary_policy, RagSummaryPolicy
        ):
            raise TypeError("rag_summary_policy must be a RagSummaryPolicy")
        self._rag_summary_policy = rag_summary_policy or RagSummaryPolicy()
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable")
        self._clock = clock or time.monotonic
        if course_hint_provider is not None and not callable(course_hint_provider):
            raise TypeError("course_hint_provider must be callable")
        self._course_hint_provider = course_hint_provider
        if direct_answer_provider is not None and not callable(direct_answer_provider):
            raise TypeError("direct_answer_provider must be callable")
        self._direct_answer_provider = direct_answer_provider
        if progress_lookup is not None and not callable(progress_lookup):
            raise TypeError("progress_lookup must be callable")
        self._progress_lookup = progress_lookup

    def respond(self, request: AdvisorRequest) -> AdvisorResponse:
        """Answer one message; a student in distress is always cared for first."""

        if not isinstance(request, AdvisorRequest):
            raise TypeError("request must be an AdvisorRequest")

        distress = detect_distress(request.user_message)
        if distress is None:
            return self._answer(request)
        support = support_response(distress, request.user_message)
        if distress != "STRAIN" or not names_course_code(request.user_message):
            return support
        # They also asked about a course: kindness first, then the answer.
        answer = self._answer(request)
        if answer.provider_failure:
            return support
        return answer.model_copy(update={"text": f"{support.text}\n\n{answer.text}"})

    def _answer(self, request: AdvisorRequest) -> AdvisorResponse:
        """What the backend can say by itself, the tools' answer, or both."""

        direct = (
            self._direct_answer_provider(request.student_id, request.user_message)
            if self._direct_answer_provider is not None
            else None
        )
        if direct is not None and direct.complete:
            return direct.response
        # Course names -> catalog codes, so "graduation project" reaches the tools.
        hint = None
        if self._course_hint_provider is not None:
            hint = self._course_hint_provider(request.student_id, request.user_message)
            if direct is None and self.needs_course_name(request, hint):
                language = detect_response_language(request.user_message)
                return AdvisorResponse(
                    text=unspecified_course_text(language),
                    grounding=AdvisorGroundingAssessment(status="NO_TRUSTED_FACTS"),
                )
        answer = self._ask_tools(request, hint)
        if answer.provider_failure:
            return answer
        answer = _with_answer_notes(request.user_message, answer, self._what_is_left(request))
        answer = _with_other_course_name(request.user_message, answer, hinted_courses(hint))
        if direct is None:
            return answer
        parts = [direct.response, answer] if direct.first else [answer, direct.response]
        return answer.model_copy(
            update={
                "text": "\n\n".join(part.text for part in parts),
                "rendered_verdicts": [v for part in parts for v in part.rendered_verdicts],
                "requires_human_review": (
                    answer.requires_human_review or direct.response.requires_human_review
                ),
                "grounding": (
                    direct.response.grounding
                    if answer.grounding.status == "NO_TRUSTED_FACTS"
                    else answer.grounding
                ),
            }
        )

    def _what_is_left(self, request: AdvisorRequest) -> Callable[[], str | None]:
        """The parts of the degree still open, from the same numbers as the progress page."""

        def text() -> str | None:
            if self._progress_lookup is None:
                return None
            try:
                progress = self._progress_lookup(request.student_id)
            except Exception:
                logger.warning("degree progress unavailable", exc_info=True)
                return None
            return what_is_left_text(progress, detect_response_language(request.user_message))

        return text

    @staticmethod
    def needs_course_name(request: AdvisorRequest, hint: str | None) -> bool:
        """ "Can I take it?" as the first message: the model must not pick a course."""

        return (
            not request.history
            and hint is None
            and len(request.user_message.split()) <= _MAX_UNNAMED_COURSE_WORDS
            and refers_to_unspecified_course(request.user_message)
        )

    def _ask_tools(self, request: AdvisorRequest, hint: str | None) -> AdvisorResponse:
        """Run a bounded sequence of grounded tool rounds."""

        deadline = self._turn_deadline()
        # [SYSTEM prompt] + history + [USER current_message].  History is never
        # sent as SYSTEM; assistant history entries are backend-written notes.
        # With no history this is exactly the original single-turn payload.
        system_prompt = self._system_prompt
        if hint:
            system_prompt = f"{system_prompt}\n\n{hint}"
        messages = [LLMMessage(role=MessageRole.SYSTEM, content=system_prompt)]
        for turn in request.history:
            messages.append(LLMMessage(role=MessageRole.USER, content=turn.user_message))
            messages.append(
                LLMMessage(role=MessageRole.ASSISTANT, content=turn.assistant_note)
            )
        messages.append(LLMMessage(role=MessageRole.USER, content=request.user_message))
        executions: list[AdvisorToolExecution] = []
        seen_requests: set[tuple[str, str]] = set()
        tool_rounds = 0
        total_executions = 0
        tools_enabled = True
        repair_generation_used = False
        pending_generation_phase = AdvisorGenerationPhase.TOOL_SELECTION
        composition_meta: CompositionMetadata | None = None
        bounced = False
        # "on" mode: the summary step asked for one more tool round (at most once).
        messages_looked_up = False
        doc_bounced = False
        doc_bounce_pending = False  # the very next generation must call a new tool
        rag_meta: RagSummaryMetadata | None = None

        while True:
            remaining_seconds = self._remaining_seconds(deadline)
            if remaining_seconds is not None and remaining_seconds <= 0:
                return self._deadline_response(
                    executions=executions,
                    transcript=messages,
                )
            generation_phase = pending_generation_phase
            pending_generation_phase = AdvisorGenerationPhase.TOOL_SELECTION
            generation_request = GenerationRequest(
                messages=list(messages),
                tools=list(self._tool_registry.definitions) if tools_enabled else [],
                max_tokens=self._limits.max_tokens_for(generation_phase),
                timeout_seconds=remaining_seconds,
                thinking=self._limits.thinking_for(generation_phase),
            )
            prepared_generation = prepare_generation_request(
                generation_request,
                self._context_policy,
            )
            self._observe_context_budget(prepared_generation.decision)
            if prepared_generation.request is None:
                return self._context_budget_response(
                    executions=executions,
                    transcript=messages,
                )
            try:
                generation_response = self._generate(prepared_generation.request)
            except LLMProviderError as exc:
                return self._provider_failure(
                    exc,
                    executions=executions,
                    transcript=messages,
                )
            except Exception:
                logger.exception("unexpected advisor provider failure")
                return self._internal_failure(
                    executions=executions,
                    transcript=messages,
                )

            if not generation_response.tool_calls and not executions and not messages_looked_up:
                # A question the model answered without looking anything up: its words are
                # never shown, so look it up here instead of asking to reword the question.
                messages_looked_up = True
                lookup = _default_lookup(request.user_message, hint, generation_response.content)
                if lookup is not None:
                    generation_response = GenerationResponse(tool_calls=[lookup])

            bounce_pending, doc_bounce_pending = doc_bounce_pending, False
            if not generation_response.tool_calls:
                if bounced:
                    # The model asked for another tool round but called none.
                    return self._bounce_failure(executions, messages)
                if bounce_pending:
                    # The summary asked for another tool but the model called none:
                    # serve the plain excerpts.
                    return self._document_fallback_response(
                        executions,
                        messages,
                        RagSummaryMetadata(
                            mode=self._rag_summary_policy.mode,
                            status="FALLBACK",
                            fallback_reason="NEEDS_MORE_TOOLS_NO_NEW_TOOL",
                        ),
                    )
                if self._deadline_expired(deadline):
                    return self._deadline_response(
                        executions=executions,
                        transcript=messages,
                    )
                messages.append(
                    LLMMessage(
                        role=MessageRole.ASSISTANT,
                        content=generation_response.content or "",
                    )
                )
                response = self._response(
                    generation_response.content or "The advisor returned no answer.",
                    executions=executions,
                    transcript=messages,
                    notice=(
                        "The advisor generation ended before a complete explanation was available."
                        if _generation_is_incomplete(generation_response)
                        else None
                    ),
                )
                if self._composition_policy.enabled:
                    response = response.model_copy(
                        update={
                            "composition": composition_meta
                            or CompositionMetadata(
                                response_mode=self._composition_policy.mode,
                                applicable=False,
                                fallback_reason="NOT_APPLICABLE:NO_TOOLS",
                            )
                        }
                    )
                if self._rag_summary_policy.mode == "shadow":
                    # Legacy flow above ran exactly as before; the summary is only
                    # computed on the side and recorded.
                    rag_meta = self._shadow_document_summary(executions, messages, deadline)
                if rag_meta is not None:
                    response = response.model_copy(update={"rag_summary": rag_meta})
                return response

            round_index = tool_rounds + 1
            tool_calls = _normalize_tool_calls(
                generation_response.tool_calls,
                round_index=round_index,
            )
            messages.append(
                LLMMessage(
                    role=MessageRole.ASSISTANT,
                    content=generation_response.content,
                    tool_calls=tool_calls,
                )
            )

            if not tools_enabled:
                reason = _budget_reason(
                    tool_rounds=tool_rounds,
                    total_executions=total_executions,
                    limits=self._limits,
                )
                return self._reject_batch(
                    tool_calls,
                    round_index=round_index,
                    code=reason[0],
                    message=reason[1],
                    executions=executions,
                    transcript=messages,
                )

            if _generation_is_incomplete(generation_response):
                return self._reject_batch(
                    tool_calls,
                    round_index=round_index,
                    code=_INCOMPLETE_GENERATION_ERROR[0],
                    message=_INCOMPLETE_GENERATION_ERROR[1],
                    executions=executions,
                    transcript=messages,
                )

            validation = self._validate_batch(
                tool_calls,
                tool_rounds=tool_rounds,
                total_executions=total_executions,
                seen_requests=seen_requests,
            )
            if validation.rejection is not None:
                return self._reject_batch(
                    tool_calls,
                    round_index=round_index,
                    code=validation.rejection[0],
                    message=validation.rejection[1],
                    per_call_errors=validation.errors,
                    executions=executions,
                    transcript=messages,
                )

            tool_rounds += 1
            batch_execution_start = len(executions)
            validated_by_call_id = {
                call.call_id or "missing-call-id": (call, arguments, request_key)
                for call, arguments, request_key in validation.calls
            }
            runtime_repairable_call_ids: set[str] = set()
            deadline_expired = False
            for call in tool_calls:
                call_id = call.call_id or "missing-call-id"
                validation_error = (validation.errors or {}).get(call_id)
                if validation_error is not None:
                    self._append_rejected_call(
                        call,
                        validation_error,
                        round_index=round_index,
                        executions=executions,
                        transcript=messages,
                        repairable=call_id in validation.repairable_call_ids,
                    )
                    continue

                call, validated_arguments, request_key = validated_by_call_id[call_id]
                if self._deadline_expired(deadline):
                    self._append_rejected_call(
                        call,
                        _TURN_DEADLINE_ERROR,
                        round_index=round_index,
                        executions=executions,
                        transcript=messages,
                        repairable=False,
                    )
                    deadline_expired = True
                    continue
                seen_requests.add(request_key)
                arguments = _model_arguments(validated_arguments)
                trusted_context = ToolExecutionContext(student_id=request.student_id)
                status = "executed"
                total_executions += 1
                try:
                    tool_result = self._tool_registry.execute(
                        call.name,
                        validated_arguments,
                        trusted_context,
                    )
                    tool_message_content = _serialize_tool_result(tool_result)
                except ToolArgumentValidationError as exc:
                    status = "rejected"
                    runtime_repairable_call_ids.add(call_id)
                    code, message = _safe_tool_error(exc, tool_name=call.name)
                    tool_result = {"error": {"code": code, "message": message}}
                    tool_message_content = _serialize_tool_result(
                        _repair_feedback(tool_result, call_id)
                    )
                except ToolError as exc:
                    status = "failed"
                    code, message = _safe_tool_error(exc, tool_name=call.name)
                    tool_result = {"error": {"code": code, "message": message}}
                    if isinstance(exc, ToolCourseNotFoundError):
                        tool_result["error"]["course_codes"] = [
                            c for c in map(_safe_course_code, exc.course_codes) if c
                        ]
                    tool_message_content = _serialize_tool_result(tool_result)
                except Exception:
                    logger.exception(
                        "unexpected advisor tool failure",
                        extra={"tool_name": call.name},
                    )
                    status = "failed"
                    tool_result = {
                        "error": {
                            "code": "TOOL_EXECUTION_FAILED",
                            "message": "The academic tool could not complete safely.",
                        }
                    }
                    tool_message_content = _serialize_tool_result(tool_result)

                executions.append(
                    AdvisorToolExecution(
                        call_id=call_id,
                        tool_name=call.name,
                        arguments=arguments,
                        status=status,
                        round_index=round_index,
                        result=tool_result,
                    )
                )
                messages.append(
                    LLMMessage(
                        role=MessageRole.TOOL,
                        content=tool_message_content,
                        tool_call_id=call.call_id,
                        tool_name=call.name,
                    )
                )

            batch_executions = executions[batch_execution_start:]
            if deadline_expired:
                return self._deadline_response(
                    executions=executions,
                    transcript=messages,
                )
            repairable_call_ids = (
                set(validation.repairable_call_ids) | runtime_repairable_call_ids
            )
            if repairable_call_ids:
                if (
                    not repair_generation_used
                    and tool_rounds < self._limits.max_tool_rounds
                    and total_executions < self._limits.max_tool_executions
                ):
                    repair_generation_used = True
                    tools_enabled = True
                    pending_generation_phase = AdvisorGenerationPhase.REPAIR
                    continue
                failure_text = _first_error_message(
                    validation.errors,
                    batch_executions,
                )
                return self._response(
                    failure_text,
                    executions=executions,
                    transcript=messages,
                    notice=failure_text,
                )

            if validation.errors:
                failure_text = _first_error_message(
                    validation.errors,
                    batch_executions,
                )
                return self._response(
                    failure_text,
                    executions=executions,
                    transcript=messages,
                    notice=failure_text,
                )

            if batch_executions and all(
                execution.status == "failed" for execution in batch_executions
            ):
                first_result = batch_executions[0].result or {}
                error = (
                    first_result.get("error")
                    if isinstance(first_result, dict)
                    else None
                )
                failure_text = (
                    error.get("message")
                    if isinstance(error, dict) and isinstance(error.get("message"), str)
                    else "The academic tools could not complete safely."
                )
                return self._response(
                    failure_text,
                    executions=executions,
                    transcript=messages,
                    notice=failure_text,
                )

            tools_enabled = not (
                tool_rounds >= self._limits.max_tool_rounds
                or total_executions >= self._limits.max_tool_executions
            )
            if not tools_enabled:
                pending_generation_phase = AdvisorGenerationPhase.FINAL

            if self._rag_summary_policy.mode == "on":
                doc_step = self._document_summary_step(
                    executions,
                    messages,
                    deadline,
                    can_bounce=tools_enabled and not doc_bounced,
                    already_bounced=doc_bounced,
                )
                if doc_step.kind == "response":
                    assert doc_step.response is not None
                    return doc_step.response
                if doc_step.kind == "more_tools":
                    doc_bounced = True
                    doc_bounce_pending = True
                    tools_enabled = True
                    pending_generation_phase = AdvisorGenerationPhase.TOOL_SELECTION
                    rag_meta = RagSummaryMetadata(
                        mode="on", status="FALLBACK", fallback_reason="NEEDS_MORE_TOOLS_ROUND"
                    )
                    continue

            if self._composition_policy.enabled:
                step = self._composition_step(
                    executions,
                    messages,
                    deadline,
                    bounced=bounced,
                    can_bounce=tools_enabled,
                )
                if step.kind == "response":
                    assert step.response is not None
                    if rag_meta is not None:
                        return step.response.model_copy(update={"rag_summary": rag_meta})
                    return step.response
                if step.kind == "more_tools":
                    bounced = True
                    tools_enabled = True
                    pending_generation_phase = AdvisorGenerationPhase.TOOL_SELECTION
                else:
                    composition_meta = step.meta

    def _bounce_failure(
        self,
        executions: list[AdvisorToolExecution],
        messages: list[LLMMessage],
    ) -> AdvisorResponse:
        response = self._response(
            _NO_PROSE_TEXT, executions=executions, transcript=messages
        )
        return response.model_copy(
            update={
                "composition": CompositionMetadata(
                    response_mode=self._composition_policy.mode,
                    applicable=True,
                    composition_status="FALLBACK",
                    fallback_reason="NEEDS_MORE_TOOLS_NO_NEW_TOOL",
                    composition_register=select_register(
                        _user_question(messages) or "x"
                    ),
                )
            }
        )

    def _turn_deadline(self) -> float | None:
        if self._limits.turn_timeout_seconds is None:
            return None
        return self._clock() + self._limits.turn_timeout_seconds

    def _remaining_seconds(self, deadline: float | None) -> float | None:
        if deadline is None:
            return None
        return max(0.0, deadline - self._clock())

    def _deadline_expired(self, deadline: float | None) -> bool:
        return deadline is not None and self._clock() >= deadline

    def _deadline_response(
        self,
        *,
        executions: list[AdvisorToolExecution],
        transcript: list[LLMMessage],
    ) -> AdvisorResponse:
        return self._response(
            _TURN_DEADLINE_ERROR[1],
            executions=executions,
            transcript=transcript,
            notice=_TURN_DEADLINE_ERROR[1],
        )

    def _observe_context_budget(self, decision: ContextBudgetDecision) -> None:
        if self._context_observer is None:
            return
        try:
            self._context_observer(decision)
        except Exception:  # noqa: BLE001 - diagnostics must not change behavior
            logger.exception("context budget observer failed")

    def _context_budget_response(
        self,
        *,
        executions: list[AdvisorToolExecution],
        transcript: list[LLMMessage],
    ) -> AdvisorResponse:
        return self._response(
            _CONTEXT_BUDGET_ERROR[1],
            executions=executions,
            transcript=transcript,
            notice=_CONTEXT_BUDGET_ERROR[1],
        )

    def _validate_batch(
        self,
        tool_calls: list[ToolCall],
        *,
        tool_rounds: int,
        total_executions: int,
        seen_requests: set[tuple[str, str]],
    ) -> "_BatchValidation":
        if any(_trusted_argument_paths(call.arguments) for call in tool_calls):
            return _BatchValidation(
                rejection=_INVALID_ARGUMENT_ERROR,
                errors={
                    call.call_id or "missing-call-id": _INVALID_ARGUMENT_ERROR
                    for call in tool_calls
                },
            )
        if tool_rounds >= self._limits.max_tool_rounds:
            return _BatchValidation(
                rejection=(
                    "TOOL_ROUND_LIMIT_EXCEEDED",
                    "The advisor reached the tool round limit for this request.",
                )
            )
        validated_calls: list[tuple[ToolCall, BaseModel, tuple[str, str]]] = []
        errors: dict[str, tuple[str, str]] = {}
        repairable_call_ids: set[str] = set()
        batch_keys: set[tuple[str, str]] = set()
        for call in tool_calls:
            call_id = call.call_id or "missing-call-id"
            try:
                tool = self._tool_registry.get(call.name)
            except UnknownToolError:
                errors[call_id] = _safe_tool_error(UnknownToolError(call.name))
                continue

            try:
                _validate_course_code_argument(call.name, call.arguments)
                validated_arguments = tool.validate_arguments(call.arguments)
                request_key = (
                    call.name,
                    _canonical_json(_model_arguments(validated_arguments)),
                )
            except ToolArgumentValidationError as exc:
                errors[call_id] = _safe_tool_error(exc, tool_name=call.name)
                repairable_call_ids.add(call_id)
                continue
            except (TypeError, ValueError):
                errors[call_id] = _INVALID_ARGUMENT_ERROR
                repairable_call_ids.add(call_id)
                continue

            if request_key in seen_requests or request_key in batch_keys:
                errors[call_id] = (
                    "REPEATED_TOOL_CALL",
                    "The advisor requested a repeated tool call.",
                )
                continue
            batch_keys.add(request_key)
            validated_calls.append((call, validated_arguments, request_key))

        if total_executions + len(validated_calls) > self._limits.max_tool_executions:
            return _BatchValidation(
                rejection=(
                    "TOOL_EXECUTION_LIMIT_EXCEEDED",
                    "The advisor reached the tool execution limit for this request.",
                ),
                errors=errors,
                repairable_call_ids=frozenset(repairable_call_ids),
            )

        return _BatchValidation(
            calls=validated_calls,
            errors=errors,
            repairable_call_ids=frozenset(repairable_call_ids),
        )

    def _reject_batch(
        self,
        tool_calls: list[ToolCall],
        *,
        round_index: int,
        code: str,
        message: str,
        executions: list[AdvisorToolExecution],
        transcript: list[LLMMessage],
        per_call_errors: dict[str, tuple[str, str]] | None = None,
    ) -> AdvisorResponse:
        for call in tool_calls:
            call_id = call.call_id or "missing-call-id"
            call_error = (per_call_errors or {}).get(call_id, (code, message))
            result = {"error": {"code": call_error[0], "message": call_error[1]}}
            executions.append(
                AdvisorToolExecution(
                    call_id=call_id,
                    tool_name=call.name,
                    arguments=_safe_rejected_arguments(call.arguments),
                    status="rejected",
                    round_index=round_index,
                    result=result,
                )
            )
            transcript.append(
                LLMMessage(
                    role=MessageRole.TOOL,
                    content=_serialize_tool_result(result),
                    tool_call_id=call_id,
                    tool_name=call.name,
                )
            )
        return self._response(
            message,
            executions=executions,
            transcript=transcript,
            notice=message,
        )

    @staticmethod
    def _append_rejected_call(
        call: ToolCall,
        error: tuple[str, str],
        *,
        round_index: int,
        executions: list[AdvisorToolExecution],
        transcript: list[LLMMessage],
        repairable: bool,
    ) -> None:
        call_id = call.call_id or "missing-call-id"
        result = {"error": {"code": error[0], "message": error[1]}}
        executions.append(
            AdvisorToolExecution(
                call_id=call_id,
                tool_name=call.name,
                arguments=_safe_rejected_arguments(call.arguments),
                status="rejected",
                round_index=round_index,
                result=result,
            )
        )
        content = _repair_feedback(result, call_id) if repairable else result
        transcript.append(
            LLMMessage(
                role=MessageRole.TOOL,
                content=_serialize_tool_result(content),
                tool_call_id=call_id,
                tool_name=call.name,
            )
        )

    def _composition_step(
        self,
        executions: list[AdvisorToolExecution],
        messages: list[LLMMessage],
        deadline: float | None,
        *,
        bounced: bool,
        can_bounce: bool,
    ) -> "_CompositionStep":
        """F3: after a tool round, replace the free-text call by the plan call.

        Returns ``response`` (final answer: composed, or the deterministic
        template on any failure), ``more_tools`` (the model asked for another
        tool round) or ``continue`` (not eligible: the ordinary loop proceeds
        untouched).  A failed plan call or check fails closed immediately,
        with no retry generation.
        """

        policy = self._composition_policy
        mode = policy.mode
        question = _user_question(messages)
        facts = build_advisor_academic_facts(executions)

        def meta(**values: Any) -> CompositionMetadata:
            return CompositionMetadata(response_mode=mode, **values)

        reason = self._composition_not_applicable(facts, executions, question)
        if reason is not None:
            return _CompositionStep(
                "continue",
                meta=meta(applicable=False, fallback_reason=f"NOT_APPLICABLE:{reason}"),
            )
        assert question is not None
        register = select_register(question)
        if register is None or register not in policy.languages:
            return _CompositionStep(
                "continue",
                meta=meta(
                    applicable=True,
                    composition_status="FALLBACK",
                    fallback_reason="REGISTER_UNSUPPORTED",
                    composition_register=register,
                ),
            )
        try:
            inputs = prepare_composition(facts, register, question)
        except CompositionFailure as failure:
            return _CompositionStep(
                "continue",
                meta=meta(
                    applicable=True,
                    composition_status="FALLBACK",
                    fallback_reason=failure.reason,
                    composition_register=register,
                ),
            )

        def fallback(failure_reason: str) -> "_CompositionStep":
            response = self._response(
                _NO_PROSE_TEXT, executions=executions, transcript=messages
            )
            return _CompositionStep(
                "response",
                response=response.model_copy(
                    update={
                        "composition": meta(
                            applicable=True,
                            composition_status="FALLBACK",
                            fallback_reason=failure_reason,
                            composition_register=register,
                        )
                    }
                ),
            )

        try:
            plan = parse_plan(self._request_plan(inputs, deadline))
            if plan.needs_more_tools:
                if bounced:
                    raise CompositionFailure("NEEDS_MORE_TOOLS_REPEATED")
                if not can_bounce:
                    raise CompositionFailure("NEEDS_MORE_TOOLS_BUDGET_EXHAUSTED")
                return _CompositionStep("more_tools")
            composed = compose_from_plan(plan, inputs, facts)
        except CompositionFailure as failure:
            return fallback(failure.reason)
        except Exception:
            logger.exception("unexpected composition failure")
            return fallback("INTERNAL_ERROR")
        serve_composed = mode == "composed"
        response = self._response(
            _NO_PROSE_TEXT, executions=executions, transcript=messages
        )
        update: dict[str, Any] = {
            "composition": meta(
                applicable=True,
                composition_status="COMPOSED",
                served="composed" if serve_composed else "template",
                composition_register=register,
                composed_text=composed.text,
                plan=composed.plan.model_dump(),
            )
        }
        if serve_composed:
            update["text"] = composed.text
        return _CompositionStep("response", response=response.model_copy(update=update))

    def _document_summary_inputs(
        self, executions: list[AdvisorToolExecution]
    ) -> Any | None:
        """Trusted facts when every execution is a successful document search with evidence."""

        if not executions or any(
            e.status != "executed" or e.tool_name != "search_official_documents"
            for e in executions
        ):
            return None
        facts = build_advisor_academic_facts(executions)
        if len(facts.official_documents) != len(executions) or not any(
            f.evidence_available for f in facts.official_documents
        ):
            return None
        return facts

    def _document_fallback_response(
        self,
        executions: list[AdvisorToolExecution],
        messages: list[LLMMessage],
        metadata: RagSummaryMetadata,
    ) -> AdvisorResponse:
        response = self._response(
            _NO_PROSE_TEXT, executions=executions, transcript=messages
        )
        return response.model_copy(update={"rag_summary": metadata})

    def _document_summary_step(
        self,
        executions: list[AdvisorToolExecution],
        messages: list[LLMMessage],
        deadline: float | None,
        *,
        can_bounce: bool,
        already_bounced: bool,
    ) -> "_DocSummaryStep":
        """``on`` mode: one constrained summary call instead of free prose.

        ``continue`` (legacy flow) unless every execution is a successful document
        search with evidence.  A failed check serves the plain excerpts and records why;
        ``needs_more_tools`` allows one more tool round when the budget and deadline
        permit and otherwise falls back with a reason.
        """

        facts = self._document_summary_inputs(executions)
        if facts is None:
            return _DocSummaryStep("continue")
        summary: ValidatedSummary | None = None
        try:
            summary = self._summarize_documents(facts, _user_question(messages), deadline)
            if summary.needs_more_tools:
                if can_bounce and not self._deadline_expired(deadline):
                    return _DocSummaryStep("more_tools")
                reason = (
                    "NEEDS_MORE_TOOLS_REPEATED"
                    if already_bounced
                    else "DEADLINE"
                    if self._deadline_expired(deadline)
                    else "NEEDS_MORE_TOOLS_BUDGET_EXHAUSTED"
                )
                raise SummaryFailure(reason)
            if not summary.insufficient and is_important_topic(_user_question(messages) or ""):
                raise SummaryFailure("IMPORTANT_TOPIC_QUOTED")
            metadata = RagSummaryMetadata(
                mode="on",
                status="SERVED",
                summary_text=(
                    "INSUFFICIENT"
                    if summary.insufficient
                    else " ".join(summary.rendered_sentences())
                ),
            )
        except SummaryFailure as failure:
            summary = None
            metadata = RagSummaryMetadata(
                mode="on", status="FALLBACK", fallback_reason=failure.reason
            )
        except Exception:
            logger.exception("unexpected document-summary failure")
            summary = None
            metadata = RagSummaryMetadata(
                mode="on", status="FALLBACK", fallback_reason="INTERNAL_ERROR"
            )
        response = self._response(
            _NO_PROSE_TEXT,
            executions=executions,
            transcript=messages,
            document_summary=summary,
        )
        return _DocSummaryStep(
            "response", response=response.model_copy(update={"rag_summary": metadata})
        )

    def _shadow_document_summary(
        self,
        executions: list[AdvisorToolExecution],
        messages: list[LLMMessage],
        deadline: float | None,
    ) -> RagSummaryMetadata | None:
        """``shadow`` mode: compute the summary on the side; never alters the response."""

        facts = self._document_summary_inputs(executions)
        if facts is None:
            return None
        try:
            summary = self._summarize_documents(facts, _user_question(messages), deadline)
            if summary.needs_more_tools:
                raise SummaryFailure("NEEDS_MORE_TOOLS")
            return RagSummaryMetadata(
                mode="shadow",
                status="SHADOW_VALID",
                summary_text=(
                    "INSUFFICIENT"
                    if summary.insufficient
                    else " ".join(summary.rendered_sentences())
                ),
            )
        except SummaryFailure as failure:
            return RagSummaryMetadata(
                mode="shadow", status="FALLBACK", fallback_reason=failure.reason
            )
        except Exception:
            logger.exception("unexpected document-summary failure")
            return RagSummaryMetadata(
                mode="shadow", status="FALLBACK", fallback_reason="INTERNAL_ERROR"
            )

    def _summarize_documents(
        self, facts: Any, question: str | None, deadline: float | None
    ) -> ValidatedSummary:
        if not question:
            raise SummaryFailure("NO_QUESTION")
        if len(facts.official_documents) != 1:
            raise SummaryFailure("MULTIPLE_SEARCHES")
        language = detect_response_language(question)
        if language is ResponseLanguage.MIXED:
            raise SummaryFailure("REGISTER_UNSUPPORTED")
        selected = select_document_excerpts(facts.official_documents[0].results, question=question)
        if not selected:
            raise SummaryFailure("NO_DISPLAYABLE_EXCERPTS")
        excerpts = [item.excerpt for item in selected]
        remaining = self._remaining_seconds(deadline)
        if remaining is not None and remaining <= 0:
            raise SummaryFailure("DEADLINE")
        request = GenerationRequest(
            messages=[
                LLMMessage(role=MessageRole.SYSTEM, content=SUMMARY_SYSTEM_PROMPT),
                LLMMessage(
                    role=MessageRole.USER,
                    content=build_summary_user_message(question, language.value, excerpts),
                ),
            ],
            tools=[],
            max_tokens=self._limits.max_tokens_for(AdvisorGenerationPhase.FINAL) or 1024,
            timeout_seconds=remaining,
            thinking=self._limits.thinking_for(AdvisorGenerationPhase.FINAL),
        )
        prepared = prepare_generation_request(request, self._context_policy)
        self._observe_context_budget(prepared.decision)
        if prepared.request is None:
            raise SummaryFailure("CONTEXT_BUDGET")
        try:
            response = self._generate(prepared.request)
        except ProviderTimeoutError:
            raise SummaryFailure("PROVIDER_TIMEOUT") from None
        except Exception:
            raise SummaryFailure("PROVIDER_ERROR") from None
        if self._deadline_expired(deadline):
            raise SummaryFailure("DEADLINE")
        if response.tool_calls:
            raise SummaryFailure("SUMMARY_NOT_JSON")
        return parse_and_validate_summary(response.content, excerpts, language.value)

    def _request_plan(self, inputs: Any, deadline: float | None) -> str | None:
        remaining = self._remaining_seconds(deadline)
        if remaining is not None and remaining <= 0:
            raise CompositionFailure("DEADLINE")
        request = GenerationRequest(
            messages=[
                LLMMessage(role=MessageRole.SYSTEM, content=PLAN_SYSTEM_PROMPT),
                LLMMessage(role=MessageRole.USER, content=inputs.catalog_json),
            ],
            tools=[],
            max_tokens=self._limits.max_tokens_for(AdvisorGenerationPhase.FINAL) or 1536,
            timeout_seconds=remaining,
            thinking=self._limits.thinking_for(AdvisorGenerationPhase.FINAL),
        )
        prepared = prepare_generation_request(request, self._context_policy)
        self._observe_context_budget(prepared.decision)
        if prepared.request is None:
            raise CompositionFailure("CONTEXT_BUDGET")
        try:
            plan_response = self._generate(prepared.request)
        except Exception:
            raise CompositionFailure("PROVIDER_ERROR") from None
        if self._deadline_expired(deadline):
            raise CompositionFailure("DEADLINE")
        if plan_response.tool_calls:
            raise CompositionFailure("PLAN_NOT_JSON")
        return plan_response.content

    def _composition_not_applicable(
        self,
        facts: Any,
        executions: list[AdvisorToolExecution],
        question: str | None,
    ) -> str | None:
        if not question:
            return "NO_QUESTION"
        if not executions:
            return "NO_TOOLS"
        if any(e.status != "executed" for e in executions):
            return "TOOL_NOT_EXECUTED"
        allowed = self._composition_policy.tools & COMPOSABLE_TOOLS
        if any(e.tool_name not in allowed for e in executions):
            return "TOOL_NOT_COMPOSED"
        if facts.official_documents:
            return "DOCUMENT_FACTS"
        fact_count = (
            len(facts.eligibility)
            + len(facts.course_information)
            + len(facts.degree_audit)
            + len(facts.semester_basket)
        )
        if fact_count != len(executions):
            return "UNPROJECTED_RESULT"
        return None

    def _generate(self, request: GenerationRequest) -> GenerationResponse:
        response = self._llm_service.generate(request)
        if not isinstance(response, GenerationResponse):
            raise InvalidProviderResponseError
        return response

    @staticmethod
    def _response(
        text: str,
        *,
        executions: list[AdvisorToolExecution],
        transcript: list[LLMMessage],
        notice: str | None = None,
        document_summary: ValidatedSummary | None = None,
    ) -> AdvisorResponse:
        legacy_name, legacy_result = _legacy_tool_fields(executions)
        academic_facts = build_advisor_academic_facts(executions)
        question = _user_question(transcript)
        candidate_text = text.strip() if isinstance(text, str) else ""
        if not candidate_text:
            candidate_text = "No generated explanation was provided."
        tool_errors = _tool_error_contexts(executions)
        rendered_notice = (
            None if _notice_matches_tool_error(notice, executions) else notice
        )
        rendered = render_advisor_response(
            academic_facts,
            question=question or "Academic advising request",
            failed_tool_names=tuple(
                dict.fromkeys(
                    execution.tool_name
                    for execution in executions
                    if execution.status in {"failed", "rejected"}
                )
            ),
            tool_errors=tool_errors,
            notice=rendered_notice,
            generated_text=candidate_text,
            document_summary=document_summary,
        )
        _, grounding = protect_advisor_text(candidate_text, academic_facts)
        if _documents_only_with_evidence(academic_facts):
            # The served text is the deterministic excerpt rendering (optionally a
            # validated summary), never the model's free prose, so its grounding
            # cannot depend on what the model happened to write.
            grounding = AdvisorGroundingAssessment(status="GROUNDED")
        return AdvisorResponse(
            text=rendered.text,
            tool_name=legacy_name,
            tool_result=legacy_result,
            requires_human_review=any(
                _requires_human_review(execution.result)
                for execution in executions
                if execution.status != "rejected"
            ),
            tool_executions=list(executions),
            transcript=_safe_response_transcript(transcript),
            academic_facts=academic_facts,
            rendered_verdicts=list(rendered.verdicts),
            supplementary_explanation=rendered.supplementary_explanation,
            grounding=grounding,
        )

    @classmethod
    def _provider_failure(
        cls,
        error: LLMProviderError,
        *,
        executions: list[AdvisorToolExecution],
        transcript: list[LLMMessage],
    ) -> AdvisorResponse:
        if isinstance(error, ProviderTimeoutError):
            text = "The advisor service timed out before it could complete the request."
        elif isinstance(error, ProviderUnavailableError):
            text = (
                "The advisor service is currently unavailable. Please try again later."
            )
        elif isinstance(error, InvalidProviderResponseError):
            text = "The advisor service returned an invalid response."
        elif isinstance(error, ProviderExecutionError):
            text = "The advisor service could not complete the request."
        else:
            text = "The advisor service could not safely complete the request."
        return cls._response(
            text,
            executions=executions,
            transcript=transcript,
            notice=text,
        ).model_copy(update={"provider_failure": True})

    @classmethod
    def _internal_failure(
        cls,
        *,
        executions: list[AdvisorToolExecution],
        transcript: list[LLMMessage],
    ) -> AdvisorResponse:
        return cls._response(
            "The advisor could not safely complete the request.",
            executions=executions,
            transcript=transcript,
            notice="The advisor could not safely complete the request.",
        ).model_copy(update={"provider_failure": True})


# "Can I take it?" is short; a longer message usually says which course it means.
_MAX_UNNAMED_COURSE_WORDS = 8


_ASKS = re.compile(
    r"[?؟]|^\W*(?:can|could|may|should|what|how|when|where|which|why|who|is|are|am|do|does|will|check|tell|explain|show)\b"
    r"|(?<!\w)(?:عايزه?|عاوزه?|ينفع|[اأ]قدر|ممكن|[اإ]زاي|[اإ]يه|كام|[اإ]مت[ىي]|ليه|هل|راجع|شوف|وريني)(?!\w)",
    re.IGNORECASE,
)
# What the documents can answer; "a course next term" is not one of them.
_BYLAW_TOPIC = re.compile(
    r"\b(?:bylaws?|regulations?|polic(?:y|ies)|rules?|training|project|thesis|honou?rs?|transfer|incomplete|"
    r"grad(?:e|es|ing)|points?|gpa|levels?|electives?|advisor|certificate|excuses?|summer)\b|"
    r"لا[ئي]ح[ةه]|قاعد[ةه]|قواعد|تدريب|مشروع|شرف|تحويل|[اأ]حو[ّ]?ل|تقدير|معدل|مستوى|عذر|[اأ]عذار|شهاد[ةه]",
    re.IGNORECASE,
)


def _default_lookup(question: str, hint: str | None, content: str | None) -> ToolCall | None:
    """The tool an academic question needs, chosen by the course codes in it."""

    if (
        not _ASKS.search(question)
        or detect_official_approval_pressure(question)
        or refers_to_unspecified_course(question)
        or scope_boundary_kind(question, content) is not None
    ):
        return None
    codes = list(dict.fromkeys([*named_course_codes(question), *hinted_courses(hint)]))
    if len(codes) == 1:
        name, arguments = "check_course_eligibility", {"course_code": codes[0]}
    elif codes:
        name, arguments = "check_semester_basket", {"course_codes": codes}
    elif _BYLAW_TOPIC.search(question) or is_important_topic(question):
        name, arguments = "search_official_documents", {"query": question}
    else:
        return None
    return ToolCall(call_id="backend-lookup", name=name, arguments=arguments)


def _with_other_course_name(
    question: str, answer: AdvisorResponse, named: dict[str, str]
) -> AdvisorResponse:
    """ "CSE244 Operating Systems": the code decides, and the answer says so."""

    typed = named_course_codes(question)
    checked = [v for v in answer.rendered_verdicts if v.course_code and v.course_name]
    if len(typed) != 1 or not named or {v.course_code for v in checked} != set(typed):
        return answer
    note = other_course_name_text(
        typed[0], checked[0].course_name or "", list(named.items()), detect_response_language(question)
    )
    return answer.model_copy(update={"text": f"{note}\n\n{answer.text}"})


def _with_answer_notes(
    question: str, answer: AdvisorResponse, what_is_left: Callable[[], str | None]
) -> AdvisorResponse:
    """Say what the answer leaves out: a course it skipped, or where the full list is."""

    language = detect_response_language(question)
    executed = [e for e in answer.tool_executions if e.status == "executed"]
    notes: list[str] = []
    if any(e.tool_name == "check_semester_basket" for e in executed):
        checked = _canonical_json([[e.arguments, e.result] for e in executed]).casefold()
        skipped = [c for c in named_course_codes(question) if c.casefold() not in checked]
        if skipped:
            notes.append(skipped_courses_text(skipped, language))
    if any(e.tool_name == "degree_audit" for e in executed):
        left = what_is_left()
        if left:
            notes.append(left)
        notes.append(degree_progress_text(language))
    if not notes:
        return answer
    return answer.model_copy(update={"text": "\n".join([answer.text, *notes])})


# Neutral text used where no model prose exists (F3 two-call path); it is never
# displayed because verdicts exist whenever composition is eligible.
_NO_PROSE_TEXT = "The advisor returned no answer."


def _documents_only_with_evidence(facts: Any) -> bool:
    return bool(
        facts.official_documents
        and all(f.evidence_available for f in facts.official_documents)
        and not (
            facts.eligibility
            or facts.course_information
            or facts.degree_audit
            or facts.semester_basket
        )
    )


@dataclass(frozen=True, slots=True)
class _DocSummaryStep:
    kind: str  # "response" | "more_tools" | "continue"
    response: AdvisorResponse | None = None


@dataclass(frozen=True, slots=True)
class _CompositionStep:
    kind: str  # "response" | "more_tools" | "continue"
    response: AdvisorResponse | None = None
    meta: CompositionMetadata | None = None


@dataclass(frozen=True, slots=True)
class _BatchValidation:
    calls: list[tuple[ToolCall, BaseModel, tuple[str, str]]] = field(
        default_factory=list
    )
    rejection: tuple[str, str] | None = None
    errors: dict[str, tuple[str, str]] | None = None
    repairable_call_ids: frozenset[str] = frozenset()


def _normalize_tool_calls(
    tool_calls: list[ToolCall], *, round_index: int
) -> list[ToolCall]:
    normalized: list[ToolCall] = []
    used_ids: set[str] = set()
    for index, call in enumerate(tool_calls, start=1):
        call_id = call.call_id or f"call-{round_index}-{index}"
        if call_id in used_ids:
            suffix = 2
            candidate = f"{call_id}-{suffix}"
            while candidate in used_ids:
                suffix += 1
                candidate = f"{call_id}-{suffix}"
            call_id = candidate
        used_ids.add(call_id)
        normalized.append(
            ToolCall(call_id=call_id, name=call.name, arguments=call.arguments)
        )
    return normalized


def _generation_is_incomplete(response: GenerationResponse) -> bool:
    """Recognize bounded provider completion reasons without parsing prose."""

    reason = (response.finish_reason or "").casefold().strip()
    return reason in {"length", "max_tokens", "max_output_tokens", "incomplete"}


def _trusted_argument_paths(value: Any, *, path: str = "") -> tuple[str, ...]:
    """Return paths that attempt to provide backend-owned academic context."""

    found: list[str] = []
    if isinstance(value, Mapping):
        for raw_key, nested in value.items():
            key = str(raw_key)
            current_path = f"{path}.{key}" if path else key
            if _normalize_argument_key(key) in _TRUSTED_CONTEXT_ARGUMENT_KEYS:
                found.append(current_path)
            found.extend(_trusted_argument_paths(nested, path=current_path))
    elif isinstance(value, (list, tuple)):
        for index, nested in enumerate(value):
            found.extend(_trusted_argument_paths(nested, path=f"{path}[{index}]"))
    return tuple(found)


def _normalize_argument_key(value: str) -> str:
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value)
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").casefold()


def _validate_course_code_argument(
    tool_name: str,
    arguments: Mapping[str, Any],
) -> None:
    """Reject malformed course-code shapes before any tool side effect."""

    if tool_name == "check_semester_basket":
        values = arguments.get("course_codes")
        if not isinstance(values, list):
            return
        try:
            for value in values:
                normalize_course_code(value, available_codes=())
        except (TypeError, ValueError):
            raise ToolMalformedCourseCodeError(tool_name) from None
        return
    if tool_name not in {"check_course_eligibility", "get_course_information"}:
        return
    if "course_code" not in arguments:
        return
    try:
        normalize_course_code(arguments["course_code"], available_codes=())
    except (TypeError, ValueError):
        raise ToolMalformedCourseCodeError(tool_name) from None


def _repair_feedback(result: dict[str, Any], call_id: str) -> dict[str, Any]:
    """Add bounded provider feedback without changing the public error result."""

    return {
        **result,
        "repair": {
            "allowed": True,
            "failed_call_id": call_id,
            "instruction": (
                "Correct only this failed tool call and do not repeat successful calls."
            ),
        },
    }


def _safe_rejected_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Keep rejected-call records free of trusted-context values."""

    if _trusted_argument_paths(arguments):
        return {}
    safe_keys = {
        "course_code",
        "course_codes",
        "document_types",
        "query",
    }
    return {
        key: _safe_argument_value(arguments[key])
        for key in sorted(arguments)
        if key in safe_keys
    }


def _safe_response_transcript(transcript: list[LLMMessage]) -> list[LLMMessage]:
    """Redact backend-owned argument values from the returned transcript copy."""

    safe_messages: list[LLMMessage] = []
    for message in transcript:
        if message.role is not MessageRole.ASSISTANT or not message.tool_calls:
            safe_messages.append(message)
            continue
        safe_calls = [
            ToolCall(
                call_id=call.call_id,
                name=call.name,
                arguments=(
                    {} if _trusted_argument_paths(call.arguments) else call.arguments
                ),
            )
            for call in message.tool_calls
        ]
        safe_messages.append(
            LLMMessage(
                role=message.role,
                content=message.content,
                tool_calls=safe_calls,
            )
        )
    return safe_messages


def _safe_argument_value(value: Any) -> Any:
    if isinstance(value, str):
        return value[:300]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, list):
        return [_safe_argument_value(item) for item in value[:20]]
    if isinstance(value, Mapping):
        return {
            str(key): _safe_argument_value(item)
            for key, item in value.items()
            if not _trusted_argument_paths({key: item})
        }
    return None


def _first_error_message(
    errors: dict[str, tuple[str, str]] | None,
    executions: list[AdvisorToolExecution],
) -> str:
    if errors:
        first_error = next(iter(errors.values()))
        return first_error[1]
    for execution in executions:
        result = execution.result
        if isinstance(result, Mapping):
            error = result.get("error")
            if isinstance(error, Mapping) and isinstance(error.get("message"), str):
                return error["message"]
    return "The academic tools could not complete safely."


def _model_arguments(arguments: BaseModel) -> dict[str, Any]:
    return arguments.model_dump(mode="json", exclude_none=False)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _serialize_tool_result(tool_result: dict[str, Any]) -> str:
    return _canonical_json(tool_result)


def _budget_reason(
    *,
    tool_rounds: int,
    total_executions: int,
    limits: AdvisorOrchestrationLimits,
) -> tuple[str, str]:
    if tool_rounds >= limits.max_tool_rounds:
        return (
            "TOOL_ROUND_LIMIT_EXCEEDED",
            "The advisor reached the tool round limit for this request.",
        )
    if total_executions >= limits.max_tool_executions:
        return (
            "TOOL_EXECUTION_LIMIT_EXCEEDED",
            "The advisor reached the tool execution limit for this request.",
        )
    return (
        "TOOL_EXECUTION_DISABLED",
        "The advisor could not safely process another tool call.",
    )


def _legacy_tool_fields(
    executions: list[AdvisorToolExecution],
) -> tuple[str | None, dict[str, Any] | None]:
    actual = [
        execution
        for execution in executions
        if execution.status in {"executed", "failed"}
    ]
    if len(actual) == 1:
        return actual[0].tool_name, actual[0].result
    if not actual and len(executions) == 1:
        return executions[0].tool_name, executions[0].result
    return None, None


def _requires_human_review(tool_result: dict[str, Any] | None) -> bool:
    if tool_result is None:
        return False
    if tool_result.get("requires_human_review") is True:
        return True
    for key in ("status", "decision", "outcome"):
        value = tool_result.get(key)
        if isinstance(value, str) and value.upper() in {
            "INDETERMINATE",
            "HUMAN_REVIEW_REQUIRED",
        }:
            return True
    return False


def _user_question(transcript: list[LLMMessage]) -> str | None:
    """Return the CURRENT (last) user message.

    With conversation history the transcript holds earlier user messages too;
    language selection and privacy/scope refusals must follow the current turn.
    """

    for message in reversed(transcript):
        if message.role is MessageRole.USER and message.content and message.content.strip():
            return message.content
    return None


def _tool_error_contexts(
    executions: list[AdvisorToolExecution],
) -> tuple[ToolErrorContext, ...]:
    """Build bounded response-layer error contexts from sanitized executions."""

    contexts: list[ToolErrorContext] = []
    seen: set[tuple[str, str, str | None]] = set()
    for execution in executions:
        if execution.status not in {"failed", "rejected"}:
            continue
        result = execution.result if isinstance(execution.result, Mapping) else {}
        error = result.get("error") if isinstance(result, Mapping) else None
        code = error.get("code") if isinstance(error, Mapping) else None
        if not isinstance(code, str) or not code.strip():
            code = "TOOL_FAILED"
        course_code = None
        if code == "COURSE_NOT_FOUND":
            course_code = _safe_course_code(execution.arguments.get("course_code"))
            if course_code is None and isinstance(error, Mapping):
                named = error.get("course_codes")
                course_code = ", ".join(named) or None if isinstance(named, list) else None
        key = (execution.tool_name, code, course_code)
        if key in seen:
            continue
        seen.add(key)
        contexts.append(
            ToolErrorContext(
                tool_name=execution.tool_name,
                code=code,
                course_code=course_code,
            )
        )
    return tuple(contexts)


def _notice_matches_tool_error(
    notice: str | None,
    executions: list[AdvisorToolExecution],
) -> bool:
    if not isinstance(notice, str) or not notice.strip():
        return False
    normalized_notice = notice.strip()
    for execution in executions:
        if execution.status not in {"failed", "rejected"}:
            continue
        result = execution.result
        if not isinstance(result, Mapping):
            continue
        error = result.get("error")
        if isinstance(error, Mapping) and error.get("message") == normalized_notice:
            return True
    return False


def _safe_course_code(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        return None
    try:
        normalized = normalize_course_code(value, available_codes=())
    except (TypeError, ValueError):
        return None
    if not re.fullmatch(r"[A-Za-z]{2,8}[0-9]{1,6}", normalized):
        return None
    return normalized


def _safe_tool_error(
    error: ToolError,
    *,
    tool_name: str | None = None,
) -> tuple[str, str]:
    if isinstance(error, ToolCourseNotFoundError):
        return (
            "COURSE_NOT_FOUND",
            "The requested course was not found in the trusted scoped academic data.",
        )
    if isinstance(error, ToolMalformedCourseCodeError):
        return (
            "MALFORMED_COURSE_CODE",
            "The course code has an invalid format.",
        )
    if isinstance(error, ToolAcademicDataIncompleteError):
        return (
            "ACADEMIC_DATA_INCOMPLETE",
            "Required academic coverage is incomplete for this operation.",
        )
    if isinstance(error, UnknownToolError):
        return (
            "UNKNOWN_TOOL",
            "The requested tool is an unknown tool or unavailable.",
        )
    if isinstance(error, ToolArgumentValidationError):
        return (
            "INVALID_TOOL_ARGUMENTS",
            "The academic request contained invalid tool arguments.",
        )
    if isinstance(error, ToolDataUnavailableError):
        return (
            "TOOL_DATA_UNAVAILABLE",
            "Required academic data is unavailable.",
        )
    if isinstance(error, ToolContextRequiredError):
        return (
            "TRUSTED_CONTEXT_UNAVAILABLE",
            "Trusted student context is unavailable.",
        )
    if isinstance(error, ToolExecutionError):
        if tool_name == "search_official_documents":
            return (
                "RAG_RETRIEVAL_FAILED",
                "Official-document retrieval could not be completed.",
            )
        return (
            "TOOL_EXECUTION_FAILED",
            "The academic tool could not complete safely.",
        )
    return (
        "TOOL_FAILED",
        "The academic tool could not complete safely.",
    )


__all__ = ["AdvisorOrchestrationLimits", "AdvisorOrchestrator"]
