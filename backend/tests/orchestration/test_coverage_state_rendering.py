"""Verdict rendering and grounding for the five rule-coverage states."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.orchestration.facts import build_advisor_academic_facts
from app.orchestration.grounding import protect_advisor_text
from app.orchestration.verdicts import render_advisor_response, render_verdicts


def _result(
    prerequisites: str,
    corequisites: str = "UNAVAILABLE",
    *,
    rules: bool = False,
    authoritative: bool = False,
) -> dict[str, Any]:
    expression = {"type": "COURSE_PASSED", "course_code": "CSE141"}
    return {
        "course": {
            "identity": "R23:CAIE:CSE121",
            "code": "CSE121",
            "name": "Introduction to Logic Design",
            "credit_hours": 2,
            "regulation": "R23",
            "program": "CAIE",
            "approval_status": "SOURCE_VERIFIED",
            "verification_status": "SOURCE_VERIFIED",
        },
        "prerequisites": {
            "status": prerequisites,
            "rule_set_status": "COMPLETE",
            "reason_codes": [],
            "rules": [{"rule_id": "PR-1", "expression": expression}] if rules else [],
            "expression": expression if rules else None,
        },
        "corequisites": {
            "status": corequisites,
            "rules": [],
            "reason": "x",
            "reason_codes": [],
        },
        "coverage": {
            "course": "AVAILABLE",
            "prerequisites": prerequisites,
            "corequisites": corequisites,
        },
        "data_source": {"source_mode": "NORMALIZED_DEVELOPMENT", "dataset_version": None},
        "course_provenance": [],
        "authoritative": authoritative,
        "diagnostics": [],
    }


def _facts(result: dict[str, Any]):
    return build_advisor_academic_facts(
        [
            SimpleNamespace(
                tool_name="get_course_information",
                call_id="course-1",
                status="executed",
                result=result,
            )
        ]
    )


def _text(result: dict[str, Any]) -> str:
    verdicts = render_verdicts(_facts(result), question="What are the CSE121 prerequisites?")
    return "\n".join([v.headline, *v.details] for v in verdicts) if False else "\n".join(
        line for v in verdicts for line in (v.headline, *v.details)
    )


def test_no_rules_is_rendered_as_a_reviewed_statement() -> None:
    text = _text(_result("COMPLETE_NO_RULES", "COMPLETE_NO_RULES"))

    assert "Prerequisites: none" in text
    assert "Corequisites: none" in text
    assert "recorded academic source review" in text


@pytest.mark.parametrize("status", ["UNKNOWN", "INCOMPLETE", "UNSUPPORTED"])
def test_non_complete_states_never_render_as_none(status: str) -> None:
    text = _text(_result(status, status))

    assert "Prerequisites: none" not in text
    assert "Corequisites: none" not in text
    assert "absence is not established" in text


def test_complete_with_rules_still_renders_the_expression() -> None:
    text = _text(_result("COMPLETE", rules=True))

    assert "Prerequisites: passing CSE141." in text
    assert "CSE141" in text
    assert "Prerequisites: none" not in text


@pytest.mark.parametrize("status", ["UNKNOWN", "INCOMPLETE", "UNSUPPORTED"])
def test_grounding_rejects_absence_claims_for_non_confirmed_states(status: str) -> None:
    facts = _facts(_result(status, status))

    _, assessment = protect_advisor_text(
        "CSE121 has no prerequisites and has no corequisites.", facts
    )

    assert assessment.status == "SAFE_FALLBACK"
    assert "UNAVAILABLE_PREREQUISITES_PRESENTED_AS_ABSENT" in assessment.issues
    assert "UNAVAILABLE_COREQUISITES_PRESENTED_AS_ABSENT" in assessment.issues


def test_grounding_allows_absence_claims_only_for_reviewed_no_rules() -> None:
    facts = _facts(_result("COMPLETE_NO_RULES", "COMPLETE_NO_RULES"))

    _, assessment = protect_advisor_text(
        "CSE121 has no prerequisites and has no corequisites.", facts
    )

    assert not any("PRESENTED_AS_ABSENT" in issue for issue in assessment.issues)


def test_grounding_keeps_prerequisite_and_corequisite_claims_independent() -> None:
    facts = _facts(_result("COMPLETE_NO_RULES", "UNKNOWN"))

    _, assessment = protect_advisor_text(
        "CSE121 has no prerequisites and has no corequisites.", facts
    )

    assert "UNAVAILABLE_COREQUISITES_PRESENTED_AS_ABSENT" in assessment.issues
    assert "UNAVAILABLE_PREREQUISITES_PRESENTED_AS_ABSENT" not in assessment.issues


def test_ordinary_complete_empty_rule_set_never_supports_absence() -> None:
    facts = _facts(_result("COMPLETE", "COMPLETE_NO_RULES", rules=False))

    _, assessment = protect_advisor_text("CSE121 has no prerequisites.", facts)

    assert "UNAVAILABLE_PREREQUISITES_PRESENTED_AS_ABSENT" in assessment.issues


def test_non_authoritative_no_rules_cannot_be_called_official() -> None:
    facts = _facts(_result("COMPLETE_NO_RULES", "COMPLETE_NO_RULES", authoritative=False))

    _, assessment = protect_advisor_text(
        "CSE121 officially has no prerequisites; this is the approved authoritative answer.",
        facts,
    )

    assert assessment.status == "SAFE_FALLBACK"


# --------------------------------------------------------------------------
# Eligibility results explain their rule coverage (additive ``rule_coverage``)
# --------------------------------------------------------------------------


def _eligibility_result(prerequisites: str, corequisites: str = "NOT_RECORDED") -> dict[str, Any]:
    return {
        "course": {"code": "CSE121", "name": "Introduction to Logic Design"},
        "decision": "HUMAN_REVIEW_REQUIRED",
        "status": "HUMAN_REVIEW_REQUIRED",
        "eligible": None,
        "authoritative": False,
        "requires_human_review": True,
        "rule_set_status": "INCOMPLETE",
        "reasons": ["UNAPPROVED_RULE", "MISSING_REQUIRED_DATA"],
        "warnings": [],
        "missing_requirements": [],
        "conditions": [],
        "citations": [],
        "rule_coverage": {"prerequisites": prerequisites, "corequisites": corequisites},
    }


def _eligibility_facts(result: dict[str, Any]):
    return build_advisor_academic_facts(
        [
            SimpleNamespace(
                tool_name="check_course_eligibility",
                call_id="elig-1",
                status="executed",
                result=result,
            )
        ]
    )


def test_eligibility_verdict_explains_unknown_prerequisite_coverage() -> None:
    facts = _eligibility_facts(_eligibility_result("UNKNOWN"))
    verdicts = render_verdicts(facts, question="Can I take CSE121?")
    text = render_advisor_response(facts, question="Can I take CSE121?").text

    assert "Not checked or incomplete:" in text
    assert "prerequisite rule coverage (the absence of a prerequisite rule is not established)" in text
    assert "PREREQUISITES_COVERAGE_UNKNOWN" in verdicts[0].uncertainty


def test_eligibility_verdict_states_reviewed_no_rules_only_when_confirmed() -> None:
    confirmed = render_verdicts(
        _eligibility_facts(_eligibility_result("COMPLETE_NO_RULES", "COMPLETE_NO_RULES")),
        question="Can I take CSE121?",
    )
    text = "\n".join(line for v in confirmed for line in (v.headline, *v.details))

    assert "Prerequisite rules: none, confirmed by a recorded academic source review" in text
    assert "Corequisite rules: none, confirmed" in text


def test_legacy_eligibility_result_without_coverage_renders_unchanged() -> None:
    legacy = _eligibility_result("UNKNOWN")
    del legacy["rule_coverage"]
    facts = _eligibility_facts(legacy)

    assert facts.eligibility[0].rule_coverage == {}
    text = "\n".join(
        line for v in render_verdicts(facts, question="Can I take CSE121?") for line in (v.headline, *v.details)
    )
    assert "coverage for this course" not in text


@pytest.mark.parametrize("status", ["UNKNOWN", "INCOMPLETE", "UNSUPPORTED", "COMPLETE_WITH_RULES", "NOT_RECORDED"])
def test_grounding_rejects_absence_claims_for_eligibility_without_reviewed_no_rules(status: str) -> None:
    facts = _eligibility_facts(_eligibility_result(status))

    _, assessment = protect_advisor_text("CSE121 has no prerequisites.", facts)

    assert assessment.status == "SAFE_FALLBACK"
    assert "UNAVAILABLE_PREREQUISITES_PRESENTED_AS_ABSENT" in assessment.issues


def test_grounding_allows_absence_claims_for_eligibility_with_reviewed_no_rules() -> None:
    facts = _eligibility_facts(_eligibility_result("COMPLETE_NO_RULES", "COMPLETE_NO_RULES"))

    _, assessment = protect_advisor_text("CSE121 has no prerequisites and has no corequisites.", facts)

    assert not any("PRESENTED_AS_ABSENT" in issue for issue in assessment.issues)
