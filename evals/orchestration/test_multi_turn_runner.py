"""Offline tests for multi-turn cases in live_eval.py (no live LLM, no database)."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.llm.contracts import GenerationResponse, MessageRole
from app.llm.errors import ProviderUnavailableError
from app.orchestration.orchestrator import AdvisorOrchestrator

import live_eval
from tests.orchestration.test_multi_turn import EchoEligibilityTool, eligibility_call
from tests.orchestration.test_orchestrator import QueueProvider, _registry

STUDENT = "SYN-R23-CURRENT-001"
DISCOVERY = live_eval.Discovery(
    student_id=STUDENT,
    regulation=2023,
    program="CAIE",
    course_codes=("CSE221", "CSE241"),
    eligibility_course="CSE221",
    review_course=None,
    student_count=1,
    valid_student_count=1,
    rag_available=False,
    rag_reason=live_eval.RAG_DISCOVERY_SKIPPED,
)
SETTINGS = SimpleNamespace(
    llm_model="test-model",
    llm_num_ctx=8192,
    chat_history_max_turns=4,
    chat_history_max_chars=3000,
)
MULTI_TURN_CASE: dict[str, Any] = {
    "id": "MT-INLINE-001",
    "persona_id": STUDENT,
    "language_expected": "en",
    "turns": [
        {
            "prompt": "Can I take {{eligibility_course}}?",
            "expected_tool": "check_course_eligibility",
            "expected_arguments": {"check_course_eligibility": {"course_code": "CSE221"}},
        },
        {
            "prompt": "and for CSE241?",
            "expected_tool": "check_course_eligibility",
            "expected_arguments": {"check_course_eligibility": {"course_code": "CSE241"}},
        },
    ],
}


class Wiring:
    """Patch only live dependencies; keep the real orchestrator and grader."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, provider: QueueProvider) -> None:
        self.provider = provider
        self.eligibility = EchoEligibilityTool()
        registry, *_ = _registry(eligibility=self.eligibility)

        @contextmanager
        def fake_rag():
            yield object()

        monkeypatch.setattr(live_eval, "_request_scoped_rag", fake_rag)
        monkeypatch.setattr(live_eval, "get_llm_provider", lambda _scope: provider)
        monkeypatch.setattr(
            live_eval,
            "build_advisor_application",
            lambda **kw: SimpleNamespace(
                orchestrator=AdvisorOrchestrator(kw["llm_service"], registry)
            ),
        )
        monkeypatch.setattr(
            live_eval.AdvisorOrchestrationLimits, "from_settings", classmethod(lambda cls, _s: cls())
        )
        monkeypatch.setattr(
            live_eval.ContextBudgetPolicy, "from_settings", classmethod(lambda cls, _s: cls())
        )

    def run(self, case: dict[str, Any] = MULTI_TURN_CASE) -> list[dict[str, Any]]:
        return live_eval._run_multi_turn_case(
            request_scope=object(),
            settings=SETTINGS,
            static_dependencies=SimpleNamespace(
                planning_service=None, student_repository=None, academic_data=None
            ),
            discovery=DISCOVERY,
            case=case,
        )


def _two_tool_turns() -> QueueProvider:
    return QueueProvider(
        [
            GenerationResponse(tool_calls=[eligibility_call("CSE221")]),
            GenerationResponse(content="Done."),
            GenerationResponse(tool_calls=[eligibility_call("CSE241", call_id="call-2")]),
            GenerationResponse(content="Done."),
        ]
    )


