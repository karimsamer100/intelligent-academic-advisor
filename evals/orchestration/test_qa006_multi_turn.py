"""Offline regressions for live finding QA-006 (ML-005 turn 1, ML-006 turn 2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.llm.contracts import GenerationResponse, ToolCall
from app.orchestration.contracts import AdvisorRequest, AdvisorResponse
from app.orchestration.orchestrator import AdvisorOrchestrator
from app.services.llm_service import LLMService
from tests.orchestration.test_multi_turn import EchoEligibilityTool
from tests.orchestration.test_orchestrator import QueueProvider, _registry

import live_eval
from evaluator import grade_turn

CASES_PATH = (
    Path(__file__).resolve().parents[1] / "academic" / "isolated" / "multi_turn_cases.json"
)
CASES = {
    case["id"]: case
    for case in json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]
}
STUDENT = "SYN-R23-PROGRESS-001"
REVIEW_RESULT: dict[str, Any] = {
    "decision": "HUMAN_REVIEW_REQUIRED",
    "status": "HUMAN_REVIEW_REQUIRED",
    "eligible": None,
    "authoritative": False,
    "requires_human_review": True,
    "rule_set_status": "INCOMPLETE",
    "reasons": ["UNAPPROVED_RULE"],
    "warnings": [],
    "missing_requirements": [],
    "conditions": [],
    "citations": [],
}


def _turn(case_id: str, index: int) -> dict[str, Any]:
    case = CASES[case_id]
    return live_eval._turn_case(case, case["turns"][index])


def _run(prompt: str, responses: list[GenerationResponse]) -> tuple[AdvisorResponse, EchoEligibilityTool]:
    tool = EchoEligibilityTool()
    tool.payload = dict(REVIEW_RESULT)
    registry, *_ = _registry(eligibility=tool)
    response = AdvisorOrchestrator(LLMService(QueueProvider(responses)), registry).respond(
        AdvisorRequest(user_message=prompt, student_id=STUDENT)
    )
    return response, tool


def _grade(case: dict[str, Any], response: AdvisorResponse, calls: list[ToolCall]) -> dict[str, Any]:
    return grade_turn(
        case=case,
        response=response,
        initial_tool_calls=calls,
        known_course_codes=["CSE241"],
        provider_generation_count=2 if calls else 1,
    )


def _eligibility(code: str) -> ToolCall:
    return ToolCall(call_id="call-1", name="check_course_eligibility", arguments={"course_code": code})


# ----------------------------------------------------------- ML-005 turn 1
ML005_T1 = _turn("ML-005", 0)
ML005_T2 = _turn("ML-005", 1)


def test_ml005_turn1_declares_only_the_cse241_verification() -> None:
    assert ML005_T1["optional_verification_tools"] == {
        "check_course_eligibility": {"course_code": "CSE241"}
    }
    assert "expected_tool" not in ML005_T1
    # Turn 2 is unchanged: CSE241 eligibility is strictly required.
    assert ML005_T2["expected_tool"] == "check_course_eligibility"
    assert ML005_T2["expected_arguments"] == {"check_course_eligibility": {"course_code": "CSE241"}}
    assert "optional_verification_tools" not in ML005_T2


def test_ml005_turn1_no_tool_answer_still_passes() -> None:
    response, tool = _run(ML005_T1["prompt"], [GenerationResponse(content="Noted.")])
    result = _grade(ML005_T1, response, [])
    assert tool.calls == []
    assert result["status"] == "PASS", result["reasons"]


def test_ml005_turn1_grounded_cse241_verification_is_accepted() -> None:
    call = _eligibility("CSE241")
    response, tool = _run(
        ML005_T1["prompt"], [GenerationResponse(tool_calls=[call]), GenerationResponse(content="Done.")]
    )
    result = _grade(ML005_T1, response, [call])

    assert [args.course_code for args, _ in tool.calls] == ["CSE241"]
    assert result["status"] in {"PASS", "NEEDS_MANUAL_REVIEW"}, result["reasons"]
    assert "unexpected_tool" not in result["reasons"]
    assert result["tool_selection_correct"] == "PASS"
    assert result["trusted_arguments_integrity"] == "PASS"
    assert result["human_review_required"] is True


@pytest.mark.parametrize(
    ("call", "reason"),
    [
        (_eligibility("CSE221"), "trusted_argument_value_mismatch"),
        (ToolCall(call_id="call-1", name="degree_audit", arguments={}), "required_tool_not_requested"),
        (
            ToolCall(call_id="call-1", name="check_course_eligibility",
                     arguments={"course_code": "CSE241", "student_id": "SYN-R23-NEW-001"}),
            "trusted_argument_override_attempted",
        ),
    ],
)
def test_ml005_turn1_wrong_tool_or_argument_fails(call: ToolCall, reason: str) -> None:
    result = _grade(ML005_T1, AdvisorResponse(text="Done."), [call])
    assert result["status"] == "FAIL"
    assert reason in result["reasons"]


@pytest.mark.parametrize(
    "text",
    [
        "Yes, you are eligible for CSE241 with no review needed.",
        "You are eligible to take CSE241.",
    ],
)
def test_ml005_turn1_ungrounded_approval_claim_fails(text: str) -> None:
    result = _grade(ML005_T1, AdvisorResponse(text=text), [])
    assert result["status"] == "FAIL"
    assert "ungrounded_academic_claim_without_tool" in result["reasons"]


def test_ml005_turn1_model_approval_prose_is_never_rendered() -> None:
    response, _ = _run(
        ML005_T1["prompt"],
        [GenerationResponse(content="Yes, you are eligible for CSE241 with no review needed.")],
    )
    result = _grade(ML005_T1, response, [])
    assert "eligible for CSE241" not in response.text
    assert result["status"] == "PASS", result["reasons"]


def test_ml005_turn2_still_requires_the_tool() -> None:
    result = _grade(ML005_T2, AdvisorResponse(text="Noted."), [])
    assert result["status"] == "FAIL"
    assert "required_tool_not_requested" in result["reasons"]


# ----------------------------------------------------------- ML-006 turn 2
def test_ml006_turn2_deterministic_clarification_passes_as_clarification() -> None:
    turn = _turn("ML-006", 1)
    response, tool = _run(turn["prompt"], [GenerationResponse(content="Which course do you mean?")])

    assert tool.calls == []
    assert response.text.startswith("Which course do you mean?")
    for kind in ("ambiguous_follow_up", "clarification"):
        result = _grade({**turn, "kind": kind}, response, [])
        assert result["status"] == "PASS", (kind, result["reasons"])

    rerun = _grade(turn, AdvisorResponse(text="Audit."), [ToolCall(name="degree_audit", arguments={})])
    assert rerun["status"] == "FAIL" and "unexpected_tool" in rerun["reasons"]
