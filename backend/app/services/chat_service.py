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
from datetime import datetime, timezone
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


class ChatRequestReusedError(AppError):
    """A request id names one send; another question needs another id."""

    status_code = 409
    code = "REQUEST_ID_REUSED"
    message = "This request id was already used for another message."


class ChatSessionTurnLimitError(AppError):
    status_code = 409
    code = "CHAT_SESSION_TURN_LIMIT"
    message = "This chat session reached its turn limit. Start a new session."


class ChatStorageUnavailableError(AppError):
    """The configured persistent session store could not be reached (fail closed)."""

    status_code = 503
    code = "CHAT_STORAGE_UNAVAILABLE"
    message = "Chat history storage is currently unavailable. Please try again later."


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


_TITLE_MAX_CHARS = 60
_PREVIEW_MAX_CHARS = 80


def make_title(message: str) -> str:
    """Session title from the first user message (collapsed, <= 60 chars)."""

    text = " ".join(sanitize_user_text(message).split())
    if len(text) <= _TITLE_MAX_CHARS:
        return text
    return text[: _TITLE_MAX_CHARS - 1].rstrip() + "\u2026"


def make_preview(message: str) -> str:
    text = " ".join(sanitize_user_text(message).split())
    if len(text) <= _PREVIEW_MAX_CHARS:
        return text
    return text[: _PREVIEW_MAX_CHARS - 1].rstrip() + "\u2026"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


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
@dataclass(frozen=True, slots=True)
class StoredTurn:
    """One completed turn as shown to the UI (never replayed into the LLM)."""

    turn_index: int
    user_message: str
    assistant_answer: str
    created_at: datetime
    tool_notes: dict[str, Any]
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SessionSummary:
    session_id: str
    title: str
    turn_count: int
    created_at: datetime
    updated_at: datetime
    last_message_preview: str


@dataclass(frozen=True, slots=True)
class SessionDetail:
    session_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    turns: tuple[StoredTurn, ...]


@dataclass(slots=True)
class ChatSession:
    session_id: str
    student_id: str
    created_at: float
    last_seen: float
    # LLM-history view only: user text + backend note (bounded by build_history).
    turns: list[ChatTurnRecord] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    # Memory store only: the full UI history and wall-clock timestamps.
    title: str | None = None
    stored_turns: list[StoredTurn] = field(default_factory=list, repr=False)
    created_dt: datetime | None = None
    updated_dt: datetime | None = None


class SessionStore(Protocol):
    """Swappable session storage (memory or PostgreSQL).

    Every method is scoped by the backend-bound ``student_id``; a missing,
    expired or foreign session is indistinguishable (``None`` / ``False``).
    """

    def create(
        self,
        student_id: str,
        *,
        regulation: str | None = None,
        program: str | None = None,
    ) -> ChatSession: ...

    def get(self, session_id: str, student_id: str) -> ChatSession | None: ...

    def append_turn(self, session: ChatSession, turn: StoredTurn) -> None: ...

    def list_sessions(self, student_id: str, limit: int) -> list[SessionSummary]: ...

    def get_detail(self, session_id: str, student_id: str) -> SessionDetail | None: ...

    def delete(self, session_id: str, student_id: str) -> bool: ...


