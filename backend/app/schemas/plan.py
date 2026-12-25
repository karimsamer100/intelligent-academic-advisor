"""Contracts for the next-term plan board (``/student/plan/*``)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PlanCourse(BaseModel):
    code: str
    name: str | None
    credit_hours: int | float | None
    # Eligibility status from the Planning Engine, e.g. ELIGIBLE, NOT_ELIGIBLE,
    # HUMAN_REVIEW_REQUIRED. Decided by deterministic rules, never by the LLM.
    status: str
    requires_human_review: bool
    # Course codes still missing (prerequisites not passed), if any.
    missing: list[str]
    # Those of ``missing`` that may be taken in the same term instead.
    with_same_term: list[str] = []
    # CONDITIONAL only: courses being taken now that must be passed first.
    if_passed: list[str] = []
    # Passed hours the course needs, and those on the record, while they are not
    # enough. With CONDITIONAL, passing this term's courses reaches them.
    needs_hours: int | float | None = None
    has_hours: int | float | None = None
    # Why, as codes (e.g. PREREQUISITE_NOT_MET, MISSING_REQUIRED_DATA).
    reasons: list[str] = []
    # Later courses that need this one passed first (options only).
    opens: list[str] = []


class PlanOptionsResponse(BaseModel):
    regulation: str
    program: str
    max_courses: int
    authoritative: Literal[False]
    notice: str
    courses: list[PlanCourse]


class PlanCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_codes: list[str] = Field(min_length=1, max_length=8)


class SavedPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_codes: list[str] = Field(max_length=8)


class SavePlanRequest(SavedPlan):
    # The plan the page showed. When the saved one changed since, the save is refused.
    base_course_codes: list[str] | None = Field(default=None, max_length=50)


class PlanCheckResponse(BaseModel):
    status: str
    authoritative: Literal[False]
    requires_human_review: bool
    load: dict[str, Any]
    courses: list[PlanCourse]
    reasons: list[str]
    notice: str
