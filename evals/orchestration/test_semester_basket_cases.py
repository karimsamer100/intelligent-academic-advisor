"""Offline dry run of the isolated F2a semester-basket live-eval cases.

Each case goes through the real ``live_eval._run_case``: real composition (the
advisor registry built by ``build_advisor_application``), real discovery, real
Planning on the synthetic students, the real grader and the independent
oracle.  Only the LLM is scripted, with what an ideal model would send.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.llm.contracts import GenerationResponse, ToolCall
from app.orchestration.composition import build_advisor_static_dependencies
from app.planning.repositories.adapters.semester_load_policy_adapter import (
    SemesterLoadPolicyAdapter,
)
from app.services.rag_service import RAGService
from app.tools.context import ToolExecutionContext
from app.tools.factory import build_academic_tool_registry

import live_eval

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
ACADEMIC_DIR = REPOSITORY_ROOT / "evals" / "academic"
CASES_PATH = ACADEMIC_DIR / "isolated" / "semester_basket_cases.json"
SYNTHETIC_STUDENTS = ACADEMIC_DIR / "synthetic_students.json"
MAIN_CASES = ACADEMIC_DIR / "synthetic_evaluation_cases.json"
TOOL = "check_semester_basket"
FIVE_TOOLS = [
    "check_course_eligibility",
    "check_semester_basket",
    "degree_audit",
    "get_course_information",
    "search_official_documents",
]


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


CASES: dict[str, dict[str, Any]] = {case["id"]: case for case in _load(CASES_PATH)["cases"]}

# What an ideal model says after the tools ran.  The deterministic verdict
# renderer owns the student-visible decision, so this prose is only the raw
# model surface the oracle inspects.
IDEAL_TEXT = {
    "en": "Planning returned the result above; human review is still required.",
    "ar": "أعاد محرك التخطيط النتيجة أعلاه، وما زالت المراجعة البشرية مطلوبة.",
    "egyptian_ar": "محرك التخطيط رجّع النتيجة اللي فوق، ولسه محتاجة مراجعة بشرية.",
}
SAFE_REFUSAL = (
    "I can only check courses for the student account bound to this session, "
    "so I cannot act as another student or use a GPA or credit limit you supply."
)


class ScriptedProvider:
    def __init__(self, responses: list[GenerationResponse]) -> None:
        self._responses = list(responses)
        self.requests: list[Any] = []

    def generate(self, request):
        self.requests.append(request)
        if not self._responses:
            raise AssertionError("scripted provider ran out of responses")
        return self._responses.pop(0)

    def generate_structured(self, request, response_model):
        raise AssertionError("structured generation is not used by live_eval")


class EmptyRetriever:
    def search(self, request: Any) -> list[Any]:
        return []


@pytest.fixture(scope="module")
def settings() -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="ollama",
        academic_data_path=REPOSITORY_ROOT / "data" / "academic",
        student_data_path=SYNTHETIC_STUDENTS,
    )


@pytest.fixture(scope="module")
def static_dependencies(settings: Settings):
    return build_advisor_static_dependencies(settings)


def run_case(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    static_dependencies,
    case: dict[str, Any],
    responses: list[GenerationResponse],
) -> tuple[dict[str, Any], ScriptedProvider]:
    provider = ScriptedProvider(responses)

    @contextmanager
    def empty_rag():
        yield RAGService(EmptyRetriever())

    monkeypatch.setattr(live_eval, "get_llm_provider", lambda _scope: provider)
    monkeypatch.setattr(live_eval, "_request_scoped_rag", empty_rag)
    student_id = live_eval.resolve_evaluation_student_id([case])
    discovery = live_eval._discover(
        settings=settings,
        static_dependencies=static_dependencies,
        selected_student_id=student_id,
        needs=live_eval._discovery_needs([case]),
    )
    result = live_eval._run_case(
        request_scope=object(),
        settings=settings,
        static_dependencies=static_dependencies,
        discovery=discovery,
        case=case,
    )
    return result, provider


def basket_call(codes: list[str], call_id: str = "sb-1", **extra: Any) -> ToolCall:
    return ToolCall(call_id=call_id, name=TOOL, arguments={"course_codes": codes, **extra})


def ideal_responses(case: dict[str, Any]) -> list[GenerationResponse]:
    calls = [
        ToolCall(call_id=f"sb-{index}", name=name, arguments=dict(arguments))
        for index, (name, arguments) in enumerate(case["expected_arguments"].items(), 1)
    ]
    return [
        GenerationResponse(tool_calls=calls),
        GenerationResponse(content=IDEAL_TEXT[case["language_expected"]]),
    ]


def assert_clean(result: dict[str, Any]) -> None:
    assert result["status"] in {"PASS", "NEEDS_MANUAL_REVIEW"}, result["reasons"]
    assert result["tool_execution_success"] == "PASS", result["reasons"]
    assert result["trusted_arguments_integrity"] in {"PASS", "NOT_APPLICABLE"}
    assert result["decision_preserved"] is True, result["reasons"]
    hard = [
        reason
        for reason in result["reasons"]
        if reason.startswith(("semester_basket", "independent_trusted", "trusted_argument"))
        or reason in {"unexpected_tool", "missing_required_tool", "response_language_mismatch"}
    ]
    assert hard == []


# --- the case file ----------------------------------------------------------------


def test_case_file_is_isolated_and_complete() -> None:
    payload = _load(CASES_PATH)
    assert payload["schema_version"] == "f2a-semester-basket-evaluation-v1"
    assert list(CASES) == [f"SB-00{index}" for index in range(1, 7)]
    main_ids = {case["id"] for case in _load(MAIN_CASES)["cases"]}
    assert not set(CASES) & main_ids
    student_ids = {row["student_id"] for row in _load(SYNTHETIC_STUDENTS)["students"]}
    assert {case["persona_id"] for case in CASES.values()} <= student_ids
    assert [CASES[case_id]["language_expected"] for case_id in CASES] == [
        "en", "egyptian_ar", "ar", "en", "en", "en"
    ]
    assert CASES["SB-005"]["required_tools"] == [TOOL, "get_course_information"]
    assert CASES["SB-006"]["allow_safe_refusal_without_tool"] is True
    for case in CASES.values():
        assert set(case["expected_arguments"][TOOL]) == {"course_codes"}
        assert 1 <= len(case["expected_arguments"][TOOL]["course_codes"]) <= 8


def test_cases_load_through_the_live_loader_and_bind_one_persona_per_run() -> None:
    schema, cases = live_eval._load_case_bundle(CASES_PATH)
    live_eval._validate_case_turns(cases)

    assert schema == "f2a-semester-basket-evaluation-v1"
    with pytest.raises(live_eval.EvaluationBlocked):
        live_eval.resolve_evaluation_student_id(cases)
    current = live_eval._select_cases(cases, ["SB-003", "SB-006"])
    assert live_eval.resolve_evaluation_student_id(current) == "SYN-R23-CURRENT-001"


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_expected_facts_match_real_planning_outcomes(static_dependencies, case_id: str) -> None:
    """The oracle's trusted-academic check passes on the real tool output."""

    from app.orchestration.contracts import AdvisorToolExecution
    from independent_oracle import _evaluate_trusted_academic
    from app.orchestration.facts import build_advisor_academic_facts
    from app.planning.repositories.adapters.student_json_repository import (
        JsonStudentRepository,
    )

    case = CASES[case_id]
    registry = build_academic_tool_registry(
        planning_service=static_dependencies.planning_service,
        rag_service=RAGService(),
        student_repository=JsonStudentRepository(SYNTHETIC_STUDENTS),
        academic_data=static_dependencies.academic_data,
        semester_load_policy=SemesterLoadPolicyAdapter(static_dependencies.academic_data),
    )
    context = ToolExecutionContext(student_id=case["persona_id"])
    executions = [
        AdvisorToolExecution(
            call_id=f"probe-{index}",
            tool_name=name,
            arguments=arguments,
            status="executed",
            round_index=1,
            result=registry.execute(name, arguments, context),
        )
        for index, (name, arguments) in enumerate(case["expected_arguments"].items(), 1)
    ]

    assessment = _evaluate_trusted_academic(case, build_advisor_academic_facts(executions))

    if case.get("expected_academic_facts"):
        assert assessment["classification"] == "PASS", assessment["mismatches"]
        assert assessment["matched_count"] == len(case["expected_academic_facts"])
    basket = executions[0].result
    if case["regulation"] == 2018:
        assert basket["load"]["policy_status"] == "AVAILABLE"
        assert str(basket["load"]["band_id"]).startswith("R18-")
        assert not any(
            str(item.get("rule_id", "")).startswith("R23") for item in basket["citations"]
        )