class InMemorySessionStore:
    """Process-local sessions with idle expiry (swept on access) and LRU eviction."""

    def __init__(
        self,
        *,
        idle_seconds: float,
        max_sessions: int,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if idle_seconds <= 0 or max_sessions <= 0:
            raise ValueError("idle_seconds and max_sessions must be positive")
        self._idle_seconds = idle_seconds
        self._max_sessions = max_sessions
        self._clock = clock
        self._wall_clock = wall_clock
        self._sessions: OrderedDict[str, ChatSession] = OrderedDict()
        self._guard = threading.Lock()

    def __len__(self) -> int:
        with self._guard:
            return len(self._sessions)

    def create(
        self,
        student_id: str,
        *,
        regulation: str | None = None,
        program: str | None = None,
    ) -> ChatSession:
        del regulation, program  # persisted only by the PostgreSQL store
        with self._guard:
            now = self._clock()
            self._sweep(now)
            wall = self._wall_clock()
            session = ChatSession(
                session_id=str(uuid.uuid4()),
                student_id=student_id,
                created_at=now,
                last_seen=now,
                created_dt=wall,
                updated_dt=wall,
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

    def append_turn(self, session: ChatSession, turn: StoredTurn) -> None:
        with self._guard:
            session.turns.append(
                ChatTurnRecord(
                    user_message=sanitize_user_text(turn.user_message),
                    assistant_note=str(turn.tool_notes.get("assistant_note", "")),
                )
            )
            session.stored_turns.append(turn)
            if session.title is None:
                session.title = make_title(turn.user_message)
            session.updated_dt = turn.created_at

    def list_sessions(self, student_id: str, limit: int) -> list[SessionSummary]:
        with self._guard:
            self._sweep(self._clock())
            owned = [
                s
                for s in self._sessions.values()
                if s.student_id == student_id and s.stored_turns
            ]
            owned.sort(key=lambda s: s.updated_dt, reverse=True)  # type: ignore[arg-type,return-value]
            return [
                SessionSummary(
                    session_id=s.session_id,
                    title=s.title or "",
                    turn_count=len(s.stored_turns),
                    created_at=s.created_dt,  # type: ignore[arg-type]
                    updated_at=s.updated_dt,  # type: ignore[arg-type]
                    last_message_preview=make_preview(s.stored_turns[-1].user_message),
                )
                for s in owned[:limit]
            ]

    def get_detail(self, session_id: str, student_id: str) -> SessionDetail | None:
        with self._guard:
            now = self._clock()
            self._sweep(now)
            session = self._sessions.get(session_id)
            if session is None or session.student_id != student_id:
                return None
            session.last_seen = now
            return SessionDetail(
                session_id=session.session_id,
                title=session.title or "",
                created_at=session.created_dt,  # type: ignore[arg-type]
                updated_at=session.updated_dt,  # type: ignore[arg-type]
                turns=tuple(session.stored_turns),
            )

    def delete(self, session_id: str, student_id: str) -> bool:
        with self._guard:
            self._sweep(self._clock())
            session = self._sessions.get(session_id)
            if session is None or session.student_id != student_id:
                return False
            del self._sessions[session_id]
            return True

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
    # What this answer is based on: {"record_date", "data_version"}.
    receipt: dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------- service
@dataclass(frozen=True, slots=True)
class ChatTurnResult:
    session_id: str
    turn_index: int
    turn_status: Literal["completed", "failed"]
    language: str
    response: AdvisorResponse
    receipt: dict[str, Any] | None = None


# A repeated send is only useful for a few minutes after the first one.
_REQUEST_MEMORY = 500


class _RequestLog:
    """Answers by (student, client request id), so one send is answered once.

    In-process like the sign-in limiter: the deployment runs one API worker.
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        # What was sent under an id: (conversation or None, message).
        self._running: dict[tuple[str, str], tuple[str | None, str]] = {}
        self._done: OrderedDict[
            tuple[str, str], tuple[tuple[str | None, str], ChatTurnResult]
        ] = OrderedDict()

    def begin(
        self, key: tuple[str, str], sent: tuple[str | None, str]
    ) -> ChatTurnResult | None:
        """The earlier answer, or None when this call must produce it."""

        with self._guard:
            if key in self._running:
                if self._running[key] != sent:
                    raise ChatRequestReusedError()
                raise ChatSessionBusyError()
            found = self._done.get(key)
            if found is None:
                self._running[key] = sent
                return None
            if found[0] != sent:
                raise ChatRequestReusedError()
            return found[1]

    def end(self, key: tuple[str, str], result: ChatTurnResult | None) -> None:
        with self._guard:
            sent = self._running.pop(key, None)
            # A failed turn is not kept: sending it again must try again.
            if sent is not None and result is not None and result.turn_status == "completed":
                self._done[key] = (sent, result)
                while len(self._done) > _REQUEST_MEMORY:
                    self._done.popitem(last=False)

    def forget_session(self, session_id: str) -> None:
        with self._guard:
            for key in [k for k, (_, v) in self._done.items() if v.session_id == session_id]:
                del self._done[key]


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
        profile_resolver: Callable[[str], tuple[str | None, str | None]] | None = None,
        wall_clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._max_turns_per_session = max_turns_per_session
        self._history_max_turns = history_max_turns
        self._history_max_chars = history_max_chars
        self._clock = clock
        self._profile_resolver = profile_resolver
        self._wall_clock = wall_clock
        self._requests = _RequestLog()

    @classmethod
    def from_settings(
        cls, settings: Any, *, student_repository: Any = None
    ) -> "ChatService":
        store: SessionStore
        if getattr(settings, "chat_session_store_backend", "memory") == "postgres":
            # Explicitly configured: never fall back to memory.  Connectivity
            # problems surface per operation as ChatStorageUnavailableError.
            from app.db.session import get_session_factory
            from app.repositories.chat_session_store import PostgresSessionStore

            # Persistent history: kept for the retention period after the last
            # message, not deleted after a short idle time.
            store = PostgresSessionStore(
                get_session_factory(),
                idle_seconds=settings.chat_history_retention_days * 86_400,
            )
        else:
            store = InMemorySessionStore(
                idle_seconds=settings.chat_session_idle_seconds,
                max_sessions=settings.chat_max_sessions,
            )
        return cls(
            store,
            max_turns_per_session=settings.chat_max_turns_per_session,
            history_max_turns=settings.chat_history_max_turns,
            history_max_chars=settings.chat_history_max_chars,
            profile_resolver=_profile_resolver(student_repository),
        )

    # ----------------------------------------------------- UI read/delete API
    def list_sessions(self, student_id: str, limit: int) -> list[SessionSummary]:
        return self._store.list_sessions(student_id, limit)

    def get_session(self, session_id: str, student_id: str) -> SessionDetail:
        detail = self._store.get_detail(session_id, student_id)
        if detail is None:
            raise ChatSessionNotFoundError()
        return detail

    def delete_session(self, session_id: str, student_id: str) -> None:
        if not self._store.delete(session_id, student_id):
            raise ChatSessionNotFoundError()
        self._requests.forget_session(session_id)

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
        request_id: str | None = None,
    ) -> ChatTurnResult:
        def run() -> ChatTurnResult:
            return self._answer(
                student_id=student_id,
                session_id=session_id,
                message=message,
                orchestration=orchestration,
            )

        if request_id is None:
            return run()
        key = (student_id, request_id)
        earlier = self._requests.begin(key, (session_id, message))
        if earlier is not None:
            return earlier
        result: ChatTurnResult | None = None
        try:
            result = run()
            return result
        finally:
            self._requests.end(key, result)

    def _answer(
        self,
        *,
        student_id: str,
        session_id: str | None,
        message: str,
        orchestration: ChatOrchestration,
    ) -> ChatTurnResult:
        if session_id is None:
            regulation, program = (
                self._profile_resolver(student_id)
                if self._profile_resolver is not None
                else (None, None)
            )
            session = self._store.create(
                student_id, regulation=regulation, program=program
            )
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
            language = detect_response_language(message).value
            failed = response.provider_failure
            receipt: dict[str, Any] | None = None
            if not failed:
                answered_at = self._wall_clock()
                if response.rendered_verdicts:
                    receipt = {
                        "answered_at": answered_at.isoformat(),
                        "record_date": None,
                        "data_version": None,
                        **orchestration.receipt,
                    }
                # Only completed turns enter history; failed turns are dropped.
                note = build_assistant_note(response.tool_executions)
                self._store.append_turn(
                    session,
                    StoredTurn(
                        turn_index=turn_index,
                        user_message=sanitize_user_text(message),
                        assistant_answer=response.text,
                        created_at=answered_at,
                        tool_notes={
                            "assistant_note": note,
                            "tools": _tool_note_entries(response.tool_executions),
                            # Server-side source for advisor review cases (never
                            # returned by the chat API).
                            "case_digest": build_case_digest(response, language),
                        },
                        metadata={
                            **build_turn_metadata(response),
                            "language": language,
                            "grounding_status": response.grounding.status,
                            # The result cards exactly as shown, so an old
                            # conversation still shows what was decided then.
                            "verdicts": [
                                v.model_dump(mode="json", exclude_none=True)
                                for v in response.rendered_verdicts
                            ],
                            "receipt": receipt,
                        },
                    ),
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
                language=language,
                response=response,
                receipt=receipt,
            )
        finally:
            session.lock.release()


def _profile_resolver(
    repository: Any,
) -> Callable[[str], tuple[str | None, str | None]] | None:
    if repository is None:
        return None

    def resolve(student_id: str) -> tuple[str | None, str | None]:
        try:
            state = repository.get_student_state(student_id)
        except Exception:  # noqa: BLE001 - profile is best-effort metadata
            return None, None
        if state is None:
            return None, None
        return str(state.regulation.value), str(state.program.value)

    return resolve


def _tool_note_entries(executions: Iterable[AdvisorToolExecution]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for execution in executions:
        if execution.status != "executed" or execution.tool_name not in _KNOWN_TOOLS:
            continue
        entry = {
            "tool_name": execution.tool_name,
            "course_codes": _note_course_codes(execution),
        }
        if entry not in entries:
            entries.append(entry)
    return entries


def build_case_digest(response: AdvisorResponse, language: str) -> dict[str, Any]:
    """Verbatim bits of one answer that a review case may copy server-side.

    Headlines, uncertainty lines and citations come straight from the rendered
    verdicts; nothing is summarized or reworded.
    """

    results: list[dict[str, str]] = []
    reasons: list[str] = []
    citations: list[dict[str, Any]] = []
    for verdict in response.rendered_verdicts:
        results.append({"kind": str(verdict.kind.value), "headline": verdict.headline})
        for line in verdict.uncertainty:
            if line not in reasons:
                reasons.append(line)
        for citation in verdict.citations:
            entry = citation.model_dump(exclude_none=True)
            if entry not in citations:
                citations.append(entry)
    return {
        "language": language,
        "results": results,
        "review_reasons": reasons,
        "citations": citations,
    }


def build_turn_metadata(response: AdvisorResponse) -> dict[str, Any]:
    """Structured UI metadata for one completed turn (no raw tool results)."""

    composition = response.composition
    tools_used = list(
        dict.fromkeys(
            e.tool_name for e in response.tool_executions if e.status == "executed"
        )
    )
    citations: list[dict[str, Any]] = []
    for verdict in response.rendered_verdicts:
        for citation in verdict.citations:
            entry = {
                key: value
                for key, value in (
                    ("source_id", citation.source_id),
                    ("page", citation.page),
                    ("rule_id", citation.rule_id),
                )
                if value is not None
            }
            if entry not in citations:
                citations.append(entry)
    authority = response.academic_facts.authority
    return {
        "requires_human_review": response.requires_human_review,
        # True only when every Planning result explicitly claims authority.
        "authoritative": bool(authority)
        and all(a.authoritative is True for a in authority),
        "response_mode": composition.response_mode if composition else "template",
        "composition_status": composition.composition_status if composition else None,
        "tools_used": tools_used,
        "citations": citations,
        "provenance_attached": bool(citations),
    }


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
    "ChatStorageUnavailableError",
    "SessionDetail",
    "SessionSummary",
    "StoredTurn",
    "build_turn_metadata",
    "make_title",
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
