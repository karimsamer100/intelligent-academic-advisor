"""Response contract for ``GET /api/v1/student/summary``."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class CreditsSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    completed: int | float | None
    required: int | float | None
    remaining: int | float | None


class DegreeAuditSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str | None
    satisfied_requirements_count: int | None
    total_requirements_count: int | None
    requirement_set_status: str | None


class StudentSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str
    regulation: str
    program: str
    passed_courses_count: int
    passed_courses: list[str]
    current_courses: list[str]
    credits: CreditsSummary
    degree_audit: DegreeAuditSummary
    authoritative: Literal[False]
    requires_human_review: bool
    notice: str
