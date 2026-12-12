"""Contracts for the SIS paste import, ``GET /student/profile`` and course history.

Mirrors ``ImportPreview`` / ``StudentProfileExtras`` / ``CourseHistoryTerm`` in
``frontend/src/api/extensions.ts`` except the SIS-driven changes listed in the
GROUP 2 report (no letter grades, new ``ImportIssue`` values, ``profile`` and
``terms`` on the preview).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

ImportIssue = Literal[
    "UNKNOWN_CODE",
    "DUPLICATE",
    "BYLAW_MISMATCH",
    "MALFORMED_ROW",
    "ORPHAN_ATTEMPT",
    "UNKNOWN_GRADE",
    "MISSING_GRADE",  # info only: the row has no grade sub-table and is still imported
]


class SisPasteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


class ImportPreviewRow(BaseModel):
    line: int
    code: str
    name: str | None
    term: str | None
    grade: str | None = None
    credits: int | float | None
    issue: ImportIssue | None
    severity: Literal["info", "warning", "error"] | None = None
    attempts_count: int = 0


class ImportPlan(BaseModel):
    bylaw: str
    program: str
    regulation: str
    program_code: str


class ImportProfile(BaseModel):
    name: str | None
    name_ar: str | None
    university_id: str
    plan: ImportPlan
    level: str | None
    cumulative_gpa: float | None
    cumulative_gpa_hours: int | float | None
    training_weeks_approved: int | None


class ImportTerm(BaseModel):
    term: str
    study_year: str
    level: str
    term_gpa: float
    term_hours: int | float
    cumulative_gpa: float
    passed_hours: int | float


class ImportPreview(BaseModel):
    rows: list[ImportPreviewRow]
    terms_found: int
    issues_count: int
    history_coverage: Literal["COMPLETE", "PARTIAL"]
    profile: ImportProfile
    terms: list[ImportTerm]


class FieldTrainingProgress(BaseModel):
    status: Literal["LOCKED", "OPEN", "IN_PROGRESS", "DONE"] | None
    opens_at_credits: int | float | None
    weeks_completed: int | None
    weeks_required: int | None


class StudentProfileExtras(BaseModel):
    display_name: str
    first_name: str
    university_id: str
    level: str | None
    gpa: float | None
    academic_standing: Literal["NEW", "GOOD", "WARNING", "PROBATION"] | None
    credits_in_progress: int | float | None
    field_training: FieldTrainingProgress


class EarlierAttempt(BaseModel):
    term: str
    grade: str
    status: Literal["PASSED", "FAILED"]


class CourseAttempt(BaseModel):
    code: str
    name_en: str
    name_ar: str
    credits: int | float
    grade: str | None = None
    status: Literal["PASSED", "FAILED"]
    attempts: list[EarlierAttempt] = []


class CourseHistoryTerm(BaseModel):
    term_id: str
    label_en: str
    label_ar: str
    term_gpa: float | None
    courses: list[CourseAttempt]
