"""Advisor review cases (deterministic, no LLM).

A case is built SERVER-SIDE from the stored chat turn of the calling student's
own session; client text is never copied into it except the short
``student_note``.  Advisors only ever see the case, never the conversation.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import AppError
from app.orchestration.verdicts import RenderedCitation, RenderedVerdictKind
from app.repositories.review_case_store import (
    CaseRecord,
    ReviewCaseAlreadyExistsError,
    ReviewCaseStore,
)
from app.services.auth_service import DemoAccount
from app.services.chat_service import ChatService, ChatSessionNotFoundError

logger = logging.getLogger(__name__)

OPEN_STATUSES = frozenset({"SENT", "IN_REVIEW"})


# A case is one question; a long back-and-forth belongs in a meeting.
MAX_ADVISOR_REPLIES = 20


class ReviewCaseReplyLimitError(AppError):
    status_code = 409
    code = "REVIEW_CASE_REPLY_LIMIT"
    message = "This case already has the maximum number of replies."


# Direct questions a student may have waiting at once.
MAX_OPEN_QUESTIONS = 5


class OpenQuestionLimitError(AppError):
    status_code = 409
    code = "OPEN_QUESTION_LIMIT"
    message = "Too many questions are still waiting for an answer."


class PlanNotSavedError(AppError):
    status_code = 409
    code = "PLAN_NOT_SAVED"
    message = "There is no saved plan to send."


class CasePlanChangedError(AppError):
    status_code = 409
    code = "PLAN_CHANGED"
    message = "The saved plan is not the one this page showed."


class QuestionAlreadySentError(AppError):
    status_code = 409
    code = "REQUEST_ID_REUSED"
    message = "This request id was already used for another question."


class ReviewCaseNotFoundError(AppError):
    status_code = 404
    code = "CASE_NOT_FOUND"
    message = "Review case not found."


class NoAdvisorAssignedError(AppError):
    """The student has no advisor yet, so a case would reach nobody's queue."""

    status_code = 409
    code = "NO_ADVISOR_ASSIGNED"
    message = "No advisor is assigned to this student yet."


