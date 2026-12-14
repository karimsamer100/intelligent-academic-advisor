"""Degree progress per group, academic standing and the assigned advisor."""

from __future__ import annotations

from typing import Any

import pytest

from app.planning.domain.course import Regulation
from app.sis_import.service import SisImportService
from app.sis_import.store import InMemoryImportedRecordStore
from tests.test_chat_api import Harness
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

    def technical_electives(self, regulation, program_code):
        return frozenset({"CSE324", "CSE345"}), 7, False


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
