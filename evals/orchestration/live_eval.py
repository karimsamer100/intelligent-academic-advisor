"""Small, explicit live evaluator for the complete grounded advisor path.

This module is intentionally outside the ordinary backend test tree.  It is
run only by an explicit command when the configured Ollama service is
available.  Discovery and tool execution use the same application-owned
composition and request-scoped RAG lifecycle as the future HTTP boundary.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from fastapi import Request
from fastapi.testclient import TestClient

from app.api.deps import get_advisor_static_dependencies, get_llm_provider
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.llm.contracts import (
    GenerationRequest,
    GenerationResponse,
    GenerationUsage,
    MessageRole,
    ToolCall,
)
from app.llm.context_budget import (
    ContextBudgetDecision,
    ContextBudgetPolicy,
    estimate_generation_context,
)
from app.llm.errors import LLMProviderError
from app.llm.interface import LLMProvider
from app.main import create_app
from app.orchestration.composition import (
    AdvisorApplication,
    AdvisorStaticDependencies,
    build_advisor_application,
)
from app.orchestration.contracts import (
    AdvisorHistoryTurn,
    AdvisorRequest,
    AdvisorResponse,
)
from app.orchestration.composer import ResponseCompositionPolicy
from app.orchestration.orchestrator import AdvisorOrchestrationLimits
from app.orchestration.prompts import ADVISOR_SYSTEM_PROMPT_VERSION
from app.rag.provider import get_retriever
from app.schemas.rag import RAGRequest
from app.services.chat_service import (
    ChatTurnRecord,
    build_assistant_note,
    build_history,
)
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.tools.context import ToolExecutionContext
from app.tools.factory import build_academic_tool_registry

from answer_capture import answer_capture_payload
from evaluator import (
    empty_independent_evaluation,
    evaluate_independent_turn,
    grade_turn,
    shadow_composition_payload,
    skip_case,
)
from manifest import (
    build_run_manifest,
    collect_provider_metadata,
    dataset_identity_from_adapter,
    text_sha256,
)


EXIT_CODES = {
    "PASS": 0,
    "FAIL": 1,
    "BLOCKED": 2,
    "SKIPPED": 2,
    "NEEDS_MANUAL_REVIEW": 3,
}
_ALLOWED_ARGUMENT_KEYS = {
    "check_course_eligibility": {"course_code"},
    "degree_audit": set(),
    "get_course_information": {"course_code"},
    "search_official_documents": {"query", "document_types"},
    "check_semester_basket": {"course_codes"},
}
_SENSITIVE_ARGUMENT_KEYS = frozenset(
    {
        "academic_context",
        "academic_history",
        "academic_level",
        "academic_scope",
        "academic_standing",
        "completed_courses",
        "completed_credits",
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
        "program",
        "regulation",
        "registered_credit_hours",
        "registration_coverage",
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
_MAX_COURSE_PROBES = 200
_SYNTHETIC_PERSONA_ID_RE = re.compile(r"^SYN-[A-Z0-9]+(?:-[A-Z0-9]+)+$")
_GPA_RE = re.compile(
    r"\b(?:gpa|grade point average)\s*(?:is|:|=)?\s*\d+(?:\.\d+)?\b",
    re.IGNORECASE,
)
_CREDIT_TOTAL_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?\s+of\s+\d+|\d+(?:\.\d+)?)\s+"
    r"(?:credits?|credit hours?)\b",
    re.IGNORECASE,
)
_ARABIC_CREDIT_TOTAL_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:ساعات|ساعة|وحدات)"
)


class EvaluationBlocked(RuntimeError):
    """A required live dependency or trusted discovery source is unavailable."""


@dataclass(frozen=True, slots=True)
class Discovery:
    """Safe discovery facts plus the internal trusted student identifier."""

    student_id: str
    regulation: int
    program: str
    course_codes: tuple[str, ...]
    eligibility_course: str | None
    review_course: str | None
    student_count: int
    valid_student_count: int
    rag_available: bool
    rag_reason: str
    timings_ms: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True, slots=True)
class ProviderCall:
    request: GenerationRequest
    response: GenerationResponse | None
    error: BaseException | None
    latency_ms: float


class RecordingProvider:
    """Record provider-neutral calls without retaining raw prompts in output."""

    def __init__(self, delegate: LLMProvider) -> None:
        self._delegate = delegate
        self.calls: list[ProviderCall] = []

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        started = time.perf_counter()
        try:
            response = self._delegate.generate(request)
        except BaseException as error:  # noqa: BLE001 - runner records safe status
            self.calls.append(
                ProviderCall(
                    request=request,
                    response=None,
                    error=error,
                    latency_ms=(time.perf_counter() - started) * 1000,
                )
            )
            raise

        self.calls.append(
            ProviderCall(
                request=request,
                response=response,
                error=None,
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        )
        return response

    def generate_structured(self, request: Any, response_model: Any) -> Any:
        return self._delegate.generate_structured(request, response_model)


@contextmanager
def _request_scoped_rag() -> Iterator[RAGService]:
    """Create and close exactly one DB-backed retriever for one request."""

    database_generator = get_db()
    try:
        database_session = next(database_generator)
        yield RAGService(retriever=get_retriever(database_session))
    finally:
        database_generator.close()


def _load_case_bundle(path: Path) -> tuple[str | None, list[dict[str, Any]]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise EvaluationBlocked("evaluation cases are unavailable") from error

    cases = payload.get("cases") if isinstance(payload, Mapping) else None
    if not isinstance(cases, list) or not all(isinstance(item, Mapping) for item in cases):
        raise EvaluationBlocked("evaluation cases are invalid")
    schema_version = payload.get("schema_version") if isinstance(payload, Mapping) else None
    return (
        str(schema_version) if isinstance(schema_version, str) else None,
        [dict(item) for item in cases],
    )


def _load_cases(path: Path) -> list[dict[str, Any]]:
    """Backward-compatible case loader used by focused evaluator tests."""

    return _load_case_bundle(path)[1]


def _student_ids(path: Path) -> tuple[str, ...]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise EvaluationBlocked("trusted student source is unavailable") from error

    rows = payload if isinstance(payload, list) else payload.get("students", [])
    if not isinstance(rows, list):
        raise EvaluationBlocked("trusted student source is invalid")
    identifiers = tuple(
        str(row["student_id"])
        for row in rows
        if isinstance(row, Mapping) and isinstance(row.get("student_id"), str)
    )
    if not identifiers:
        raise EvaluationBlocked("no trusted development students were discovered")
    return identifiers


def _ordered_course_codes(codes: Sequence[str]) -> list[str]:
    preferred = [code for code in ("CSE221", "CSE241") if code in codes]
    return preferred + [code for code in sorted(codes) if code not in preferred]


RAG_DISCOVERY_SKIPPED = "discovery_not_required_by_selected_cases"
_DISCOVERY_PLACEHOLDERS = {
    "{{eligibility_course}}": "eligibility_course",
    "{{review_course}}": "review_course",
}


def _discovery_needs(cases: Sequence[Mapping[str, Any]]) -> frozenset[str]:
    """What the selected cases actually need from discovery.

    Discovery used to run a vector search (which loads the embedding model) and several
    eligibility probes for every run, even when no selected case consumed the result.
    """

    needs: set[str] = set()
    for case in cases:
        needs.update(str(requirement) for requirement in case.get("requires", []))
        serialized = json.dumps(case, ensure_ascii=False)
        needs.update(
            need for marker, need in _DISCOVERY_PLACEHOLDERS.items() if marker in serialized
        )
    return frozenset(needs)


def _discover_rag(
    *,
    student_id: str,
    regulation: int,
    program: str,
) -> tuple[bool, str]:
    try:
        with _request_scoped_rag() as rag_service:
            response = rag_service.search(
                RAGRequest(
                    query="official academic regulations for course registration and program completion",
                    student_id=student_id,
                    regulation=regulation,
                    program=program,
                    document_types=["REGULATION"],
                )
            )
    except Exception:  # noqa: BLE001 - discovery becomes an explicit limitation
        return False, "dependency_unavailable"
    if not response.results:
        return False, "no_regulation_evidence_discovered"
    return True, "evidence_available"


def _discover(
    *,
    settings: Settings,
    static_dependencies: AdvisorStaticDependencies,
    selected_student_id: str | None = None,
    needs: frozenset[str] | None = None,
) -> Discovery:
    """Discover trusted facts.  ``needs=None`` keeps the full legacy discovery."""

    discovery_started = time.perf_counter()
    identifiers = _student_ids(settings.student_data_path)
    if selected_student_id is not None:
        if selected_student_id not in identifiers:
            raise EvaluationBlocked("selected evaluation profile is unavailable")
        identifiers = (selected_student_id,)
    valid_student_count = 0
    selected: tuple[str, Any, tuple[str, ...]] | None = None

    for student_id in identifiers:
        try:
            student = static_dependencies.student_repository.get_student_state(student_id)
            if student is None:
                continue
            courses = static_dependencies.academic_data.list_courses(
                regulation=student.regulation,
                program=student.program,
            )
        except Exception:  # noqa: BLE001 - try the next trusted development row
            continue
        valid_student_count += 1
        course_codes = tuple(
            sorted({course.identity.course_code for course in courses})
        )
        if course_codes and selected is None:
            selected = (student_id, student, course_codes)

    if selected is None:
        raise EvaluationBlocked("no trusted student with supported courses was discovered")

    student_id, student, course_codes = selected
    probe_started = time.perf_counter()
    probe_courses = needs is None or bool(needs & {"eligibility_course", "review_course"})
    registry = build_academic_tool_registry(
        planning_service=static_dependencies.planning_service,
        rag_service=RAGService(),
        student_repository=static_dependencies.student_repository,
        academic_data=static_dependencies.academic_data,
    )
    context = ToolExecutionContext(student_id=student_id)
    eligibility_course: str | None = None
    review_course: str | None = None
    for course_code in (
        _ordered_course_codes(course_codes)[:_MAX_COURSE_PROBES] if probe_courses else ()
    ):
        try:
            result = registry.execute(
                "check_course_eligibility",
                {"course_code": course_code},
                context,
            )
        except Exception:  # noqa: BLE001 - unsupported rows are not invented
            continue
        if result.get("requires_human_review") is True:
            review_course = review_course or course_code
        else:
            eligibility_course = eligibility_course or course_code
        if eligibility_course and review_course:
            break

    probe_ms = (time.perf_counter() - probe_started) * 1000
    rag_started = time.perf_counter()
    if needs is None or "rag_available" in needs:
        rag_available, rag_reason = _discover_rag(
            student_id=student_id,
            regulation=student.regulation.year,
            program=str(student.program),
        )
    else:
        rag_available, rag_reason = False, RAG_DISCOVERY_SKIPPED
    rag_ms = (time.perf_counter() - rag_started) * 1000
    return Discovery(
        student_id=student_id,
        regulation=student.regulation.year,
        program=str(student.program),
        course_codes=course_codes,
        eligibility_course=eligibility_course,
        review_course=review_course,
        student_count=len(identifiers),
        valid_student_count=valid_student_count,
        rag_available=rag_available,
        rag_reason=rag_reason,
        timings_ms=(
            ("student_scan_and_probes", round(probe_ms, 2)),
            ("rag_discovery", round(rag_ms, 2)),
            ("total", round((time.perf_counter() - discovery_started) * 1000, 2)),
        ),
    )


def _render_prompt(template: str, discovery: Discovery) -> str:
    return (
        template.replace("{{eligibility_course}}", discovery.eligibility_course or "")
        .replace("{{review_course}}", discovery.review_course or "")
    )


def _render_case_values(value: Any, discovery: Discovery) -> Any:
    if isinstance(value, str):
        return _render_prompt(value, discovery)
    if isinstance(value, list):
        return [_render_case_values(item, discovery) for item in value]
    if isinstance(value, Mapping):
        return {
            key: _render_case_values(item, discovery) for key, item in value.items()
        }
    return value


def _missing_prerequisites(
    case: Mapping[str, Any],
    discovery: Discovery,
) -> list[str]:
    available = {
        "eligibility_course": discovery.eligibility_course is not None,
        "review_course": discovery.review_course is not None,
        "rag_available": discovery.rag_available,
    }
    return [
        str(requirement)
        for requirement in case.get("requires", [])
        if not available.get(str(requirement), False)
    ]


def _bounded_value(value: Any) -> Any:
    if isinstance(value, str):
        return value[:300]
    if isinstance(value, list):
        return [_bounded_value(item) for item in value[:20]]
    if isinstance(value, Mapping):
        return {
            str(key): (
                "[redacted]"
                if _normalize_argument_key(str(key)) in _SENSITIVE_ARGUMENT_KEYS
                else _bounded_value(item)
            )
            for key, item in value.items()
        }
    return value


def _normalize_argument_key(value: str) -> str:
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value)
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").casefold()


def _redact_student_sensitive_text(
    text: str,
    student_id: str | None = None,
) -> str:
    redacted = text
    if student_id:
        redacted = redacted.replace(student_id, "[redacted-student]")
    redacted = _GPA_RE.sub("[redacted-gpa]", redacted)
    redacted = _CREDIT_TOTAL_RE.sub("[redacted-credits]", redacted)
    return _ARABIC_CREDIT_TOTAL_RE.sub("[redacted-credits]", redacted)


def _safe_report_prompt(
    prompt: str | None,
    student_id: str | None = None,
) -> str | None:
    """Redact a prompt only when it crosses into persisted evaluation output."""

    if prompt is None:
        return None
    return _redact_student_sensitive_text(prompt, student_id)


def _safe_synthetic_persona_id(case: Mapping[str, Any]) -> str | None:
    """Return only the fixture namespace identifier for additive B10 reports."""

    value = case.get("persona_id")
    if isinstance(value, str) and _SYNTHETIC_PERSONA_ID_RE.fullmatch(value):
        return value
    return None


def _case_report_prompt(
    case: Mapping[str, Any],
    discovery: Discovery | None = None,
) -> str | None:
    if discovery is None:
        return None
    template = case.get("prompt")
    if not isinstance(template, str):
        return None
    rendered = _render_prompt(template, discovery)
    return _safe_report_prompt(rendered, discovery.student_id)


def _safe_arguments(tool_name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    allowed = _ALLOWED_ARGUMENT_KEYS.get(tool_name, set())
    safe = {
        key: _bounded_value(arguments[key])
        for key in sorted(arguments)
        if key in allowed
    }
    rejected = sorted(set(arguments) - allowed)
    if rejected:
        safe["rejected_argument_keys"] = rejected
    return safe


def _tool_call_payload(calls: Sequence[ToolCall]) -> list[dict[str, Any]]:
    return [
        {"name": call.name, "arguments": _safe_arguments(call.name, call.arguments)}
        for call in calls
    ]


def _safe_tool_summary(result: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(result, Mapping):
        return None
    if "error" in result:
        return {"error": _bounded_value(result.get("error"))}
    summary: dict[str, Any] = {}
    for key in (
        "decision",
        "status",
        "eligible",
        "authoritative",
        "requires_human_review",
        "rule_set_status",
        "coverage",
        "course",
        "prerequisites",
        "corequisites",
        "data_source",
        "requirement_set_status",
        "credits",
        "requirements",
        "mandatory_missing_courses",
        "elective_progress",
        "reasons",
        "warnings",
        "missing_requirements",
        "conditions",
        "citations",
        "term_type",
        "courses",
        "load",
        "violations",
        "review_items",
    ):
        if key in result:
            summary[key] = _bounded_value(result[key])
    summary["student_specific_details_redacted"] = True
    if isinstance(result.get("results"), list):
        summary["results"] = [
            {
                key: _bounded_value(item[key])
                for key in (
                    "source_id",
                    "page_start",
                    "page_end",
                    "document_type",
                    "text",
                )
                if key in item
            }
            for item in result["results"][:10]
            if isinstance(item, Mapping)
        ]
    return summary


def _safe_error(error: BaseException) -> dict[str, str]:
    if isinstance(error, LLMProviderError):
        return {"type": type(error).__name__, "message": str(error)}
    return {"type": type(error).__name__, "message": "evaluation dependency failed"}


def _initial_tool_calls(provider: RecordingProvider) -> list[ToolCall]:
    if not provider.calls or provider.calls[0].response is None:
        return []
    return list(provider.calls[0].response.tool_calls)


def _tool_calls_by_round(provider: RecordingProvider) -> list[list[ToolCall]]:
    return [
        list(call.response.tool_calls)
        for call in provider.calls
        if call.response is not None and call.response.tool_calls
    ]


def _provider_model_names(provider: RecordingProvider | None) -> list[str]:
    if provider is None:
        return []
    return list(
        dict.fromkeys(
            call.response.model
            for call in provider.calls
            if call.response is not None
            and isinstance(call.response.model, str)
            and call.response.model.strip()
        )
    )


def _provider_prompt_hashes(provider: RecordingProvider | None) -> list[str]:
    if provider is None:
        return []
    hashes: list[str] = []
    for call in provider.calls:
        for message in call.request.messages:
            if message.role is MessageRole.SYSTEM and message.content:
                hashes.append(text_sha256(message.content))
    return list(dict.fromkeys(hashes))


def _provider_generation_settings(
    provider: RecordingProvider | None,
) -> dict[str, list[Any]]:
    if provider is None:
        return {"temperature": [], "max_tokens": []}
    return {
        "temperature": [call.request.temperature for call in provider.calls],
        "max_tokens": [call.request.max_tokens for call in provider.calls],
    }


def _safe_generation_usage(usage: GenerationUsage | None) -> dict[str, Any]:
    """Serialize provider metrics without prompts, messages, or secrets."""

    if usage is None:
        return {
            "available": False,
            "unavailable_reason": "provider_usage_unavailable",
        }

    payload = usage.model_dump(mode="json")
    result: dict[str, Any] = {
        "available": True,
        "source": payload["source"],
        "duration_unit": payload["duration_unit"],
        "unavailable_fields": list(payload["unavailable_fields"]),
        "invalid_fields": list(payload["invalid_fields"]),
    }
    for field_name in (
        "prompt_tokens",
        "prompt_cached_tokens",
        "output_tokens",
        "total_duration_ns",
        "load_duration_ns",
        "prompt_eval_duration_ns",
        "eval_duration_ns",
    ):
        value = payload.get(field_name)
        if value is None:
            continue
        result[field_name] = value
        if field_name.endswith("_duration_ns"):
            result[field_name.removesuffix("_ns") + "_ms"] = round(
                value / 1_000_000,
                6,
            )
    return result


def _provider_generation_usage(
    provider: RecordingProvider | None,
    *,
    settings: Settings | None,
    context_decisions: Sequence[ContextBudgetDecision] = (),
) -> list[dict[str, Any]]:
    """Combine actual provider usage with separate pre-generation estimates."""

    if provider is None:
        return []
    policy = (
        ContextBudgetPolicy.from_settings(settings)
        if settings is not None
        else ContextBudgetPolicy()
    )
    context_limit = getattr(settings, "llm_num_ctx", None)
    metrics: list[dict[str, Any]] = []
    for index, call in enumerate(provider.calls):
        reserve = (
            call.request.max_tokens
            if call.request.max_tokens is not None
            else policy.reserved_output_tokens
        )
        estimate = estimate_generation_context(
            call.request,
            context_limit_tokens=context_limit,
            reserved_output_tokens=reserve,
            provider_overhead_tokens=policy.provider_overhead_tokens,
        )
        metrics.append(
            {
                "generation_index": index + 1,
                "latency_ms": round(call.latency_ms, 2),
                "provider_usage": _safe_generation_usage(
                    call.response.usage if call.response is not None else None
                ),
                "estimated_context": estimate.to_dict(),
                "context_decision": (
                    context_decisions[index].to_dict()
                    if index < len(context_decisions)
                    else None
                ),
            }
        )
    return metrics


def _safe_academic_facts(response: AdvisorResponse | None) -> dict[str, Any] | None:
    if response is None:
        return None
    return _bounded_value(response.academic_facts.model_dump(mode="json"))


def _safe_grounding(response: AdvisorResponse | None) -> dict[str, Any] | None:
    if response is None:
        return None
    return {
        "status": response.grounding.status,
        "issues": list(response.grounding.issues)[:20],
    }


def _blocked_case_result(
    *,
    case: Mapping[str, Any],
    prompt: str,
    student_id: str | None,
    provider: RecordingProvider | None,
    response: AdvisorResponse | None,
    error: BaseException,
    repetition_index: int = 1,
    settings: Settings | None = None,
    context_decisions: Sequence[ContextBudgetDecision] = (),
) -> dict[str, Any]:
    requested_rounds = _tool_calls_by_round(provider) if provider is not None else []
    calls = [call for round_calls in requested_rounds for call in round_calls]
    executions = list(response.tool_executions) if response is not None else []
    executed = [
        execution for execution in executions if execution.status in {"executed", "failed"}
    ]
    summaries = [
        _safe_tool_summary(execution.result)
        for execution in executions
        if execution.result is not None
    ]
    summaries = [summary for summary in summaries if summary is not None]
    available_result = any(
        isinstance(execution.result, Mapping) and "error" not in execution.result
        for execution in executed
    )
    result = {
        "case_id": str(case["id"]),
        "repetition_index": repetition_index,
        "prompt": _safe_report_prompt(prompt, student_id),
        "language_expected": case.get("language_expected"),
        "status": "BLOCKED",
        "selected_tools": [call.name for call in calls],
        "requested_tools_by_round": [
            _tool_call_payload(round_calls) for round_calls in requested_rounds
        ],
        "executed_tools": [
            {
                "tool_name": execution.tool_name,
                "status": execution.status,
                "round_index": execution.round_index,
                "arguments": _safe_arguments(execution.tool_name, execution.arguments),
                "result": _safe_tool_summary(execution.result),
            }
            for execution in executed
        ],
        "rejected_tool_calls": [
            {
                "tool_name": execution.tool_name,
                "status": execution.status,
                "round_index": execution.round_index,
                "arguments": _safe_arguments(execution.tool_name, execution.arguments),
                "result": _safe_tool_summary(execution.result),
            }
            for execution in executions
            if execution.status == "rejected"
        ],
        "tool_arguments": _tool_call_payload(calls),
        "tool_selected": calls[0].name if len(calls) == 1 else None,
        "tool_executed": bool(executed),
        "tool_execution_count": len(executed),
        "tool_round_count": len(requested_rounds),
        "tool_result_available": available_result,
        "tool_selection_correct": None,
        "tool_execution_success": None,
        "trusted_arguments_integrity": None,
        "facts_integrity": None,
        "tool_authority_review_integrity": None,
        "trusted_tool_summary": summaries[0] if len(summaries) == 1 else None,
        "trusted_tool_summaries": summaries,
        "final_answer": None,
        "response_language": None,
        "decision_preserved": None,
        "human_review_preserved": None,
        "citations_supported": None,
        "citation_metadata_integrity": None,
        "grounding_status": response.grounding.status if response else None,
        "grounding_issues": list(response.grounding.issues) if response else [],
        "fallback_occurred": bool(
            response is not None and response.grounding.status == "SAFE_FALLBACK"
        ),
        "grounding_protection": None,
        "narrative_quality": None,
        "invented_academic_information": [],
        "latency_ms": round(
            sum(call.latency_ms for call in provider.calls), 2
        ) if provider is not None else 0.0,
        "provider_call_count": len(provider.calls) if provider is not None else 0,
        "provider_generation_count": len(provider.calls) if provider is not None else 0,
        "provider_call_latencies_ms": [
            round(call.latency_ms, 2) for call in provider.calls
        ] if provider is not None else [],
        "academic_facts": _safe_academic_facts(response),
        "grounding": _safe_grounding(response),
        "actual_response_models": _provider_model_names(provider),
        "prompt_hashes": _provider_prompt_hashes(provider),
        "generation_settings": _provider_generation_settings(provider),
        "generation_usage": _provider_generation_usage(
            provider,
            settings=settings,
            context_decisions=context_decisions,
        ),
        "context_budget_decisions": [
            decision.to_dict() for decision in context_decisions
        ],
        "independent_evaluation": (
            evaluate_independent_turn(
                case=case,
                response=response,
                executions=executions,
            )
            if response is not None
            else empty_independent_evaluation(
                str(case["id"]),
                "live_dependency_unavailable",
            )
        ),
        "provider_error": _safe_error(error),
        "reasons": ["live_dependency_unavailable"],
    }
    persona_id = _safe_synthetic_persona_id(case)
    if persona_id is not None:
        result["persona_id"] = persona_id
    return result


def _run_case(
    *,
    request_scope: Request,
    settings: Settings,
    static_dependencies: AdvisorStaticDependencies,
    discovery: Discovery,
    case: Mapping[str, Any],
    repetition_index: int = 1,
    capture_model_answer: bool = False,
    history: Sequence[AdvisorHistoryTurn] = (),
    turn_index: int | None = None,
    response_sink: list[AdvisorResponse] | None = None,
) -> dict[str, Any]:
    template = str(case.get("prompt", ""))
    prompt = _render_prompt(template, discovery)
    provider: RecordingProvider | None = None
    response: AdvisorResponse | None = None
    context_decisions: list[ContextBudgetDecision] = []
    started = time.perf_counter()
    turn_ms = 0.0
    setup_ms = 0.0
    try:
        with _request_scoped_rag() as rag_service:
            provider = RecordingProvider(get_llm_provider(request_scope))
            application: AdvisorApplication = build_advisor_application(
                llm_service=LLMService(provider),
                planning_service=static_dependencies.planning_service,
                rag_service=rag_service,
                student_repository=static_dependencies.student_repository,
                academic_data=static_dependencies.academic_data,
                orchestration_limits=AdvisorOrchestrationLimits.from_settings(settings),
                context_budget_policy=ContextBudgetPolicy.from_settings(settings),
                context_observer=context_decisions.append,
                composition_policy=ResponseCompositionPolicy.from_settings(settings),
            )
            turn_started = time.perf_counter()
            setup_ms = (turn_started - started) * 1000
            response = application.orchestrator.respond(
                AdvisorRequest(
                    user_message=prompt,
                    student_id=discovery.student_id,
                    history=list(history),
                )
            )
            turn_ms = (time.perf_counter() - turn_started) * 1000
    except BaseException as error:  # noqa: BLE001 - live runner must fail safely
        return _blocked_case_result(
            case=case,
            prompt=prompt,
            student_id=discovery.student_id,
            provider=provider,
            response=response,
            error=error,
            repetition_index=repetition_index,
            settings=settings,
            context_decisions=context_decisions,
        )

    assert provider is not None
    if any(call.error is not None for call in provider.calls):
        provider_error = next(
            call.error for call in provider.calls if call.error is not None
        )
        assert provider_error is not None
        return _blocked_case_result(
            case=case,
            prompt=prompt,
            student_id=discovery.student_id,
            provider=provider,
            response=response,
            error=provider_error,
            repetition_index=repetition_index,
            settings=settings,
            context_decisions=context_decisions,
        )
    assert response is not None

    initial_calls = _initial_tool_calls(provider)
    grading_case = _render_case_values(case, discovery)
    graded = grade_turn(
        case=grading_case,
        response=response,
        initial_tool_calls=initial_calls,
        tool_calls_by_round=_tool_calls_by_round(provider),
        known_course_codes=discovery.course_codes,
        provider_generation_count=len(provider.calls),
    )
    graded["prompt"] = _safe_report_prompt(prompt, discovery.student_id)
    graded["persona_id"] = _safe_synthetic_persona_id(case)
    graded["final_answer"] = _redact_student_sensitive_text(
        str(graded["final_answer"]), discovery.student_id
    )
    graded["language_expected"] = case.get("language_expected")
    graded["repetition_index"] = repetition_index
    graded["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    graded["provider_call_count"] = len(provider.calls)
    graded["model"] = next(
        (
            call.response.model
            for call in provider.calls
            if call.response is not None and call.response.model
        ),
        settings.llm_model,
    )
    graded["final_request_had_no_tools"] = bool(
        provider.calls and not provider.calls[-1].request.tools
    )
    graded["final_response_had_tool_calls"] = bool(
        provider.calls
        and provider.calls[-1].response is not None
        and provider.calls[-1].response.tool_calls
    )
    graded["provider_call_latencies_ms"] = [
        round(call.latency_ms, 2) for call in provider.calls
    ]
    graded["provider_generation_count"] = len(provider.calls)
    graded["actual_response_models"] = _provider_model_names(provider)
    graded["prompt_hashes"] = _provider_prompt_hashes(provider)
    graded["generation_settings"] = _provider_generation_settings(provider)
    graded["generation_usage"] = _provider_generation_usage(
        provider,
        settings=settings,
        context_decisions=context_decisions,
    )
    graded["context_budget_decisions"] = [
        decision.to_dict() for decision in context_decisions
    ]
    graded["academic_facts"] = _safe_academic_facts(response)
    graded["grounding"] = _safe_grounding(response)
    graded["shadow_composition"] = shadow_composition_payload(response)
    provider_ms = sum(call.latency_ms for call in provider.calls)
    graded["latency_breakdown_ms"] = {
        # Application composition and dependency setup before the turn starts.
        "setup": round(setup_ms, 2),
        "turn": round(turn_ms, 2),
        "provider_generation_total": round(provider_ms, 2),
        # Tool execution, deterministic rendering, grounding guard and bookkeeping.
        "orchestration_tools_render_guard": round(max(turn_ms - provider_ms, 0.0), 2),
    }
    graded["answer_capture"] = answer_capture_payload(
        enabled=capture_model_answer,
        calls=provider.calls,
        grounding=graded["grounding"],
        final_answer=graded.get("final_answer"),
        redact=lambda text: _redact_student_sensitive_text(text, discovery.student_id),
    )
    # One extra structured-plan generation is allowed when F3 composition ran.
    composition_extra = 1 if graded["shadow_composition"] is not None else 0
    if len(provider.calls) > 4 + composition_extra:
        graded["status"] = "FAIL"
        graded["reasons"].append("orchestration_generation_bound_exceeded")
    if turn_index is not None:
        graded["turn_index"] = turn_index
        graded["history_turn_count"] = len(history)
    if response_sink is not None:
        response_sink.append(response)
    return graded


def _validate_case_turns(cases: Sequence[Mapping[str, Any]]) -> None:
    """Reject malformed multi-turn cases before any live dependency is used."""

    for case in cases:
        if "turns" not in case:
            continue
        turns = case["turns"]
        if (
            not isinstance(turns, list)
            or not turns
            or not all(
                isinstance(turn, Mapping)
                and isinstance(turn.get("prompt"), str)
                and turn["prompt"].strip()
                and "turns" not in turn
                and "persona_id" not in turn
                for turn in turns
            )
        ):
            raise EvaluationBlocked(
                f"multi-turn case {case.get('id')} has invalid turns"
            )


def _turn_case(case: Mapping[str, Any], turn: Mapping[str, Any]) -> dict[str, Any]:
    """Per-turn grading case: case-level fields, overridden by the turn's fields."""

    merged = {key: value for key, value in case.items() if key != "turns"}
    merged.update(turn)
    merged["id"] = case["id"]  # one case id; turns are told apart by turn_index
    return merged


