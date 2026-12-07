"""Offline guards for the minimal-sufficient tool routing policy (B10-001)."""

from __future__ import annotations

import re

from app.orchestration.prompts import (
    ADVISOR_SYSTEM_PROMPT,
    ADVISOR_SYSTEM_PROMPT_VERSION,
)
from app.tools.course_information import GetCourseInformationTool
from app.tools.eligibility import CheckCourseEligibilityTool


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_prompt_version_is_bumped_for_routing_change() -> None:
    assert ADVISOR_SYSTEM_PROMPT_VERSION == "advisor-system-v10"
    assert "advisor-system-v10" in ADVISOR_SYSTEM_PROMPT


def test_prompt_requires_minimum_sufficient_tool_set() -> None:
    prompt = _flat(ADVISOR_SYSTEM_PROMPT)

    assert "minimum sufficient set of tools" in prompt
    assert "only to enrich" in prompt
    # The permissive wording that invited over-selection must stay gone.
    assert "several useful tools" not in prompt


def test_prompt_keeps_eligibility_only_requests_to_one_tool() -> None:
    prompt = _flat(ADVISOR_SYSTEM_PROMPT)

    assert "eligibility-only question" in prompt
    assert "needs no other tool" in prompt
    assert "what the stored data can or cannot establish" in prompt
    assert "is not a request for static course facts" in prompt


def test_prompt_still_routes_static_and_compound_requests() -> None:
    prompt = _flat(ADVISOR_SYSTEM_PROMPT)

    assert "Use get_course_information when the student asks for static" in prompt
    assert "separate, explicitly requested responsibility" in prompt
    assert "Use search_official_documents for official policy wording" in prompt
    assert "Use degree_audit for degree requirements" in prompt


def test_prompt_trust_and_review_protections_are_unchanged() -> None:
    prompt = _flat(ADVISOR_SYSTEM_PROMPT)

    for required in (
        "Never try to supply or override those fields through tool arguments",
        "never introduce, replace, reverse, or silently reinterpret a Planning decision",
        "do not turn authoritative=false or UNAPPROVED_RULE into an officially approved",
        "Preserve requires_human_review=true and INDETERMINATE explicitly",
    ):
        assert required in prompt


def test_tool_descriptions_separate_the_two_course_responsibilities() -> None:
    eligibility = _flat(CheckCourseEligibilityTool.description)
    information = _flat(GetCourseInformationTool.description)

    assert "student-specific registration eligibility" in eligibility
    assert "do not pair it with get_course_information" in eligibility
    assert "only when the student asks for those static facts" in information
    assert "supporting context for an eligibility question" in information
