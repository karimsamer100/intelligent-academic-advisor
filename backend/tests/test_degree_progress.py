"""Degree progress per group, academic standing and the assigned advisor."""

from __future__ import annotations

from typing import Any

import pytest

from app.planning.audit.degree_groups import PoolSpec, degree_groups, remaining_credits
from app.planning.domain.course import Regulation
from app.sis_import.service import SisImportService
from app.sis_import.store import InMemoryImportedRecordStore
from tests.test_chat_api import Harness
from tests.test_review_cases import ROOT
from tests.test_sis_import import SAMPLE, STUDENTS_JSON, SECRET, headers


class Catalog:
    def __init__(self, warning: tuple[str, float] | None = ("R23-035", 2.0)) -> None:
        self.warning = warning

    def courses_for(self, regulation, program_code):
        return {
            "CSE121": ("Logic Design", 2.0),
            "PHM111": ("Mathematics (1)", 3.0),
            "CSE324": ("Data Mining", 3.0),
            "CSE345": ("Software Product Lines", 3.0),
        }

    def required_training_weeks(self, regulation, program_code):
        return 8

    def academic_warning_rule(self, regulation, program_code):
        return self.warning

    def elective_pools(self, regulation, program_code):
        return (
            PoolSpec("technical_electives", frozenset({"CSE324", "CSE345"}), 7, reviewed=False),
        )


def record(*, terms: list[dict[str, Any]], courses: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "parser_version": "t",
        "regulation": "R23",
        "program": "CAIE",
        "profile": {"english_name": "Test Student", "university_id": "99P0001", "training_weeks_approved": 0},
        "courses": courses,
        "terms": terms,
        "history_coverage": "COMPLETE",
        "excluded_rows": 0,
    }


def term(label: str, year: str, gpa: float) -> dict[str, Any]:
    return {
        "term": label, "study_year": year, "level": "Freshmen", "term_gpa": gpa,
        "term_hours": 15, "cumulative_gpa": gpa, "cumulative_hours": 15, "passed_hours": 15,
    }


def course(code: str, hours: float, grade: str | None = "B") -> dict[str, Any]:
    return {"code": code, "name": code, "hours": hours, "term": "Fall 2024", "bylaw": "UG2023",
            "grade": grade, "grade_source": "sis", "attempts": []}


def service(rec: dict[str, Any], catalog: Catalog | None = None) -> SisImportService:
    store = InMemoryImportedRecordStore()
    store.save("S-1", rec, "t")
    return SisImportService(catalog=catalog or Catalog(), store=store)


# ------------------------------------------------------------- standing
def test_warning_uses_latest_main_term_not_summer() -> None:
    rec = record(
        terms=[term("Fall 2024", "2024/2025", 2.4), term("Spring 2025", "2024/2025", 1.8),
               term("Summer 2025", "2024/2025", 2.1)],
        courses=[],
    )
    profile = service(rec).profile("S-1")
    assert profile["academic_standing"] == "WARNING"
    assert profile["standing_reason"] == {
        "rule_id": "R23-035", "cumulative_gpa": 1.8, "threshold": 2.0, "term": "Spring 2025",
    }


def test_gpa_at_the_line_is_good() -> None:
    profile = service(record(terms=[term("Fall 2024", "2024/2025", 2.0)], courses=[])).profile("S-1")
    assert profile["academic_standing"] == "GOOD"


@pytest.mark.parametrize("catalog, terms", [
    (Catalog(warning=None), [term("Fall 2024", "2024/2025", 1.5)]),  # no rule: no verdict
    (Catalog(), []),  # no GPA yet
])
def test_standing_unknown_is_null(catalog: Catalog, terms: list[dict[str, Any]]) -> None:
    profile = service(record(terms=terms, courses=[]), catalog).profile("S-1")
    assert profile["academic_standing"] is None and profile["standing_reason"] is None


# ------------------------------------------------------- degree progress
def test_groups_split_required_electives_and_other() -> None:
    rec = record(
        terms=[term("Fall 2024", "2024/2025", 3.0)],
        courses=[course("CSE121", 2), course("CSE324", 3, "A"), course("ASUx11", 2, None)],
    )
    progress = service(rec).degree_progress("S-1")
    groups = {g["id"]: g for g in progress["groups"]}
    req = groups["required"]
    assert req["unit"] == "credits" and req["required"] == 5 and req["earned"] == 2
    assert [(c["code"], c["status"], c["grade"]) for c in req["courses"]] == [
        ("CSE121", "passed", "B"), ("PHM111", "not_taken", None),
    ]
    te = groups["technical_electives"]
    assert te["unit"] == "courses" and te["required"] == 7 and te["earned"] == 1
    assert te["requires_review"] is True  # the pool is not approved yet
    assert [c["code"] for c in te["courses"]] == ["CSE324"]
    other = groups["other"]
    assert other["required"] is None and other["earned"] == 2 and other["courses"][0]["code"] == "ASUx11"
    assert progress["authoritative"] is False and progress["requires_human_review"] is True


def test_no_other_group_when_every_course_is_in_the_catalog() -> None:
    progress = service(record(terms=[], courses=[course("CSE121", 2)])).degree_progress("S-1")
    assert [g["id"] for g in progress["groups"]] == ["required", "technical_electives"]


# ------------------------------------------------------------------- API
@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(
        monkeypatch, auth_mode="demo", auth_secret=SECRET, dev_student_id=None,
        student_data_path=STUDENTS_JSON,
    )