class AdvisorStudentNotFoundError(AppError):
    status_code = 404
    code = "STUDENT_NOT_FOUND"
    message = "Student not found."


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ReviewCaseService:
    def __init__(
        self,
        *,
        store: ReviewCaseStore,
        chat: ChatService,
        student_accounts: dict[str, DemoAccount],
        advisor_accounts: list[DemoAccount],
        profile_provider: Callable[[str], dict[str, Any] | None],
        summary_provider: Callable[[str], dict[str, Any] | None],
        plan_provider: Callable[[str], dict[str, Any] | None] = lambda _sid: None,
        courses_provider: Callable[[str], dict[str, Any] | None] = lambda _sid: None,
        clock: Callable[[], datetime] = _now,
        require_assigned_advisor: bool = False,
    ) -> None:
        self._store = store
        # True with real sign-in: a case must land in an advisor's queue.
        self._require_advisor = require_assigned_advisor
        self._chat = chat
        self._students = student_accounts  # keyed by backend student_id
        self._advisors = advisor_accounts
        self._profile = profile_provider
        self._summary = summary_provider
        self._plan = plan_provider
        self._courses = courses_provider
        self._clock = clock

    # ------------------------------------------------------------ snapshot
    def snapshot(self, student_id: str) -> dict[str, Any]:
        """Live, null-safe snapshot (profile from the import + degree summary)."""

        profile = self._profile(student_id) or {}
        summary = self._summary(student_id) or {}
        credits = summary.get("credits") or {}
        account = self._students.get(student_id)
        return {
            "student_id": student_id,
            "university_id": profile.get("university_id")
            or (account.account_id if account else ""),
            "display_name": profile.get("display_name")
            or (account.display_name if account else student_id),
            "display_name_ar": profile.get("display_name_ar"),
            "first_name": profile.get("first_name")
            or (account.first_name if account else ""),
            "regulation": summary.get("regulation"),
            "program": summary.get("program"),
            "level": profile.get("level"),
            "gpa": profile.get("gpa"),
            "academic_standing": profile.get("academic_standing"),
            "standing_reason": profile.get("standing_reason"),
            "credits_completed": credits.get("completed"),
            "credits_required": credits.get("required"),
            "credits_in_progress": profile.get("credits_in_progress"),
        }

    def _advisor_for(self, student_id: str) -> DemoAccount | None:
        advisor = next(
            (a for a in sorted(self._advisors, key=lambda a: a.account_id)
             if student_id in a.assigned_student_ids),
            None,
        )
        if advisor is None and self._require_advisor:
            # Refuse rather than store a case no advisor queue would show.
            raise NoAdvisorAssignedError()
        return advisor

    # ------------------------------------------------------------- student
    def ask(
        self,
        student_id: str,
        *,
        question: str,
        include_plan: bool,
        plan_course_codes: list[str] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """A question written straight to the advisor, without a chat answer.

        ``plan_course_codes`` is the plan the student saw: the advisor never gets
        another one. ``request_id`` makes a repeated send return the first case.
        """

        advisor = self._advisor_for(student_id)
        if request_id is not None:
            sent = self._sent_question(student_id, request_id)
            if sent is not None:
                return self._same_question(sent, question)
        plan = self._plan(student_id) if include_plan else None
        if include_plan and plan is None:
            raise PlanNotSavedError()
        if plan is not None and plan_course_codes is not None:
            if {c["code"] for c in plan["courses"]} != set(plan_course_codes):
                raise CasePlanChangedError()
        case_id = str(uuid.uuid4())
        record = CaseRecord(
            case_id=case_id,
            student_id=student_id,
            advisor_id=advisor.account_id if advisor else None,
            status="SENT",
            created_at=self._clock(),
            snapshot=self.snapshot(student_id),
            issue=question,
            assistant_answer="",
            answer_language=None,
            review_reasons=[],
            results=[],
            citations=[],
            student_note=None,
            kind="QUESTION",
            plan=plan,
            # No chat turn: the case points at its own send, so each send is one case.
            source_session_id=request_id or case_id,
            source_turn_index=0,
        )
        try:
            self._store.add(record, guard=_refuse_too_many_questions)
        except ReviewCaseAlreadyExistsError:
            sent = self._sent_question(student_id, record.source_session_id)
            if sent is None:
                raise
            return self._same_question(sent, question)
        logger.info("direct question created", extra={"case_id": case_id})
        return _public(record)

    def _sent_question(self, student_id: str, request_id: str) -> CaseRecord | None:
        return next(
            (
                r
                for r in self._store.list_for_student(student_id)
                if r.kind == "QUESTION" and r.source_session_id == request_id
            ),
            None,
        )

    @staticmethod
    def _same_question(sent: CaseRecord, question: str) -> dict[str, Any]:
        if sent.issue != question:
            raise QuestionAlreadySentError()
        return _public(sent)

    def create(
        self,
        student_id: str,
        *,
        session_id: str,
        turn_index: int,
        student_note: str | None,
    ) -> dict[str, Any]:
        # 404 for a foreign / unknown / expired session (same as the chat API).
        detail = self._chat.get_session(session_id, student_id)
        turn = next((t for t in detail.turns if t.turn_index == turn_index), None)
        if turn is None:
            raise ChatSessionNotFoundError()
        digest = _read_digest(turn.tool_notes, turn.metadata)
        advisor = self._advisor_for(student_id)
        receipt = turn.metadata.get("receipt")
        record = CaseRecord(
            case_id=str(uuid.uuid4()),
            student_id=student_id,
            advisor_id=advisor.account_id if advisor else None,
            status="SENT",
            created_at=self._clock(),
            snapshot=self.snapshot(student_id),
            issue=turn.user_message,
            assistant_answer=turn.assistant_answer,
            answer_language=digest["language"],
            review_reasons=digest["review_reasons"],
            results=digest["results"],
            citations=digest["citations"],
            student_note=student_note,
            receipt=receipt if isinstance(receipt, dict) else None,
            source_session_id=detail.session_id,
            source_turn_index=turn.turn_index,
        )
        self._store.add(record)
        logger.info("review case created", extra={"case_id": record.case_id})
        return _public(record)

    def list_mine(self, student_id: str) -> list[dict[str, Any]]:
        return [_public(r) for r in self._store.list_for_student(student_id)]

    # ------------------------------------------------------------- advisor
    def _assigned(self, advisor: DemoAccount) -> frozenset[str]:
        return advisor.assigned_student_ids

    def _case_for(self, advisor: DemoAccount, case_id: str) -> CaseRecord:
        record = self._store.get(case_id)
        if record is None or record.student_id not in self._assigned(advisor):
            raise ReviewCaseNotFoundError()
        return record

    def list_cases(self, advisor: DemoAccount) -> list[dict[str, Any]]:
        return [
            _detail(r) for r in self._store.list_for_students(self._assigned(advisor))
        ]

    def _change(
        self,
        advisor: DemoAccount,
        case_id: str,
        edit: Callable[[CaseRecord], CaseRecord],
    ) -> dict[str, Any]:
        self._case_for(advisor, case_id)  # 404 unless this advisor's student
        changed = self._store.change(case_id, edit)
        if changed is None:
            raise ReviewCaseNotFoundError()
        return _detail(changed)

    def open_case(self, advisor: DemoAccount, case_id: str) -> dict[str, Any]:
        record = self._case_for(advisor, case_id)
        if record.status != "SENT":
            return _detail(record)
        now = self._clock()

        def edit(r: CaseRecord) -> CaseRecord:
            return replace(r, status="IN_REVIEW", opened_at=now) if r.status == "SENT" else r

        return self._change(advisor, case_id, edit)

    def set_reviewed(self, advisor: DemoAccount, case_id: str, reviewed: bool) -> dict[str, Any]:
        now = self._clock()

        def edit(r: CaseRecord) -> CaseRecord:
            opened = r.opened_at or now
            if reviewed:
                return replace(
                    r, status="REVIEWED", opened_at=opened, reviewed_at=r.reviewed_at or now
                )
            return replace(r, status="IN_REVIEW", opened_at=opened, reviewed_at=None)

        return self._change(advisor, case_id, edit)

    def reply(self, advisor: DemoAccount, case_id: str, text: str) -> dict[str, Any]:
        now = self._clock()
        reply = {"text": text, "sent_at": now.isoformat(), "advisor_name": advisor.display_name}

        def edit(r: CaseRecord) -> CaseRecord:
            if len(r.advisor_replies) >= MAX_ADVISOR_REPLIES:
                raise ReviewCaseReplyLimitError()
            # A new reply adds to the thread; the earlier ones stay visible.
            return replace(
                r,
                advisor_reply=reply,
                advisor_replies=[*r.advisor_replies, reply],
                status="IN_REVIEW" if r.status == "SENT" else r.status,
                opened_at=r.opened_at or now,
            )

        return self._change(advisor, case_id, edit)

    def set_note(self, advisor: DemoAccount, case_id: str, note: str) -> None:
        self._change(advisor, case_id, lambda r: replace(r, private_note=note))

    def _open_counts(self, advisor: DemoAccount) -> tuple[dict[str, int], list[CaseRecord]]:
        cases = self._store.list_for_students(self._assigned(advisor))
        counts: dict[str, int] = {}
        for c in cases:
            if c.status in OPEN_STATUSES:
                counts[c.student_id] = counts.get(c.student_id, 0) + 1
        return counts, cases

    def list_students(self, advisor: DemoAccount) -> list[dict[str, Any]]:
        counts, _ = self._open_counts(advisor)
        return [
            {**self.snapshot(sid), "open_cases": counts.get(sid, 0)}
            for sid in sorted(self._assigned(advisor))
        ]

    def student_detail(self, advisor: DemoAccount, student_id: str) -> dict[str, Any]:
        if student_id not in self._assigned(advisor):
            raise AdvisorStudentNotFoundError()
        counts, cases = self._open_counts(advisor)
        return {
            "student": {**self.snapshot(student_id), "open_cases": counts.get(student_id, 0)},
            "cases": [_detail(c) for c in cases if c.student_id == student_id],
            # None when the student has not imported a record yet.
            "courses": self._courses(student_id),
        }


# --------------------------------------------------------------- helpers
def _refuse_too_many_questions(cases: list[CaseRecord]) -> None:
    waiting = [
        r for r in cases
        if r.kind == "QUESTION" and r.status in OPEN_STATUSES and not r.advisor_replies
    ]
    if len(waiting) >= MAX_OPEN_QUESTIONS:
        raise OpenQuestionLimitError()


def _read_digest(tool_notes: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:
    """Validated copy of the stored digest; turns stored before it existed
    only have citations in their metadata."""

    raw = tool_notes.get("case_digest")
    raw = raw if isinstance(raw, dict) else {}
    results: list[dict[str, Any]] = []
    for item in raw.get("results") or []:
        try:
            results.append(
                {"kind": RenderedVerdictKind(item["kind"]).value, "headline": str(item["headline"])}
            )
        except (KeyError, TypeError, ValueError):
            continue
    citations: list[dict[str, Any]] = []
    for item in (raw.get("citations") or metadata.get("citations") or []):
        try:
            citations.append(RenderedCitation.model_validate(item).model_dump(exclude_none=True))
        except (ValidationError, TypeError):
            continue
    language = raw.get("language")
    return {
        "language": language
        if language in {"ENGLISH", "ARABIC", "EGYPTIAN_ARABIC", "MIXED"}
        else None,
        "results": results,
        "review_reasons": [str(x) for x in raw.get("review_reasons") or []],
        "citations": citations,
    }


def _public(record: CaseRecord) -> dict[str, Any]:
    """Student-visible case: never ``private_note`` or the source pointers."""

    return {
        "case_id": record.case_id,
        "status": record.status,
        "created_at": record.created_at,
        "opened_at": record.opened_at,
        "reviewed_at": record.reviewed_at,
        "student": record.snapshot,
        "issue": record.issue,
        "review_reasons": record.review_reasons,
        "assistant_answer": record.assistant_answer,
        "answer_language": record.answer_language,
        "results": record.results,
        "citations": record.citations,
        "student_note": record.student_note,
        "advisor_reply": record.advisor_reply,
        "advisor_replies": record.advisor_replies,
        "kind": record.kind,
        "receipt": record.receipt,
        "plan": record.plan,
    }


def _detail(record: CaseRecord) -> dict[str, Any]:
    return {**_public(record), "private_note": record.private_note}