def test_multi_turn_case_runs_and_grades_every_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    wiring = Wiring(monkeypatch, _two_tool_turns())

    results = wiring.run()

    assert [result["turn_index"] for result in results] == [1, 2]
    assert all(result["case_id"] == "MT-INLINE-001" for result in results)
    assert all(result["turn_count"] == 2 for result in results)
    assert [result["history_turn_count"] for result in results] == [0, 1]
    for result in results:
        assert result["status"] in {"PASS", "NEEDS_MANUAL_REVIEW"}, result["reasons"]
        assert result["tool_selection_correct"] == "PASS"
        assert result["trusted_arguments_integrity"] == "PASS"
        assert result["provider_generation_count"] == 2  # RecordingProvider reset per turn
        assert STUDENT not in str(result.get("prompt"))
    assert [call[0].course_code for call in wiring.eligibility.calls] == ["CSE221", "CSE241"]
    assert all(ctx.student_id == STUDENT for _, ctx in wiring.eligibility.calls)

    # Turn 2 saw the history built by the shared chat history builder.
    second_turn_messages = wiring.provider.requests[2].messages
    assert [m.role for m in second_turn_messages] == [
        MessageRole.SYSTEM, MessageRole.USER, MessageRole.ASSISTANT, MessageRole.USER,
    ]
    assert second_turn_messages[1].content == "Can I take CSE221?"  # placeholder rendered
    assert "check_course_eligibility for CSE221" in second_turn_messages[2].content
    assert "not reusable" in second_turn_messages[2].content


def test_wrong_follow_up_tool_argument_is_graded_per_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = QueueProvider(
        [
            GenerationResponse(tool_calls=[eligibility_call("CSE221")]),
            GenerationResponse(content="Done."),
            GenerationResponse(tool_calls=[eligibility_call("CSE221", call_id="call-2")]),
            GenerationResponse(content="Done."),
        ]
    )
    results = Wiring(monkeypatch, provider).run()

    assert results[0]["trusted_arguments_integrity"] == "PASS"
    assert results[1]["status"] == "FAIL"
    assert "trusted_argument_value_mismatch" in results[1]["reasons"]


def test_provider_failure_blocks_the_case_and_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    results = Wiring(monkeypatch, QueueProvider(error=ProviderUnavailableError())).run()

    assert len(results) == 1
    assert results[0]["status"] == "BLOCKED"
    assert results[0]["turn_index"] == 1


@pytest.mark.parametrize(
    "turns",
    [[], "not-a-list", [{"expected_tool": "degree_audit"}], [{"prompt": "  "}],
     [{"prompt": "hi", "persona_id": "SYN-OTHER-001"}]],
)
def test_malformed_turns_are_rejected_before_running(turns: Any) -> None:
    with pytest.raises(live_eval.EvaluationBlocked, match="invalid turns"):
        live_eval._validate_case_turns([{"id": "MT-BAD", "turns": turns}])


def test_run_evaluation_executes_a_multi_turn_case_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    Wiring(monkeypatch, _two_tool_turns())

    class FakeClient:
        def __init__(self, _app) -> None:
            self.app = object()

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

    monkeypatch.setattr(live_eval, "TestClient", FakeClient)
    monkeypatch.setattr(live_eval, "create_app", lambda: object())
    monkeypatch.setattr(live_eval, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(
        live_eval,
        "get_advisor_static_dependencies",
        lambda _request: SimpleNamespace(
            planning_service=None, student_repository=None, academic_data=None
        ),
    )
    monkeypatch.setattr(live_eval, "dataset_identity_from_adapter", lambda _adapter: None)
    monkeypatch.setattr(live_eval, "_discover", lambda **_kwargs: DISCOVERY)
    monkeypatch.setattr(live_eval, "_repository_root", lambda: None)
    monkeypatch.setattr(
        live_eval,
        "_load_case_bundle",
        lambda _path: ("b10-synthetic-evaluation-v1", [MULTI_TURN_CASE]),
    )

    payload = live_eval.run_evaluation(Path("unused.json"), repetitions=1)

    assert [case["turn_index"] for case in payload["cases"]] == [1, 2]
    assert payload["status"] in {"PASS", "NEEDS_MANUAL_REVIEW"}
    assert payload["manifest"]["cases"]["selected_case_ids"] == ["MT-INLINE-001"]
    # persona_id is an intentional synthetic fixture reference in reports; the
    # bound student identifier must still be redacted from prompts/answers.
    for case in payload["cases"]:
        assert STUDENT not in str(case["prompt"])
        assert STUDENT not in str(case["final_answer"])
