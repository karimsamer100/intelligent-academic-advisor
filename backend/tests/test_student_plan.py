"""Next-term plan board: /student/plan/options and /student/plan/check."""

from __future__ import annotations

import pytest

from tests.test_sis_import import CONFIRM, STUDENTS_JSON, SECRET, headers, paste_for
from tests.test_chat_api import Harness

OPTIONS, CHECK = "/api/v1/student/plan/options", "/api/v1/student/plan/check"


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(
        monkeypatch, auth_mode="demo", auth_secret=SECRET, dev_student_id=None,
        student_data_path=STUDENTS_JSON,
    )


@pytest.fixture
def student(demo: Harness) -> dict[str, str]:
    h = headers(demo, "99P0003")
    assert demo.client.post(CONFIRM, json={"text": paste_for("99P0003")}, headers=h).status_code == 204
    return h


def test_options_lists_unpassed_courses_with_deterministic_status(demo: Harness, student) -> None:
    body = demo.client.get(OPTIONS, headers=student).json()
    assert body["authoritative"] is False and body["notice"]
    assert (body["regulation"], body["program"], body["max_courses"]) == ("R23", "CAIE", 8)
    codes = [c["code"] for c in body["courses"]]
    assert len(codes) == len(set(codes)) and codes
    passed = set(demo.client.get("/api/v1/student/summary", headers=student).json()["passed_courses"])
    assert not passed & set(codes)  # never offers a course already passed
    statuses = [c["status"] for c in body["courses"]]
    assert "ELIGIBLE" in statuses and "NOT_ELIGIBLE" in statuses
    # eligible first, blocked later
    assert statuses.index("ELIGIBLE") < statuses.index("NOT_ELIGIBLE")
    blocked = [c for c in body["courses"] if c["status"] == "NOT_ELIGIBLE"]
    assert all(c["missing"] or c["needs_hours"] for c in blocked)  # says what is missing


def test_check_runs_the_basket_validator_and_is_never_authoritative(demo: Harness, student) -> None:
    eligible = [c["code"] for c in demo.client.get(OPTIONS, headers=student).json()["courses"] if c["status"] == "ELIGIBLE"][:3]
    r = demo.client.post(CHECK, json={"course_codes": eligible}, headers=student)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["authoritative"] is False and body["notice"]
    assert [c["code"] for c in body["courses"]] == eligible
    assert body["load"]["course_count"] == 3
    assert body["load"]["total_credit_hours"] == sum(c["credit_hours"] for c in body["courses"])


def test_check_refuses_bad_baskets(demo: Harness, student) -> None:
    for codes in (["NOPE999"], ["CSE142", "CSE142"], []):
        r = demo.client.post(CHECK, json={"course_codes": codes}, headers=student)
        assert r.status_code == 422, (codes, r.text)
    r = demo.client.post(CHECK, json={"course_codes": ["CSE142"], "student_id": "X"}, headers=student)
    assert r.status_code == 422  # identity is never taken from the body


def test_plan_needs_a_student_token(demo: Harness) -> None:
    assert demo.client.get(OPTIONS).status_code == 401
    advisor = demo.client.post(
        "/api/v1/auth/sign-in", json={"role": "advisor", "account_id": "ST-0217", "password": "Demo-Advisor-1!"}
    ).json()["token"]
    assert demo.client.get(OPTIONS, headers={"Authorization": f"Bearer {advisor}"}).status_code == 403
