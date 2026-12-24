"""GROUP 3: advisor review cases and the advisor workspace."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

import app.api.deps as api_deps  # noqa: F401
from app.repositories.review_case_store import (
    CaseRecord,
    InMemoryReviewCaseStore,
    ReviewCaseAlreadyExistsError,
    SqlReviewCaseStore,
)
from app.services.review_case_service import _read_digest
from tests.test_chat_api import Harness, _tool_turn
from tests.test_config import PERSISTENT_STORES
from tests.test_sis_import import expected_standing

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = (Path(__file__).parent / "fixtures" / "sis_export_sample.txt").read_text(encoding="utf-8")
STUDENTS_JSON = ROOT / "data" / "students" / "students.json"
SECRET = "unit-test-secret-" + "x" * 32
PASSWORDS = {
    ("student", "99P0001"): "Demo-Student-1!",
    ("student", "99P0002"): "Demo-Student-2!",
    ("student", "99P0003"): "Demo-Student-3!",
    ("advisor", "ST-0217"): "Demo-Advisor-1!",
    ("advisor", "ST-0342"): "Demo-Advisor-2!",
}
CASES, MINE, ADV_CASES, ADV_STUDENTS = (
    "/api/v1/cases", "/api/v1/cases/mine", "/api/v1/advisor/cases", "/api/v1/advisor/students",
)
PRIVATE = "PRIVATE-ADVISOR-NOTE-7731"


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(
        monkeypatch, auth_mode="demo", auth_secret=SECRET, dev_student_id=None,
        student_data_path=STUDENTS_JSON,
    )


def auth(h: Harness, role: str, account_id: str) -> dict[str, str]:
    r = h.client.post(
        "/api/v1/auth/sign-in",
        json={"role": role, "account_id": account_id, "password": PASSWORDS[(role, account_id)]},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def chat_turn(h: Harness, headers: dict[str, str], message: str, session_id: str | None = None,
              code: str = "CSE221") -> dict:
    h.queue(_tool_turn(code))
    body = {"message": message, **({"session_id": session_id} if session_id else {})}
    r = h.client.post("/api/v1/chat", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def flag(h: Harness, headers: dict[str, str], chat: dict, note: str | None = None):
    body = {"session_id": chat["session_id"], "turn_index": chat["turn_index"]}
    if note is not None:
        body["student_note"] = note
    return h.client.post(CASES, json=body, headers=headers)


@pytest.fixture
def one_case(demo: Harness):
    """A case by 99P0001 (assigned to ST-0217) plus the chat it came from."""
    s1 = auth(demo, "student", "99P0001")
    chat = chat_turn(demo, s1, "Can I take CSE221?")
    created = flag(demo, s1, chat, "Please double check")
    assert created.status_code == 201, created.text
    return demo, s1, chat, created.json()


# ------------------------------------------------------------ student side
def test_case_is_built_server_side_from_the_stored_turn(one_case) -> None:
    demo, s1, chat, case = one_case
    assert case["status"] == "SENT" and case["opened_at"] is None and case["reviewed_at"] is None
    assert case["issue"] == "Can I take CSE221?"
    assert case["assistant_answer"] == chat["answer"]
    assert case["answer_language"] == "ENGLISH"
    assert case["results"] == [
        {"kind": v["kind"], "headline": v["headline"]} for v in chat["verdicts"]
    ] and case["results"]
    assert case["student_note"] == "Please double check"
    assert case["advisor_reply"] is None
    expected_reasons = []
    for v in chat["verdicts"]:
        expected_reasons += [u for u in v["uncertainty"] if u not in expected_reasons]
    assert case["review_reasons"] == expected_reasons
    assert case["student"]["student_id"] == "DEMO-STUDENT-001"
    assert "private_note" not in case and "source_session_id" not in case


def test_snapshot_is_null_safe_without_an_import(one_case) -> None:
    snap = one_case[3]["student"]
    assert snap["university_id"] == "99P0001" and snap["display_name"] == "Demo Student One"
    for key in ("level", "gpa", "academic_standing", "credits_in_progress"):
        assert snap[key] is None


def test_snapshot_uses_the_import_when_there_is_one(demo: Harness) -> None:
    s1 = auth(demo, "student", "99P0001")
    assert demo.client.post(
        "/api/v1/student/record/confirm", json={"text": SAMPLE}, headers=s1
    ).status_code == 204
    case = flag(demo, s1, chat_turn(demo, s1, "Can I take CSE221?")).json()
    snap = case["student"]
    assert snap["university_id"] == "99P0001"
    assert snap["gpa"] == 2.95 and snap["level"] == "Sophomore"
    # GPA 2.95 is above the bylaw's academic-warning line (R23-035: < 2.0).
    assert snap["academic_standing"] == expected_standing("GOOD") and snap["credits_in_progress"] is None
    if snap["academic_standing"] is not None:
        assert snap["standing_reason"]["rule_id"] == "R23-035"
    assert snap["regulation"] == "R23"


@pytest.mark.parametrize(
    "extra",
    [
        {"issue": "forged"}, {"assistant_answer": "forged"}, {"results": []},
        {"student_id": "DEMO-STUDENT-002"}, {"advisor_id": "ST-0342"}, {"status": "REVIEWED"},
        {"private_note": "x"}, {"review_reasons": ["x"]}, {"citations": []},
    ],
)
def test_client_supplied_case_content_is_refused(demo: Harness, extra: dict) -> None:
    s1 = auth(demo, "student", "99P0001")
    chat = chat_turn(demo, s1, "Can I take CSE221?")
    body = {"session_id": chat["session_id"], "turn_index": 1, **extra}
    assert demo.client.post(CASES, json=body, headers=s1).status_code == 422
    assert demo.client.get(MINE, headers=s1).json() == []


def test_cannot_flag_another_students_session_or_a_missing_turn(demo: Harness) -> None:
    s1, s2 = auth(demo, "student", "99P0001"), auth(demo, "student", "99P0002")
    chat = chat_turn(demo, s1, "Can I take CSE221?")
    foreign = flag(demo, s2, chat)
    assert foreign.status_code == 404
    unknown = demo.client.post(
        CASES, json={"session_id": "00000000-0000-0000-0000-000000000000", "turn_index": 1}, headers=s1
    )
    assert unknown.status_code == 404
    assert foreign.json() == unknown.json()  # a foreign session looks like a missing one
    no_turn = demo.client.post(
        CASES, json={"session_id": chat["session_id"], "turn_index": 9}, headers=s1
    )
    assert no_turn.status_code == 404
    assert demo.client.get(MINE, headers=s2).json() == []


def test_flagging_the_same_answer_twice_is_409(one_case) -> None:
    demo, s1, chat, _ = one_case
    again = flag(demo, s1, chat)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "REVIEW_CASE_ALREADY_EXISTS"
    assert len(demo.client.get(MINE, headers=s1).json()) == 1


def test_my_cases_are_isolated_and_never_show_the_private_note(one_case) -> None:
    demo, s1, _, case = one_case
    adv = auth(demo, "advisor", "ST-0217")
    demo.client.put(f"{ADV_CASES}/{case['case_id']}/note", json={"note": PRIVATE}, headers=adv)
    mine = demo.client.get(MINE, headers=s1)
    assert [c["case_id"] for c in mine.json()] == [case["case_id"]]
    assert PRIVATE not in mine.text and "private_note" not in mine.text
    s2 = auth(demo, "student", "99P0002")
    assert demo.client.get(MINE, headers=s2).json() == []


@pytest.mark.parametrize("method, path", [("post", CASES), ("get", MINE)])
def test_student_routes_need_a_student_token(demo: Harness, method: str, path: str) -> None:
    kwargs = {"json": {"session_id": "x", "turn_index": 1}} if method == "post" else {}
    assert getattr(demo.client, method)(path, **kwargs).status_code == 401
    adv = auth(demo, "advisor", "ST-0217")
    assert getattr(demo.client, method)(path, headers=adv, **kwargs).status_code == 403


def test_note_is_trimmed_and_bounded(demo: Harness) -> None:
    s1 = auth(demo, "student", "99P0001")
    chat = chat_turn(demo, s1, "Can I take CSE221?")
    too_long = {"session_id": chat["session_id"], "turn_index": 1, "student_note": "x" * 1001}
    assert demo.client.post(CASES, json=too_long, headers=s1).status_code == 422
    assert flag(demo, s1, chat, "   ").json()["student_note"] is None


# ------------------------------------------------------- the chat stays private
def test_no_route_returns_the_full_chat(demo: Harness) -> None:
    s1 = auth(demo, "student", "99P0001")
    first = chat_turn(demo, s1, "FIRST-QUESTION-ALPHA about CSE221")
    second = chat_turn(demo, s1, "SECOND-QUESTION-BETA about CSE241", first["session_id"], "CSE241")
    adv = auth(demo, "advisor", "ST-0217")
    case = flag(demo, s1, second).json()
    texts = [
        demo.client.get(MINE, headers=s1).text,
        demo.client.get(ADV_CASES, headers=adv).text,
        demo.client.get(f"{ADV_CASES}/{case['case_id']}", headers=adv).text,
        demo.client.get(f"{ADV_STUDENTS}/DEMO-STUDENT-001", headers=adv).text,
        demo.client.get(ADV_STUDENTS, headers=adv).text,
    ]
    for text in texts:
        assert "FIRST-QUESTION-ALPHA" not in text
        assert first["session_id"] not in text and "turns" not in text
    assert "SECOND-QUESTION-BETA" in texts[2]  # only the flagged question
    detail = demo.client.get(f"{ADV_CASES}/{case['case_id']}", headers=adv).json()
    assert set(detail) == {
        "case_id", "status", "created_at", "opened_at", "reviewed_at", "student", "issue",
        "review_reasons", "assistant_answer", "answer_language", "results", "citations",
        "student_note", "advisor_reply", "advisor_replies", "private_note",
        "kind", "receipt", "plan",
    }


def test_chat_session_responses_do_not_expose_the_digest(demo: Harness) -> None:
    s1 = auth(demo, "student", "99P0001")
    chat = chat_turn(demo, s1, "Can I take CSE221?")
    detail = demo.client.get(f"/api/v1/chat/sessions/{chat['session_id']}", headers=s1).text
    assert "case_digest" not in detail


# ------------------------------------------------------------ advisor side
def test_advisor_routes_need_an_advisor_token(one_case) -> None:
    demo, s1, _, case = one_case
    cid = case["case_id"]
    routes = [
        ("get", ADV_CASES, None), ("get", f"{ADV_CASES}/{cid}", None),
        ("post", f"{ADV_CASES}/{cid}/reviewed", {"reviewed": True}),
        ("post", f"{ADV_CASES}/{cid}/reply", {"text": "hi"}),
        ("put", f"{ADV_CASES}/{cid}/note", {"note": "n"}),
        ("get", ADV_STUDENTS, None), ("get", f"{ADV_STUDENTS}/DEMO-STUDENT-001", None),
    ]
    for method, path, body in routes:
        kw = {"json": body} if body is not None else {}
        assert getattr(demo.client, method)(path, **kw).status_code == 401, path
        assert getattr(demo.client, method)(path, headers=s1, **kw).status_code == 403, path
    # the student's case was not touched by the refused calls
    assert demo.client.get(MINE, headers=s1).json()[0]["status"] == "SENT"


def test_unassigned_advisor_gets_404_everywhere(one_case) -> None:
    demo, _, _, case = one_case
    other = auth(demo, "advisor", "ST-0342")  # assigned to students 003/004 only
    cid = case["case_id"]
    assert demo.client.get(ADV_CASES, headers=other).json() == []
    missing = demo.client.get(f"{ADV_CASES}/{'0' * 8}-0000-0000-0000-{'0' * 12}", headers=other)
    for r in (
        demo.client.get(f"{ADV_CASES}/{cid}", headers=other),
        demo.client.post(f"{ADV_CASES}/{cid}/reviewed", json={"reviewed": True}, headers=other),
        demo.client.post(f"{ADV_CASES}/{cid}/reply", json={"text": "hi"}, headers=other),
        demo.client.put(f"{ADV_CASES}/{cid}/note", json={"note": "n"}, headers=other),
    ):
        assert r.status_code == 404
        assert r.json() == missing.json()  # same as a case that does not exist
    assert demo.client.get(f"{ADV_STUDENTS}/DEMO-STUDENT-001", headers=other).status_code == 404
    assert [s["student_id"] for s in demo.client.get(ADV_STUDENTS, headers=other).json()] == [
        "DEMO-STUDENT-003", "DEMO-STUDENT-004",
    ]
    # nothing changed by the refused calls
    adv = auth(demo, "advisor", "ST-0217")
    after = demo.client.get(ADV_CASES, headers=adv).json()[0]
    assert after["status"] == "SENT" and after["private_note"] == "" and after["advisor_reply"] is None


def test_status_transitions(one_case) -> None:
    demo, s1, _, case = one_case
    adv = auth(demo, "advisor", "ST-0217")
    cid = case["case_id"]
    listed = demo.client.get(ADV_CASES, headers=adv).json()
    assert [c["status"] for c in listed] == ["SENT"]  # listing does not open it

    opened = demo.client.get(f"{ADV_CASES}/{cid}", headers=adv).json()
    assert opened["status"] == "IN_REVIEW" and opened["opened_at"] is not None
    again = demo.client.get(f"{ADV_CASES}/{cid}", headers=adv).json()
    assert again["opened_at"] == opened["opened_at"]  # first open only

    done = demo.client.post(f"{ADV_CASES}/{cid}/reviewed", json={"reviewed": True}, headers=adv).json()
    assert done["status"] == "REVIEWED" and done["reviewed_at"] is not None
    assert demo.client.get(f"{ADV_CASES}/{cid}", headers=adv).json()["status"] == "REVIEWED"
    assert demo.client.get(MINE, headers=s1).json()[0]["status"] == "REVIEWED"

    reopened = demo.client.post(f"{ADV_CASES}/{cid}/reviewed", json={"reviewed": False}, headers=adv).json()
    assert reopened["status"] == "IN_REVIEW" and reopened["reviewed_at"] is None


def test_reply_is_visible_to_the_student_and_moves_a_new_case_in_review(one_case) -> None:
    demo, s1, _, case = one_case
    adv = auth(demo, "advisor", "ST-0217")
    r = demo.client.post(
        f"{ADV_CASES}/{case['case_id']}/reply", json={"text": "  Please see me on Sunday.  "}, headers=adv
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "IN_REVIEW" and body["opened_at"] is not None
    assert body["advisor_reply"]["text"] == "Please see me on Sunday."
    assert body["advisor_reply"]["advisor_name"] == "Dr. Demo Advisor One"
    assert body["advisor_reply"]["sent_at"]
    mine = demo.client.get(MINE, headers=s1).json()[0]
    assert mine["advisor_reply"]["text"] == "Please see me on Sunday."


def test_replies_form_a_thread_and_never_overwrite(one_case, monkeypatch) -> None:
    import app.services.review_case_service as rcs

    demo, s1, _, case = one_case
    adv = auth(demo, "advisor", "ST-0217")
    url = f"{ADV_CASES}/{case['case_id']}/reply"
    for text in ("First answer.", "Second answer."):
        assert demo.client.post(url, json={"text": text}, headers=adv).status_code == 200
    mine = demo.client.get(MINE, headers=s1).json()[0]
    assert [r["text"] for r in mine["advisor_replies"]] == ["First answer.", "Second answer."]
    assert mine["advisor_reply"]["text"] == "Second answer."  # latest, for older clients
    monkeypatch.setattr(rcs, "MAX_ADVISOR_REPLIES", 2)
    r = demo.client.post(url, json={"text": "Third."}, headers=adv)
    assert r.status_code == 409 and r.json()["error"]["code"] == "REVIEW_CASE_REPLY_LIMIT"


def test_reply_and_note_validation(one_case) -> None:
    demo, _, _, case = one_case
    adv = auth(demo, "advisor", "ST-0217")
    url = f"{ADV_CASES}/{case['case_id']}"
    assert demo.client.post(f"{url}/reply", json={"text": "   "}, headers=adv).status_code == 422
    assert demo.client.post(f"{url}/reply", json={"text": "x" * 4001}, headers=adv).status_code == 422
    assert demo.client.put(f"{url}/note", json={"note": "x" * 4001}, headers=adv).status_code == 422
    assert demo.client.post(f"{url}/reviewed", json={}, headers=adv).status_code == 422
    assert demo.client.post(f"{url}/reply", json={"text": "ok", "status": "REVIEWED"}, headers=adv).status_code == 422


def test_private_note_is_advisor_only(one_case) -> None:
    demo, s1, _, case = one_case
    adv = auth(demo, "advisor", "ST-0217")
    url = f"{ADV_CASES}/{case['case_id']}"
    put = demo.client.put(f"{url}/note", json={"note": PRIVATE}, headers=adv)
    assert put.status_code == 204 and put.content == b""
    assert demo.client.get(url, headers=adv).json()["private_note"] == PRIVATE
    assert demo.client.get(ADV_CASES, headers=adv).json()[0]["private_note"] == PRIVATE
    for text in (demo.client.get(MINE, headers=s1).text, demo.client.get(CASES.replace("cases", "chat/sessions"), headers=s1).text):
        assert PRIVATE not in text
    demo.client.put(f"{url}/note", json={"note": ""}, headers=adv)  # can be cleared
    assert demo.client.get(url, headers=adv).json()["private_note"] == ""


def test_advisor_students_and_student_detail(one_case) -> None:
    demo, _, _, case = one_case
    adv = auth(demo, "advisor", "ST-0217")
    students = demo.client.get(ADV_STUDENTS, headers=adv).json()
    assert [(s["student_id"], s["open_cases"]) for s in students] == [
        ("DEMO-STUDENT-001", 1), ("DEMO-STUDENT-002", 0),
    ]
    assert set(students[0]) >= {"university_id", "display_name", "gpa", "credits_completed", "open_cases"}
    detail = demo.client.get(f"{ADV_STUDENTS}/DEMO-STUDENT-001", headers=adv).json()
    assert set(detail) == {"student", "cases", "courses"}
    assert [c["case_id"] for c in detail["cases"]] == [case["case_id"]]
    assert detail["student"]["open_cases"] == 1
    demo.client.post(f"{ADV_CASES}/{case['case_id']}/reviewed", json={"reviewed": True}, headers=adv)
    assert demo.client.get(ADV_STUDENTS, headers=adv).json()[0]["open_cases"] == 0
    assert demo.client.get(f"{ADV_STUDENTS}/DEMO-STUDENT-999", headers=adv).status_code == 404
    assert demo.client.get(f"{ADV_STUDENTS}/DEMO-STUDENT-003", headers=adv).status_code == 404


def test_cases_of_two_students_stay_separate(demo: Harness) -> None:
    s1, s2 = auth(demo, "student", "99P0001"), auth(demo, "student", "99P0002")
    c1 = flag(demo, s1, chat_turn(demo, s1, "question one")).json()
    c2 = flag(demo, s2, chat_turn(demo, s2, "question two")).json()
    assert [c["case_id"] for c in demo.client.get(MINE, headers=s1).json()] == [c1["case_id"]]
    assert [c["case_id"] for c in demo.client.get(MINE, headers=s2).json()] == [c2["case_id"]]
    adv = auth(demo, "advisor", "ST-0217")
    assert {c["case_id"] for c in demo.client.get(ADV_CASES, headers=adv).json()} == {
        c1["case_id"], c2["case_id"],
    }


def test_off_mode_has_cases_for_the_dev_student_and_no_advisor_routes(monkeypatch) -> None:
    h = Harness(monkeypatch, student_data_path=STUDENTS_JSON)  # AUTH_MODE=off
    chat = chat_turn(h, {}, "Can I take CSE221?")
    created = flag(h, {}, chat)
    assert created.status_code == 201, created.text
    assert len(h.client.get(MINE).json()) == 1
    for path in (ADV_CASES, ADV_STUDENTS):
        r = h.client.get(path)
        assert r.status_code == 404 and r.json()["error"]["code"] == "AUTH_DISABLED"


# ------------------------------------------------------------- digest + stores
def test_digest_reader_is_defensive_and_falls_back_to_metadata_citations() -> None:
    old = _read_digest({}, {"citations": [{"source_id": "BYLAW", "page": 4}, {"nope": 1}]})
    assert old == {
        "language": None, "results": [], "review_reasons": [],
        "citations": [{"source_id": "BYLAW", "page": 4}],
    }
    bad = _read_digest(
        {"case_digest": {"language": "KLINGON", "results": [{"kind": "X", "headline": "h"}, 5],
                         "review_reasons": ["A"], "citations": "oops"}}, {}
    )
    assert bad["language"] is None and bad["results"] == [] and bad["review_reasons"] == ["A"]


def _record(case_id: str = "c1", student: str = "S1", turn: int = 1) -> CaseRecord:
    from datetime import datetime, timezone

    return CaseRecord(
        case_id=case_id, student_id=student, advisor_id="ST-0217", status="SENT",
        created_at=datetime(2026, 12, 12, tzinfo=timezone.utc), snapshot={"student_id": student},
        issue="q", assistant_answer="a", answer_language="ENGLISH", review_reasons=["R"],
        results=[{"kind": "ELIGIBLE", "headline": "h"}], citations=[{"source_id": "X"}],
        student_note=None, source_session_id="sess", source_turn_index=turn,
    )


def _sqlite_store() -> SqlReviewCaseStore:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.db.base import Base

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Base.metadata.tables["review_cases"]])
    return SqlReviewCaseStore(sessionmaker(bind=engine, expire_on_commit=False))


@pytest.mark.parametrize("make", [InMemoryReviewCaseStore, _sqlite_store])
def test_store_contract(make) -> None:
    from dataclasses import replace

    store = make()
    store.add(_record("c1", "S1", 1))
    store.add(_record("c2", "S2", 1))
    store.add(_record("c3", "S1", 2))
    with pytest.raises(ReviewCaseAlreadyExistsError):
        store.add(_record("c4", "S1", 1))  # same student + session + turn
    assert store.get("missing") is None
    assert {r.case_id for r in store.list_for_student("S1")} == {"c1", "c3"}
    assert {r.case_id for r in store.list_for_students(frozenset({"S2"}))} == {"c2"}
    assert store.list_for_students(frozenset()) == []
    store.change("c1", lambda r: replace(r, private_note="n"))
    store.change("c1", lambda r: replace(r, status="IN_REVIEW", issue="changed",
                                         advisor_reply={"text": "t", "sent_at": "x", "advisor_name": "d"}))
    assert store.change("missing", lambda r: r) is None
    got = store.get("c1")
    assert (got.status, got.private_note, got.advisor_reply["text"]) == ("IN_REVIEW", "n", "t")
    assert got.issue == "q" and got.citations == [{"source_id": "X"}]  # copy fields never change


# ------------------------------------------------------------------ migration
def _load_migration(pattern: str):
    path = next((Path(__file__).resolve().parents[1] / "alembic" / "versions").glob(pattern))
    spec = importlib.util.spec_from_file_location("mig_" + pattern[1:5], path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migrations_0005_0006_up_down_and_models_match() -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.pool import StaticPool

    from app.db.base import Base

    mig = _load_migration("*0005*.py")
    assert (mig.revision, mig.down_revision) == ("0005", "0004")
    mig6 = _load_migration("*0006*.py")
    assert (mig6.revision, mig6.down_revision) == ("0006", "0005")
    mig7 = _load_migration("*0007*.py")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mig.upgrade()
            mig6.upgrade()
            mig7.upgrade()
        assert "review_cases" in inspect(conn).get_table_names()
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        assert [d for d in diff if "review_cases" in repr(d)] == []
        cols = {c["name"]: c for c in inspect(conn).get_columns("review_cases")}
        assert set(cols) == {
            "case_id", "student_id", "advisor_id", "status", "created_at", "opened_at",
            "reviewed_at", "snapshot", "issue", "assistant_answer", "answer_language",
            "review_reasons", "results", "citations", "student_note", "advisor_reply",
            "advisor_replies", "private_note", "source_session_id", "source_turn_index",
            "kind", "receipt", "plan",
        }
        assert not cols["status"]["nullable"] and cols["advisor_reply"]["nullable"]
        assert not cols["advisor_replies"]["nullable"]
        with Operations.context(MigrationContext.configure(conn)):
            mig7.downgrade()
            assert "kind" not in {c["name"] for c in inspect(conn).get_columns("review_cases")}
            mig6.downgrade()
            assert "advisor_replies" not in {c["name"] for c in inspect(conn).get_columns("review_cases")}
            mig.downgrade()
        assert "review_cases" not in inspect(conn).get_table_names()


def test_alembic_head_is_0007_and_single() -> None:
    versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    revs: dict[str, str | None] = {}
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        rev = re.search(r'^revision[^=]*=\s*"(\w+)"', text, re.M).group(1)
        down = re.search(r'^down_revision[^=]*=\s*(?:"(\w+)"|None)', text, re.M).group(1)
        revs[rev] = down
    assert set(revs) - {d for d in revs.values() if d} == {"0007"} and revs["0007"] == "0006"


# ------------------------------------------------- batch A (GPT audit F13, F07)
def test_case_is_refused_when_the_student_has_no_advisor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A case nobody's queue would show is never stored (audit F13)."""

    import json

    accounts = json.loads((ROOT / "data" / "students" / "demo_accounts.json").read_text(encoding="utf-8"))
    for advisor in accounts["advisors"]:
        advisor["assigned_student_ids"] = [
            s for s in advisor["assigned_student_ids"] if s != "DEMO-STUDENT-001"
        ]
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps(accounts), encoding="utf-8")
    h = Harness(
        monkeypatch, auth_mode="demo", auth_secret=SECRET, dev_student_id=None,
        student_data_path=STUDENTS_JSON, demo_accounts_path=path,
    )
    s1 = auth(h, "student", "99P0001")
    r = flag(h, s1, chat_turn(h, s1, "Can I take CSE221?"))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "NO_ADVISOR_ASSIGNED"
    assert h.client.get(MINE, headers=s1).json() == []


