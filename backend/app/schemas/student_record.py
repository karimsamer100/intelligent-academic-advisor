"""Contracts for the SIS paste import, ``GET /student/profile`` and course history.

Mirrors ``ImportPreview`` / ``StudentProfileExtras`` / ``CourseHistoryTerm`` in
``frontend/src/api/extensions.ts`` except the SIS-driven changes listed in the
GROUP 2 report (no letter grades, new ``ImportIssue`` values, ``profile`` and
``terms`` on the preview).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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


class SisConfirmRequest(SisPasteRequest):
    # The student agreed that courses of the saved record may disappear.
    accept_missing_courses: bool = False


class MissingCourse(BaseModel):
    code: str
    name: str | None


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
    # True when this row makes the rest of the history uncertain.
    blocks_answers: bool = False


class CreditsCheck(BaseModel):
    """SIS cumulative hours against the hours of the passed courses we read."""

    sis_hours: int | float
    counted_hours: int | float
    matches: bool


class CurrentCoursesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_codes: list[str] = Field(max_length=10)
    # The list the page showed. When the saved one changed since, the save is refused.
    base_course_codes: list[str] | None = Field(default=None, max_length=50)


class CurrentCourse(BaseModel):
    code: str
    name: str | None
    credits: int | float | None


class CurrentCourses(BaseModel):
    """What the student says they are taking this term (the SIS paste has no such list)."""

    courses: list[CurrentCourse]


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
    credits_check: CreditsCheck | None = None
    # Courses of the saved record that this paste does not have.
    missing_courses: list[MissingCourse] = []
    profile: ImportProfile
    terms: list[ImportTerm]


class FieldTrainingProgress(BaseModel):
    status: Literal["LOCKED", "OPEN", "IN_PROGRESS", "DONE"] | None
    opens_at_credits: int | float | None
    weeks_completed: int | None
    weeks_required: int | None


class StandingReason(BaseModel):
    """Why ``academic_standing`` is what it is: the bylaw rule and the GPA it read."""

    rule_id: str
    cumulative_gpa: float
    threshold: float
    term: str


class StudentProfileExtras(BaseModel):
    display_name: str
    display_name_ar: str | None = None
    first_name: str
    university_id: str
    level: str | None
    gpa: float | None
    academic_standing: Literal["NEW", "GOOD", "WARNING", "PROBATION"] | None
    standing_reason: StandingReason | None = None
    credits_in_progress: int | float | None
    credits_check: CreditsCheck | None = None
    # PARTIAL: some rows could not be read, so most answers need the advisor.
    history_coverage: Literal["COMPLETE", "PARTIAL"] | None = None
    field_training: FieldTrainingProgress


class EarlierAttempt(BaseModel):
    term: str
    grade: str
    status: Literal["PASSED", "FAILED", "WITHDRAWN"]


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


class DegreeCourse(BaseModel):
    code: str
    name: str
    credits: int | float | None
    status: Literal["passed", "in_progress", "not_taken"]
    grade: str | None


class DegreeGroup(BaseModel):
    id: Literal["required", "university_electives", "technical_electives", "other"]
    unit: Literal["credits", "courses"]
    required: int | float | None
    earned: int | float
    in_progress: int | float
    requires_review: bool
    courses: list[DegreeCourse]


class DegreeProgress(BaseModel):
    regulation: str
    program: str
    groups: list[DegreeGroup]
    history_coverage: str | None
    authoritative: Literal[False]
    requires_human_review: bool


class AssignedAdvisor(BaseModel):
    display_name: str
