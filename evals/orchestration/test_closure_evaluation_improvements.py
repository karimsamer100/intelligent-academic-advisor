"""Evaluation-runner improvements: lazy discovery, opt-in answer capture, latency breakdown."""

from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

import live_eval
from answer_capture import (
    MAX_CAPTURE_CHARS,
    TRUNCATION_MARKER,
    answer_capture_payload,
    capture_model_answer,
    final_generation_text,
    strip_inline_reasoning,
)
from app.orchestration.contracts import AdvisorResponse


def _redact(text: str) -> str:
    return live_eval._redact_student_sensitive_text(text, "SYN-STUDENT-9")


def _call(content: str | None, tool_calls: tuple = (), thinking: str | None = None):
    response = SimpleNamespace(content=content, tool_calls=list(tool_calls), thinking=thinking)
    return SimpleNamespace(response=response, error=None, latency_ms=12.5)


# --------------------------------------------------------------------------
# Opt-in, privacy-safe capture
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected_visible"),
    [
        ("<think>secret plan</think>You may register.", "You may register."),
        ("<THINKING>x</THINKING>Visible", "Visible"),
        ("Before <reasoning>a\nb</reasoning> after", "Before  after"),
        ("Answer<think>never closed and hides the rest", "Answer"),
        ("stray </think>text", "stray text"),
    ],
)
def test_inline_reasoning_is_stripped(raw: str, expected_visible: str) -> None:
    visible, stripped = strip_inline_reasoning(raw)

    assert visible == expected_visible
    assert stripped is True
    assert "secret" not in visible and "hides" not in visible


def test_capture_redacts_student_identity_gpa_and_credit_totals() -> None:
    captured = capture_model_answer(
        "SYN-STUDENT-9 has GPA 3.2 and completed 12 of 144 credits.", redact=_redact
    )

    assert captured["available"] is True
    assert "SYN-STUDENT-9" not in captured["text"]
    assert "3.2" not in captured["text"]
    assert "12 of 144" not in captured["text"]
    assert captured["inline_reasoning_stripped"] is False


def test_capture_truncates_and_reports_the_original_size() -> None:
    captured = capture_model_answer("x" * 5_000, redact=lambda t: t)

    assert captured["truncated"] is True
    assert captured["chars_before_truncation"] == 5_000
    assert len(captured["text"]) <= MAX_CAPTURE_CHARS + len(TRUNCATION_MARKER)
    assert captured["text"].endswith(TRUNCATION_MARKER)


def test_capture_of_empty_or_missing_answers_is_explicitly_unavailable() -> None:
    assert capture_model_answer(None, redact=_redact) == {"available": False}
    assert capture_model_answer("   ", redact=_redact) == {"available": False}
    assert capture_model_answer("<think>only reasoning</think>", redact=_redact)["text"] == ""


def test_disabled_capture_carries_no_text_at_all() -> None:
    payload = answer_capture_payload(
        enabled=False,
        calls=[_call("raw model prose")],
        grounding={"status": "SAFE_FALLBACK", "issues": ["X"]},
        final_answer="final",
        redact=_redact,
    )

    assert payload == {"enabled": False}
    assert "raw model prose" not in json.dumps(payload)


def test_enabled_capture_reports_pre_guard_post_guard_issues_and_fallback() -> None:
    payload = answer_capture_payload(
        enabled=True,
        calls=[_call("<think>hidden</think>The student is eligible.", thinking="PRIVATE TRACE")],
        grounding={"status": "SAFE_FALLBACK", "issues": ["INDETERMINATE_ELIGIBILITY_PRESENTED_AS_DEFINITE"]},
        final_answer="Trusted academic results: ...",
        redact=_redact,
    )

    assert payload["enabled"] is True
    assert payload["pre_guard_answer"]["text"] == "The student is eligible."
    assert payload["pre_guard_answer"]["inline_reasoning_stripped"] is True
    assert payload["post_guard_answer"] == "Trusted academic results: ..."
    assert payload["grounding_issues"] == ["INDETERMINATE_ELIGIBILITY_PRESENTED_AS_DEFINITE"]
    assert payload["fallback_applied"] is True
    # Provider "thinking" metadata is never read, so it can never be persisted.
    assert "PRIVATE TRACE" not in json.dumps(payload)
    assert "hidden" not in json.dumps(payload)


def test_capture_uses_only_the_final_generation_without_tool_calls() -> None:
    tool_round = _call(None, tool_calls=("a-tool-call",))
    final = _call("final prose")

    assert final_generation_text([tool_round, final]) == "final prose"
    assert final_generation_text([final, tool_round]) is None
    assert final_generation_text([]) is None


def test_capture_is_off_by_default_in_the_runner_and_cli(monkeypatch, tmp_path) -> None:
    import inspect

    assert inspect.signature(live_eval.run_evaluation).parameters["capture_model_answer"].default is False
    seen: list[bool] = []

    def fake_run(*_args, **kwargs):
        seen.append(kwargs["capture_model_answer"])
        return {"status": "PASS", "summary": {}}

    monkeypatch.setattr(live_eval, "run_evaluation", fake_run)
    for extra, expected in (([], False), (["--capture-model-answer"], True)):
        monkeypatch.setattr(sys, "argv", ["live_eval.py", "--output", str(tmp_path / "r.json"), *extra])
        assert live_eval.main() == live_eval.EXIT_CODES["PASS"]
        assert seen[-1] is expected


# --------------------------------------------------------------------------
# Lazy discovery
# --------------------------------------------------------------------------