def test_degree_progress_api_on_real_academic_data(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    assert demo.client.get("/api/v1/student/degree-progress", headers=h).status_code == 404
    demo.client.post("/api/v1/student/record/confirm", json={"text": SAMPLE}, headers=h)
    body = demo.client.get("/api/v1/student/degree-progress", headers=h).json()
    assert body["regulation"] == Regulation.R23.value and body["program"] == "CAIE"
    groups = {g["id"]: g for g in body["groups"]}
    assert groups["required"]["required"] > 0 and groups["required"]["earned"] > 0
    assert groups["technical_electives"]["required"] == 7
    passed = {c["code"] for g in body["groups"] for c in g["courses"] if c["status"] == "passed"}
    assert "CSE121" in passed


def test_assigned_advisor(demo: Harness) -> None:
    r = demo.client.get("/api/v1/student/advisor", headers=headers(demo, "99P0001"))
    assert r.status_code == 200 and r.json() == {"display_name": "Dr. Demo Advisor One"}


# ------------------------------------------------- one calculation, real data
def _import_demo(demo: Harness, account: str) -> dict[str, str]:
    h = headers(demo, account)
    text = (ROOT / "data/students/demo_sis" / f"{account}.txt").read_text(encoding="utf-8")
    assert demo.client.post("/api/v1/student/record/confirm", json={"text": text}, headers=h).status_code == 204
    return h


def test_groups_add_up_to_the_plan_and_match_the_overview(demo: Harness) -> None:
    """R23 CAIE is 117 core + 3 ASU electives (6 h) + 7 technical electives (21 h) = 144."""

    h = _import_demo(demo, "99P0002")
    groups = {g["id"]: g for g in demo.client.get("/api/v1/student/degree-progress", headers=h).json()["groups"]}
    assert (groups["required"]["required"], groups["required"]["earned"]) == (117, 117)
    assert (groups["university_electives"]["required"], groups["university_electives"]["earned"]) == (3, 0)
    # Twelve technical electives were passed; only seven count.
    assert (groups["technical_electives"]["required"], groups["technical_electives"]["earned"]) == (7, 7)
    credits = demo.client.get("/api/v1/student/summary", headers=h).json()["credits"]
    assert credits == {"completed": 153, "required": 144, "remaining": 6}


def test_two_electives_from_one_pool_do_not_fill_another() -> None:
    pools = (
        PoolSpec("university_electives", frozenset({"A1", "A2"}), 1),
        PoolSpec("university_electives", frozenset({"B1"}), 1),
    )
    groups = degree_groups(catalog={"C": 3.0}, pools=pools, passed={"A1", "A2", "C"})
    asu = groups[1]
    assert (asu.required, asu.earned) == (2, 1)
    assert remaining_credits(groups) is None  # the pool has no hours in the data: never guessed


# ------------------------------------------------------------ current courses
CURRENT = "/api/v1/student/current-courses"


def _option(demo: Harness, h: dict[str, str], code: str) -> dict[str, Any] | None:
    courses = demo.client.get("/api/v1/student/plan/options", headers=h).json()["courses"]
    return next((c for c in courses if c["code"] == code), None)


def test_current_course_opens_the_next_one_conditionally(demo: Harness) -> None:
    h = _import_demo(demo, "99P0003")
    blocked = next(
        c for c in demo.client.get("/api/v1/student/plan/options", headers=h).json()["courses"]
        if c["status"] == "NOT_ELIGIBLE" and len(c["missing"]) == 1
        and (_option(demo, h, c["missing"][0]) or {}).get("status") == "ELIGIBLE"
    )
    prerequisite = blocked["missing"][0]
    r = demo.client.put(CURRENT, json={"course_codes": [prerequisite.lower()]}, headers=h)
    assert r.status_code == 200 and [c["code"] for c in r.json()["courses"]] == [prerequisite]

    now = _option(demo, h, blocked["code"])
    assert now is not None and now["status"] == "CONDITIONAL" and now["if_passed"] == [prerequisite]
    assert _option(demo, h, prerequisite) is None  # already taking it
    check = demo.client.post(
        "/api/v1/student/plan/check", json={"course_codes": [blocked["code"]]}, headers=h
    ).json()
    assert check["status"] == "CONDITIONAL" and check["courses"][0]["if_passed"] == [prerequisite]
    assert demo.client.get("/api/v1/student/profile", headers=h).json()["credits_in_progress"] > 0
    # Importing again keeps the list, because the course is still not passed.
    _import_demo(demo, "99P0003")
    assert [c["code"] for c in demo.client.get(CURRENT, headers=h).json()["courses"]] == [prerequisite]


@pytest.mark.parametrize("codes", [["XXX999"], ["PHM111"], ["CSE341", "cse341"]])
def test_bad_current_courses_are_refused(demo: Harness, codes: list[str]) -> None:
    h = _import_demo(demo, "99P0003")
    r = demo.client.put(CURRENT, json={"course_codes": codes}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "CURRENT_COURSES_INVALID"


def test_missing_latest_gpa_does_not_fall_back_to_an_older_term() -> None:
    latest = term("Spring 2025", "2024/2025", 1.0) | {"cumulative_gpa": None}
    rec = record(terms=[term("Fall 2024", "2024/2025", 3.0), latest], courses=[])
    assert service(rec).profile("S-1")["academic_standing"] is None