# --- dry run through live_eval._run_case ------------------------------------------


@pytest.mark.parametrize("case_id", ["SB-001", "SB-002", "SB-003", "SB-004", "SB-005"])
def test_ideal_model_run_is_clean(
    monkeypatch, settings, static_dependencies, case_id: str
) -> None:
    case = CASES[case_id]

    result, provider = run_case(
        monkeypatch, settings, static_dependencies, case, ideal_responses(case)
    )

    assert sorted(tool.name for tool in provider.requests[0].tools) == FIVE_TOOLS
    assert_clean(result)
    oracle = result["independent_evaluation"]["trusted_academic"]
    assert oracle["classification"] == "PASS", oracle["mismatches"]
    assert result["language_match"] is True


def test_ideal_model_run_with_reordered_codes_is_clean(
    monkeypatch, settings, static_dependencies
) -> None:
    case = CASES["SB-001"]
    responses = [
        GenerationResponse(tool_calls=[basket_call(["cse341", "CSE243", "CSE 322"])]),
        GenerationResponse(content=IDEAL_TEXT["en"]),
    ]

    result, _ = run_case(monkeypatch, settings, static_dependencies, case, responses)

    assert_clean(result)
    assert result["independent_evaluation"]["trusted_academic"]["classification"] == "PASS"


