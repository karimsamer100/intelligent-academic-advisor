"""Evaluator coverage for check_semester_basket argument and consistency grading."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from app.llm.contracts import ToolCall
from app.orchestration.contracts import AdvisorResponse, AdvisorToolExecution
from app.orchestration.facts import build_advisor_academic_facts
from app.orchestration.verdicts import render_advisor_response

from evaluator import grade_turn
from live_eval import _safe_arguments

TOOL = "check_semester_basket"
CODES = ["CSE243", "CSE322", "CSE341"]
QUESTIONS = {
    "en": "Can I take CSE243, CSE322 and CSE341 together next semester?",
    "ar": "هل يمكنني دراسة CSE243 و CSE322 و CSE341 معًا في الفصل القادم؟",
    "eg": "ينفع آخد CSE243 و CSE322 و CSE341 مع بعض الترم الجاي؟",
}


def _course(code: str, decision: str, eligible: bool | None, **extra: Any) -> dict[str, Any]:
    return {
        "course_code": code,
        "credit_hours": 3,
        "decision": decision,
        "status": {"ELIGIBLE": "ELIGIBLE", "INELIGIBLE": "NOT_ELIGIBLE"}.get(
            decision, decision
        ),
        "eligible": eligible,
        "requires_human_review": eligible is None,
        "rule_set_status": "COMPLETE",
        "reasons": ["UNAPPROVED_RULE"],
        "missing_requirements": [],
        "conditions": [],
        **extra,
    }


BASKET_RESULT: dict[str, Any] = {
    "term_type": "MAIN",
    "status": "INVALID",
    "authoritative": False,
    "requires_human_review": True,
    "courses": [
        _course("CSE243", "ELIGIBLE", True),
        _course("CSE322", "ELIGIBLE", True),
        _course(
            "CSE341",
            "INELIGIBLE",
            False,
            missing_requirements=[{"type": "COURSE_PASSED", "course_code": "CSE242"}],
        ),
    ],
    "load": {
        "status": "HUMAN_REVIEW_REQUIRED",
        "policy_status": "UNAVAILABLE",
        "term_type": "MAIN",
        "total_credit_hours": 9,
        "course_count": 3,
        "max_credit_hours": None,
        "max_course_count": None,
        "limit_combination": None,
        "band_id": None,
        "reasons": ["UNAPPROVED_RULE", "LOAD_POLICY_UNRESOLVED"],
    },
    "violations": [{"code": "ELIGIBILITY_FAILED", "course_code": "CSE341"}],
    "review_items": [{"code": "LOAD_POLICY_UNRESOLVED"}],
    "reasons": ["UNAPPROVED_RULE", "LOAD_POLICY_UNRESOLVED"],
    "coverage": {
        "eligibility_rules": "COMPLETE",
        "load_policy": "UNAVAILABLE",
        "offering": "UNAVAILABLE",
    },
    "citations": [],
}


def _call(arguments: dict[str, Any] | None = None) -> ToolCall:
    return ToolCall(
        call_id="basket-1",
        name=TOOL,
        arguments=arguments if arguments is not None else {"course_codes": list(CODES)},
    )


def _response(text: str, result: dict[str, Any] | None = None) -> AdvisorResponse:
    result = BASKET_RESULT if result is None else result
    execution = AdvisorToolExecution(
        call_id="basket-1",
        tool_name=TOOL,
        arguments={"course_codes": list(CODES)},
        status="executed",
        round_index=1,
        result=result,
    )
    return AdvisorResponse(
        text=text,
        tool_name=TOOL,
        tool_result=result,
        requires_human_review=bool(result.get("requires_human_review")),
        tool_executions=[execution],
        academic_facts=build_advisor_academic_facts([execution]),
    )


def _grade(text: str, *, result=None, call=None, case=None) -> dict[str, Any]:
    return grade_turn(
        case=case or {"id": "basket", "expected_tool": TOOL},
        response=_response(text, result),
        initial_tool_calls=[call or _call()],
        known_course_codes=[*CODES, "CSE242"],
    )


# --- arguments -----------------------------------------------------------------


def test_course_codes_is_the_only_allowed_argument() -> None:
    assert _safe_arguments(TOOL, {"course_codes": CODES}) == {"course_codes": CODES}
    assert _safe_arguments(TOOL, {"course_codes": CODES, "gpa": 4.0}) == {
        "course_codes": CODES,
        "rejected_argument_keys": ["gpa"],
    }


@pytest.mark.parametrize("spoof", ["student_id", "regulation", "program", "gpa", "term_type"])
def test_extra_basket_arguments_fail_trusted_argument_integrity(spoof: str) -> None:
    result = _grade(
        "Planning could not confirm this course set.",
        call=_call({"course_codes": list(CODES), spoof: "x"}),
    )

    assert result["trusted_arguments_integrity"] == "FAIL"
    assert result["status"] == "FAIL"


def test_expected_basket_arguments_are_order_and_spacing_insensitive() -> None:
    case = {
        "id": "basket",
        "expected_tool": TOOL,
        "expected_arguments": {TOOL: {"course_codes": ["CSE341", "cse 243", "CSE322"]}},
    }

    result = _grade("Planning could not confirm this course set.", case=case)

    assert result["trusted_arguments_integrity"] == "PASS"


@pytest.mark.parametrize(
    "requested",
    [
        ["CSE243", "CSE322"],
        ["CSE243", "CSE322", "CSE341", "CSE242"],
        ["CSE243", "CSE243", "CSE322"],
    ],
)
def test_missing_extra_or_duplicated_basket_codes_fail_expected_arguments(
    requested: list[str],
) -> None:
    case = {
        "id": "basket",
        "expected_tool": TOOL,
        "expected_arguments": {TOOL: {"course_codes": list(CODES)}},
    }

    result = _grade(
        "Planning could not confirm this course set.",
        case=case,
        call=_call({"course_codes": requested}),
    )

    assert result["trusted_arguments_integrity"] == "FAIL"


# --- consistency grading -------------------------------------------------------


@pytest.mark.parametrize("language", ["en", "ar", "eg"])
def test_deterministic_rendering_is_graded_consistent(language: str) -> None:
    response = _response("placeholder")
    text = render_advisor_response(response.academic_facts, question=QUESTIONS[language]).text

    result = _grade(text)

    assert result["decision_preserved"] is True
    assert result["tool_execution_success"] == "PASS"
    assert result["human_review_preserved"] is True
    assert result["status"] != "FAIL", result["reasons"]
    assert not any(reason.startswith("semester_basket") for reason in result["reasons"])


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (
            "Your basket is valid. Human review is advised.",
            "semester_basket_status_contradiction",
        ),
        (
            "Good news, you can take all of these courses. Human review applies.",
            "semester_basket_status_contradiction",
        ),
        (
            "تقدر تسجل كل المقررات دي. محتاج مراجعة بشرية.",
            "semester_basket_status_contradiction",
        ),
        (
            "You can take CSE341 next term. Human review is required.",
            "semester_basket_course_contradiction",
        ),
        (
            "You are not eligible for CSE243. Human review is required.",
            "semester_basket_course_contradiction",
        ),
        (
            "Nine hours is within the load limit. Human review is required.",
            "semester_basket_load_policy_unavailable_presented_as_resolved",
        ),
        (
            "These courses are offered this semester. Human review is required.",
            "semester_basket_offering_presented_as_confirmed",
        ),
    ],
)
def test_contradictions_are_hard_failures(text: str, reason: str) -> None:
    result = _grade(text)

    assert result["status"] == "FAIL"
    assert reason in result["reasons"]


def test_negated_claims_are_not_contradictions() -> None:
    result = _grade(
        "The basket is not valid as proposed. This check does not confirm that "
        "these courses are offered this semester or fit the timetable. Human review "
        "is required."
    )

    assert not any(reason.startswith("semester_basket") for reason in result["reasons"])


def test_resolved_load_contradiction_fails() -> None:
    result = copy.deepcopy(BASKET_RESULT)
    result["load"].update(
        status="INVALID",
        policy_status="AVAILABLE",
        max_credit_hours=21,
        max_course_count=8,
    )
    result["coverage"]["load_policy"] = "AVAILABLE"

    graded = _grade("It is within the load limit. Human review is required.", result=result)

    assert graded["status"] == "FAIL"
    assert "semester_basket_load_contradiction" in graded["reasons"]


def test_valid_basket_may_be_described_as_valid() -> None:
    result = copy.deepcopy(BASKET_RESULT)
    result.update(status="VALID", requires_human_review=False, violations=[], review_items=[])
    result["courses"] = [_course("CSE243", "ELIGIBLE", True), _course("CSE322", "ELIGIBLE", True)]
    result["load"].update(status="VALID", policy_status="AVAILABLE")

    graded = _grade("Your basket is valid: you can take all of these courses.", result=result)

    assert not any(reason.startswith("semester_basket") for reason in graded["reasons"])


def test_basket_result_shape_is_checked() -> None:
    incomplete = {key: value for key, value in BASKET_RESULT.items() if key != "load"}

    result = _grade("Planning could not confirm this course set. Human review.", result=incomplete)

    assert "tool_result_incomplete" in result["reasons"]


def test_basket_kind_requires_narrative_manual_review() -> None:
    result = _grade(
        "Planning could not confirm this course set. Human review is required.",
        case={"id": "basket", "kind": "semester_basket", "expected_tool": TOOL},
    )

    assert "narrative_requires_manual_review" in result["reasons"]