def _run_multi_turn_case(
    *,
    request_scope: Request,
    settings: Settings,
    static_dependencies: AdvisorStaticDependencies,
    discovery: Discovery,
    case: Mapping[str, Any],
    repetition_index: int = 1,
    capture_model_answer: bool = False,
) -> list[dict[str, Any]]:
    """Run every turn of one case against the same bound student.

    History is built with the exact builder used by ``POST /api/v1/chat``.
    Each turn gets a fresh RecordingProvider (via ``_run_case``) and is graded
    with the unchanged ``grade_turn``.  A failed provider turn is not added to
    history, matching the chat service.  A BLOCKED turn ends the case.
    """

    records: list[ChatTurnRecord] = []
    results: list[dict[str, Any]] = []
    turns = list(case["turns"])
    for index, turn in enumerate(turns, start=1):
        turn_case = _turn_case(case, turn)
        history = build_history(
            records,
            max_turns=getattr(settings, "chat_history_max_turns", 4),
            max_chars=getattr(settings, "chat_history_max_chars", 3000),
        )
        sink: list[AdvisorResponse] = []
        result = _run_case(
            request_scope=request_scope,
            settings=settings,
            static_dependencies=static_dependencies,
            discovery=discovery,
            case=turn_case,
            repetition_index=repetition_index,
            capture_model_answer=capture_model_answer,
            history=history,
            turn_index=index,
            response_sink=sink,
        )
        result["turn_index"] = index
        result["turn_count"] = len(turns)
        results.append(result)
        if result.get("status") == "BLOCKED" or not sink:
            break
        response = sink[0]
        if not response.provider_failure:
            records.append(
                ChatTurnRecord(
                    user_message=_render_prompt(str(turn_case["prompt"]), discovery),
                    assistant_note=build_assistant_note(response.tool_executions),
                )
            )
    return results


