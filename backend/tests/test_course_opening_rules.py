"""Owner decisions of 2026-12-25: no entry courses, and the hours before the graduation project."""

from __future__ import annotations

import json
from typing import Any

import pytest

import app.api.deps as api_deps
from app.llm.contracts import GenerationResponse
from app.tools.context import ToolExecutionContext
from app.tools.course_information import GetCourseInformationTool
from tests.orchestration.test_multi_turn import eligibility_call
from tests.test_batch1_fixes import OneStudent, ROOT, ask, options, record, static, with_student  # noqa: F401

R23_FIRST_YEAR = ["PHM111", "PHM121", "PHM122", "PHM131", "PHM141"]
R18_FIRST_YEAR = ["PHM012", "PHM021", "PHM022", "PHM031", "PHM041", "MDP081"]
# Each project course, with the parts before it already passed.
R23_PROJECT = {"CSE392": [], "CSE493": ["CSE392"], "CSE494": ["CSE392", "CSE493"], "ASUx31": []}


def student(hours: float | None, passed: list[str] = ["CSE141"], *, now: list[str] = [], r18: bool = False) -> OneStudent:
    data = record(passed)
    if hours is None:
        data["terms"] = []
        data["history_coverage"] = "PARTIAL"
    else:
        data["terms"][0].update(cumulative_hours=hours, passed_hours=hours)
    if r18:
        data.update(regulation="R18", program="CESS")
    data["current_courses"] = now
    return OneStudent(data)


def check(static, repo: OneStudent, codes: list[str]) -> dict[str, dict[str, Any]]:
    result = api_deps.get_student_plan_service(with_student(static, repo)).check("S1", codes)
    return {c["code"]: c for c in result["courses"]}


# ------------------------------------------------------------ entry courses
@pytest.mark.parametrize("r18, codes", [(False, R23_FIRST_YEAR), (True, R18_FIRST_YEAR)])
def test_first_year_courses_are_open_to_a_new_student(static, r18, codes) -> None:  # noqa: F811
    found = options(static, student(0, ["CSE111" if r18 else "CSE141"], r18=r18))
    assert {code: found[code]["status"] for code in codes} == dict.fromkeys(codes, "ELIGIBLE")
    assert not any(found[code]["requires_human_review"] for code in codes)


@pytest.mark.parametrize("code", ["ASU041", "ASU011", "PHM011", "Eng/Math"])
def test_the_entry_courses_are_nowhere_in_the_data(code: str) -> None:
    for name in ("courses", "prerequisites", "academic_rules", "program_requirements", "rule_coverage"):
        for row in json.loads((ROOT / f"data/academic/normalized/{name}.json").read_text(encoding="utf-8")):
            facts = {k: v for k, v in row.items() if k not in {"notes", "evidence_note", "approval_note"}}
            assert code not in json.dumps(facts), row.get("course_id") or row.get("rule_id")


# ------------------------------------------------------------ hours before the project
@pytest.mark.parametrize("code", R23_PROJECT)
def test_project_courses_stay_closed_below_seventy_percent(static, code) -> None:  # noqa: F811
    course = options(static, student(100, ["CSE141", *R23_PROJECT[code]]))[code]
    assert course["status"] == "NOT_ELIGIBLE"
    assert (course["needs_hours"], course["has_hours"]) == (101, 100)
    assert course["missing"] == []


def test_project_courses_open_at_seventy_percent(static) -> None:  # noqa: F811
    found = options(static, student(101))
    assert found["CSE392"]["status"] == found["ASUx31"]["status"] == "ELIGIBLE"
    assert found["CSE392"]["needs_hours"] is None
    # The parts still come in order.
    assert found["CSE494"]["status"] == "NOT_ELIGIBLE" and found["CSE494"]["missing"] == ["CSE493"]
    both = check(static, student(101), ["CSE392", "CSE493"])
    assert {c["status"] for c in both.values()} == {"ELIGIBLE"}


def test_the_2018_project_needs_130_hours(static) -> None:  # noqa: F811
    below = options(static, student(129, ["CSE111"], r18=True))["CSE491"]
    assert below["status"] == "NOT_ELIGIBLE" and below["needs_hours"] == 130
    assert options(static, student(130, ["CSE111"], r18=True))["CSE491"]["status"] == "ELIGIBLE"


def test_other_courses_have_no_hour_condition(static) -> None:  # noqa: F811
    assert options(static, student(0))["PHM111"]["needs_hours"] is None


def test_this_terms_courses_count_as_a_condition(static) -> None:  # noqa: F811
    # 95 hours and 6 this term: 101 when both are passed.
    now = ["CSE241", "PHM111"]
    repo = student(95, now=now)
    for course in (options(static, repo)["CSE392"], check(static, repo, ["CSE392"])["CSE392"]):
        assert course["status"] == "CONDITIONAL"
        assert (course["needs_hours"], course["has_hours"]) == (101, 95)
    assert options(static, student(94, now=now))["CSE392"]["status"] == "NOT_ELIGIBLE"
    # Repeating a course already passed adds no hours.
    assert options(static, student(95, ["CSE241"], now=now))["CSE392"]["status"] == "NOT_ELIGIBLE"


def test_unknown_hours_are_never_read_as_enough(static) -> None:  # noqa: F811
    assert options(static, student(None))["CSE392"]["status"] == "HUMAN_REVIEW_REQUIRED"


# ------------------------------------------------------------ what the student reads
@pytest.mark.parametrize(
    "question, words",
    [
        ("Can I take CSE392?", "at least 101 passed credit hours. Your record shows 46"),
        ("ينفع اخد CSE392؟", "101 ساعة معتمدة"),
    ],
)
def test_the_chat_says_how_many_hours_are_missing(static, question, words) -> None:  # noqa: F811
    replies = [GenerationResponse(tool_calls=[eligibility_call("CSE392")]), GenerationResponse(content="Done.")]
    response, _ = ask(static, question, student(46), replies)
    assert words in response.text and "46" in response.text
    assert "identity" not in response.text and "هوية" not in response.text
    # The course has a condition, so the answer cannot also say it has none.
    assert "rules: none" not in response.text and "مفيش، بحسب" not in response.text


def test_the_chat_explains_the_condition_on_this_term(static) -> None:  # noqa: F811
    replies = [GenerationResponse(tool_calls=[eligibility_call("CSE392")]), GenerationResponse(content="Done.")]
    response, _ = ask(static, "Can I take CSE392?", student(95, now=["CSE241", "PHM111"]), replies)
    assert "101" in response.text and "95" in response.text and "this term" in response.text


def test_course_information_lists_the_hours_with_the_prerequisite(static) -> None:  # noqa: F811
    tool = GetCourseInformationTool(
        student_repository=student(46), academic_data=static.academic_data
    )
    result = tool.execute({"course_code": "CSE494"}, ToolExecutionContext(student_id="S1"))
    kinds = {rule["expression"]["type"] for rule in result["prerequisites"]["rules"]}
    assert kinds == {"COURSE_PASSED", "MIN_EARNED_CREDITS"}
    assert result["prerequisites"]["status"] == "COMPLETE"


def test_the_hours_of_this_term_are_worded_with_their_unit() -> None:
    from app.orchestration.verdicts import hour_requirement_variants

    item = {"minimum_hours": "101", "earned_hours": "100", "registered_hours": "1"}
    en, ar, eg = hour_requirement_variants("CSE392", item)
    assert "this term (1 hour) gets you there" in en
    assert "(1)" not in ar and "(1)" not in eg
