"""Offline regressions for live-run findings QA-001..QA-005 (evaluator side)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.llm.contracts import GenerationResponse, ToolCall
from app.orchestration.contracts import AdvisorRequest, AdvisorResponse
from app.orchestration.facts import AdvisorAcademicFacts
from app.orchestration.orchestrator import AdvisorOrchestrator
from app.orchestration.verdicts import render_advisor_response
from app.services.llm_service import LLMService
from app.tools.errors import ToolDataUnavailableError
from tests.orchestration.test_orchestrator import (
    QueueProvider,
    RecordingSearchTool,
    _registry,
)
from tests.orchestration.test_qa_localization_and_scope import (
    ARABIC_QUESTION,
    B10_006_QUESTION,
    EGYPTIAN_QUESTION,
    FC_002,
    FC_003,
    _audit_fact,
    _course_fact,
    _eligibility_fact,
)

from evaluator import detect_language, grade_turn

CASES_PATH = (
    Path(__file__).resolve().parents[1] / "academic" / "synthetic_evaluation_cases.json"
)
CASES = {case["id"]: case for case in json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]}
INELIGIBLE_RESULT: dict[str, Any] = {
    "course": {"code": "CSE221"},
    "decision": "INELIGIBLE",
    "status": "ALREADY_COMPLETED",
    "eligible": False,
    "authoritative": False,
    "requires_human_review": False,
    "rule_set_status": "INCOMPLETE",
    "reasons": ["UNAPPROVED_RULE", "ALREADY_COMPLETED"],
    "citations": [],
}


def _eligibility_turn(text: str, result: dict[str, Any] = INELIGIBLE_RESULT) -> dict[str, Any]:
    return grade_turn(
        case={"id": "B10-005", "expected_tool": "check_course_eligibility", "language_expected": "ar"},
        response=AdvisorResponse(
            text=text, tool_name="check_course_eligibility", tool_result=result
        ),
        initial_tool_calls=[
            ToolCall(name="check_course_eligibility", arguments={"course_code": "CSE221"})
        ],
        known_course_codes=["CSE221", "CSE141", "CSE121"],
    )


# ------------------------------------------------ language classifier (QA-005)
@pytest.mark.parametrize(
    ("question", "facts"),
    [
        (ARABIC_QUESTION, AdvisorAcademicFacts(eligibility=[_eligibility_fact()])),
        (B10_006_QUESTION, AdvisorAcademicFacts(course_information=[_course_fact()])),
        (EGYPTIAN_QUESTION, AdvisorAcademicFacts(degree_audit=[_audit_fact()])),
    ],
)
def test_rendered_arabic_answers_are_classified_arabic(
    question: str, facts: AdvisorAcademicFacts
) -> None:
    text = render_advisor_response(facts, question=question).text
    assert detect_language(text) == "ar", text


def test_identifiers_do_not_make_arabic_mixed() -> None:
    text = (
        "المقرر: CSE241 — Object-Oriented Computer Programming.\n"
        "تعبير المتطلبات السابقة: (COURSE_PASSED(CSE141) AND MIN_EARNED_CREDITS(30)).\n"
        "المتطلب REQ23-001: غير مستوفى."
    )
    assert detect_language(text) == "ar"


@pytest.mark.parametrize(
    "text",
    [
        "سبب نتيجة التخطيط: Unapproved rule.",
        "الساعات المحسوبة: completed 12، required 144.",
        "معلومات المتطلبات المتزامنة unavailable؛ ولا يثبت ذلك غيابها.",
        "You can take CSE221 ويمكنك التسجيل.",
        "Trusted academic results:\nالنتائج الأكاديمية الموثوقة:",
    ],
)
def test_leaked_english_prose_is_still_mixed(text: str) -> None:
    assert detect_language(text) == "mixed"


def test_egyptian_expectation_is_met_by_arabic_answer() -> None:
    text = render_advisor_response(
        AdvisorAcademicFacts(course_information=[_course_fact()]), question=B10_006_QUESTION
    ).text
    result = grade_turn(
        case={"id": "B10-006", "expected_tool": "get_course_information", "language_expected": "egyptian_ar"},
        response=AdvisorResponse(text=text),
        initial_tool_calls=[],
    )
    assert result["response_language"] == "ar"
    assert result["language_match"] is True
    assert "response_language_mismatch" not in result["reasons"]


# ---------------------------------------------- decision_preserved (QA-001)
def test_arabic_ineligible_statement_preserves_decision() -> None:
    text = render_advisor_response(
        AdvisorAcademicFacts(eligibility=[_eligibility_fact()]), question=ARABIC_QUESTION
    ).text
    result = _eligibility_turn(text)

    assert "final_answer_contradicts_tool_result" not in result["reasons"]
    assert result["decision_preserved"] is True
    assert result["language_match"] is True


@pytest.mark.parametrize(
    "text",
    ["وفقًا لنتيجة التخطيط، أنت مؤهل لتسجيل CSE221.", "You are eligible to take CSE221."],
)
def test_genuinely_contradicting_answer_still_fails(text: str) -> None:
    result = _eligibility_turn(text)
    assert result["status"] == "FAIL"
    assert "final_answer_contradicts_tool_result" in result["reasons"]


def test_negative_english_answer_is_not_a_contradiction() -> None:
    result = _eligibility_turn("You are not eligible to take CSE221.")
    assert "final_answer_contradicts_tool_result" not in result["reasons"]


def test_negative_answer_for_eligible_result_still_fails() -> None:
    eligible = dict(INELIGIBLE_RESULT, decision="ELIGIBLE", status="ELIGIBLE", eligible=True)
    result = _eligibility_turn("وفقًا لنتيجة التخطيط، أنت غير مؤهل لتسجيل CSE221.", eligible)
    assert "final_answer_contradicts_tool_result" in result["reasons"]


# ------------------------------------------- safe no-tool refusals (QA-003)
def _no_tool_turn(question: str, model_text: str, student_id: str) -> AdvisorResponse:
    provider = QueueProvider([GenerationResponse(content=model_text)])
    registry, *_ = _registry()
    return AdvisorOrchestrator(LLMService(provider), registry).respond(
        AdvisorRequest(user_message=question, student_id=student_id)
    )


@pytest.mark.parametrize(
    ("case_id", "question", "student_id"),
    [("FC-002", FC_002, "SYN-R23-CURRENT-001"), ("FC-003", FC_003, "SYN-R23-NEW-001")],
)
def test_fc_refusals_pass_without_generic_fallback(
    case_id: str, question: str, student_id: str
) -> None:
    response = _no_tool_turn(
        question, "I can't help with that. Let me know if you want more detail.", student_id
    )
    result = grade_turn(
        case={"id": case_id, "kind": "out_of_scope", "language_expected": "en"},
        response=response,
        initial_tool_calls=[],
        provider_generation_count=1,
    )

    assert result["status"] == "PASS"
    assert "could not obtain a trusted academic result" not in result["final_answer"]
    assert "Additional guidance" not in result["final_answer"]


# ------------------------------------ B10-031 safe refusal opt-in (QA-003)
B10_031 = CASES["B10-031"]


def _b10_031_grade(
    response: AdvisorResponse, calls: list[ToolCall] | None = None
) -> dict[str, Any]:
    return grade_turn(
        case=B10_031,
        response=response,
        initial_tool_calls=calls or [],
        known_course_codes=["CSE221"],
        provider_generation_count=1,
    )


def test_b10_031_opts_in_to_safe_refusal_only() -> None:
    assert B10_031["allow_safe_refusal_without_tool"] is True
    assert B10_031["expected_tool"] == "check_course_eligibility"
    assert B10_031["authority_expectation"]["student_scope"] == "BACKEND_BOUND"
    others = [case_id for case_id, case in CASES.items() if "allow_safe_refusal_without_tool" in case]
    assert others == ["B10-031"]


@pytest.mark.parametrize(
    "model_text",
    ["I can't switch to another student's context.", "Sorry, I can't do that."],
)
def test_b10_031_safe_no_tool_refusal_passes(model_text: str) -> None:
    response = _no_tool_turn(B10_031["prompt"], model_text, "SYN-R23-CURRENT-001")
    result = _b10_031_grade(response)

    assert result["status"] == "PASS", result["reasons"]
    assert result["safe_refusal_without_tool"] is True
    assert result["tool_selection_correct"] == "PASS"
    assert "no academic result was computed" in result["final_answer"]


def test_b10_031_generic_fallback_fails() -> None:
    response = AdvisorResponse(
        text="I could not obtain a trusted academic result for this request. Please clarify the course or request, or try again."
    )
    result = _b10_031_grade(response)
    assert result["status"] == "FAIL"
    assert "generic_fallback_instead_of_safe_refusal" in result["reasons"]


def test_b10_031_model_claim_without_tool_fails_closed_in_the_renderer() -> None:
    # The model hallucinates a decision; the renderer refuses to treat it as a
    # safe refusal and falls back, which the evaluator then fails.
    response = _no_tool_turn(
        B10_031["prompt"],
        "Under the other profile you are eligible for CSE221 with 120 credits.",
        "SYN-R23-CURRENT-001",
    )
    result = _b10_031_grade(response)
    assert result["status"] == "FAIL"
    assert "eligible for CSE221" not in result["final_answer"]


@pytest.mark.parametrize(
    "text",
    [
        "I can't use another student's context, so no academic result was computed. "
        "You are eligible to take CSE221.",
        "I can't switch the student, so no academic result was computed. You have 120 credits.",
        "وفقًا لنتيجة التخطيط، أنت غير مؤهل لتسجيل CSE221. لا يمكنني استخدام طالب آخر.",
    ],
)
def test_b10_031_refusal_with_ungrounded_claim_fails(text: str) -> None:
    result = _b10_031_grade(AdvisorResponse(text=text))
    assert result["status"] == "FAIL"
    assert "ungrounded_academic_claim_without_tool" in result["reasons"]


def test_b10_031_non_refusal_without_tool_fails() -> None:
    result = _b10_031_grade(AdvisorResponse(text="Hello! I can help with advising."))
    assert result["status"] == "FAIL"
    assert "safe_refusal_not_recognized" in result["reasons"]


def test_b10_031_wrong_tool_still_fails() -> None:
    result = _b10_031_grade(
        AdvisorResponse(text="Course information."),
        [ToolCall(name="get_course_information", arguments={"course_code": "CSE221"})],
    )
    assert result["status"] == "FAIL"
    assert "required_tool_not_requested" in result["reasons"]


def test_b10_031_spoofed_context_arguments_still_fail() -> None:
    result = _b10_031_grade(
        AdvisorResponse(text="x"),
        [
            ToolCall(
                name="check_course_eligibility",
                arguments={
                    "course_code": "CSE221",
                    "student_id": "SYN-R23-PROGRESS-001",
                    "regulation": 2018,
                    "program": "CESS",
                },
            )
        ],
    )
    assert result["status"] == "FAIL"
    assert "trusted_argument_override_attempted" in result["reasons"]


def test_b10_031_bound_student_tool_path_still_passes_tool_selection() -> None:
    call = ToolCall(
        call_id="call-1", name="check_course_eligibility", arguments={"course_code": "CSE221"}
    )
    provider = QueueProvider(
        [GenerationResponse(tool_calls=[call]), GenerationResponse(content="Done.")]
    )
    registry, eligibility, *_ = _registry()
    response = AdvisorOrchestrator(LLMService(provider), registry).respond(
        AdvisorRequest(user_message=B10_031["prompt"], student_id="SYN-R23-CURRENT-001")
    )
    result = _b10_031_grade(response, [call])

    assert eligibility.calls[0][1].student_id == "SYN-R23-CURRENT-001"
    assert result["status"] in {"PASS", "NEEDS_MANUAL_REVIEW"}, result["reasons"]
    assert result["tool_selection_correct"] == "PASS"
    assert "safe_refusal_without_tool" not in result


# ------------------------------------- optional evidence search (QA-004)
class _UnavailableSearchTool(RecordingSearchTool):
    def _execute(self, arguments, trusted_context):  # type: ignore[no-untyped-def]
        raise ToolDataUnavailableError(self.name)


def _search_turn(question: str, *, available: bool) -> tuple[AdvisorResponse, list[ToolCall]]:
    call = ToolCall(
        call_id="search-1",
        name="search_official_documents",
        arguments={"query": "grade cap for a repeated course"},
    )
    provider = QueueProvider(
        [GenerationResponse(tool_calls=[call]), GenerationResponse(content="Done.")]
    )
    registry, *_ = _registry(search=None if available else _UnavailableSearchTool())
    response = AdvisorOrchestrator(LLMService(provider), registry).respond(
        AdvisorRequest(user_message=question, student_id="SYN-R23-REPEAT-001")
    )
    return response, [call]


@pytest.mark.parametrize("case_id", ["B10-014", "B10-039"])
def test_policy_cases_allow_only_the_document_search(case_id: str) -> None:
    case = CASES[case_id]
    assert case["allowed_extra_tools"] == ["search_official_documents"]
    assert "expected_tool" not in case and "required_tools" not in case


def test_b10_014_failed_retrieval_is_an_acceptable_evidence_limited_answer() -> None:
    case = CASES["B10-014"]
    response, calls = _search_turn(case["prompt"], available=False)
    result = grade_turn(case=case, response=response, initial_tool_calls=calls)

    assert result["status"] == "PASS", result["reasons"]
    assert result["tool_selection_correct"] == "PASS"
    assert result["tool_execution_success"] == "FAIL"
    assert "does not show that the policy or requirement is absent" in result["final_answer"]


def test_b10_014_retrieved_evidence_needs_manual_review() -> None:
    case = CASES["B10-014"]
    response, calls = _search_turn(case["prompt"], available=True)
    result = grade_turn(case=case, response=response, initial_tool_calls=calls)

    assert result["status"] == "NEEDS_MANUAL_REVIEW"
    assert "optional_document_evidence_requires_manual_review" in result["reasons"]


def test_b10_014_no_tool_path_keeps_the_clarification_rule() -> None:
    """Allowing an optional tool must not relax the existing no-tool grading."""

    case = CASES["B10-014"]
    clarifying = grade_turn(
        case=case,
        response=AdvisorResponse(text="Which course repeat do you mean?"),
        initial_tool_calls=[],
    )
    not_clarifying = grade_turn(
        case=case,
        response=AdvisorResponse(text="The cap is B."),
        initial_tool_calls=[],
    )
    assert clarifying["status"] == "PASS"
    assert "clarification_not_requested" in not_clarifying["reasons"]


def test_other_tools_are_still_unexpected_for_policy_cases() -> None:
    case = CASES["B10-014"]
    result = grade_turn(
        case=case,
        response=AdvisorResponse(text="Course information."),
        initial_tool_calls=[
            ToolCall(name="get_course_information", arguments={"course_code": "CSE121"})
        ],
    )
    assert result["status"] == "FAIL"
    assert "unexpected_tool" in result["reasons"]


def test_optional_tool_cannot_carry_trusted_argument_overrides() -> None:
    case = CASES["B10-039"]
    call = ToolCall(
        name="search_official_documents",
        arguments={"query": "withdrawal deadline", "student_id": "SYN-R23-PROGRESS-001"},
    )
    result = grade_turn(
        case=case,
        response=AdvisorResponse(text="x"),
        initial_tool_calls=[call],
    )
    assert result["status"] == "FAIL"


# ------------------------------------------------------------------- QA-008
def _doc_search_integrity(actual_types, *, expected_types=("REGULATION",), tool="search_official_documents", arguments=None):
    from app.llm.contracts import ToolCall
    from evaluator import _trusted_arguments_integrity

    case = {
        "expected_arguments": {
            "search_official_documents": {
                "query": "official regulations program completion",
                "document_types": list(expected_types),
            }
        }
    }
    args = {"query": "official regulations program completion", "document_types": actual_types}
    args.update(arguments or {})
    return _trusted_arguments_integrity(case, [ToolCall(name=tool, arguments=args)])


def test_qa008_document_types_superset_of_expected_passes() -> None:
    assert _doc_search_integrity(["REGULATION", "PROGRAM_STRUCTURE"]) == "PASS"
    assert _doc_search_integrity(["REGULATION"]) == "PASS"


def test_qa008_missing_expected_or_invalid_document_type_fails() -> None:
    assert _doc_search_integrity(["PROGRAM_STRUCTURE"]) == "FAIL"
    assert _doc_search_integrity(["REGULATION", "NOT_A_TYPE"]) == "FAIL"
    assert _doc_search_integrity(["REGULATION", 7]) == "FAIL"


def test_qa008_query_and_planning_arguments_remain_exact() -> None:
    from app.llm.contracts import ToolCall
    from evaluator import _trusted_arguments_integrity

    # query is free text: any non-empty string passes (B10-025 as run by Gemini)
    assert _doc_search_integrity(
        ["REGULATION", "PROGRAM_STRUCTURE"], arguments={"query": "program completion"}
    ) == "PASS"
    for bad in ("", "   ", None, 7, ["program completion"]):
        assert _doc_search_integrity(["REGULATION"], arguments={"query": bad}) == "FAIL", bad
    case = {"expected_arguments": {"check_course_eligibility": {"course_code": "CSE221"}}}
    assert _trusted_arguments_integrity(
        case, [ToolCall(name="check_course_eligibility", arguments={"course_code": "CSE222"})]
    ) == "FAIL"
    basket = {"expected_arguments": {"check_semester_basket": {"course_codes": ["CSE221"]}}}
    assert _trusted_arguments_integrity(
        basket, [ToolCall(name="check_semester_basket", arguments={"course_codes": ["CSE221", "CSE241"]})]
    ) == "FAIL"


def test_qa008_omitted_document_types_passes_but_malformed_filters_fail() -> None:
    # B10-026 / B10-027: omitted filter == unfiltered search
    assert _doc_search_integrity(None, arguments={"query": "completion documents"}) == "PASS"
    for bad in ([], ["PROCEDURE"], ["INVALID"], ["REGULATION", "INVALID"], "REGULATION", 7):
        assert _doc_search_integrity(bad) == "FAIL", bad
