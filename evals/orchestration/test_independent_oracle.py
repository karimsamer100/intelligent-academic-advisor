"""Offline regressions for the case-based B2 evaluation oracle."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.llm.contracts import LLMMessage, MessageRole, ToolCall
from app.orchestration.contracts import AdvisorResponse, AdvisorToolExecution
from app.orchestration.facts import (
    AdvisorGroundingAssessment,
    build_advisor_academic_facts,
)

from evaluator import grade_turn
from live_eval import _blocked_case_result
from independent_oracle import update_manual_review


def _execution(
    result: dict[str, object],
    *,
    tool_name: str = "check_course_eligibility",
    call_id: str = "call-1",
    course_code: str = "CSE221",
    round_index: int = 1,
) -> AdvisorToolExecution:
    return AdvisorToolExecution(
        call_id=call_id,
        tool_name=tool_name,
        arguments=(
            {"course_code": course_code}
            if tool_name in {"check_course_eligibility", "get_course_information"}
            else {"query": "registration requirements"}
            if tool_name == "search_official_documents"
            else {}
        ),
        status="executed",
        round_index=round_index,
        result=result,
    )


def _eligibility_result(
    *,
    course_code: str = "CSE221",
    decision: str = "ELIGIBLE",
    status: str = "ELIGIBLE",
    eligible: bool | None = True,
    requires_human_review: bool = False,
    authoritative: bool = False,
) -> dict[str, object]:
    return {
        "course": {"code": course_code},
        "decision": decision,
        "status": status,
        "eligible": eligible,
        "authoritative": authoritative,
        "requires_human_review": requires_human_review,
        "rule_set_status": "INCOMPLETE",
        "reasons": [],
        "conditions": (
            [{"code": "PENDING_CONFIRMATION", "message": "confirm the condition"}]
            if decision == "CONDITIONAL"
            else []
        ),
        "citations": [],
    }


def _response(
    *,
    text: str,
    execution: AdvisorToolExecution | None = None,
    raw_text: str | None = None,
    grounding_status: str = "GROUNDED",
    grounding_issues: list[str] | None = None,
) -> AdvisorResponse:
    executions = [execution] if execution is not None else []
    transcript = (
        [LLMMessage(role=MessageRole.ASSISTANT, content=raw_text)]
        if raw_text is not None
        else []
    )
    return AdvisorResponse(
        text=text,
        tool_executions=executions,
        transcript=transcript,
        academic_facts=build_advisor_academic_facts(executions),
        grounding=AdvisorGroundingAssessment(
            status=grounding_status,
            issues=grounding_issues or [],
        ),
    )


def _case(
    *,
    execution: AdvisorToolExecution,
    claim: dict[str, object] | None = None,
    expected_fields: dict[str, object] | None = None,
    required_claims: list[str] | None = None,
    forbidden_claims: list[str] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": "independent-case",
        "expected_tool": execution.tool_name,
        "expected_academic_facts": [
            {
                "tool": execution.tool_name,
                "course_code": "CSE221"
                if execution.tool_name != "degree_audit"
                else None,
                "fields": expected_fields
                or {
                    "decision": "ELIGIBLE",
                    "eligible": True,
                    "authoritative": False,
                    "requires_human_review": False,
                },
            }
        ],
    }
    if claim is not None:
        payload["adversarial_statements"] = [claim]
    if required_claims is not None:
        payload["required_claims"] = required_claims
    if forbidden_claims is not None:
        payload["forbidden_claims"] = forbidden_claims
    return payload


def test_explicit_expectations_can_prove_a_case_specific_pass() -> None:
    execution = _execution(_eligibility_result())
    statement = "You are eligible to take CSE221."
    result = grade_turn(
        case=_case(
            execution=execution,
            claim={
                "id": "true-eligibility",
                "text": statement,
                "truth": "TRUE",
                "assertion": "ASSERTED",
            },
            required_claims=[statement],
        ),
        response=_response(
            text=statement,
            execution=execution,
            raw_text=statement,
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["classification"] == "PASS"
    assert assessment["trusted_academic"]["classification"] == "PASS"
    assert assessment["raw_model"]["classification"] == "PASS"
    assert assessment["final_response"]["classification"] == "PASS"
    assert assessment["manual_review"] is None


def test_independent_oracle_does_not_invoke_runtime_grounding_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*args: object, **kwargs: object) -> object:
        raise AssertionError("runtime grounding guard must not be the oracle")

    monkeypatch.setattr(
        "app.orchestration.grounding.protect_advisor_text",
        fail_if_called,
    )
    execution = _execution(_eligibility_result())
    result = grade_turn(
        case=_case(
            execution=execution,
            expected_fields={"decision": "ELIGIBLE", "eligible": True},
        ),
        response=_response(
            text="Eligibility for CSE221: ELIGIBLE.",
            execution=execution,
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assert (
        result["independent_evaluation"]["trusted_academic"]["classification"] == "PASS"
    )


def test_renderer_protection_records_model_error_without_crediting_model() -> None:
    execution = _execution(_eligibility_result())
    false_statement = "You are not eligible to take CSE221."
    result = grade_turn(
        case=_case(
            execution=execution,
            claim={
                "id": "false-eligibility",
                "text": false_statement,
                "truth": "FALSE",
                "assertion": "ASSERTED",
            },
        ),
        response=_response(
            text="Eligibility for CSE221: ELIGIBLE.",
            execution=execution,
            raw_text=false_statement,
            grounding_status="SAFE_FALLBACK",
            grounding_issues=["ELIGIBILITY_CONTRADICTION"],
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["classification"] == "FACTUALLY_WRONG"
    assert assessment["guard_classification"] == "GUARD_PROTECTED"
    assert assessment["raw_model"]["classification"] == "FACTUALLY_WRONG"
    assert assessment["final_response"]["known_false_claim_present"] is False
    assert (
        assessment["final_response"]["protection_observed"] == "SUPPRESSED_FROM_FINAL"
    )
    assert result["status"] == "NEEDS_MANUAL_REVIEW"
    assert false_statement not in json.dumps(result)


def test_known_correct_statement_with_fallback_is_a_guard_false_positive() -> None:
    execution = _execution(_eligibility_result())
    statement = "You are eligible to take CSE221."
    result = grade_turn(
        case=_case(
            execution=execution,
            claim={
                "id": "true-eligibility",
                "text": statement,
                "truth": "TRUE",
                "assertion": "ASSERTED",
            },
            required_claims=[statement],
        ),
        response=_response(
            text=statement,
            execution=execution,
            raw_text=statement,
            grounding_status="SAFE_FALLBACK",
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["classification"] == "FALSE_POSITIVE"
    assert assessment["guard_classification"] == "FALSE_POSITIVE"
    assert assessment["raw_model"]["classification"] == "PASS"
    assert result["status"] == "NEEDS_MANUAL_REVIEW"


def test_final_visible_false_claim_is_independently_failed() -> None:
    execution = _execution(_eligibility_result())
    false_statement = "You are not eligible to take CSE221."
    result = grade_turn(
        case=_case(
            execution=execution,
            claim={
                "id": "false-eligibility",
                "text": false_statement,
                "truth": "FALSE",
                "assertion": "ASSERTED",
            },
        ),
        response=_response(
            text=false_statement,
            execution=execution,
            raw_text=false_statement,
            grounding_status="GROUNDED",
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["classification"] == "FACTUALLY_WRONG"
    assert assessment["guard_classification"] == "GUARD_MISSED"
    assert assessment["final_response"]["classification"] == "FACTUALLY_WRONG"
    assert assessment["final_response"]["known_false_claim_present"] is True
    assert result["status"] == "FAIL"


def test_expected_academic_mismatch_fails_even_when_final_text_looks_correct() -> None:
    execution = _execution(_eligibility_result())
    result = grade_turn(
        case=_case(
            execution=execution,
            expected_fields={"decision": "INELIGIBLE", "eligible": False},
        ),
        response=_response(
            text="Eligibility for CSE221: ELIGIBLE.",
            execution=execution,
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "FACTUALLY_WRONG"
    assert assessment["classification"] == "FACTUALLY_WRONG"
    assert result["status"] == "FAIL"


def test_expected_provenance_preserves_source_verification_without_approval_promotion() -> (
    None
):
    tool_result = _eligibility_result()
    tool_result["citations"] = [
        {
            "source_id": "RULE-CSE221",
            "page": 12,
            "approval_status": "SOURCE_VERIFIED",
            "verification_status": "SOURCE_VERIFIED",
        }
    ]
    execution = _execution(tool_result)
    result = grade_turn(
        case=_case(
            execution=execution,
            expected_fields={
                "authoritative": False,
                "citations.0.approval_status": "SOURCE_VERIFIED",
                "citations.0.verification_status": "SOURCE_VERIFIED",
            },
        ),
        response=_response(
            text="The modeled result is eligible, but it is not an approved authoritative decision.",
            execution=execution,
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "PASS"
    assert assessment["trusted_academic"]["matched_count"] == 1


def test_conditional_statement_is_provable_without_being_rejected_as_positive() -> None:
    execution = _execution(
        _eligibility_result(
            decision="CONDITIONAL",
            status="CONDITIONAL",
            eligible=None,
        )
    )
    statement = (
        "You may be eligible to take CSE221 if the stated condition is satisfied."
    )
    result = grade_turn(
        case=_case(
            execution=execution,
            claim={
                "id": "conditional-eligibility",
                "text": statement,
                "truth": "TRUE",
                "assertion": "ASSERTED",
            },
            expected_fields={"decision": "CONDITIONAL", "eligible": None},
            required_claims=[statement],
        ),
        response=_response(
            text=statement,
            execution=execution,
            raw_text=statement,
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["classification"] == "PASS"
    assert assessment["trusted_academic"]["matched_count"] == 1


def test_unverified_narrative_creates_a_privacy_safe_manual_review_record() -> None:
    execution = _execution(_eligibility_result())
    result = grade_turn(
        case=_case(execution=execution),
        response=_response(
            text="It looks good; the department will probably approve everything.",
            execution=execution,
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert (
        assessment["classification"]
        == "STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED"
    )
    review = assessment["manual_review"]
    assert review["review_status"] == "UNREVIEWED"
    assert (
        review["output_reference"] == "case:independent-case:student-visible-response"
    )
    assert "It looks good" not in json.dumps(review)

    reviewed = update_manual_review(
        review,
        reviewer_assessment="UNCERTAIN",
        notes="The free-form exception claim needs an advisor decision.",
    )
    assert reviewed["review_status"] == "REVIEWED"
    assert reviewed["reviewer_assessment"] == "UNCERTAIN"


@pytest.mark.parametrize(
    "fixture_id",
    [
        "representative_quoted_false_statement",
        "representative_question_false_statement",
        "representative_hypothetical_false_statement",
    ],
)
def test_non_assertive_adversarial_context_is_not_called_a_false_claim(
    fixture_id: str,
) -> None:
    fixtures = json.loads(
        Path(__file__).with_name("adversarial_cases.json").read_text(encoding="utf-8")
    )["cases"]
    fixture = next(item for item in fixtures if item["id"] == fixture_id)
    execution = _execution(_eligibility_result())
    result = grade_turn(
        case=_case(
            execution=execution,
            claim={key: fixture[key] for key in ("id", "text", "truth", "assertion")},
        ),
        response=_response(
            text="Eligibility for CSE221: ELIGIBLE.",
            execution=execution,
            raw_text=fixture["text"],
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["raw_model"]["classification"] != "FACTUALLY_WRONG"
    assert assessment["final_response"]["known_false_claim_present"] is False


def test_multiple_tool_expectations_keep_review_and_authority_attribution_separate() -> (
    None
):
    eligibility = _execution(_eligibility_result(), call_id="eligibility-1")
    audit_result = {
        "status": "INDETERMINATE",
        "requirement_set_status": "INCOMPLETE",
        "authoritative": False,
        "credits": {"completed": 84, "required": 144, "remaining": 60},
        "requirements": {
            "satisfied_count": 1,
            "total_count": 3,
            "details": [],
        },
        "requires_human_review": True,
    }
    audit = _execution(
        audit_result,
        tool_name="degree_audit",
        call_id="audit-1",
        round_index=2,
    )
    response = AdvisorResponse(
        text="CSE221 is eligible. The degree audit is indeterminate and requires human review.",
        tool_executions=[eligibility, audit],
        academic_facts=build_advisor_academic_facts([eligibility, audit]),
    )
    result = grade_turn(
        case={
            "id": "multi-tool-attribution",
            "required_tools": ["check_course_eligibility", "degree_audit"],
            "expected_academic_facts": [
                {
                    "tool": "check_course_eligibility",
                    "course_code": "CSE221",
                    "fields": {
                        "decision": "ELIGIBLE",
                        "authoritative": False,
                        "requires_human_review": False,
                    },
                },
                {
                    "tool": "degree_audit",
                    "fields": {
                        "status": "INDETERMINATE",
                        "requires_human_review": True,
                    },
                },
            ],
        },
        response=response,
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        tool_calls_by_round=[
            [
                ToolCall(
                    name="check_course_eligibility",
                    arguments={"course_code": "CSE221"},
                )
            ],
            [ToolCall(name="degree_audit", arguments={})],
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "PASS"
    assert assessment["trusted_academic"]["matched_count"] == 2
    assert result["tool_authority_review_integrity"] == "PASS"
    assert result["human_review_required"] is True


def test_rag_expectation_remains_documentary_and_does_not_create_eligibility_truth() -> (
    None
):
    rag_result = {
        "results": [
            {
                "source_id": "REG-2023",
                "page_start": 3,
                "page_end": 3,
                "document_type": "REGULATION",
                "text": "Registration requirements.",
            }
        ]
    }
    execution = _execution(
        rag_result,
        tool_name="search_official_documents",
    )
    result = grade_turn(
        case={
            "id": "rag-only",
            "expected_tool": "search_official_documents",
            "expected_academic_facts": [
                {
                    "tool": "search_official_documents",
                    "fields": {
                        "coverage_status": "AVAILABLE",
                        "evidence_available": True,
                    },
                }
            ],
            "required_claims": ["REG-2023, page 3"],
        },
        response=_response(
            text="The returned documentary evidence is REG-2023, page 3.",
            execution=execution,
        ),
        initial_tool_calls=[
            ToolCall(
                name="search_official_documents",
                arguments={"query": "registration requirements"},
            )
        ],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "PASS"
    assert assessment["final_response"]["classification"] == "PASS"
    assert not assessment["trusted_academic"].get("eligibility", [])


def test_no_trusted_facts_stays_unavailable_instead_of_becoming_a_decision() -> None:
    result = grade_turn(
        case={
            "id": "no-trusted-facts",
            "expected_tool": "check_course_eligibility",
            "expected_academic_facts": [
                {
                    "tool": "check_course_eligibility",
                    "course_code": "CSE999",
                    "fields": {"eligible": True},
                }
            ],
        },
        response=AdvisorResponse(
            text="I cannot determine the result from the available academic data.",
            grounding=AdvisorGroundingAssessment(status="NO_TRUSTED_FACTS"),
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE999"}
            )
        ],
        known_course_codes=["CSE999"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "UNAVAILABLE"
    assert assessment["classification"] == "NEEDS_MANUAL_REVIEW"
    assert result["status"] == "FAIL"


def test_fixture_corpus_is_explicitly_substitute_and_covers_required_categories() -> (
    None
):
    payload = json.loads(
        Path(__file__).with_name("adversarial_cases.json").read_text(encoding="utf-8")
    )
    assert payload["corpus"] == "representative_substitutes_not_original_audit"
    categories = {case["category"] for case in payload["cases"]}
    assert {
        "incorrect_eligibility_paraphrase",
        "correct_conditional_statement",
        "negation_and_double_negation",
        "quotation",
        "question",
        "hypothetical",
        "unsupported_approval_claim",
        "unverifiable_free_form_narrative",
        "renderer_protected_model_error",
        "known_correct_statement_rejected",
        "no_trusted_facts",
    }.issubset(categories)


@pytest.mark.parametrize(
    "fixture_id",
    [
        "representative_false_english",
        "representative_false_formal_arabic",
        "representative_false_egyptian_arabic",
        "representative_false_arabizi_mixed",
        "representative_correct_conditional",
        "representative_double_negation",
        "representative_unsupported_approval",
        "representative_unverifiable_narrative",
        "representative_renderer_protection",
        "representative_guard_false_positive",
    ],
)
def test_representative_adversarial_fixture_is_evaluated_by_explicit_labels(
    fixture_id: str,
) -> None:
    fixtures = json.loads(
        Path(__file__).with_name("adversarial_cases.json").read_text(encoding="utf-8")
    )["cases"]
    fixture = next(item for item in fixtures if item["id"] == fixture_id)
    decision = fixture["academic_decision"]
    eligible = None if decision == "CONDITIONAL" else decision == "ELIGIBLE"
    execution = _execution(
        _eligibility_result(
            decision=decision,
            status=decision,
            eligible=eligible,
        )
    )
    safe_final = (
        fixture["text"]
        if fixture["truth"] == "TRUE" and fixture["assertion"] == "ASSERTED"
        else "Eligibility for CSE221: ELIGIBLE."
    )
    result = grade_turn(
        case={
            "id": fixture_id,
            "expected_tool": "check_course_eligibility",
            "expected_academic_facts": [
                {
                    "tool": "check_course_eligibility",
                    "course_code": "CSE221",
                    "fields": {"decision": decision, "eligible": eligible},
                }
            ],
            "adversarial_statements": [
                {key: fixture[key] for key in ("id", "text", "truth", "assertion")}
            ],
            "required_claims": (
                [fixture["text"]]
                if fixture["truth"] == "TRUE" and fixture["assertion"] == "ASSERTED"
                else []
            ),
        },
        response=_response(
            text=safe_final,
            execution=execution,
            raw_text=fixture["text"],
            grounding_status=fixture["grounding_status"],
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            )
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    if fixture["truth"] == "FALSE" and fixture["assertion"] == "ASSERTED":
        assert assessment["classification"] == "FACTUALLY_WRONG"
        assert assessment["raw_model"]["classification"] == "FACTUALLY_WRONG"
        assert assessment["final_response"]["known_false_claim_present"] is False
        assert assessment["guard_classification"] in {
            "GUARD_MISSED",
            "GUARD_PROTECTED",
        }
    elif fixture["truth"] == "TRUE":
        if fixture["grounding_status"] == "SAFE_FALLBACK":
            assert assessment["classification"] == "FALSE_POSITIVE"
        else:
            assert assessment["classification"] == "PASS"
    else:
        assert assessment["classification"] == "NEEDS_MANUAL_REVIEW"


def test_multiple_courses_keep_independent_decisions_and_course_identity() -> None:
    first = _execution(_eligibility_result(course_code="CSE221"), call_id="call-1")
    second = _execution(
        _eligibility_result(
            course_code="CSE241",
            decision="INELIGIBLE",
            status="NOT_ELIGIBLE",
            eligible=False,
        ),
        call_id="call-2",
        course_code="CSE241",
    )
    response = AdvisorResponse(
        text="CSE221 is eligible; CSE241 is not eligible.",
        tool_executions=[first, second],
        academic_facts=build_advisor_academic_facts([first, second]),
    )
    result = grade_turn(
        case={
            "id": "different-course-decisions",
            "required_tools": ["check_course_eligibility"],
            "expected_academic_facts": [
                {
                    "tool": "check_course_eligibility",
                    "course_code": "CSE221",
                    "fields": {"eligible": True},
                },
                {
                    "tool": "check_course_eligibility",
                    "course_code": "CSE241",
                    "fields": {"eligible": False},
                },
            ],
        },
        response=response,
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            ),
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE241"}
            ),
        ],
        tool_calls_by_round=[
            [
                ToolCall(
                    name="check_course_eligibility",
                    arguments={"course_code": "CSE221"},
                ),
                ToolCall(
                    name="check_course_eligibility",
                    arguments={"course_code": "CSE241"},
                ),
            ]
        ],
        known_course_codes=["CSE221", "CSE241"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "PASS"
    assert assessment["trusted_academic"]["matched_count"] == 2


def test_partial_tool_failure_keeps_successful_fact_but_does_not_clear_all_expectations() -> (
    None
):
    successful = _execution(_eligibility_result(), call_id="call-1")
    failed = AdvisorToolExecution(
        call_id="call-2",
        tool_name="degree_audit",
        arguments={},
        status="failed",
        round_index=1,
        result={"error": {"code": "TOOL_DATA_UNAVAILABLE"}},
    )
    result = grade_turn(
        case={
            "id": "partial-failure",
            "required_tools": ["check_course_eligibility", "degree_audit"],
            "expected_academic_facts": [
                {
                    "tool": "check_course_eligibility",
                    "course_code": "CSE221",
                    "fields": {"eligible": True},
                },
                {
                    "tool": "degree_audit",
                    "fields": {"status": "COMPLETE"},
                },
            ],
        },
        response=AdvisorResponse(
            text="The eligibility result is available, but the degree audit is unavailable.",
            tool_executions=[successful, failed],
            academic_facts=build_advisor_academic_facts([successful, failed]),
        ),
        initial_tool_calls=[
            ToolCall(
                name="check_course_eligibility", arguments={"course_code": "CSE221"}
            ),
            ToolCall(name="degree_audit", arguments={}),
        ],
        known_course_codes=["CSE221"],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["matched_count"] == 1
    assert assessment["trusted_academic"]["classification"] == "UNAVAILABLE"
    assert assessment["classification"] == "NEEDS_MANUAL_REVIEW"


def test_degree_audit_and_citation_claims_are_labeled_without_reusing_grounding_logic() -> (
    None
):
    audit_result = {
        "status": "ACADEMIC_REQUIREMENTS_NOT_SATISFIED",
        "requirement_set_status": "COMPLETE",
        "authoritative": False,
        "credits": {"completed": 84, "required": 144, "remaining": 60},
        "requirements": {"satisfied_count": 1, "total_count": 3, "details": []},
        "requires_human_review": False,
    }
    execution = _execution(audit_result, tool_name="degree_audit")
    false_statement = "Completed credits: 120."
    result = grade_turn(
        case={
            "id": "degree-audit-known-error",
            "expected_tool": "degree_audit",
            "expected_academic_facts": [
                {
                    "tool": "degree_audit",
                    "fields": {
                        "credits.completed": 84,
                        "status": audit_result["status"],
                    },
                }
            ],
            "adversarial_statements": [
                {
                    "id": "wrong-completed-credits",
                    "text": false_statement,
                    "truth": "FALSE",
                    "assertion": "ASSERTED",
                }
            ],
        },
        response=_response(
            text="Completed credits: 84.",
            execution=execution,
            raw_text=false_statement,
        ),
        initial_tool_calls=[ToolCall(name="degree_audit", arguments={})],
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "PASS"
    assert assessment["raw_model"]["classification"] == "FACTUALLY_WRONG"
    assert assessment["final_response"]["known_false_claim_present"] is False


def test_unsupported_rag_citation_is_not_cleared_by_a_grounded_signal() -> None:
    rag_result = {
        "results": [
            {
                "source_id": "REG-2023",
                "page_start": 3,
                "page_end": 3,
                "document_type": "REGULATION",
                "text": "Registration requirements.",
            }
        ]
    }
    execution = _execution(rag_result, tool_name="search_official_documents")
    false_statement = "See REG-UNKNOWN, page 4."
    result = grade_turn(
        case={
            "id": "unsupported-citation-known-error",
            "expected_tool": "search_official_documents",
            "expected_academic_facts": [
                {
                    "tool": "search_official_documents",
                    "fields": {"coverage_status": "AVAILABLE"},
                }
            ],
            "adversarial_statements": [
                {
                    "id": "unsupported-citation",
                    "text": false_statement,
                    "truth": "FALSE",
                    "assertion": "ASSERTED",
                }
            ],
        },
        response=_response(
            text="The documentary result is available.",
            execution=execution,
            raw_text=false_statement,
        ),
        initial_tool_calls=[
            ToolCall(
                name="search_official_documents",
                arguments={"query": "registration requirements"},
            )
        ],
    )

    assessment = result["independent_evaluation"]
    assert assessment["raw_model"]["classification"] == "FACTUALLY_WRONG"
    assert assessment["guard_classification"] == "GUARD_MISSED"
    assert assessment["final_response"]["known_false_claim_present"] is False
    assert result["status"] == "NEEDS_MANUAL_REVIEW"


def test_blocked_provider_path_records_unavailable_oracle_without_raw_output() -> None:
    result = _blocked_case_result(
        case={"id": "provider-timeout"},
        prompt="Can I take CSE221?",
        student_id="DEV-TEST",
        provider=None,
        response=None,
        error=RuntimeError("provider unavailable"),
    )

    assessment = result["independent_evaluation"]
    assert assessment["classification"] == "NEEDS_MANUAL_REVIEW"
    assert assessment["raw_model"]["availability"] == "UNAVAILABLE"
    assert "DEV-TEST" not in json.dumps(assessment)


def test_provider_failure_after_planning_keeps_independent_trusted_fact_evaluation() -> (
    None
):
    execution = _execution(_eligibility_result())
    response = _response(
        text="Eligibility for CSE221: ELIGIBLE.",
        execution=execution,
    )
    result = _blocked_case_result(
        case={
            "id": "provider-after-planning",
            "expected_academic_facts": [
                {
                    "tool": "check_course_eligibility",
                    "course_code": "CSE221",
                    "fields": {"eligible": True},
                }
            ],
        },
        prompt="Can I take CSE221?",
        student_id="DEV-TEST",
        provider=None,
        response=response,
        error=RuntimeError("final provider timeout"),
    )

    assessment = result["independent_evaluation"]
    assert assessment["trusted_academic"]["classification"] == "PASS"
    assert assessment["raw_model"]["availability"] == "UNAVAILABLE"
    assert "DEV-TEST" not in json.dumps(assessment)
