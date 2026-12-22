"""Chat session persistence, history endpoints, student summary, CORS (offline)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import StaticPool, create_engine, func, select
from sqlalchemy.orm import sessionmaker

import app.api.deps as api_deps
from app.core.config import Settings
from app.db.base import Base
from app.db.models.chat import ChatSessionRow, ChatTurnRow
from app.main import create_app
from app.orchestration.composition import build_advisor_static_dependencies
from app.repositories.chat_session_store import PostgresSessionStore
from app.services.chat_service import (
    ChatService,
    ChatStorageUnavailableError,
    InMemorySessionStore,
    StoredTurn,
    make_title,
)
from tests.test_chat_api import Harness

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def _sqlite_factory():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine,
        tables=[Base.metadata.tables["chat_sessions"], Base.metadata.tables["chat_turns"]],
    )
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False), engine


def _turn(index: int, text: str = "hello", *, at: datetime = T0) -> StoredTurn:
    return StoredTurn(
        turn_index=index,
        user_message=f"{text} {index}",
        assistant_answer=f"answer {index}",
        created_at=at,
        tool_notes={"assistant_note": f"note {index}", "tools": []},
        metadata={"requires_human_review": True, "authoritative": False,
                  "response_mode": "template", "composition_status": None,
                  "tools_used": [], "citations": [], "provenance_attached": False},
    )


@pytest.fixture(params=["memory", "postgres_repo"])
def store_pair(request):
    clock = Clock()
    if request.param == "memory":
        store = InMemorySessionStore(
            idle_seconds=100, max_sessions=50, wall_clock=clock,
            clock=lambda: (clock.now - T0).total_seconds(),
        )
    else:
        factory, _ = _sqlite_factory()
        store = PostgresSessionStore(factory, idle_seconds=100, wall_clock=clock)
    return store, clock


# ------------------------------------------------------------ store contract
def test_store_crud_and_title(store_pair) -> None:
    store, _ = store_pair
    s = store.create("A", regulation="R23", program="CAIE")
    store.append_turn(s, _turn(1, "x" * 100))
    store.append_turn(s, _turn(2))
    detail = store.get_detail(s.session_id, "A")
    assert [t.turn_index for t in detail.turns] == [1, 2]
    assert detail.title == make_title("x" * 100 + " 1") and len(detail.title) <= 60
    assert store.get(s.session_id, "A").turns[0].assistant_note == "note 1"
    listing = store.list_sessions("A", 20)
    assert listing[0].turn_count == 2 and listing[0].last_message_preview == "hello 2"
    assert store.delete(s.session_id, "A") is True
    assert store.get_detail(s.session_id, "A") is None
    assert store.delete(s.session_id, "A") is False


def test_store_cross_student_isolation(store_pair) -> None:
    store, _ = store_pair
    s = store.create("A")
    store.append_turn(s, _turn(1))
    assert store.get(s.session_id, "B") is None
    assert store.get_detail(s.session_id, "B") is None
    assert store.delete(s.session_id, "B") is False
    assert store.list_sessions("B", 20) == []
    assert store.get_detail(s.session_id, "A") is not None  # untouched


def test_store_ttl_expiry(store_pair) -> None:
    store, clock = store_pair
    s = store.create("A")
    store.append_turn(s, _turn(1))
    clock.advance(99)
    assert store.get(s.session_id, "A") is not None  # touch slides expiry
    clock.advance(99)
    assert store.get_detail(s.session_id, "A") is not None
    clock.advance(101)
    assert store.get(s.session_id, "A") is None
    assert store.list_sessions("A", 20) == []
    assert store.delete(s.session_id, "A") is False


def test_store_list_order_and_limit(store_pair) -> None:
    store, clock = store_pair
    ids = []
    for _ in range(3):
        s = store.create("A")
        clock.advance(1)
        store.append_turn(s, _turn(1, at=clock.now))
        ids.append(s.session_id)
    assert [x.session_id for x in store.list_sessions("A", 20)] == ids[::-1]
    assert len(store.list_sessions("A", 2)) == 2


# --------------------------------------------------- postgres-store specifics
def test_postgres_store_persists_across_reinstantiation_and_cascades() -> None:
    factory, _ = _sqlite_factory()
    first = PostgresSessionStore(factory, idle_seconds=100)
    s = first.create("A", regulation="R23", program="CAIE")
    first.append_turn(s, _turn(1, at=datetime.now(timezone.utc)))
    second = PostgresSessionStore(factory, idle_seconds=100)  # "restart"
    assert second.get_detail(s.session_id, "A").turns[0].assistant_answer == "answer 1"
    with factory() as db:
        row = db.get(ChatSessionRow, s.session_id)
        assert (row.regulation, row.program) == ("R23", "CAIE")
    assert second.delete(s.session_id, "A")
    with factory() as db:
        assert db.execute(select(func.count()).select_from(ChatTurnRow)).scalar_one() == 0


def test_postgres_store_duplicate_turn_index_is_rejected() -> None:
    factory, _ = _sqlite_factory()
    store = PostgresSessionStore(factory, idle_seconds=100)
    s = store.create("A")
    store.append_turn(s, _turn(1))
    with pytest.raises(Exception):
        store.append_turn(s, _turn(1))


def test_postgres_store_unreachable_db_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = sessionmaker(bind=create_engine("postgresql+psycopg://u:p@127.0.0.1:1/none",
                                             connect_args={"connect_timeout": 1}))
    store = PostgresSessionStore(broken, idle_seconds=100)
    with pytest.raises(ChatStorageUnavailableError):
        store.create("A")
    # settings-level wiring never degrades to memory
    import app.db.session as db_session
    monkeypatch.setattr(db_session, "get_session_factory", lambda: broken)
    service = ChatService.from_settings(
        Settings(_env_file=None, chat_session_store_backend="postgres")
    )
    assert isinstance(service.store, PostgresSessionStore)
    with pytest.raises(ChatStorageUnavailableError):
        service.list_sessions("A", 5)
    assert ChatStorageUnavailableError.status_code == 503


def test_default_backend_is_memory() -> None:
    assert Settings(_env_file=None).chat_session_store_backend == "memory"
    service = ChatService.from_settings(Settings(_env_file=None))
    assert isinstance(service.store, InMemorySessionStore)


# --------------------------------------------------------------- HTTP layer
def _services(kind: str):
    if kind == "memory":
        return None
    factory, _ = _sqlite_factory()
    return PostgresSessionStore(factory, idle_seconds=1800)


@pytest.fixture(params=["memory", "postgres_repo"])
def harness(request, monkeypatch: pytest.MonkeyPatch) -> Harness:
    h = Harness(monkeypatch)
    store = _services(request.param)
    if store is not None:
        h.service = ChatService(
            store,
            max_turns_per_session=h.settings.chat_max_turns_per_session,
            history_max_turns=h.settings.chat_history_max_turns,
            history_max_chars=h.settings.chat_history_max_chars,
        )
    return h


def _say(h: Harness, text: str, session_id: str | None = None) -> dict[str, Any]:
    h.queue([_tool_call(), _done()])
    body: dict[str, Any] = {"message": text}
    if session_id:
        body["session_id"] = session_id
    r = h.post(body)
    assert r.status_code == 200, r.text
    return r.json()


def _tool_call():
    from app.llm.contracts import GenerationResponse
    from tests.orchestration.test_multi_turn import eligibility_call
    return GenerationResponse(tool_calls=[eligibility_call("CSE221")])


def _done():
    from app.llm.contracts import GenerationResponse
    return GenerationResponse(content="Done.")


def test_history_endpoints_roundtrip(harness: Harness) -> None:
    first = _say(harness, "Can I take CSE221?")
    sid = first["session_id"]
    _say(harness, "and again?", sid)
    r = harness.client.get(f"/api/v1/chat/sessions/{sid}")
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Can I take CSE221?"
    assert [t["turn_index"] for t in body["turns"]] == [1, 2]
    turn = body["turns"][0]
    assert {"user_message", "assistant_answer", "created_at", "requires_human_review",
            "authoritative", "response_mode", "composition_status", "tools_used",
            "citations", "provenance_attached"} <= set(turn)
    assert turn["tools_used"] == ["check_course_eligibility"]
    assert turn["authoritative"] is False and turn["response_mode"] == "template"
    listing = harness.client.get("/api/v1/chat/sessions").json()["sessions"]
    assert listing[0]["session_id"] == sid and listing[0]["turn_count"] == 2
    assert listing[0]["last_message_preview"] == "and again?"
    assert set(listing[0]) == {"session_id", "title", "turn_count", "created_at",
                               "updated_at", "last_message_preview"}
    assert harness.client.delete(f"/api/v1/chat/sessions/{sid}").status_code == 204
    assert harness.client.get(f"/api/v1/chat/sessions/{sid}").status_code == 404
    assert harness.client.delete(f"/api/v1/chat/sessions/{sid}").status_code == 404


def test_limit_validation(harness: Harness) -> None:
    assert harness.client.get("/api/v1/chat/sessions?limit=0").status_code == 422
    assert harness.client.get("/api/v1/chat/sessions?limit=101").status_code == 422
    assert harness.client.get("/api/v1/chat/sessions?limit=100").status_code == 200


def test_http_cross_student_isolation(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.orchestration.test_multi_turn import OTHER_STUDENT
    sid = _say(harness, "Can I take CSE221?")["session_id"]
    other = Settings(_env_file=None, app_env="test", dev_student_id=OTHER_STUDENT)
    monkeypatch.setattr(api_deps, "get_settings", lambda: other)
    assert harness.client.get(f"/api/v1/chat/sessions/{sid}").status_code == 404
    assert harness.client.delete(f"/api/v1/chat/sessions/{sid}").status_code == 404
    assert harness.client.get("/api/v1/chat/sessions").json()["sessions"] == []
    missing = harness.client.get("/api/v1/chat/sessions/00000000-0000-4000-8000-000000000000")
    assert missing.json() == harness.client.get(f"/api/v1/chat/sessions/{sid}").json()
    monkeypatch.setattr(api_deps, "get_settings", lambda: harness.settings)
    assert harness.client.get(f"/api/v1/chat/sessions/{sid}").status_code == 200


def test_full_ui_history_vs_bounded_llm_history(harness: Harness) -> None:
    sid = None
    for i in range(7):
        sid = _say(harness, f"question number {i} " + "y" * 900, sid)["session_id"]
    detail = harness.client.get(f"/api/v1/chat/sessions/{sid}").json()
    assert len(detail["turns"]) == 7
    session = harness.service.store.get(sid, harness.settings.dev_student_id)
    from app.services.chat_service import build_history
    history = build_history(
        session.turns,
        max_turns=harness.settings.chat_history_max_turns,
        max_chars=harness.settings.chat_history_max_chars,
    )
    assert len(session.turns) == 7
    assert len(history) <= 4
    assert sum(len(h.user_message) + len(h.assistant_note) for h in history) <= 3000
    assert all("answer" not in h.assistant_note.lower().split("not an answer")[0] for h in history)


# ------------------------------------------------------------ student summary
def _students_file(tmp_path: Path) -> Path:
    base = json.loads((ROOT / "data/students/students.json").read_text(encoding="utf-8"))["students"][0]
    r18 = json.loads(json.dumps(base).replace("R23:", "R18:"))
    r18["student_id"] = "R18-STUDENT"
    r18["regulation"] = 2018
    r18["course_attempts"] = [dict(a, student_id="R18-STUDENT") for a in r18["course_attempts"]]
    r18["academic_snapshot"]["student_id"] = "R18-STUDENT"
    r18["academic_snapshot"]["regulation"] = 2018
    path = tmp_path / "students.json"
    path.write_text(json.dumps({"students": [base, r18]}), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("student_id", "regulation"), [("DEV-STUDENT-001", "R23"), ("R18-STUDENT", "R18")]
)
def test_student_summary(tmp_path, monkeypatch, student_id, regulation) -> None:
    settings = Settings(
        _env_file=None, app_env="test", dev_student_id=student_id,
        academic_data_path=ROOT / "data/academic",
        student_data_path=_students_file(tmp_path),
    )
    monkeypatch.setattr(api_deps, "get_settings", lambda: settings)
    app = create_app()
    app.dependency_overrides[api_deps.get_advisor_static_dependencies] = (
        lambda: build_advisor_static_dependencies(settings)
    )
    app.dependency_overrides[api_deps.get_llm_provider] = lambda: pytest.fail("LLM must not be used")
    app.dependency_overrides[api_deps.get_chat_orchestration] = lambda: pytest.fail("no orchestration")
    r = TestClient(app).get("/api/v1/student/summary")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["student_id"] == student_id and body["regulation"] == regulation
    assert body["program"] == "CAIE"
    assert body["passed_courses_count"] == len(body["passed_courses"]) == 2
    assert body["passed_courses"] == ["CSE121", "CSE141"]
    assert set(body["credits"]) == {"completed", "required", "remaining"}
    assert body["credits"]["completed"] == 6
    if regulation == "R23":
        assert body["credits"]["required"] is not None
        assert body["credits"]["remaining"] == body["credits"]["required"] - 6
    else:  # R18 program credits are not modeled: reported as null, never guessed
        assert body["credits"]["required"] is None and body["credits"]["remaining"] is None
    assert body["authoritative"] is False and body["requires_human_review"] is True
    assert "not an official" in body["notice"]
    assert body["degree_audit"]["total_requirements_count"] is not None
    assert body["degree_audit"]["status"]
    assert body["degree_audit"]["requirement_set_status"]


def test_student_summary_unknown_student_404(tmp_path, monkeypatch) -> None:
    settings = Settings(
        _env_file=None, app_env="test", dev_student_id="NOBODY",
        academic_data_path=ROOT / "data/academic",
        student_data_path=_students_file(tmp_path),
    )
    monkeypatch.setattr(api_deps, "get_settings", lambda: settings)
    app = create_app()
    app.dependency_overrides[api_deps.get_advisor_static_dependencies] = (
        lambda: build_advisor_static_dependencies(settings)
    )
    r = TestClient(app).get("/api/v1/student/summary")
    assert r.status_code == 404 and r.json()["error"]["code"] == "STUDENT_NOT_FOUND"


# ----------------------------------------------------------------------- CORS
def test_cors_preflight_from_vite_origin() -> None:
    client = TestClient(create_app())
    r = client.options(
        "/api/v1/chat/sessions",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    denied = client.options(
        "/api/v1/chat/sessions",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers


def test_cors_default_origins_and_comma_env() -> None:
    assert Settings(_env_file=None).cors_origin_list == [
        "http://localhost:3000", "http://localhost:5173",
        "http://127.0.0.1:3000", "http://127.0.0.1:5173",
    ]
    assert Settings(_env_file=None, cors_allowed_origins="http://a.test, http://b.test").cors_origin_list == [
        "http://a.test", "http://b.test"
    ]


# ------------------------------------------------------------------- alembic
def test_alembic_single_head_and_chain() -> None:
    import re

    versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    links: dict[str, str | None] = {}
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        rev = re.search(r'^revision[^=]*=\s*"(\w+)"', text, re.M).group(1)
        down = re.search(r'^down_revision[^=]*=\s*(None|"(\w+)")', text, re.M)
        links[rev] = down.group(2)
    heads = set(links) - {d for d in links.values() if d}
    assert heads == {"0007"}
    assert links == {"0001": None, "0002": "0001", "0003": "0002", "0004": "0003", "0005": "0004", "0006": "0005", "0007": "0006"}


def test_models_registered_in_metadata() -> None:
    import app.db.models  # noqa: F401
    assert {"chat_sessions", "chat_turns"} <= set(Base.metadata.tables)
    turns = Base.metadata.tables["chat_turns"]
    fk = next(iter(turns.c.session_id.foreign_keys))
    assert fk.ondelete == "CASCADE"
