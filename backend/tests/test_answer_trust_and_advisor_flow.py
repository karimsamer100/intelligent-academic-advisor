"""Batches C and D: stored verdicts, sources, one answer per send, real data and
Gemini, direct advisor questions, the saved plan and the advisor's course view."""

from __future__ import annotations

import threading
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.api.deps import get_source_chunks, is_synthetic_student
from app.orchestration.doc_summary import is_important_topic
from app.services.source_library import SourceLibrary
from app.sis_import.store import StoredImport
from tests.test_chat_api import Harness, _tool_turn
from tests.test_review_cases import (
    ADV_CASES,
    ADV_STUDENTS,
    SAMPLE,
    _record,
    _sqlite_store,
    auth,
    chat_turn,
    demo,  # noqa: F401 - fixture
    flag,
)

CHAT = "/api/v1/chat"
ASK = "/api/v1/cases/question"
PLAN = "/api/v1/student/plan"
SOURCE = "/api/v1/sources/text"


def imported(h: Harness, account: str = "99P0001") -> dict[str, str]:
    headers = auth(h, "student", account)
    r = h.client.post("/api/v1/student/record/confirm", json={"text": SAMPLE}, headers=headers)
    assert r.status_code == 204, r.text
    return headers


# ------------------------------------------------------------- chat history
def test_history_returns_the_same_verdicts_and_receipt(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    live = chat_turn(demo, s1, "Can I take CSE221?")
    turn = demo.client.get(f"{CHAT}/sessions/{live['session_id']}", headers=s1).json()["turns"][0]
    assert [v["headline"] for v in turn["verdicts"]] == [v["headline"] for v in live["verdicts"]]
    assert turn["verdicts"][0]["kind"] == live["verdicts"][0]["kind"]
    assert turn["language"] == "ENGLISH" and turn["receipt"] == live["receipt"]
    assert "case_digest" not in turn and "tool_notes" not in turn


def test_turns_stored_before_verdicts_were_kept_still_open(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    live = chat_turn(demo, s1, "Can I take CSE221?")
    stored = demo.service.store._sessions[live["session_id"]].stored_turns[0]
    for key in ("verdicts", "language", "grounding_status", "receipt"):
        del stored.metadata[key]
    r = demo.client.get(f"{CHAT}/sessions/{live['session_id']}", headers=s1)
    assert r.status_code == 200 and r.json()["turns"][0]["verdicts"] == []


# ------------------------------------------------------- one answer per send
def test_the_same_request_id_is_answered_once(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    demo.queue(_tool_turn("CSE221"))
    body = {"message": "Can I take CSE221?", "request_id": str(uuid.uuid4())}
    first = demo.client.post(CHAT, json=body, headers=s1).json()
    again = demo.client.post(CHAT, json=body, headers=s1).json()  # nothing queued: must not run
    assert again == first
    assert len(demo.client.get(f"{CHAT}/sessions", headers=s1).json()["sessions"]) == 1
    # Another student's identical id is a different send.
    s2 = auth(demo, "student", "99P0002")
    demo.queue(_tool_turn("CSE221"))
    other = demo.client.post(CHAT, json=body, headers=s2).json()
    assert other["session_id"] != first["session_id"]


def test_a_failed_send_can_be_sent_again_with_the_same_id(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    body = {"message": "Can I take CSE221?", "request_id": str(uuid.uuid4())}
    demo.queue(error=RuntimeError("boom"))
    assert demo.client.post(CHAT, json=body, headers=s1).json()["turn_status"] == "failed"
    demo.queue(_tool_turn("CSE221"))
    assert demo.client.post(CHAT, json=body, headers=s1).json()["turn_status"] == "completed"


# ----------------------------------------------------- real data and Gemini
def _stored(code: str) -> StoredImport:
    return StoredImport({"profile": {"university_id": code}}, "v", datetime.now(timezone.utc))


@pytest.mark.parametrize(
    ("student_id", "stored", "expected"),
    [
        ("DEMO-STUDENT-001", None, True),
        ("DEV-STUDENT-001", _stored("99P0001"), True),
        ("DEMO-STUDENT-001", _stored("23P0001"), False),  # a real page in a demo account
        ("DEV-STUDENT-001", _stored(""), False),
        ("23P0001", None, False),
    ],
)
def test_only_synthetic_students_count_as_synthetic(student_id, stored, expected) -> None:
    assert is_synthetic_student(student_id, stored) is expected


@pytest.mark.parametrize(("provider", "status"), [("gemini", 403), ("ollama", 200)])
def test_gemini_never_gets_a_real_record(monkeypatch, provider, status) -> None:
    import app.api.deps as deps
    from fastapi import Request

    h = Harness(monkeypatch, llm_provider=provider, gemini_api_key="test-key")
    h.app.dependency_overrides.pop(deps.get_chat_orchestration)
    h.queue(_tool_turn("CSE221"))
    queued = h.queued.popleft()
    called = []
    monkeypatch.setattr(deps, "is_synthetic_student", lambda *a: called.append(a) or False)

    class App:
        orchestrator = queued.orchestrator

    monkeypatch.setattr(deps, "build_advisor_application", lambda **kw: App)
    h.app.dependency_overrides[deps.get_rag_service] = lambda: None
    monkeypatch.setattr(deps, "get_llm_provider", lambda request: None)
    r = h.client.post(CHAT, json={"message": "Can I take CSE221?"})
    assert r.status_code == status, r.text
    if status == 403:
        assert r.json()["error"]["code"] == "CHAT_NOT_AVAILABLE" and "emini" not in r.text


# ---------------------------------------------------------- important topics
@pytest.mark.parametrize(
    "question",
    ["When can I withdraw from a course?", "What happens if I fail?", "إمتى يحصل فصل من الكلية؟",
     "شروط التخرج إيه؟", "What is the attendance policy?"],
)
def test_important_topics_are_quoted(question: str) -> None:
    assert is_important_topic(question)


@pytest.mark.parametrize("question", ["What is the graduation project?", "إيه هو مشروع التخرج؟", "Where is the training portal?"])
def test_other_topics_keep_the_summary(question: str) -> None:
    assert not is_important_topic(question)


# ------------------------------------------------------------------- sources
def test_source_text_is_the_stored_rule_text(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    demo.app.dependency_overrides[get_source_chunks] = lambda: lambda chunk_id: None
    r = demo.client.get(SOURCE, params={"rule_id": "R23-035"}, headers=s1)
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "RULE" and r.json()["text"] and r.json()["title"]
    unknown = demo.client.get(SOURCE, params={"rule_id": "NOPE", "source_id": "X", "page": "3"}, headers=s1).json()
    assert unknown["text"] is None and unknown["page"] == "3"
    assert demo.client.get(SOURCE, params={"rule_id": "R23-035"}).status_code == 401


def test_source_text_shows_the_indexed_document_chunk(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    chunk = {"source_id": "S", "title": "Doc", "page": 4, "text": "Original words."}
    demo.app.dependency_overrides[get_source_chunks] = lambda: lambda chunk_id: chunk
    r = demo.client.get(SOURCE, params={"chunk_id": "c1"}, headers=s1).json()
    assert (r["kind"], r["text"], r["page"], r["title"]) == ("DOCUMENT", "Original words.", 4, "Doc")


def test_data_version_changes_only_with_the_data(tmp_path: Path) -> None:
    folder = tmp_path / "normalized"
    folder.mkdir()
    (folder / "a.json").write_bytes(b"[1]\n")
    first = SourceLibrary(tmp_path).data_version
    (folder / "a.json").write_bytes(b"[1]\r\n")
    assert SourceLibrary(tmp_path).data_version == first
    (folder / "a.json").write_bytes(b"[2]\n")
    assert SourceLibrary(tmp_path).data_version != first


# -------------------------------------------------------------- advisor flow
@pytest.mark.parametrize("sql", [False, True])
def test_two_changes_at_once_keep_both(sql: bool) -> None:
    from app.repositories.review_case_store import InMemoryReviewCaseStore

    store = _sqlite_store() if sql else InMemoryReviewCaseStore()
    store.add(_record("c1", "S1", 1))
    note = lambda r: replace(r, private_note="note")  # noqa: E731
    reply = lambda r: replace(r, advisor_replies=[*r.advisor_replies, {"text": "hi"}])  # noqa: E731
    if sql:  # one shared SQLite connection: run in turn, each from the latest row
        store.change("c1", note)
        store.change("c1", reply)
    else:
        threads = [threading.Thread(target=store.change, args=("c1", e)) for e in (note, reply) * 10]
        [t.start() for t in threads]
        [t.join() for t in threads]
    got = store.get("c1")
    assert got.private_note == "note" and got.advisor_replies


def test_direct_question_reaches_the_advisor(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    r = demo.client.post(ASK, json={"question": "Which elective fits me?"}, headers=s1)
    assert r.status_code == 201, r.text
    case = r.json()
    assert (case["kind"], case["issue"], case["assistant_answer"], case["plan"]) == (
        "QUESTION", "Which elective fits me?", "", None)
    a1 = auth(demo, "advisor", "ST-0217")
    assert demo.client.get(ADV_CASES, headers=a1).json()[0]["case_id"] == case["case_id"]
    replied = demo.client.post(f"{ADV_CASES}/{case['case_id']}/reply", json={"text": "NLP"}, headers=a1)
    assert replied.status_code == 200
    assert demo.client.post(ASK, json={"question": "x", "plan": {}}, headers=s1).status_code == 422


def test_waiting_questions_are_limited(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    codes = [demo.client.post(ASK, json={"question": f"q{i}"}, headers=s1).status_code for i in range(6)]
    assert codes == [201] * 5 + [409]


def test_saved_plan_survives_and_is_sent_checked(demo: Harness) -> None:  # noqa: F811
    s1 = imported(demo)
    no_plan = demo.client.post(ASK, json={"question": "ok?", "include_plan": True}, headers=s1)
    assert no_plan.status_code == 409 and no_plan.json()["error"]["code"] == "PLAN_NOT_SAVED"
    options = demo.client.get("/api/v1/student/plan/options", headers=s1).json()["courses"]
    codes = [c["code"] for c in options[:2]]
    assert demo.client.put(PLAN, json={"course_codes": codes}, headers=s1).json() == {"course_codes": codes}
    assert demo.client.put(PLAN, json={"course_codes": ["ZZZ999"]}, headers=s1).status_code == 422
    imported(demo)  # the same page again
    assert demo.client.get(PLAN, headers=s1).json() == {"course_codes": codes}
    case = demo.client.post(ASK, json={"question": "ok?", "include_plan": True}, headers=s1).json()
    assert [c["code"] for c in case["plan"]["courses"]] == codes and case["plan"]["status"]
    checked = demo.client.post("/api/v1/student/plan/check", json={"course_codes": codes}, headers=s1).json()
    assert case["plan"]["status"] == checked["status"]


def test_saving_a_plan_keeps_the_record_date(demo: Harness) -> None:  # noqa: F811
    s1 = imported(demo)
    a1 = auth(demo, "advisor", "ST-0217")
    url = f"{ADV_STUDENTS}/DEMO-STUDENT-001"
    before = demo.client.get(url, headers=a1).json()["courses"]
    assert before["terms"] and before["terms"][0]["courses"][0]["code"]
    demo.client.put(PLAN, json={"course_codes": []}, headers=s1)
    assert demo.client.get(url, headers=a1).json()["courses"]["record_date"] == before["record_date"]


def test_advisor_sees_no_courses_before_an_import(demo: Harness) -> None:  # noqa: F811
    a1 = auth(demo, "advisor", "ST-0217")
    assert demo.client.get(f"{ADV_STUDENTS}/DEMO-STUDENT-001", headers=a1).json()["courses"] is None


def test_case_keeps_the_receipt_of_its_answer(demo: Harness) -> None:  # noqa: F811
    s1 = auth(demo, "student", "99P0001")
    live = chat_turn(demo, s1, "Can I take CSE221?")
    assert flag(demo, s1, live).json()["receipt"] == live["receipt"]


def test_options_say_which_later_courses_each_one_opens(demo: Harness) -> None:  # noqa: F811
    s1 = imported(demo)
    options = demo.client.get("/api/v1/student/plan/options", headers=s1).json()["courses"]
    by_code = {c["code"]: c for c in options}
    opened = [(c["code"], later) for c in options for later in c["opens"]]
    assert opened
    for code, later in opened:
        assert later in by_code
        waits = by_code[later]["missing"] + by_code[later]["if_passed"]
        # An unmet prerequisite is always listed on the later course (unless its data needs review).
        assert code in waits or by_code[later]["requires_human_review"]


def test_a_blocked_course_says_what_to_pass(demo: Harness) -> None:  # noqa: F811
    s1 = imported(demo)
    options = demo.client.get("/api/v1/student/plan/options", headers=s1).json()["courses"]
    blocked = next(c for c in options if c["status"] == "NOT_ELIGIBLE" and c["missing"])
    # The chat test double has no real engine, so render the real tool result.
    from app.orchestration.verdicts import _courses_to_pass

    items = [{"type": "PREREQUISITE", "course_code": c} for c in blocked["missing"]]
    assert _courses_to_pass(items, items) == blocked["missing"]
    assert _courses_to_pass([{"type": "CREDITS"}]) == []