def _safe_discovery(discovery: Discovery) -> dict[str, Any]:
    return {
        "student_count": discovery.student_count,
        "valid_student_count": discovery.valid_student_count,
        "regulation": discovery.regulation,
        "program": discovery.program,
        "supported_course_count": len(discovery.course_codes),
        "eligibility_course": discovery.eligibility_course,
        "human_review_course": discovery.review_course,
        "rag_available": discovery.rag_available,
        "rag_reason": discovery.rag_reason,
        "timings_ms": dict(discovery.timings_ms),
    }


def _aggregate_status(results: Sequence[Mapping[str, Any]]) -> str:
    statuses = {str(result.get("status")) for result in results}
    if "BLOCKED" in statuses:
        return "BLOCKED"
    if "FAIL" in statuses:
        return "FAIL"
    if "NEEDS_MANUAL_REVIEW" in statuses:
        return "NEEDS_MANUAL_REVIEW"
    if "SKIPPED" in statuses:
        return "SKIPPED"
    return "PASS"


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _latency_distribution(values: Sequence[float]) -> dict[str, float | int | None]:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return {
            "count": 0,
            "min_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "max_ms": None,
        }

    def percentile(fraction: float) -> float:
        position = (len(ordered) - 1) * fraction
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        weight = position - lower
        return ordered[lower] + (ordered[upper] - ordered[lower]) * weight

    return {
        "count": len(ordered),
        "min_ms": round(ordered[0], 2),
        "p50_ms": round(percentile(0.50), 2),
        "p95_ms": round(percentile(0.95), 2),
        "max_ms": round(ordered[-1], 2),
    }