def test_raw_document_search_is_advisor_only_when_auth_is_on(demo: Harness) -> None:
    """POST /rag/search takes caller-chosen scope, so students and anonymous
    callers are refused (audit F07); advisors reach the retriever."""

    from app.schemas.rag import RAGResult
    from app.services.rag_service import RAGService

    class Stub:
        def search(self, request):
            return [RAGResult(chunk_id="CHK-0", text="t", score=0.9, source_id="SRC-001")]

    demo.app.dependency_overrides[api_deps.get_rag_service] = lambda: RAGService(retriever=Stub())
    body = {"query": "withdrawal", "regulation": 23, "program": "CAIE"}
    anon = demo.client.post("/api/v1/rag/search", json=body)
    assert anon.status_code == 401
    student = demo.client.post("/api/v1/rag/search", json=body, headers=auth(demo, "student", "99P0001"))
    assert student.status_code == 403
    advisor = demo.client.post("/api/v1/rag/search", json=body, headers=auth(demo, "advisor", "ST-0217"))
    assert advisor.status_code == 200 and advisor.json()["results"][0]["chunk_id"] == "CHK-0"


def test_raw_document_search_is_closed_outside_development_without_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = Harness(
        monkeypatch, app_env="production", auth_mode="off", dev_student_id=None, **PERSISTENT_STORES
    )
    r = h.client.post("/api/v1/rag/search", json={"query": "withdrawal"})
    assert r.status_code == 401