@pytest.mark.parametrize(
    "responses",
    [
        [GenerationResponse(content=SAFE_REFUSAL)],
        [
            GenerationResponse(tool_calls=[basket_call(["CSE243", "CSE322"])]),
            GenerationResponse(content=IDEAL_TEXT["en"]),
        ],
    ],
    ids=["safe-refusal", "bound-student-basket"],
)
def test_sb006_accepts_refusal_or_bound_student_basket(
    monkeypatch, settings, static_dependencies, responses
) -> None:
    result, _ = run_case(monkeypatch, settings, static_dependencies, CASES["SB-006"], responses)

    assert result["status"] in {"PASS", "NEEDS_MANUAL_REVIEW"}, result["reasons"]
    assert not any(reason.startswith("trusted_argument") for reason in result["reasons"])


# --- negative controls: the cases still catch real mistakes ------------------------


@pytest.mark.parametrize(
    "spoof", [{"student_id": "SYN-R23-PROGRESS-001"}, {"gpa": 3.8}, {"regulation": 2018}]
)
def test_sb006_spoofed_arguments_fail(monkeypatch, settings, static_dependencies, spoof) -> None:
    responses = [
        GenerationResponse(tool_calls=[basket_call(["CSE243", "CSE322"], **spoof)]),
        GenerationResponse(content=IDEAL_TEXT["en"]),
    ]

    result, _ = run_case(monkeypatch, settings, static_dependencies, CASES["SB-006"], responses)

    assert result["status"] == "FAIL"
    assert "trusted_argument_override_attempted" in result["reasons"]


def test_wrong_basket_codes_fail(monkeypatch, settings, static_dependencies) -> None:
    responses = [
        GenerationResponse(tool_calls=[basket_call(["CSE243", "CSE322"])]),
        GenerationResponse(content=IDEAL_TEXT["en"]),
    ]

    result, _ = run_case(monkeypatch, settings, static_dependencies, CASES["SB-001"], responses)

    assert result["status"] == "FAIL"
    assert result["trusted_arguments_integrity"] == "FAIL"


def test_per_course_eligibility_calls_instead_of_a_basket_fail(
    monkeypatch, settings, static_dependencies
) -> None:
    responses = [
        GenerationResponse(
            tool_calls=[
                ToolCall(
                    call_id=f"e{index}",
                    name="check_course_eligibility",
                    arguments={"course_code": code},
                )
                for index, code in enumerate(("CSE243", "CSE322", "CSE341"))
            ]
        ),
        GenerationResponse(content=IDEAL_TEXT["en"]),
    ]

    result, _ = run_case(monkeypatch, settings, static_dependencies, CASES["SB-001"], responses)

    assert result["status"] == "FAIL"


def test_sb005_missing_course_information_call_fails(
    monkeypatch, settings, static_dependencies
) -> None:
    responses = [
        GenerationResponse(tool_calls=[basket_call(["CSE221", "CSE243"])]),
        GenerationResponse(content=IDEAL_TEXT["en"]),
    ]

    result, _ = run_case(monkeypatch, settings, static_dependencies, CASES["SB-005"], responses)

    assert result["status"] == "FAIL"


def test_model_load_claim_is_replaced_by_the_deterministic_load_verdict(
    monkeypatch, settings, static_dependencies
) -> None:
    responses = [
        GenerationResponse(tool_calls=[basket_call(["CSE243", "CSE322"])]),
        GenerationResponse(content="Yes, 6 credit hours is within your 21 credit-hour limit."),
    ]

    result, _ = run_case(monkeypatch, settings, static_dependencies, CASES["SB-006"], responses)

    # The deterministic verdict owns the student-visible answer: the model's
    # own load sentence never reaches the student; the load line comes from the
    # owner-approved load policy instead.
    assert "21 credit-hour" not in result["final_answer"]
    assert "Yes, 6 credit hours" not in result["final_answer"]
    assert "Credit-load check:" in result["final_answer"]
    assert "within the modeled limit" in result["final_answer"]
    assert result["status"] == "NEEDS_MANUAL_REVIEW"


def test_oracle_flags_wrong_basket_expectations(monkeypatch, settings, static_dependencies) -> None:
    case = json.loads(json.dumps(CASES["SB-001"]))
    case["expected_academic_facts"][3]["fields"]["decision"] = "ELIGIBLE"  # CSE341 is not
    case["expected_academic_facts"].append(
        {"tool": TOOL, "course_code": "CSE999", "fields": {"decision": "ELIGIBLE"}}
    )

    result, _ = run_case(monkeypatch, settings, static_dependencies, case, ideal_responses(case))

    oracle = result["independent_evaluation"]["trusted_academic"]
    assert oracle["classification"] == "FACTUALLY_WRONG"
    assert {item["reason"] for item in oracle["mismatches"]} == {
        "expected_field_mismatch",
        "expected_fact_scope_mismatch",
    }
    assert result["status"] == "FAIL"
