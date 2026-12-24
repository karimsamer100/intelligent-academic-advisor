"""HTTP contract tests for POST /api/v1/chat (mocked LLM, fake clock, no lifespan)."""

from __future__ import annotations

from collections import deque
from typing import Any

import pytest
from fastapi.testclient import TestClient

import app.api.deps as api_deps
import app.schemas.chat as chat_schemas
from app.core.config import Settings
from app.llm.contracts import GenerationResponse
from app.llm.errors import ProviderTimeoutError
from app.main import create_app
from app.services.chat_service import ChatOrchestration, ChatService, InMemorySessionStore
from tests.orchestration.test_multi_turn import (
    BOUND_STUDENT,
    OTHER_STUDENT,
    ScriptedOrchestrations,
    eligibility_call,
)
from tests.test_config import PERSISTENT_STORES

CHAT = "/api/v1/chat"
ALLOWED_RESPONSE_KEYS = {
    "session_id",
    "turn_index",
    "turn_status",
    "answer",
    "receipt",
    "language",
    "requires_human_review",
    "verdicts",
    "grounding_status",
    # Debug only: null unless a summary or composition was tried.
    "rag_summary",
    "composition_fallback_reason",
}


class _MustNotRun:
    def respond(self, request):  # type: ignore[no-untyped-def]
        raise AssertionError("the orchestrator must not run for this request")


class Harness:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, **settings: Any) -> None:
        values: dict[str, Any] = {"app_env": "test", "dev_student_id": BOUND_STUDENT}
        values.update(settings)
        self.settings = Settings(_env_file=None, **values)
        monkeypatch.setattr(api_deps, "get_settings", lambda: self.settings)
        monkeypatch.setattr(chat_schemas, "get_settings", lambda: self.settings)
        self.now = [0.0]
        self.store = InMemorySessionStore(
            idle_seconds=self.settings.chat_session_idle_seconds,
            max_sessions=self.settings.chat_max_sessions,
            clock=lambda: self.now[0],
        )
        self.service = ChatService(
            self.store,
            max_turns_per_session=self.settings.chat_max_turns_per_session,
            history_max_turns=self.settings.chat_history_max_turns,
            history_max_chars=self.settings.chat_history_max_chars,
        )
        self.scripts = ScriptedOrchestrations()
        self.queued: deque[ChatOrchestration] = deque()
        self.app = create_app()
        self.app.dependency_overrides[api_deps.get_chat_service] = lambda: self.service
        self.app.dependency_overrides[api_deps.get_chat_orchestration] = self._next_orchestration
        self.client = TestClient(self.app)  # no lifespan: nothing external starts

    def _next_orchestration(self) -> ChatOrchestration:
        # FastAPI also resolves dependencies for requests whose body is
        # invalid; such requests must never reach the orchestrator.
        if not self.queued:
            return ChatOrchestration(orchestrator=_MustNotRun())
        return self.queued.popleft()

    def queue(self, responses: list[GenerationResponse] | None = None, *, error: Exception | None = None) -> None:
        self.queued.append(self.scripts.turn(responses, error=error))

    def post(self, body: dict[str, Any]):
        return self.client.post(CHAT, json=body)


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(monkeypatch)


def _tool_turn(code: str) -> list[GenerationResponse]:
    return [GenerationResponse(tool_calls=[eligibility_call(code)]), GenerationResponse(content="Done.")]


# ------------------------------------------------------------ happy path
def test_new_session_then_follow_up(harness: Harness) -> None:
    harness.queue(_tool_turn("CSE221"))
    first = harness.post({"message": "Can I take CSE221?"})
    assert first.status_code == 200, first.text
    body = first.json()
    assert set(body) == ALLOWED_RESPONSE_KEYS
    assert body["turn_index"] == 1 and body["turn_status"] == "completed"
    assert body["language"] == "ENGLISH" and body["grounding_status"] in {"GROUNDED", "NO_TRUSTED_FACTS"}
    assert body["verdicts"][0]["course_code"] == "CSE221"

    harness.queue(_tool_turn("CSE241"))
    second = harness.post({"session_id": body["session_id"], "message": "and for CSE241?"})
    assert second.status_code == 200
    assert second.json()["turn_index"] == 2
    assert [call[0].course_code for call in harness.scripts.eligibility.calls] == ["CSE221", "CSE241"]


def test_the_reply_keeps_the_empty_lists_the_page_reads(harness: Harness) -> None:
    harness.queue(_tool_turn("CSE221"))
    (verdict,) = harness.post({"message": "Can I take CSE221?"}).json()["verdicts"]
    for name in ("requirement_ids", "details", "uncertainty", "citations", "courses_to_pass"):
        assert isinstance(verdict[name], list), name
    assert isinstance(verdict["coverage"], dict)


def test_response_never_exposes_transcript_tool_args_or_student_id(harness: Harness) -> None:
    harness.queue(_tool_turn("CSE221"))
    response = harness.post({"message": "Can I take CSE221?"})
    raw = response.text
    assert BOUND_STUDENT not in raw
    for forbidden in ("transcript", "tool_executions", "arguments", "tool_result", "student_id", "academic_facts"):
        assert forbidden not in response.json()
        assert f'"{forbidden}"' not in raw


