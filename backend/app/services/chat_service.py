"""Chat sessions, bounded history, and one chat turn over the advisor orchestrator.

Trust model
-----------
* The student identity is supplied by the backend (``get_current_student_id``)
  and is bound to a session when the session is created.  A session can only
  be used by that same student; anything else looks exactly like an unknown
  session (404).
* History is used only so the LLM can resolve follow-ups ("and for CSE241?").
  Earlier user messages are passed as USER messages.  Earlier assistant turns
  are replaced by a backend-written note naming the tools that ran and their
  course codes.  Earlier verdicts, tool results and model prose are never
  stored or replayed, so nothing from history can become a trusted fact: the
  orchestrator builds facts, verdicts and grounding from the current turn only.
* Message text is never logged.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel

from app.core.exceptions import AppError
from app.llm.contracts import GenerationRequest, GenerationResponse
from app.llm.interface import LLMProvider
from app.orchestration.contracts import (
    AdvisorHistoryTurn,
    AdvisorRequest,
    AdvisorResponse,
    AdvisorToolExecution,
)
from app.orchestration.facts import AdvisorAcademicFacts
from app.orchestration.verdicts import (
    detect_response_language,
    render_advisor_response,
)

logger = logging.getLogger(__name__)

StructuredT = TypeVar("StructuredT", bound=BaseModel)

_KNOWN_TOOLS = frozenset(
    {
        "check_course_eligibility",
        "get_course_information",
        "degree_audit",
        "search_official_documents",
        "check_semester_basket",
    }
)
_MAX_NOTE_COURSE_CODES = 8
_COURSE_CODE_RE = re.compile(r"^[A-Z]{2,6}\d{3}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SAFE_FAILURE_NOTICE = "The advisor could not safely complete the request."


# --------------------------------------------------------------------- errors
class ChatSessionNotFoundError(AppError):
    """Unknown, expired, or another student's session (deliberately identical)."""

    status_code = 404
    code = "CHAT_SESSION_NOT_FOUND"
    message = "Chat session not found or expired. Start a new session."


class ChatSessionBusyError(AppError):
    status_code = 409
    code = "CHAT_SESSION_BUSY"
    message = "A message is already being processed for this session."


class ChatSessionTurnLimitError(AppError):
    status_code = 409
    code = "CHAT_SESSION_TURN_LIMIT"
    message = "This chat session reached its turn limit. Start a new session."


class ChatIdentityUnavailableError(AppError):
    status_code = 403
    code = "CHAT_IDENTITY_UNAVAILABLE"
    message = "Chat is unavailable: no backend-bound student identity is configured."


# -------------------------------------------------------------- history model
@dataclass(frozen=True, slots=True)
class ChatTurnRecord:
    """What a completed turn leaves behind: untrusted text + a backend note."""

    user_message: str
    assistant_note: str


def sanitize_user_text(text: str) -> str:
    """Strip control characters so history cannot smuggle terminal/control data."""

    return _CONTROL_CHARS_RE.sub(" ", text).strip()


def build_assistant_note(executions: Iterable[AdvisorToolExecution]) -> str:
    """Backend-written summary of an earlier turn: tool names and course codes only.

    Only executed calls to known tools are listed.  Course codes are included
    only when they are well-formed identifiers, so LLM-controlled argument
    text can never be replayed into history.
    """

    entries: list[str] = []
    has_course_code = False
    for execution in executions:
        if execution.status != "executed" or execution.tool_name not in _KNOWN_TOOLS:
            continue
        codes = _note_course_codes(execution)
        if codes:
            has_course_code = True
            entry = f"{execution.tool_name} for {', '.join(codes)}"
        else:
            entry = execution.tool_name
        if entry not in entries:
            entries.append(entry)
    if entries:
        # Say explicitly when no course was involved (e.g. only degree_audit),
        # so a later "that course" is not resolved by guessing or by re-running
        # an unrelated tool.
        no_course = (
            "" if has_course_code else " No specific course code was involved in that turn."
        )
        return (
            "[Backend note for an earlier turn, not an answer: the backend ran "
            + "; ".join(entries)
            + "."
            + no_course
            + " Earlier results are not reusable; call the tools again for any "
            "academic fact needed in this turn.]"
        )
    return (
        "[Backend note for an earlier turn, not an answer: no academic tool was "
        "run. Nothing from that turn is a trusted academic fact.]"
    )


