"""Contracts for advisor review cases and the advisor workspace.

Mirrors ``ReviewCase`` / ``AdvisorCaseDetail`` / ``AdvisorStudentItem`` in
``frontend/src/api/extensions.ts``.  The one deliberate change: the student
sends only ``{session_id, turn_index, student_note}``; the case content is
copied server-side from the stored chat turn.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.orchestration.verdicts import RenderedCitation, RenderedVerdictKind
from app.schemas.chat import AnswerReceipt
from app.schemas.plan import PlanCourse
from app.schemas.student_record import CourseHistoryTerm, CurrentCourse, StandingReason

ReviewCaseStatus = Literal["SENT", "IN_REVIEW", "REVIEWED"]
AcademicStanding = Literal["NEW", "GOOD", "WARNING", "PROBATION"]
ChatLanguage = Literal["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC", "MIXED"]

STUDENT_NOTE_MAX_CHARS = 1000
ADVISOR_TEXT_MAX_CHARS = 4000


class CreateReviewCaseRequest(BaseModel):
    """Student input.  Extra fields (issue, answer, ...) are refused, not trusted."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: str = Field(min_length=1, max_length=64)
    turn_index: int = Field(ge=1)
    student_note: str | None = Field(default=None, max_length=STUDENT_NOTE_MAX_CHARS)

    @field_validator("student_note")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None


class AskAdvisorRequest(BaseModel):
    """A question written straight to the advisor. The plan itself is never taken
    from the client: the server attaches its own check of the saved one, and
    ``plan_course_codes`` only says which plan the student saw."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=STUDENT_NOTE_MAX_CHARS)
    include_plan: bool = False
    # Refused with PLAN_CHANGED when the saved plan is not this one any more.
    plan_course_codes: list[str] | None = Field(default=None, max_length=50)
    # Client-made id of this send: the same id again returns the first case.
    request_id: UUID | None = None


class CasePlan(BaseModel):
    checked_at: datetime
    status: str
    total_credit_hours: int | float | None
    max_credit_hours: int | float | None
    max_course_count: int | None = None
    courses: list[PlanCourse]


class CaseStudentSnapshot(BaseModel):
    student_id: str
    university_id: str
    display_name: str
    display_name_ar: str | None = None  # so the advisor can search by it
    first_name: str
    regulation: str | None
    program: str | None
    level: str | None
    gpa: float | None
    academic_standing: AcademicStanding | None
    standing_reason: StandingReason | None = None
    credits_completed: int | float | None
    credits_required: int | float | None
    credits_in_progress: int | float | None


class CaseResultItem(BaseModel):
    kind: RenderedVerdictKind
    headline: str


class AdvisorReply(BaseModel):
    text: str
    sent_at: datetime
    advisor_name: str


class ReviewCase(BaseModel):
    case_id: str
    status: ReviewCaseStatus
    created_at: datetime
    opened_at: datetime | None
    reviewed_at: datetime | None
    student: CaseStudentSnapshot
    issue: str
    review_reasons: list[str]
    assistant_answer: str
    answer_language: ChatLanguage | None
    results: list[CaseResultItem]
    citations: list[RenderedCitation]
    student_note: str | None
    # Latest reply (kept for older clients).
    advisor_reply: AdvisorReply | None
    # Every advisor reply, oldest first.
    advisor_replies: list[AdvisorReply] = []
    # QUESTION: written straight to the advisor, so assistant_answer is empty.
    kind: Literal["ANSWER", "QUESTION"] = "ANSWER"
    receipt: AnswerReceipt | None = None
    plan: CasePlan | None = None


class AdvisorCaseDetail(ReviewCase):
    """Advisor-only view; ``private_note`` is never sent to students."""

    private_note: str


class AdvisorStudentItem(CaseStudentSnapshot):
    open_cases: int


class AdvisorStudentCourses(BaseModel):
    record_date: datetime
    history_coverage: str | None
    current: list[CurrentCourse]
    terms: list[CourseHistoryTerm]


class AdvisorStudentDetail(BaseModel):
    student: AdvisorStudentItem
    cases: list[AdvisorCaseDetail]
    courses: AdvisorStudentCourses | None = None


class MarkReviewedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewed: bool


class AdvisorReplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=ADVISOR_TEXT_MAX_CHARS)


class AdvisorNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    note: str = Field(max_length=ADVISOR_TEXT_MAX_CHARS)