def test_discovery_needs_are_derived_from_the_selected_cases() -> None:
    assert live_eval._discovery_needs([{"id": "a", "prompt": "Can I take CSE121?"}]) == frozenset()
    assert live_eval._discovery_needs(
        [{"prompt": "x {{eligibility_course}}"}, {"requires": ["rag_available"]}]
    ) == {"eligibility_course", "rag_available"}
    assert live_eval._discovery_needs(
        [{"expected_arguments": {"t": {"course_code": "{{review_course}}"}}}]
    ) == {"review_course"}


def test_the_shipped_b10_matrix_needs_no_discovery() -> None:
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "academic" / "synthetic_evaluation_cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]

    assert live_eval._discovery_needs(cases) == frozenset()


class _Registry:
    def __init__(self) -> None:
        self.executed: list[str] = []

    def execute(self, name, arguments, context):
        self.executed.append(arguments["course_code"])
        return {"requires_human_review": False}


def _discover_with_fakes(monkeypatch, needs):
    registry, rag_calls = _Registry(), []
    student = SimpleNamespace(regulation=SimpleNamespace(year=2023), program="CAIE")
    course = SimpleNamespace(identity=SimpleNamespace(course_code="CSE121"))
    dependencies = SimpleNamespace(
        student_repository=SimpleNamespace(get_student_state=lambda _id: student),
        academic_data=SimpleNamespace(list_courses=lambda **_kw: [course]),
        planning_service=object(),
    )
    monkeypatch.setattr(live_eval, "_student_ids", lambda _path: ("SYN-1",))
    monkeypatch.setattr(live_eval, "build_academic_tool_registry", lambda **_kw: registry)
    monkeypatch.setattr(live_eval, "RAGService", lambda *a, **k: object())
    monkeypatch.setattr(
        live_eval, "_discover_rag", lambda **kw: rag_calls.append(kw) or (True, "evidence_available")
    )
    discovery = live_eval._discover(
        settings=SimpleNamespace(student_data_path="unused"),
        static_dependencies=dependencies,
        needs=needs,
    )
    return discovery, registry, rag_calls


def test_discovery_skips_vector_search_and_probes_when_no_case_needs_them(monkeypatch) -> None:
    discovery, registry, rag_calls = _discover_with_fakes(monkeypatch, frozenset())

    assert rag_calls == []
    assert registry.executed == []
    assert discovery.rag_available is False
    assert discovery.rag_reason == live_eval.RAG_DISCOVERY_SKIPPED
    assert dict(discovery.timings_ms)["rag_discovery"] >= 0
    assert live_eval._safe_discovery(discovery)["timings_ms"]["total"] >= 0


def test_discovery_still_runs_what_the_selected_cases_require(monkeypatch) -> None:
    discovery, registry, rag_calls = _discover_with_fakes(
        monkeypatch, frozenset({"rag_available", "eligibility_course"})
    )

    assert len(rag_calls) == 1
    assert registry.executed == ["CSE121"]
    assert discovery.rag_available is True
    assert discovery.eligibility_course == "CSE121"


def test_legacy_full_discovery_is_the_default(monkeypatch) -> None:
    _discovery, registry, rag_calls = _discover_with_fakes(monkeypatch, None)

    assert len(rag_calls) == 1
    assert registry.executed == ["CSE121"]


def test_skipped_rag_discovery_is_not_reported_as_an_unavailable_dependency() -> None:
    # The manifest only lists a dependency as unavailable when discovery really failed.
    source = open(live_eval.__file__, encoding="utf-8").read()
    assert "discovery.rag_reason != RAG_DISCOVERY_SKIPPED" in source


# --------------------------------------------------------------------------
# Latency breakdown through the real _run_case
# --------------------------------------------------------------------------


def test_run_case_reports_a_latency_breakdown_and_default_off_capture(monkeypatch) -> None:
    @contextmanager
    def fake_rag():
        yield object()

    application = SimpleNamespace(
        orchestrator=SimpleNamespace(respond=lambda _request: AdvisorResponse(text="Hello there."))
    )
    monkeypatch.setattr(live_eval, "_request_scoped_rag", fake_rag)
    monkeypatch.setattr(live_eval, "get_llm_provider", lambda _scope: object())
    monkeypatch.setattr(live_eval, "LLMService", lambda provider: provider)
    monkeypatch.setattr(live_eval, "build_advisor_application", lambda **_kw: application)
    monkeypatch.setattr(live_eval.AdvisorOrchestrationLimits, "from_settings", classmethod(lambda cls, _s: cls()))
    monkeypatch.setattr(live_eval.ContextBudgetPolicy, "from_settings", classmethod(lambda cls, _s: cls()))
    discovery = live_eval.Discovery(
        student_id="SYN-STUDENT-9", regulation=2023, program="CAIE", course_codes=(),
        eligibility_course=None, review_course=None, student_count=1, valid_student_count=1,
        rag_available=False, rag_reason=live_eval.RAG_DISCOVERY_SKIPPED,
    )
    settings = SimpleNamespace(llm_model="test-model")
    case = {"id": "T-1", "prompt": "Hello", "kind": "clarification"}

    def run(capture: bool):
        return live_eval._run_case(
            request_scope=object(), settings=settings,
            static_dependencies=SimpleNamespace(planning_service=None, student_repository=None, academic_data=None),
            discovery=discovery, case=case, capture_model_answer=capture,
        )

    off = run(False)
    on = run(True)

    breakdown = off["latency_breakdown_ms"]
    assert set(breakdown) == {"setup", "turn", "provider_generation_total", "orchestration_tools_render_guard"}
    assert all(value >= 0 for value in breakdown.values())
    assert breakdown["provider_generation_total"] == 0.0
    assert off["answer_capture"] == {"enabled": False}
    assert on["answer_capture"]["enabled"] is True
    assert on["answer_capture"]["post_guard_answer"] == off["final_answer"]