def _note_course_codes(execution: AdvisorToolExecution) -> list[str]:
    """Well-formed course codes from the call arguments; results are never read."""

    if execution.tool_name == "check_semester_basket":
        raw_codes = execution.arguments.get("course_codes")
        raw_values = (
            raw_codes[:_MAX_NOTE_COURSE_CODES] if isinstance(raw_codes, list) else []
        )
    else:
        raw_values = [execution.arguments.get("course_code")]
    codes: list[str] = []
    for raw in raw_values:
        code = raw.strip().upper() if isinstance(raw, str) else ""
        if _COURSE_CODE_RE.fullmatch(code) and code not in codes:
            codes.append(code)
    return codes


def build_history(
    turns: Sequence[ChatTurnRecord],
    *,
    max_turns: int,
    max_chars: int,
) -> list[AdvisorHistoryTurn]:
    """Return the bounded history window: last ``max_turns``, <= ``max_chars``.

    The oldest turns are dropped first.  The character budget counts both the
    user text and the backend note of every kept turn.
    """

    if max_turns <= 0 or max_chars <= 0:
        return []
    selected = [
        ChatTurnRecord(sanitize_user_text(turn.user_message), turn.assistant_note)
        for turn in list(turns)[-max_turns:]
    ]
    selected = [turn for turn in selected if turn.user_message]
    total = sum(len(turn.user_message) + len(turn.assistant_note) for turn in selected)
    while selected and total > max_chars:
        dropped = selected.pop(0)
        total -= len(dropped.user_message) + len(dropped.assistant_note)
    return [
        AdvisorHistoryTurn(
            user_message=turn.user_message,
            assistant_note=turn.assistant_note,
        )
        for turn in selected
    ]


# ------------------------------------------------------------- session store
@dataclass(slots=True)
class ChatSession:
    session_id: str
    student_id: str
    created_at: float
    last_seen: float
    turns: list[ChatTurnRecord] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class SessionStore(Protocol):
    """Swappable session storage (in-memory now, PostgreSQL later)."""

    def create(self, student_id: str) -> ChatSession: ...

    def get(self, session_id: str, student_id: str) -> ChatSession | None: ...


class InMemorySessionStore:
    """Process-local sessions with idle expiry (swept on access) and LRU eviction."""

    def __init__(
        self,
        *,
        idle_seconds: float,
        max_sessions: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if idle_seconds <= 0 or max_sessions <= 0:
            raise ValueError("idle_seconds and max_sessions must be positive")
        self._idle_seconds = idle_seconds
        self._max_sessions = max_sessions
        self._clock = clock
        self._sessions: OrderedDict[str, ChatSession] = OrderedDict()
        self._guard = threading.Lock()

    def __len__(self) -> int:
        with self._guard:
            return len(self._sessions)

    def create(self, student_id: str) -> ChatSession:
        with self._guard:
            now = self._clock()
            self._sweep(now)
            session = ChatSession(
                session_id=str(uuid.uuid4()),
                student_id=student_id,
                created_at=now,
                last_seen=now,
            )
            self._sessions[session.session_id] = session
            while len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)  # least recently used
            return session

    def get(self, session_id: str, student_id: str) -> ChatSession | None:
        with self._guard:
            now = self._clock()
            self._sweep(now)
            session = self._sessions.get(session_id)
            if session is None or session.student_id != student_id:
                return None
            session.last_seen = now
            self._sessions.move_to_end(session_id)
            return session

    def _sweep(self, now: float) -> None:
        expired = [
            session_id
            for session_id, session in self._sessions.items()
            if now - session.last_seen >= self._idle_seconds
            and not session.lock.locked()
        ]
        for session_id in expired:
            del self._sessions[session_id]


# ---------------------------------------------------------- usage recording
@dataclass(slots=True)
class TurnUsage:
    generations: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0


class UsageRecordingProvider:
    """LLM provider wrapper that totals provider-reported token usage per turn."""

    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner
        self.usage = TurnUsage()

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self.usage.generations += 1
        response = self._inner.generate(request)
        if response.usage is not None:
            self.usage.prompt_tokens += response.usage.prompt_tokens or 0
            self.usage.output_tokens += response.usage.output_tokens or 0
        return response

    def generate_structured(
        self,
        request: GenerationRequest,
        response_model: type[StructuredT],
    ) -> StructuredT:
        self.usage.generations += 1
        return self._inner.generate_structured(request, response_model)


class TurnResponder(Protocol):
    def respond(self, request: AdvisorRequest) -> AdvisorResponse: ...


