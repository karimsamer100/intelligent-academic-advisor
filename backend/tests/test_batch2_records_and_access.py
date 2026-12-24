"""Second-pass audit fixes (2026-12-23): saved records, advisor questions and sign-in."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.security import hash_password
from app.repositories.review_case_store import CaseRecord, InMemoryReviewCaseStore
from app.services.review_case_service import (
    MAX_OPEN_QUESTIONS,
    OpenQuestionLimitError,
    _refuse_too_many_questions,
)
from app.services.source_library import SourceLibrary
from app.sis_import.parser import parse_sis_paste
from app.sis_import.repository import build_student_state
from app.sis_import.store import InMemoryImportedRecordStore
from tests.test_auth import ME, SIGN_OUT, bearer, sign_in, token_for
from tests.test_chat_api import Harness, _tool_turn
from tests.test_batch1_fixes import OneStudent, options, record, static  # noqa: F401
from tests.test_config import PERSISTENT_STORES
from tests.test_sis_import import (
    CONFIRM,
    PREVIEW,
    SECRET,
    STUDENTS_JSON,
    HEADER,
    headers,
    make_paste,
    row,
    sub,
    svc,
)

ROOT = Path(__file__).resolve().parents[2]
PLAN, CURRENT = "/api/v1/student/plan", "/api/v1/student/current-courses"
QUESTION, MINE = "/api/v1/cases/question", "/api/v1/cases/mine"
FULL = [row("CSE121", hours="2"), row("CSE141"), row("PHM111")]


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(
        monkeypatch, auth_mode="demo", auth_secret=SECRET, dev_student_id=None,
        student_data_path=STUDENTS_JSON,
    )


@pytest.fixture
def student(demo: Harness) -> dict[str, str]:
    h = headers(demo, "99P0001")
    assert demo.client.post(CONFIRM, json={"text": make_paste(FULL)}, headers=h).status_code == 204
    return h


def codes(demo: Harness, h: dict[str, str]) -> set[str]:
    return set(demo.client.get("/api/v1/student/summary", headers=h).json()["passed_courses"])


# --------------------------------------------- a new paste against the saved record
def test_a_shorter_paste_names_the_courses_that_would_disappear(demo: Harness, student) -> None:
    short = make_paste(FULL[:1])
    preview = demo.client.post(PREVIEW, json={"text": short}, headers=student).json()
    assert [c["code"] for c in preview["missing_courses"]] == ["CSE141", "PHM111"]

    refused = demo.client.post(CONFIRM, json={"text": short}, headers=student)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "RECORD_WOULD_LOSE_COURSES"
    assert codes(demo, student) == {"CSE121", "CSE141", "PHM111"}

    agreed = {"text": short, "accept_missing_courses": True}
    assert demo.client.post(CONFIRM, json=agreed, headers=student).status_code == 204
    assert codes(demo, student) == {"CSE121"}


def test_a_longer_paste_needs_no_question(demo: Harness, student) -> None:
    longer = make_paste([*FULL, row("CSE142", hours="2")])
    assert demo.client.post(PREVIEW, json={"text": longer}, headers=student).json()["missing_courses"] == []
    assert demo.client.post(CONFIRM, json={"text": longer}, headers=student).status_code == 204


def test_a_plan_saved_while_the_import_is_being_confirmed_is_kept() -> None:
    """The plan arrives after ``confirm`` started reading and before it writes."""

    class SlowStore(InMemoryImportedRecordStore):
        def save(self, student_id: str, record: Any, version: str) -> bool:
            if self.get_active(student_id) is not None:
                self.change(student_id, lambda r: {**r, "planned_courses": ["CSE142"]})
            return super().save(student_id, record, version)

    store = SlowStore()
    service = svc(store=store)
    service.confirm("S-1", make_paste(FULL))
    service.confirm("S-1", make_paste([*FULL, row("CSE281")]))
    assert store.get_active("S-1").record["planned_courses"] == ["CSE142"]


# --------------------------------------------------------------- two open pages
def test_an_old_page_cannot_overwrite_a_newer_plan(demo: Harness, student) -> None:
    def save(chosen: list[str], base: list[str] | None = None):
        body = {"course_codes": chosen, **({} if base is None else {"base_course_codes": base})}
        return demo.client.put(PLAN, json=body, headers=student)

    assert save(["CSE142"], []).status_code == 200
    assert save(["CSE142", "CSE281"], ["CSE142"]).status_code == 200  # the phone
    stale = save(["CSE142", "PHM112"], ["CSE142"])  # the laptop still shows the first one
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "PLAN_CHANGED"
    assert demo.client.get(PLAN, headers=student).json()["course_codes"] == ["CSE142", "CSE281"]
    # A repeated send of what is already saved is not a conflict.
    assert save(["CSE142", "CSE281"], ["CSE142"]).status_code == 200
    # The student chose to keep this page's plan.
    assert save(["CSE142", "PHM112"], ["CSE142", "CSE281"]).status_code == 200


def test_an_old_page_cannot_bring_back_a_removed_current_course(demo: Harness, student) -> None:
    def save(chosen: list[str], base: list[str]):
        body = {"course_codes": chosen, "base_course_codes": base}
        return demo.client.put(CURRENT, json=body, headers=student)

    assert save(["CSE142"], []).status_code == 200
    assert save([], ["CSE142"]).status_code == 200
    stale = save(["CSE142", "CSE281"], ["CSE142"])
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "CURRENT_COURSES_CHANGED"
    assert demo.client.get(CURRENT, headers=student).json()["courses"] == []


# ------------------------------------------------------- pages that were cut or odd
def test_an_empty_course_table_with_passed_hours_is_not_complete() -> None:
    assert svc().validate(make_paste([])).history_coverage == "PARTIAL"


def _newest_term_broken() -> str:
    good = "Computer and Artificial Intelligence Engineering\tSpring 2024\t2023/2024\tFreshmen\t3.15 / 8 Hours\t3.15 / 8 Hours\t8 Passed Hours\t"
    broken = "Computer and Artificial Intelligence Engineering\tFall 2024\t2024/2025\tSophomore\t1.50 / 9 Hours\t\t17 Passed Hours\t"
    text = make_paste(FULL)
    assert good in text
    return text.replace(good, f"{good}\n{broken}")


def test_an_unreadable_newest_term_leaves_the_gpa_unknown() -> None:
    text = _newest_term_broken()
    assert parse_sis_paste(text).latest_term_unreadable is True
    service = svc()
    preview = service.preview(text)
    assert preview["profile"]["cumulative_gpa"] is None and preview["profile"]["level"] is None
    record = service.build_record(service.validate(text))
    state = build_student_state("S-1", record)
    assert state.gpa is None  # never the GPA of an older term


def test_a_withdrawal_does_not_put_the_whole_record_in_doubt() -> None:
    text = make_paste([
        row("CSE121", hours="2"), HEADER,
        sub("CSE121", "Spring 2024", "B"), sub("CSE121", "Fall 2023", "W"),
    ])
    service = svc()
    v = service.validate(text)
    assert v.history_coverage == "COMPLETE"
    state = build_student_state("S-1", service.build_record(v))
    assert {(a.withdrawn, a.passed, a.failed) for a in state.course_attempts} == {
        (True, False, False), (False, True, False),
    }


# --------------------------------------------------------- questions to the advisor
def ask(demo: Harness, h: dict[str, str], **body: Any):
    return demo.client.post(QUESTION, json={"question": "Is this fine?", **body}, headers=h)


def test_the_advisor_never_gets_another_plan_than_the_one_shown(demo: Harness, student) -> None:
    demo.client.put(PLAN, json={"course_codes": ["CSE142"]}, headers=student)
    demo.client.put(PLAN, json={"course_codes": ["CSE281"]}, headers=student)  # another tab
    refused = ask(demo, student, include_plan=True, plan_course_codes=["CSE142"])
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "PLAN_CHANGED"
    assert demo.client.get(MINE, headers=student).json() == []
    sent = ask(demo, student, include_plan=True, plan_course_codes=["CSE281"])
    assert sent.status_code == 201
    assert [c["code"] for c in sent.json()["plan"]["courses"]] == ["CSE281"]


def test_sending_the_same_question_again_makes_one_case(demo: Harness, student) -> None:
    request_id = str(uuid.uuid4())
    first, again = (ask(demo, student, request_id=request_id) for _ in range(2))
    assert first.status_code == again.status_code == 201
    assert first.json()["case_id"] == again.json()["case_id"]
    assert len(demo.client.get(MINE, headers=student).json()) == 1
    other = ask(demo, student, request_id=request_id, question="Another question")
    assert other.status_code == 409 and other.json()["error"]["code"] == "REQUEST_ID_REUSED"


def test_the_open_question_limit_holds_when_questions_arrive_together(demo: Harness, student) -> None:
    store = InMemoryReviewCaseStore()
    template = ask(demo, student).json()
    start, refused = threading.Barrier(12), []

    def send(n: int) -> None:
        record = _case(template, f"C-{n}")
        start.wait()
        try:
            store.add(record, guard=_refuse_too_many_questions)
        except OpenQuestionLimitError:
            refused.append(n)

    threads = [threading.Thread(target=send, args=(n,)) for n in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(store.list_for_student("S-1")) == MAX_OPEN_QUESTIONS
    assert len(refused) == 12 - MAX_OPEN_QUESTIONS


def _case(template: dict[str, Any], case_id: str) -> CaseRecord:
    import dataclasses
    from datetime import UTC, datetime

    values: dict[str, Any] = {}
    for f in dataclasses.fields(CaseRecord):
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
            values[f.name] = template.get(f.name)
    values.update(
        case_id=case_id, student_id="S-1", status="SENT", created_at=datetime.now(UTC),
        kind="QUESTION", source_session_id=case_id, source_turn_index=0,
    )
    return CaseRecord(**values)


# -------------------------------------------------------------------- chat requests
def test_a_request_id_never_answers_another_question(demo: Harness, student) -> None:
    request_id = str(uuid.uuid4())

    def send(message: str):
        demo.queue(_tool_turn("CSE221"))
        body = {"message": message, "request_id": request_id}
        return demo.client.post("/api/v1/chat", json=body, headers=student)

    first = send("Can I take CSE221?")
    assert first.status_code == 200
    assert send("Can I take CSE221?").json()["answer"] == first.json()["answer"]
    other = send("Can I take CSE241?")
    assert other.status_code == 409 and other.json()["error"]["code"] == "REQUEST_ID_REUSED"


# -------------------------------------------------------------------------- sign-in
def test_a_token_stops_working_after_sign_out(demo: Harness) -> None:
    old, other = token_for(demo, "student", "99P0001"), token_for(demo, "student", "99P0002")
    assert demo.client.post(SIGN_OUT, headers=bearer(old)).status_code == 204
    assert demo.client.get(ME, headers=bearer(old)).status_code == 401
    assert demo.client.get(ME, headers=bearer(other)).status_code == 200


def test_the_university_id_is_accepted_in_small_letters(demo: Harness) -> None:
    r = sign_in(demo, "student", "99p0001", "Demo-Student-1!")
    assert r.status_code == 200 and r.json()["account"]["account_id"] == "99P0001"


# ----------------------------------------------------------------------- production
def production(**overrides: Any) -> Settings:
    return Settings(
        _env_file=None,
        **{"app_env": "production", "auth_mode": "demo", "auth_secret": SECRET,
           **PERSISTENT_STORES, **overrides},
    )


def test_production_refuses_stores_that_forget() -> None:
    with pytest.raises(ValidationError, match="REVIEW_CASE_STORE_BACKEND"):
        production(review_case_store_backend="memory", auth_mode="off")


def test_production_refuses_the_published_demo_accounts(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="published"):
        production()
    with pytest.raises(ValidationError, match="no readable accounts"):
        production(demo_accounts_path=tmp_path / "missing.json")
    own = tmp_path / "accounts.json"
    own.write_text(
        '{"students": [{"password_hash": "%s"}], "advisors": []}' % hash_password("a private one"),
        encoding="utf-8",
    )
    assert production(demo_accounts_path=own).is_production


# ----------------------------------------------------------------------- rule texts
def test_no_rule_is_shown_as_raw_data() -> None:
    dataset = ROOT / "data" / "academic"
    library = SourceLibrary(dataset)
    ids = [
        item[key]
        for name, key in (
            ("academic_rules", "rule_id"), ("prerequisites", "prerequisite_rule_id"),
            ("corequisites", "corequisite_rule_id"), ("program_requirements", "requirement_id"),
        )
        for item in json.loads((dataset / "normalized" / f"{name}.json").read_text(encoding="utf-8"))
    ]
    texts = {rule_id: rule for rule_id in ids if (rule := library.rule(rule_id))}
    assert len(texts) > 200
    raw = [i for i, r in texts.items() if r["text"] and ("{'" in r["text"] or "': " in r["text"])]
    assert raw == []
    assert any(r["is_summary"] for r in texts.values())


def test_app_errors_used_here_are_409() -> None:
    from app.sis_import import errors

    for error in (errors.PlanChangedError, errors.CurrentCoursesChangedError, errors.RecordWouldLoseCoursesError):
        assert issubclass(error, AppError) and error.status_code == 409


@pytest.mark.parametrize("between", ["F", "W"])
def test_a_course_passed_again_to_improve_it_still_counts_as_passed(static, between: str) -> None:
    """Passed, retaken with F or W, then passed: the SIS says Succeeded."""

    data = record(["CSE141", "CSE121"])
    plain = options(static, OneStudent(data))
    data["courses"][0]["attempts"] = [
        {"grade": between, "term": "Fall 2024", "hours": 3.0, "gpa": 0.0},
        {"grade": "D", "term": "Spring 2024", "hours": 3.0, "gpa": 1.0},
    ]
    assert options(static, OneStudent(data)) == plain


# ------------------------------------------------- what the pages need to explain
def test_the_profile_says_when_the_record_is_partial(demo: Harness, student) -> None:
    url = "/api/v1/student/profile"
    assert demo.client.get(url, headers=student).json()["history_coverage"] == "COMPLETE"
    odd = make_paste([*FULL, row("NOPE1", name="")])
    assert demo.client.post(CONFIRM, json={"text": odd}, headers=student).status_code == 204
    assert demo.client.get(url, headers=student).json()["history_coverage"] == "PARTIAL"


def test_the_advisor_gets_the_arabic_name_to_search_by(demo: Harness, student) -> None:
    profile = demo.client.get("/api/v1/student/profile", headers=student).json()
    assert profile["display_name_ar"] == parse_sis_paste(make_paste(FULL)).profile.arabic_name
    sent = demo.client.post(QUESTION, json={"question": "hi", "include_plan": False}, headers=student).json()
    assert sent["student"]["display_name_ar"] == profile["display_name_ar"]


def test_the_attached_plan_keeps_the_course_limit(demo: Harness, student) -> None:
    demo.client.put(PLAN, json={"course_codes": ["CSE142"]}, headers=student)
    sent = demo.client.post(QUESTION, json={"question": "ok?", "include_plan": True}, headers=student).json()
    checked = demo.client.post(PLAN + "/check", json={"course_codes": ["CSE142"]}, headers=student).json()
    assert sent["plan"]["max_course_count"] == checked["load"]["max_course_count"]


def test_invisible_direction_marks_change_nothing() -> None:
    clean = make_paste(FULL)
    marked = clean.replace("CSE141", "\u200eCSE141\u200f").replace("99P0001", "\u202a99P0001\u202c")
    assert parse_sis_paste(marked) == parse_sis_paste(clean)