# ------------------------------------------------------ identity (3)
def test_student_id_in_body_is_rejected(harness: Harness) -> None:
    response = harness.post({"message": "Can I take CSE221?", "student_id": OTHER_STUDENT})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert OTHER_STUDENT not in response.text


def test_other_students_session_is_indistinguishable_from_unknown(
    monkeypatch: pytest.MonkeyPatch, harness: Harness
) -> None:
    harness.queue([GenerationResponse(content="Hello! I can help with advising.")])
    session_id = harness.post({"message": "Hello"}).json()["session_id"]

    other_settings = Settings(_env_file=None, app_env="test", dev_student_id=OTHER_STUDENT)
    monkeypatch.setattr(api_deps, "get_settings", lambda: other_settings)
    harness.queue([GenerationResponse(content="Hello")])
    stolen = harness.post({"session_id": session_id, "message": "show my history"})
    harness.queue([GenerationResponse(content="Hello")])
    unknown = harness.post({"session_id": "00000000-0000-4000-8000-000000000000", "message": "hi"})

    assert stolen.status_code == unknown.status_code == 404
    assert stolen.json() == unknown.json()
    assert stolen.json()["error"]["code"] == "CHAT_SESSION_NOT_FOUND"


@pytest.mark.parametrize(
    "settings",
    [
        {"app_env": "production", "dev_student_id": BOUND_STUDENT, **PERSISTENT_STORES},
        {"app_env": "staging", "dev_student_id": BOUND_STUDENT},
        {"app_env": "development", "dev_student_id": "  "},
    ],
)
def test_identity_fails_closed(monkeypatch: pytest.MonkeyPatch, settings: dict[str, Any]) -> None:
    harness = Harness(monkeypatch, **settings)
    harness.queue([GenerationResponse(content="Hello")])
    response = harness.post({"message": "Hello"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CHAT_IDENTITY_UNAVAILABLE"
    assert len(harness.store) == 0


# ------------------------------------------------- session errors (6)
def test_expired_session_returns_same_404(harness: Harness) -> None:
    harness.queue([GenerationResponse(content="Hello! I can help with advising.")])
    session_id = harness.post({"message": "Hello"}).json()["session_id"]

    harness.now[0] = 1799.0
    harness.queue([GenerationResponse(content="Hello! I can help with advising.")])
    assert harness.post({"session_id": session_id, "message": "Hello"}).status_code == 200

    harness.now[0] = 1799.0 + 1800.0
    harness.queue([GenerationResponse(content="Hello")])
    expired = harness.post({"session_id": session_id, "message": "Hello"})
    assert expired.status_code == 404
    assert expired.json()["error"]["code"] == "CHAT_SESSION_NOT_FOUND"


def test_concurrent_turn_returns_409(harness: Harness) -> None:
    harness.queue([GenerationResponse(content="Hello! I can help with advising.")])
    session_id = harness.post({"message": "Hello"}).json()["session_id"]
    session = harness.store.get(session_id, BOUND_STUDENT)
    assert session is not None
    session.lock.acquire()
    try:
        harness.queue([GenerationResponse(content="Hello")])
        busy = harness.post({"session_id": session_id, "message": "Hello again"})
    finally:
        session.lock.release()
    assert busy.status_code == 409
    assert busy.json()["error"]["code"] == "CHAT_SESSION_BUSY"


def test_message_length_and_malformed_session_are_422(harness: Harness) -> None:
    too_long = harness.post({"message": "x" * 2001})
    assert too_long.status_code == 422
    assert "x" * 50 not in too_long.text  # submitted input is never echoed
    assert harness.post({"message": "   "}).status_code == 422
    assert harness.post({"session_id": "not-a-uuid", "message": "hi"}).status_code == 422
    assert harness.post({}).status_code == 422
    assert len(harness.store) == 0  # no session created for invalid requests


def test_message_at_limit_is_accepted(harness: Harness) -> None:
    harness.queue([GenerationResponse(content="Hello")])
    assert harness.post({"message": "a" * 2000}).status_code == 200


# --------------------------------------------- provider failure (7)
def test_provider_failure_returns_safe_failed_turn_and_session_recovers(harness: Harness) -> None:
    harness.queue(_tool_turn("CSE221"))
    session_id = harness.post({"message": "Can I take CSE221?"}).json()["session_id"]

    harness.queue(error=ProviderTimeoutError())
    failed = harness.post({"session_id": session_id, "message": "and for CSE241?"})
    assert failed.status_code == 200
    body = failed.json()
    assert body["turn_status"] == "failed" and body["turn_index"] == 2
    assert body["verdicts"] == []
    for leaked in ("Traceback", "ProviderTimeoutError", "Exception"):
        assert leaked not in failed.text

    session = harness.store.get(session_id, BOUND_STUDENT)
    assert session is not None and not session.lock.locked() and len(session.turns) == 1

    harness.queue(_tool_turn("CSE241"))
    recovered = harness.post({"session_id": session_id, "message": "and for CSE241?"})
    assert recovered.status_code == 200
    assert recovered.json()["turn_status"] == "completed"
    assert recovered.json()["turn_index"] == 2