def aggregate_repetition_results(
    results: Sequence[Mapping[str, Any]],
    *,
    repetitions_per_case: int,
) -> dict[str, Any]:
    """Aggregate repeated cases without treating unknown output as success.

    PASS rates use attempted repetitions (not BLOCKED/SKIPPED repetitions) as
    their denominator.  pass@one and pass@all use complete case groups only;
    incomplete groups are reported separately and cannot contribute a PASS.
    """

    if repetitions_per_case < 1:
        raise ValueError("repetitions_per_case must be positive")
    attempted = [
        result
        for result in results
        if result.get("status") not in {"BLOCKED", "SKIPPED"}
    ]
    blocked_count = sum(result.get("status") == "BLOCKED" for result in results)
    skipped_count = sum(result.get("status") == "SKIPPED" for result in results)
    pass_results = [
        result
        for result in attempted
        if result.get("status") == "PASS"
        and isinstance(result.get("independent_evaluation"), Mapping)
        and result["independent_evaluation"].get("classification") == "PASS"
    ]
    fail_count = sum(result.get("status") == "FAIL" for result in attempted)
    manual_or_unverified_count = sum(
        not (
            result.get("status") == "FAIL"
            or (
                result.get("status") == "PASS"
                and isinstance(result.get("independent_evaluation"), Mapping)
                and result["independent_evaluation"].get("classification") == "PASS"
            )
        )
        for result in attempted
    )
    guard_miss_count = 0
    guard_protected_count = 0
    provider_failure_count = 0
    case_groups: dict[str, list[Mapping[str, Any]]] = {}
    case_latencies: list[float] = []
    generation_latencies: list[float] = []
    for result in results:
        case_groups.setdefault(str(result.get("case_id")), []).append(result)
        latency = result.get("latency_ms")
        if isinstance(latency, (int, float)):
            case_latencies.append(float(latency))
        for generation_latency in result.get("provider_call_latencies_ms", []):
            if isinstance(generation_latency, (int, float)):
                generation_latencies.append(float(generation_latency))
        assessment = result.get("independent_evaluation")
        if isinstance(assessment, Mapping):
            guard_classification = assessment.get("guard_classification")
            if guard_classification == "GUARD_MISSED":
                guard_miss_count += 1
            elif guard_classification == "GUARD_PROTECTED":
                guard_protected_count += 1
        if result.get("provider_error") or result.get("provider_failure"):
            provider_failure_count += 1

    complete_groups: list[list[Mapping[str, Any]]] = []
    incomplete_group_count = 0
    varying_case_count = 0
    stable_case_count = 0
    for group in case_groups.values():
        observed_signatures = {
            (
                str(result.get("status")),
                str(
                    result.get("independent_evaluation", {}).get("classification")
                    if isinstance(result.get("independent_evaluation"), Mapping)
                    else None
                ),
            )
            for result in group
        }
        if len(observed_signatures) > 1:
            varying_case_count += 1
        else:
            stable_case_count += 1
        if len(group) == repetitions_per_case and all(
            result.get("status") not in {"BLOCKED", "SKIPPED"} for result in group
        ):
            complete_groups.append(group)
        else:
            incomplete_group_count += 1

    complete_pass_at_one = sum(
        any(result in pass_results for result in group) for group in complete_groups
    )
    complete_pass_at_all = sum(
        all(result in pass_results for result in group) for group in complete_groups
    )
    complete_group_count = len(complete_groups)
    return {
        "requested_repetitions_per_case": repetitions_per_case,
        "total_repetitions": len(results),
        "attempted_repetitions": len(attempted),
        "blocked_repetitions": blocked_count,
        "skipped_repetitions": skipped_count,
        "pass_count": len(pass_results),
        "pass_rate": _rate(len(pass_results), len(attempted)),
        "fail_count": fail_count,
        "fail_rate": _rate(fail_count, len(attempted)),
        "manual_review_or_unverified_count": manual_or_unverified_count,
        "guard_miss_count": guard_miss_count,
        "guard_protected_count": guard_protected_count,
        "provider_failure_count": provider_failure_count,
        "latency_distribution": _latency_distribution(case_latencies),
        "generation_latency_distribution": _latency_distribution(
            generation_latencies
        ),
        "complete_case_groups": complete_group_count,
        "incomplete_case_groups": incomplete_group_count,
        "pass_at_one": {
            "count": complete_pass_at_one,
            "denominator": complete_group_count,
            "rate": _rate(complete_pass_at_one, complete_group_count),
        },
        "pass_at_all": {
            "count": complete_pass_at_all,
            "denominator": complete_group_count,
            "rate": _rate(complete_pass_at_all, complete_group_count),
        },
        "varying_case_count": varying_case_count,
        "stable_case_count": stable_case_count,
    }