@dataclass(frozen=True, slots=True)
class ChatOrchestration:
    """Per-request orchestrator plus the usage totals of its provider."""

    orchestrator: TurnResponder
    usage: TurnUsage = field(default_factory=TurnUsage)


# ------------------------------------------------------------------- service
@dataclass(frozen=True, slots=True)
class ChatTurnResult:
    session_id: str
    turn_index: int
    turn_status: Literal["completed", "failed"]
    language: str
    response: AdvisorResponse


class ChatService:
    """Run one chat turn: session lookup, bounded history, orchestrator call."""

    def __init__(
        self,
        store: SessionStore,
        *,
        max_turns_per_session: int,
        history_max_turns: int,
        history_max_chars: int,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._store = store
        self._max_turns_per_session = max_turns_per_session
        self._history_max_turns = history_max_turns
        self._history_max_chars = history_max_chars
        self._clock = clock

    @classmethod
    def from_settings(cls, settings: Any) -> "ChatService":
        return cls(
            InMemorySessionStore(
                idle_seconds=settings.chat_session_idle_seconds,
                max_sessions=settings.chat_max_sessions,
            ),
            max_turns_per_session=settings.chat_max_turns_per_session,
            history_max_turns=settings.chat_history_max_turns,
            history_max_chars=settings.chat_history_max_chars,
        )

    @property
    def store(self) -> SessionStore:
        return self._store

    def respond(
        self,
        *,
        student_id: str,
        session_id: str | None,
        message: str,
        orchestration: ChatOrchestration,
    ) -> ChatTurnResult:
        if session_id is None:
            session = self._store.create(student_id)
        else:
            session = self._store.get(session_id, student_id)
            if session is None:
                raise ChatSessionNotFoundError()
        if not session.lock.acquire(blocking=False):
            raise ChatSessionBusyError()
        try:
            if len(session.turns) >= self._max_turns_per_session:
                raise ChatSessionTurnLimitError()
            turn_index = len(session.turns) + 1
            history = build_history(
                session.turns,
                max_turns=self._history_max_turns,
                max_chars=self._history_max_chars,
            )
            started = self._clock()
            try:
                response = orchestration.orchestrator.respond(
                    AdvisorRequest(
                        user_message=message,
                        student_id=session.student_id,
                        history=history,
                    )
                )
            except Exception as exc:  # noqa: BLE001 - never leak internals
                logger.error(
                    "chat turn failed",
                    extra={
                        "chat_session_id": session.session_id,
                        "turn_index": turn_index,
                        "error_type": type(exc).__name__,
                    },
                )
                response = _safe_failure_response(message)
            failed = response.provider_failure
            if not failed:
                # Only completed turns enter history; failed turns are dropped.
                session.turns.append(
                    ChatTurnRecord(
                        user_message=sanitize_user_text(message),
                        assistant_note=build_assistant_note(response.tool_executions),
                    )
                )
            logger.info(
                "chat turn",
                extra={
                    "chat_session_id": session.session_id,
                    "turn_index": turn_index,
                    "turn_status": "failed" if failed else "completed",
                    "history_turns": len(history),
                    "latency_ms": round((self._clock() - started) * 1000, 1),
                    "provider_generations": orchestration.usage.generations,
                    "prompt_tokens": orchestration.usage.prompt_tokens,
                    "output_tokens": orchestration.usage.output_tokens,
                },
            )
            return ChatTurnResult(
                session_id=session.session_id,
                turn_index=turn_index,
                turn_status="failed" if failed else "completed",
                language=detect_response_language(message).value,
                response=response,
            )
        finally:
            session.lock.release()


def _safe_failure_response(message: str) -> AdvisorResponse:
    """A localized, deterministic failure answer with no internal details."""

    rendered = render_advisor_response(
        AdvisorAcademicFacts(),
        question=message,
        notice=_SAFE_FAILURE_NOTICE,
    )
    return AdvisorResponse(text=rendered.text, provider_failure=True)


__all__ = [
    "ChatIdentityUnavailableError",
    "ChatOrchestration",
    "ChatService",
    "ChatSession",
    "ChatSessionBusyError",
    "ChatSessionNotFoundError",
    "ChatSessionTurnLimitError",
    "ChatTurnRecord",
    "ChatTurnResult",
    "InMemorySessionStore",
    "SessionStore",
    "TurnUsage",
    "UsageRecordingProvider",
    "build_assistant_note",
    "build_history",
    "sanitize_user_text",
]