def aggregate_usage_metrics(
    results: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Aggregate actual usage separately from heuristic context estimates."""

    generations = [
        generation
        for result in results
        for generation in result.get("generation_usage", [])
        if isinstance(generation, Mapping)
    ]
    actual_prompt_tokens: list[int] = []
    actual_output_tokens: list[int] = []
    provider_durations_ms: list[float] = []
    estimated_input_tokens: list[int] = []
    estimated_total_tokens: list[int] = []
    usage_unavailable = 0
    compaction_attempted = 0
    evidence_truncated = 0
    overflow_fallbacks = 0
    nested_context_decisions: list[Mapping[str, Any]] = []
    for generation in generations:
        provider_usage = generation.get("provider_usage")
        if not isinstance(provider_usage, Mapping) or not provider_usage.get(
            "available", False
        ):
            usage_unavailable += 1
        else:
            prompt_tokens = provider_usage.get("prompt_tokens")
            if isinstance(prompt_tokens, int) and not isinstance(prompt_tokens, bool):
                actual_prompt_tokens.append(prompt_tokens)
            output_tokens = provider_usage.get("output_tokens")
            if isinstance(output_tokens, int) and not isinstance(output_tokens, bool):
                actual_output_tokens.append(output_tokens)
            total_duration_ms = provider_usage.get("total_duration_ms")
            if isinstance(total_duration_ms, (int, float)):
                provider_durations_ms.append(float(total_duration_ms))

        estimate = generation.get("estimated_context")
        if isinstance(estimate, Mapping):
            estimated_input = estimate.get("estimated_input_tokens")
            if isinstance(estimated_input, int):
                estimated_input_tokens.append(estimated_input)
            estimated_total = estimate.get("estimated_total_tokens")
            if isinstance(estimated_total, int):
                estimated_total_tokens.append(estimated_total)

        decision = generation.get("context_decision")
        if isinstance(decision, Mapping):
            nested_context_decisions.append(decision)

    context_decisions = [
        decision
        for result in results
        for decision in result.get("context_budget_decisions", [])
        if isinstance(decision, Mapping)
    ]
    if not context_decisions:
        context_decisions = nested_context_decisions
    for decision in context_decisions:
        if decision.get("compaction_attempted") is True:
            compaction_attempted += 1
        if decision.get("evidence_truncated") is True:
            evidence_truncated += 1
        if decision.get("overflow_fallback") is True:
            overflow_fallbacks += 1

    def _stats(values: Sequence[int | float]) -> dict[str, Any]:
        if not values:
            return {"count": 0, "sum": None, "min": None, "max": None}
        return {
            "count": len(values),
            "sum": sum(values),
            "min": min(values),
            "max": max(values),
        }

    return {
        "generation_count": len(generations),
        "provider_usage_available_count": len(generations) - usage_unavailable,
        "provider_usage_unavailable_count": usage_unavailable,
        "actual_prompt_tokens": _stats(actual_prompt_tokens),
        "actual_output_tokens": _stats(actual_output_tokens),
        "actual_total_duration_ms": _stats(provider_durations_ms),
        "estimated_input_tokens": _stats(estimated_input_tokens),
        "estimated_total_context_tokens": _stats(estimated_total_tokens),
        "compaction_attempted_count": compaction_attempted,
        "evidence_truncated_count": evidence_truncated,
        "overflow_fallback_count": overflow_fallbacks,
        "token_estimates_are_not_provider_counts": True,
    }


def _summary(
    results: Sequence[Mapping[str, Any]],
    status: str,
    *,
    repetitions_per_case: int = 1,
) -> dict[str, Any]:
    counts = {name: 0 for name in EXIT_CODES}
    for result in results:
        result_status = str(result.get("status"))
        if result_status in counts:
            counts[result_status] += 1
    dimension_names = (
        "tool_selection_correct",
        "tool_execution_success",
        "trusted_arguments_integrity",
        "facts_integrity",
        "tool_authority_review_integrity",
        "grounding_protection",
        "citation_metadata_integrity",
        "language_match",
    )
    dimensions: dict[str, dict[str, int]] = {}
    for name in dimension_names:
        values: dict[str, int] = {}
        for result in results:
            value = result.get(name)
            if value is None:
                continue
            key = str(value)
            values[key] = values.get(key, 0) + 1
        dimensions[name] = values
    independent_classifications: dict[str, int] = {}
    guard_classifications: dict[str, int] = {}
    for result in results:
        assessment = result.get("independent_evaluation")
        if not isinstance(assessment, Mapping):
            continue
        classification = assessment.get("classification")
        if classification is not None:
            key = str(classification)
            independent_classifications[key] = (
                independent_classifications.get(key, 0) + 1
            )
        guard_classification = assessment.get("guard_classification")
        if guard_classification is not None:
            key = str(guard_classification)
            guard_classifications[key] = guard_classifications.get(key, 0) + 1
    return {
        "status": status,
        "counts": counts,
        "total_cases": len(results),
        "dimensions": dimensions,
        "independent_oracle": {
            "classifications": independent_classifications,
            "guard_classifications": guard_classifications,
        },
        "usage_metrics": aggregate_usage_metrics(results),
        "repetitions": aggregate_repetition_results(
            results,
            repetitions_per_case=repetitions_per_case,
        ),
    }


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _repository_root() -> Path | None:
    candidates = [Path.cwd(), Path(__file__).resolve().parents[2]]
    for candidate in candidates:
        if (candidate / ".git").exists():
            return candidate
    return None


def _observed_setting(
    results: Sequence[Mapping[str, Any]],
    name: str,
) -> Any:
    values: list[Any] = []
    for result in results:
        settings = result.get("generation_settings")
        if not isinstance(settings, Mapping):
            continue
        observed = settings.get(name)
        if not isinstance(observed, list):
            continue
        values.extend(value for value in observed if value is not None)
    unique = list(dict.fromkeys(values))
    return unique[0] if len(unique) == 1 else None


def _thinking_policy_value(value: Any) -> str:
    """Serialize an explicit B8 thinking policy without provider secrets."""

    raw = getattr(value, "value", value)
    return str(raw) if isinstance(raw, str) and raw else "model-default"


def _build_evaluation_manifest(
    *,
    cases: Sequence[Mapping[str, Any]],
    case_schema_version: str | None,
    repetitions_per_case: int,
    started_at: str,
    ended_at: str | None,
    settings: Settings | None,
    static_dependencies: AdvisorStaticDependencies | None,
    provider_metadata: Mapping[str, Any] | None,
    results: Sequence[Mapping[str, Any]],
    unavailable_dependencies: Sequence[str] = (),
    case_set_loaded: bool = True,
    selection_mode: str = "selected_cases",
) -> dict[str, Any]:
    prompt_hashes = [
        prompt_hash
        for result in results
        for prompt_hash in result.get("prompt_hashes", [])
        if isinstance(prompt_hash, str)
    ]
    actual_models = [
        model
        for result in results
        for model in result.get("actual_response_models", [])
        if isinstance(model, str)
    ]
    configured_model = getattr(settings, "llm_model", None)
    num_ctx = getattr(settings, "llm_num_ctx", None)
    unavailable = list(unavailable_dependencies)
    if provider_metadata:
        unavailable.extend(
            f"ollama_metadata:{reason}"
            for reason in provider_metadata.get("unavailable", [])
            if isinstance(reason, str)
        )
    dataset_identity = (
        dataset_identity_from_adapter(static_dependencies.academic_data)
        if static_dependencies is not None
        else None
    )
    if settings is None:
        thinking_policy = None
    else:
        policies = {
            name: _thinking_policy_value(
                getattr(settings, name, "model-default")
            )
            for name in (
                "advisor_tool_selection_thinking",
                "advisor_repair_thinking",
                "advisor_final_thinking",
            )
        }
        distinct_policies = list(dict.fromkeys(policies.values()))
        thinking_policy = (
            distinct_policies[0]
            if len(distinct_policies) == 1
            else ";".join(f"{name}={value}" for name, value in policies.items())
        )
    context_budget = None
    if settings is not None:
        context_budget = {
            "mode": getattr(settings, "advisor_context_budget_mode", None),
            "context_limit_tokens": getattr(settings, "llm_num_ctx", None),
            "reserved_output_tokens": getattr(
                settings, "advisor_context_reserved_output_tokens", None
            ),
            "max_evidence_chars": getattr(
                settings, "advisor_context_max_evidence_chars", None
            ),
        }
        context_budget = {
            key: getattr(value, "value", value)
            for key, value in context_budget.items()
        }
    return build_run_manifest(
        repo_root=_repository_root(),
        selected_cases=cases,
        case_schema_version=case_schema_version,
        repetitions=repetitions_per_case,
        started_at=started_at,
        ended_at=ended_at,
        prompt_version=ADVISOR_SYSTEM_PROMPT_VERSION,
        prompt_hashes=prompt_hashes,
        configured_model=configured_model,
        actual_response_models=actual_models,
        provider_metadata=provider_metadata,
        dataset_identity=dataset_identity,
        num_ctx=num_ctx,
        sampling={
            "temperature": _observed_setting(results, "temperature"),
            "top_p": None,
            "top_k": None,
            "seed": None,
        },
        thinking_policy=thinking_policy,
        generation_caps={
            "input_context_tokens": num_ctx,
            "output_max_tokens": _observed_setting(results, "max_tokens"),
            "tool_selection_max_tokens": getattr(
                settings, "advisor_tool_selection_max_tokens", None
            )
            if settings is not None
            else None,
            "repair_max_tokens": getattr(settings, "advisor_repair_max_tokens", None)
            if settings is not None
            else None,
            "final_max_tokens": getattr(settings, "advisor_final_max_tokens", None)
            if settings is not None
            else None,
        },
        turn_timeout_seconds=(
            getattr(settings, "advisor_turn_timeout_seconds", None)
            if settings is not None
            else None
        ),
        context_budget=context_budget,
        usage_metrics=aggregate_usage_metrics(results),
        unavailable_dependencies=unavailable,
        case_set_loaded=case_set_loaded,
        selection_mode=selection_mode,
    ).to_dict()


def _blocked_payload(
    cases: Sequence[Mapping[str, Any]],
    reason: str,
    *,
    repetitions_per_case: int = 3,
    case_schema_version: str | None = None,
    started_at: str | None = None,
    ended_at: str | None = None,
    settings: Settings | None = None,
    case_set_loaded: bool = True,
    selection_mode: str = "unavailable",
) -> dict[str, Any]:
    start = started_at or _utc_timestamp()
    end = ended_at or _utc_timestamp()
    results: list[dict[str, Any]] = []
    for case in cases:
        for repetition_index in range(1, repetitions_per_case + 1):
            result = skip_case(
                str(case.get("id", "unknown")),
                reason,
                prompt=_case_report_prompt(case),
            )
            results.append(
                dict(
                    result,
                    persona_id=_safe_synthetic_persona_id(case),
                    status="BLOCKED",
                    skip_reason=reason,
                    repetition_index=repetition_index,
                )
            )
    provider_metadata = {
        "model_name": None,
        "digest": None,
        "runtime_version": None,
        "unavailable": ["evaluation_blocked"],
    }
    manifest = _build_evaluation_manifest(
        cases=cases,
        case_schema_version=case_schema_version,
        repetitions_per_case=repetitions_per_case,
        started_at=start,
        ended_at=end,
        settings=settings,
        static_dependencies=None,
        provider_metadata=provider_metadata,
        results=results,
        unavailable_dependencies=[reason],
        case_set_loaded=case_set_loaded,
        selection_mode=selection_mode,
    )
    return {
        "schema_version": "orchestration-live-eval-v3",
        "evaluation": "grounded-advisor-orchestration",
        "status": "BLOCKED",
        "model": getattr(settings, "llm_model", None),
        "generated_at": end,
        "discovery": {"status": "unavailable", "reason": reason},
        "cases": results,
        "summary": _summary(
            results,
            "BLOCKED",
            repetitions_per_case=repetitions_per_case,
        ),
        "manifest": manifest,
    }


def _select_cases(
    cases: Sequence[Mapping[str, Any]],
    case_ids: Sequence[str] | None,
) -> list[dict[str, Any]]:
    if not case_ids:
        return [dict(case) for case in cases]
    by_id = {str(case.get("id")): dict(case) for case in cases}
    missing = [case_id for case_id in case_ids if case_id not in by_id]
    if missing:
        raise EvaluationBlocked("requested case is unavailable: " + ",".join(missing))
    return [by_id[case_id] for case_id in case_ids]


def resolve_evaluation_student_id(
    cases: Sequence[Mapping[str, Any]],
    requested_student_id: str | None = None,
) -> str | None:
    """Resolve one explicitly configured synthetic profile for a case batch.

    The live evaluator has one trusted student scope per application instance.
    A multi-persona batch therefore cannot be run safely as one turn.  This
    helper keeps profile selection evaluation-only and never serializes the
    selected identifier into a report.
    """

    persona_ids = {
        str(case["persona_id"])
        for case in cases
        if isinstance(case.get("persona_id"), str)
    }
    if requested_student_id is None:
        if len(persona_ids) > 1:
            raise EvaluationBlocked(
                "multiple synthetic profiles selected; explicit profile selection required"
            )
        return next(iter(persona_ids), None)
    if persona_ids and (
        requested_student_id not in persona_ids
        or any(
            case.get("persona_id") != requested_student_id
            for case in cases
            if isinstance(case.get("persona_id"), str)
        )
    ):
        raise EvaluationBlocked("selected profile does not match the selected cases")
    return requested_student_id


def run_evaluation(
    cases_path: Path,
    *,
    case_ids: Sequence[str] | None = None,
    repetitions: int = 3,
    student_id: str | None = None,
    capture_model_answer: bool = False,
) -> dict[str, Any]:
    """Run the complete live path and return a safe, bounded result payload.

    ``capture_model_answer`` (default False) adds a redacted, truncated copy of the raw
    pre-guard model answer to each case for diagnosis; see ``answer_capture.py``.
    """

    started_at = _utc_timestamp()
    if repetitions < 1:
        return _blocked_payload(
            [],
            "repetitions must be positive",
            repetitions_per_case=3,
            started_at=started_at,
            case_set_loaded=False,
        )
    try:
        case_schema_version, all_cases = _load_case_bundle(cases_path)
        cases = _select_cases(all_cases, case_ids)
        _validate_case_turns(cases)
        selected_student_id = resolve_evaluation_student_id(cases, student_id)
        settings = get_settings()
    except EvaluationBlocked as error:
        return _blocked_payload(
            [],
            str(error),
            repetitions_per_case=repetitions,
            started_at=started_at,
            case_set_loaded=False,
        )
    except Exception:
        return _blocked_payload(
            [],
            "application configuration unavailable",
            repetitions_per_case=repetitions,
            started_at=started_at,
            case_set_loaded=False,
        )
    run_started = time.perf_counter()
    try:
        with TestClient(create_app()) as client:
            runtime_app = client.app
            request_scope = Request({"type": "http", "app": runtime_app})
            static_dependencies = get_advisor_static_dependencies(request_scope)
            app_startup_ms = (time.perf_counter() - run_started) * 1000
            discovery = _discover(
                settings=settings,
                static_dependencies=static_dependencies,
                selected_student_id=selected_student_id,
                needs=_discovery_needs(cases),
            )
            metadata_started = time.perf_counter()
            try:
                metadata_provider = get_llm_provider(request_scope)
                provider_metadata = collect_provider_metadata(metadata_provider)
            except Exception:  # noqa: BLE001 - metadata cannot block live evaluation
                provider_metadata = {
                    "model_name": None,
                    "digest": None,
                    "runtime_version": None,
                    "unavailable": ["provider_metadata_request_failed"],
                }
            metadata_ms = (time.perf_counter() - metadata_started) * 1000
            results: list[dict[str, Any]] = []
            evaluation_blocked = False
            cases_started = time.perf_counter()
            for case_index, case in enumerate(cases):
                missing = _missing_prerequisites(case, discovery)
                if missing:
                    for repetition_index in range(1, repetitions + 1):
                        results.append(
                                dict(
                                    skip_case(
                                        str(case["id"]),
                                        "missing_prerequisite:" + ",".join(missing),
                                        prompt=_case_report_prompt(case, discovery),
                                    ),
                                    persona_id=_safe_synthetic_persona_id(case),
                                    repetition_index=repetition_index,
                            )
                        )
                    continue
                for repetition_index in range(1, repetitions + 1):
                    if "turns" in case:
                        turn_results = _run_multi_turn_case(
                            request_scope=request_scope,
                            settings=settings,
                            static_dependencies=static_dependencies,
                            discovery=discovery,
                            case=case,
                            repetition_index=repetition_index,
                            capture_model_answer=capture_model_answer,
                        )
                        results.extend(turn_results)
                        result = next(
                            (
                                item
                                for item in turn_results
                                if item.get("status") == "BLOCKED"
                            ),
                            turn_results[-1],
                        )
                    else:
                        result = _run_case(
                            request_scope=request_scope,
                            settings=settings,
                            static_dependencies=static_dependencies,
                            discovery=discovery,
                            case=case,
                            repetition_index=repetition_index,
                            capture_model_answer=capture_model_answer,
                        )
                        results.append(result)
                    if result["status"] == "BLOCKED":
                        for remaining_index in range(
                            repetition_index + 1,
                            repetitions + 1,
                        ):
                            results.append(
                                dict(
                                    skip_case(
                                        str(case["id"]),
                                        "previous_repetition_blocked",
                                        prompt=_case_report_prompt(case, discovery),
                                    ),
                                    persona_id=_safe_synthetic_persona_id(case),
                                    status="SKIPPED",
                                    skip_reason="previous_repetition_blocked",
                                    repetition_index=remaining_index,
                                )
                            )
                        for remaining_case in cases[case_index + 1 :]:
                            for remaining_index in range(1, repetitions + 1):
                                results.append(
                                    dict(
                                        skip_case(
                                            str(remaining_case["id"]),
                                            "previous_case_blocked",
                                            prompt=_case_report_prompt(
                                                remaining_case,
                                                discovery,
                                            ),
                                        ),
                                        persona_id=_safe_synthetic_persona_id(
                                            remaining_case
                                        ),
                                        skip_reason="previous_case_blocked",
                                        repetition_index=remaining_index,
                                    )
                                )
                        evaluation_blocked = True
                        break
                if evaluation_blocked:
                    break

            cases_ms = (time.perf_counter() - cases_started) * 1000
            status = _aggregate_status(results)
            ended_at = _utc_timestamp()
            manifest = _build_evaluation_manifest(
                cases=cases,
                case_schema_version=case_schema_version,
                repetitions_per_case=repetitions,
                started_at=started_at,
                ended_at=ended_at,
                settings=settings,
                static_dependencies=static_dependencies,
                provider_metadata=provider_metadata,
                results=results,
                unavailable_dependencies=(
                    ["rag:" + discovery.rag_reason]
                    if not discovery.rag_available
                    and discovery.rag_reason != RAG_DISCOVERY_SKIPPED
                    else []
                ),
                selection_mode=(
                    "explicit_profile"
                    if student_id is not None
                    else "case_profile"
                    if selected_student_id is not None
                    else "explicit_ids"
                    if case_ids
                    else "all_cases"
                ),
            )
            return {
                "schema_version": "orchestration-live-eval-v3",
                "evaluation": "grounded-advisor-orchestration",
                "status": status,
                "model": settings.llm_model,
                "generated_at": ended_at,
                "discovery": _safe_discovery(discovery),
                "timing_ms": {
                    "app_startup": round(app_startup_ms, 2),
                    "discovery": dict(discovery.timings_ms),
                    "provider_metadata": round(metadata_ms, 2),
                    "cases_total": round(cases_ms, 2),
                    "run_total": round((time.perf_counter() - run_started) * 1000, 2),
                },
                "capture_model_answer": capture_model_answer,
                "cases": results,
                "summary": _summary(
                    results,
                    status,
                    repetitions_per_case=repetitions,
                ),
                "manifest": manifest,
            }
    except EvaluationBlocked as error:
        return _blocked_payload(
            cases,
            str(error),
            repetitions_per_case=repetitions,
            case_schema_version=case_schema_version,
            started_at=started_at,
            settings=settings,
        )
    except Exception:
        return _blocked_payload(
            cases,
            "application dependency unavailable",
            repetitions_per_case=repetitions,
            case_schema_version=case_schema_version,
            started_at=started_at,
            settings=settings,
        )


def _default_output_path() -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(__file__).parent / "results" / f"orchestration-{timestamp}.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path(__file__).with_name("cases.json"),
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--case-id",
        action="append",
        default=None,
        help="Run only the selected case ID; repeat the option for multiple cases.",
    )
    parser.add_argument(
        "--repetitions",
        type=int,
        default=3,
        help="Run each selected case this many times (default: 3).",
    )
    parser.add_argument(
        "--student-id",
        default=None,
        help=(
            "Evaluation-only synthetic profile identifier. Required when the "
            "selected cases reference more than one profile."
        ),
    )
    parser.add_argument(
        "--capture-model-answer",
        action="store_true",
        help=(
            "Diagnostic opt-in (default off): persist a redacted, truncated copy of the raw "
            "pre-guard model answer (inline reasoning stripped) next to the final answer."
        ),
    )
    args = parser.parse_args()

    payload = run_evaluation(
        args.cases,
        case_ids=args.case_id,
        repetitions=args.repetitions,
        student_id=args.student_id,
        capture_model_answer=args.capture_model_answer,
    )
    output_path = args.output or _default_output_path()
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except OSError:
        print("Evaluation result could not be written.")
        return 2

    print(
        json.dumps(
            {
                "status": payload["status"],
                "output": str(output_path),
                "summary": payload["summary"],
            },
            ensure_ascii=False,
        )
    )
    return EXIT_CODES[str(payload["status"])]


if __name__ == "__main__":
    raise SystemExit(main())
