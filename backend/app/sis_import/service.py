"""Validation, preview, confirm and read models for the SIS paste import.

Deterministic: no LLM, no network.  Course/program validity comes only from the
loaded academic data; eligibility is never decided here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.exceptions import AcademicDataUnavailableError, AppError
from app.planning.audit.degree_groups import PoolSpec, degree_groups, pool_specs
from app.planning.domain.course import Program, Regulation
from app.sis_import.errors import (
    CurrentCoursesChangedError,
    CurrentCoursesInvalidError,
    PlanChangedError,
    PlanCoursesInvalidError,
    RecordWouldLoseCoursesError,
    SisIdentityMismatchError,
    SisPasteInvalidError,
    SisPasteTooLargeError,
    SisProgramUnsupportedError,
    StudentRecordNotFoundError,
)
from app.sis_import.parser import (
    PARSER_VERSION,
    WITHDRAWN_GRADE,
    ParsedAttempt,
    ParsedCourseRow,
    ParsedSis,
    ParsedTermRow,
    normalize_course_code,
    parse_sis_paste,
    term_sort_key,
)
from app.sis_import.store import ImportedRecordStore

MAX_PASTE_BYTES = 100 * 1024

# Bylaw label in the SIS plan -> regulation.  Never mix regulations.
_BYLAW_TO_REGULATION = {"UG2023": Regulation.R23, "UG2018": Regulation.R18}

# Exact SIS program names -> program code.  A program is only usable when the
# loaded academic data has courses for (regulation, code); otherwise 422.
PROGRAM_NAME_TO_CODE: dict[str, str] = {
    "computer and artificial intelligence engineering": "CAIE",
    "computer engineering and software systems": "CESS",
}

_ARABIC_SEASONS = {"Fall": "خريف", "Winter": "شتاء", "Spring": "ربيع", "Summer": "صيف"}


logger = logging.getLogger(__name__)

class CourseCatalog(Protocol):
    def courses_for(self, regulation: Regulation, program_code: str) -> dict[str, tuple[str, float]]:
        """``{course_code: (name, credit_hours)}`` for one regulation + program."""
        ...

    def required_training_weeks(self, regulation: Regulation, program_code: str) -> int | None: ...

    def elective_pools(self, regulation: Regulation, program_code: str) -> tuple[PoolSpec, ...]: ...


def _approved(rule: Any) -> bool:
    """Only an approved rule without open conflicts may produce a statement about a student."""

    return (
        rule.approval_status == "APPROVED"
        and rule.planner_usable is True
        and not rule.conflict_ids
    )


class AcademicDataCatalog:
    """Catalog backed by the already-loaded academic data adapter (read-only)."""

    def __init__(self, academic_data: Any) -> None:
        self._data = academic_data

    def courses_for(self, regulation: Regulation, program_code: str) -> dict[str, tuple[str, float]]:
        try:
            program = Program(program_code)
        except ValueError:
            return {}  # a program we do not model: unsupported, not an outage
        try:
            courses = self._data.list_courses(regulation=regulation, program=program)
        except Exception:  # noqa: BLE001 - an outage must not look like "unsupported program"
            logger.exception("academic data unavailable while reading the course catalog")
            raise AcademicDataUnavailableError() from None
        return {
            c.identity.course_code: (c.course_name, float(c.credit_hours))
            for c in courses
            if c.identity.course_code != "-"
        }

    def academic_warning_rule(self, regulation: Regulation, program_code: str) -> tuple[str, float] | None:
        """``(rule_id, gpa)``: a main term ending with cumulative GPA below it is a warning."""

        lister = getattr(self._data, "list_academic_rules", None)
        if lister is None:
            return None
        try:
            rules = lister(regulation=regulation, rule_type="ACADEMIC_WARNING")
        except Exception:  # noqa: BLE001
            return None
        for scope in (program_code, "ALL_FOE"):
            found = {
                (r.rule_id, dict(r.conditions).get("cumulative_gpa_lt"))
                for r in rules
                if r.program == scope and _approved(r)
            }
            if not found:
                continue
            if len(found) == 1:
                rule_id, value = next(iter(found))
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    return rule_id, float(value)
            return None  # conflicting or malformed: no verdict
        return None

    def elective_pools(self, regulation: Regulation, program_code: str) -> tuple[PoolSpec, ...]:
        """The program's technical and university elective pools."""

        try:
            program = Program(program_code)
        except ValueError:
            return ()
        try:
            pools = self._data.list_elective_pools(regulation=regulation, program=program)
        except Exception:  # noqa: BLE001
            logger.exception("academic data unavailable while reading elective pools")
            raise AcademicDataUnavailableError() from None
        return pool_specs(pools)

    def required_training_weeks(self, regulation: Regulation, program_code: str) -> int | None:
        lister = getattr(self._data, "list_academic_rules", None)
        if lister is None:
            return None
        try:
            rules = lister(regulation=regulation, rule_type="FIELD_TRAINING_REQUIREMENT")
        except Exception:  # noqa: BLE001
            return None
        for scope in (program_code, "ALL_FOE"):
            values = {
                r.result_value("required_weeks") for r in rules if r.program == scope and _approved(r)
            }
            values.discard(None)
            if len(values) == 1:
                value = next(iter(values))
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    return int(value)
                return None
            if len(values) > 1:
                return None
        return None


@dataclass(frozen=True, slots=True)
class RowResult:
    row: ParsedCourseRow
    code: str
    name: str | None
    issue: str | None
    grade: str | None = None  # final attempt's SIS grade (official), None without a sub-table
    earlier: tuple[dict[str, Any], ...] = ()  # earlier attempts, newest first (known grades only)
    attempts_count: int = 0
    unknown_grade: bool = False  # an attempt token we could not read (row still imported)
    # A clean passed row whose code and name match nothing in the catalog.  It cannot
    # be one of the courses we decide on, so only this row needs review.
    isolated: bool = False

    @property
    def imported(self) -> bool:
        return self.issue is None


def evaluate_attempts(row: ParsedCourseRow) -> tuple[str | None, tuple[dict[str, Any], ...], int, bool]:
    """Final grade, earlier attempts, attempts count, unknown-grade flag.  Never guesses."""

    if not row.attempts:
        return None, (), 0, False
    ordered = sorted(
        row.attempts, key=lambda a: term_sort_key(a.term) if a.term else (0, 0), reverse=True
    )  # stable: pasted order (newest first) is kept for equal terms
    final, rest = ordered[0], ordered[1:]
    unknown = False
    # A course the SIS lists as Succeeded cannot end in F or W: do not trust that line.
    grade = (
        final.grade if final.grade_known and final.grade not in {"F", WITHDRAWN_GRADE} else None
    )
    if grade is None:
        unknown = True
    earlier: list[dict[str, Any]] = []
    for attempt in rest:
        if not attempt.grade_known:
            unknown = True
            continue
        earlier.append(_attempt_dict(attempt))
    return grade, tuple(earlier), len(ordered), unknown


def _attempt_dict(attempt: ParsedAttempt) -> dict[str, Any]:
    return {
        "term": attempt.term,
        "grade": attempt.grade,
        "gpa": attempt.gpa,
        "hours": _num(attempt.hours),
    }


@dataclass(frozen=True, slots=True)
class ValidatedImport:
    parsed: ParsedSis
    regulation: Regulation
    program_code: str
    rows: tuple[RowResult, ...]

    @property
    def accepted(self) -> tuple[RowResult, ...]:
        return tuple(r for r in self.rows if r.issue is None)

    @property
    def orphans(self) -> tuple[ParsedAttempt, ...]:
        return self.parsed.orphan_attempts

    @property
    def issues_count(self) -> int:
        """Rows with an error or warning (info notes are not counted)."""

        return (
            sum(1 for r in self.rows if r.issue is not None or r.unknown_grade)
            + len(self.orphans)
        )

    @property
    def history_coverage(self) -> str:
        # Fail closed: an unplaceable or unreadable attempt could hide a failure.
        # A readable course we simply do not model does not hide anything else.
        isolated = sum(1 for r in self.rows if r.isolated)
        blocking = self.issues_count - isolated
        if blocking or self.parsed.malformed_term_rows:
            return "PARTIAL"
        # An empty course table cannot be the whole story of a student with passed hours.
        if not self.rows and any(t.cumulative_hours > 0 for t in self.parsed.terms):
            return "PARTIAL"
        return "COMPLETE"

    @property
    def credits_check(self) -> dict[str, Any] | None:
        """SIS cumulative hours against the hours of the passed courses in the paste."""

        latest = self.latest_term
        if (
            latest is None
            or latest.cumulative_hours is None
            or self.parsed.latest_term_unreadable
        ):
            return None
        counted = sum(float(r.row.hours or 0) for r in self.rows if r.imported or r.isolated)
        return {
            "sis_hours": _num(latest.cumulative_hours),
            "counted_hours": _num(counted),
            "matches": abs(counted - float(latest.cumulative_hours)) < 0.01,
        }

    @property
    def latest_term(self) -> ParsedTermRow | None:
        if not self.parsed.terms:
            return None
        return max(self.parsed.terms, key=lambda t: term_sort_key(t.term, t.study_year))


def _num(value: float | None) -> int | float | None:
    if value is None:
        return None
    return int(value) if float(value).is_integer() else value


class SisImportService:
    def __init__(self, *, catalog: CourseCatalog, store: ImportedRecordStore) -> None:
        self._catalog = catalog
        self._store = store

    # ------------------------------------------------------------ validation
    def validate(self, text: str, *, expected_university_id: str | None = None) -> ValidatedImport:
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_PASTE_BYTES:
            raise SisPasteTooLargeError()
        parsed = parse_sis_paste(text)
        profile = parsed.profile
        if (
            not parsed.has_courses_table
            or not profile.university_id
            or not profile.plan_bylaw
            or not profile.program_name
        ):
            raise SisPasteInvalidError()
        regulation = _BYLAW_TO_REGULATION.get(profile.plan_bylaw)
        name_key = " ".join(profile.program_name.lower().split())
        if name_key.endswith(" program"):
            name_key = name_key[: -len(" program")]
        program_code = PROGRAM_NAME_TO_CODE.get(name_key)
        if regulation is None or program_code is None:
            raise SisProgramUnsupportedError()
        catalog = self._catalog.courses_for(regulation, program_code)
        if not catalog:
            raise SisProgramUnsupportedError()
        # University electives can be listed in a pool without a catalog entry.
        known = set(catalog).union(
            *(pool.codes for pool in self._catalog.elective_pools(regulation, program_code))
        )
        catalog_names = {_name_key(name) for name, _ in catalog.values()}
        if expected_university_id is not None and (
            profile.university_id.strip().upper() != expected_university_id.strip().upper()
        ):
            raise SisIdentityMismatchError()

        # Duplicates are judged among rows that could be imported at all
        # (readable, same bylaw as the plan).  Identical repeats keep the first
        # row; conflicting repeats are all flagged because we cannot know which
        # one is right.
        by_code: dict[str, list[ParsedCourseRow]] = {}
        for row in parsed.courses:
            if not row.malformed and row.bylaw == profile.plan_bylaw:
                by_code.setdefault(row.code, []).append(row)

        results: list[RowResult] = []
        for row in parsed.courses:
            code = normalize_course_code(row.code)
            sis_name = row.name or None
            issue: str | None = None
            siblings = by_code.get(row.code, [])
            if row.malformed:
                issue = "MALFORMED_ROW"
            elif row.bylaw != profile.plan_bylaw:
                issue = "BYLAW_MISMATCH"
            elif len(siblings) > 1 and (
                row is not siblings[0] or not _all_identical(siblings)
            ):
                issue = "DUPLICATE"
            elif code not in known:
                issue = "UNKNOWN_CODE"
            grade, earlier, count, unknown = (
                evaluate_attempts(row) if issue is None else (None, (), len(row.attempts), False)
            )
            results.append(
                RowResult(
                    row=row,
                    code=code,
                    name=sis_name,
                    issue=issue,
                    grade=grade,
                    earlier=earlier,
                    attempts_count=count,
                    unknown_grade=unknown,
                    # Same name under another code may be a renamed course: not isolated.
                    isolated=issue == "UNKNOWN_CODE"
                    and bool(_name_key(row.name))
                    and _name_key(row.name) not in catalog_names,
                )
            )
        return ValidatedImport(
            parsed=parsed, regulation=regulation, program_code=program_code, rows=tuple(results)
        )

    # --------------------------------------------------------------- preview
    def preview(
        self,
        text: str,
        *,
        expected_university_id: str | None = None,
        student_id: str | None = None,
    ) -> dict[str, Any]:
        v = self.validate(text, expected_university_id=expected_university_id)
        latest = None if v.parsed.latest_term_unreadable else v.latest_term
        profile = v.parsed.profile
        return {
            "rows": [self._preview_row(v, r) for r in v.rows]
            + [self._orphan_row(o) for o in v.orphans],
            "terms_found": len(v.parsed.terms),
            "issues_count": v.issues_count,
            "history_coverage": v.history_coverage,
            "credits_check": v.credits_check,
            "missing_courses": self._missing_from(student_id, v) if student_id else [],
            "profile": {
                "name": profile.english_name,
                "name_ar": profile.arabic_name,
                "university_id": profile.university_id,
                "plan": {
                    "bylaw": profile.plan_bylaw,
                    "program": profile.program_name,
                    "regulation": v.regulation.value,
                    "program_code": v.program_code,
                },
                "level": latest.level if latest else None,
                "cumulative_gpa": latest.cumulative_gpa if latest else None,
                "cumulative_gpa_hours": _num(latest.cumulative_hours) if latest else None,
                "training_weeks_approved": profile.training_weeks_approved,
            },
            "terms": [
                {
                    "term": t.term,
                    "study_year": t.study_year,
                    "level": t.level,
                    "term_gpa": t.term_gpa,
                    "term_hours": _num(t.term_hours),
                    "cumulative_gpa": t.cumulative_gpa,
                    "passed_hours": _num(t.passed_hours),
                }
                for t in sorted(
                    v.parsed.terms, key=lambda t: term_sort_key(t.term, t.study_year), reverse=True
                )
            ],
        }

    def _preview_row(self, v: ValidatedImport, r: RowResult) -> dict[str, Any]:
        if r.issue is not None:
            issue, severity = r.issue, "error"
        elif r.unknown_grade:
            issue, severity = "UNKNOWN_GRADE", "warning"  # imported, grade left null
        elif r.attempts_count == 0:
            issue, severity = "MISSING_GRADE", "info"  # no sub-table: imported, grade null
        else:
            issue, severity = None, None
        return {
            "line": r.row.line,
            "code": r.code,
            "name": r.name or (self._catalog_name(v, r.code)),
            "term": r.row.term,
            "grade": r.grade,
            "credits": _num(r.row.hours),
            "issue": issue,
            "severity": severity,
            "attempts_count": r.attempts_count,
            "blocks_answers": (r.issue is not None and not r.isolated) or r.unknown_grade,
        }

    @staticmethod
    def _orphan_row(o: ParsedAttempt) -> dict[str, Any]:
        return {
            "line": o.line,
            "code": o.code,
            "name": None,
            "term": o.term,
            "grade": None,
            "credits": None,
            "issue": "ORPHAN_ATTEMPT",
            "severity": "error",
            "attempts_count": 0,
            "blocks_answers": True,
        }

    def _catalog_name(self, v: ValidatedImport, code: str) -> str | None:
        found = self._catalog.courses_for(v.regulation, v.program_code).get(code)
        return found[0] if found else None

    # --------------------------------------------------------------- confirm
    def build_record(self, v: ValidatedImport) -> dict[str, Any]:
        """The ONLY thing that is ever stored: whitelisted, parsed, valid rows."""

        profile = v.parsed.profile
        return {
            "parser_version": PARSER_VERSION,
            "regulation": v.regulation.value,
            "program": v.program_code,
            "profile": {
                "english_name": profile.english_name,
                "arabic_name": profile.arabic_name,
                "university_id": profile.university_id,
                "plan_bylaw": profile.plan_bylaw,
                "program_name": profile.program_name,
                "training_weeks_approved": profile.training_weeks_approved,
            },
            "courses": [
                {
                    "code": r.code,
                    "name": r.name,
                    "hours": _num(r.row.hours),
                    "term": r.row.term,
                    "bylaw": r.row.bylaw,
                    "grade": r.grade,
                    "grade_source": "sis" if r.grade else None,
                    "attempts": list(r.earlier),  # earlier attempts only, newest first
                }
                for r in v.accepted
            ],
            "terms": [
                {
                    "term": t.term,
                    "study_year": t.study_year,
                    "level": t.level,
                    "term_gpa": t.term_gpa,
                    "term_hours": _num(t.term_hours),
                    "cumulative_gpa": t.cumulative_gpa,
                    "cumulative_hours": _num(t.cumulative_hours),
                    "passed_hours": _num(t.passed_hours),
                }
                for t in v.parsed.terms
            ],
            "latest_term_unreadable": v.parsed.latest_term_unreadable,
            "history_coverage": v.history_coverage,
            "excluded_rows": v.issues_count,
            "credits_check": v.credits_check,
            "unrecognized_courses": [
                {"code": r.code, "name": r.name, "hours": _num(r.row.hours), "term": r.row.term}
                for r in v.rows
                if r.isolated
            ],
            "current_courses": [],
            "planned_courses": [],
        }

    def _missing_from(self, student_id: str, v: ValidatedImport) -> list[dict[str, Any]]:
        stored = self._store.get_active(student_id)
        return _lost_courses(stored.record, self.build_record(v)) if stored else []

    def confirm(
        self,
        student_id: str,
        text: str,
        *,
        expected_university_id: str | None = None,
        accept_missing_courses: bool = False,
    ) -> bool:
        v = self.validate(text, expected_university_id=expected_university_id)
        record = self.build_record(v)

        def merge(previous: dict[str, Any] | None) -> dict[str, Any]:
            if previous is None:
                return record
            if _lost_courses(previous, record) and not accept_missing_courses:
                raise RecordWouldLoseCoursesError()
            if not _same_plan(previous, record):
                return record
            # Courses the student said they are taking now stay, unless they are passed.
            passed = {c["code"] for c in record["courses"]}
            kept = {
                key: [c for c in previous.get(key, []) if c not in passed]
                for key in ("current_courses", "planned_courses")
            }
            return {**record, **kept}

        return self._store.save(student_id, merge, PARSER_VERSION)

    # -------------------------------------------------------- current courses
    def current_courses(self, student_id: str) -> dict[str, Any]:
        record = self._record(student_id)
        catalog = self._catalog.courses_for(Regulation(record["regulation"]), record["program"])
        return {
            "courses": [
                {
                    "code": code,
                    "name": catalog[code][0] if code in catalog else None,
                    "credits": _num(catalog[code][1]) if code in catalog else None,
                }
                for code in record.get("current_courses", [])
            ]
        }

    def set_current_courses(
        self, student_id: str, codes: list[str], *, base: list[str] | None = None
    ) -> dict[str, Any]:
        """Replace the courses the student says they are taking this term.

        ``base`` is the list the page showed: a page left open on another device must
        not bring back what was removed since.
        """

        record = self._record(student_id)
        catalog = self._catalog.courses_for(Regulation(record["regulation"]), record["program"])
        by_key = {code.casefold(): code for code in catalog}
        wanted = [by_key.get(normalize_course_code(code).casefold()) for code in codes]
        passed = {c["code"] for c in record.get("courses", [])}
        if None in wanted or len(set(wanted)) != len(wanted) or passed.intersection(wanted):
            raise CurrentCoursesInvalidError()
        self._edit(
            student_id, "current_courses", sorted(wanted), base, CurrentCoursesChangedError
        )
        return self.current_courses(student_id)

    def _edit(
        self,
        student_id: str,
        key: str,
        codes: list[str],
        base: list[str] | None,
        changed: type[AppError],
    ) -> None:
        def edit(record: dict[str, Any]) -> dict[str, Any]:
            now = record.get(key) or []
            # Saving again what is already there (a retry) is not a conflict.
            if base is not None and set(now) not in (set(base), set(codes)):
                raise changed()
            return {**record, key: codes}

        if self._store.change(student_id, edit) is None:
            raise StudentRecordNotFoundError()

    # ------------------------------------------------------------- saved plan
    def saved_plan(self, student_id: str) -> dict[str, Any]:
        return {"course_codes": list(self._record(student_id).get("planned_courses") or [])}

    def save_plan(
        self, student_id: str, codes: list[str], *, base: list[str] | None = None
    ) -> dict[str, Any]:
        """Keep the student's draft plan; it is checked again each time it is read."""

        record = self._record(student_id)
        catalog = self._catalog.courses_for(Regulation(record["regulation"]), record["program"])
        by_key = {code.casefold(): code for code in catalog}
        wanted = [by_key.get(normalize_course_code(code).casefold()) for code in codes]
        if None in wanted or len(set(wanted)) != len(wanted):
            raise PlanCoursesInvalidError()
        self._edit(student_id, "planned_courses", wanted, base, PlanChangedError)
        return self.saved_plan(student_id)

    def courses_for_advisor(self, student_id: str) -> dict[str, Any] | None:
        stored = self._store.get_active(student_id)
        if stored is None:
            return None
        return {
            "record_date": stored.imported_at,
            "history_coverage": stored.record.get("history_coverage"),
            "current": self.current_courses(student_id)["courses"],
            "terms": self.course_history(student_id),
        }

    # ------------------------------------------------------------ read models
    def _record(self, student_id: str) -> dict[str, Any]:
        stored = self._store.get_active(student_id)
        if stored is None:
            raise StudentRecordNotFoundError()
        return stored.record

    def profile(self, student_id: str) -> dict[str, Any]:
        record = self._record(student_id)
        profile = record["profile"]
        terms = record.get("terms", [])
        latest = _latest_term(record)
        name = profile.get("english_name") or ""
        weeks_done = profile.get("training_weeks_approved")
        weeks_required = self._catalog.required_training_weeks(
            Regulation(record["regulation"]), record["program"]
        )
        status = (
            "DONE"
            if weeks_done is not None and weeks_required is not None and weeks_done >= weeks_required
            else None
        )
        standing, standing_reason = self._standing(record, terms)
        return {
            "display_name": name,
            "display_name_ar": profile.get("arabic_name"),
            "first_name": name.split()[0] if name else "",
            "university_id": profile.get("university_id") or "",
            "level": latest["level"] if latest else None,
            "gpa": latest["cumulative_gpa"] if latest else None,
            "academic_standing": standing,
            "standing_reason": standing_reason,
            "credits_in_progress": self._credits_in_progress(record),
            "credits_check": record.get("credits_check"),
            "history_coverage": record.get("history_coverage"),
            "field_training": {
                "status": status,
                "opens_at_credits": None,
                "weeks_completed": weeks_done,
                "weeks_required": weeks_required,
            },
        }

    def standing(self, student_id: str) -> tuple[str | None, dict[str, Any] | None]:
        """``WARNING``, ``GOOD`` or ``None`` (unknown), with the numbers behind it."""

        record = self._record(student_id)
        return self._standing(record, record.get("terms", []))

    def _credits_in_progress(self, record: dict[str, Any]) -> int | float | None:
        current = record.get("current_courses") or []
        if not current:
            return None
        catalog = self._catalog.courses_for(Regulation(record["regulation"]), record["program"])
        return _num(sum(catalog[code][1] for code in current if code in catalog))

    def _standing(
        self, record: dict[str, Any], terms: list[dict[str, Any]]
    ) -> tuple[str | None, dict[str, Any] | None]:
        """Academic warning from the bylaw rule and the latest main-term cumulative GPA.

        ``None`` when the rule or the GPA is unknown: never guessed.
        """

        rule_lookup = getattr(self._catalog, "academic_warning_rule", None)
        rule = rule_lookup(Regulation(record["regulation"]), record["program"]) if rule_lookup else None
        main_terms = [t for t in terms if t["term"].split()[0] in {"Fall", "Spring"}]
        if rule is None or not main_terms or record.get("latest_term_unreadable"):
            return None, None
        latest = max(main_terms, key=lambda t: term_sort_key(t["term"], t["study_year"]))
        if latest.get("cumulative_gpa") is None:
            return None, None  # an older term's GPA must not stand in for the latest one
        rule_id, threshold = rule
        gpa = float(latest["cumulative_gpa"])
        reason = {"rule_id": rule_id, "cumulative_gpa": gpa, "threshold": threshold, "term": latest["term"]}
        return ("WARNING" if gpa < threshold else "GOOD"), reason

    def degree_progress(self, student_id: str) -> dict[str, Any]:
        """Per-group progress from the imported record and the program catalog (no LLM)."""

        record = self._record(student_id)
        regulation = Regulation(record["regulation"])
        catalog = self._catalog.courses_for(regulation, record["program"])
        pools = self._catalog.elective_pools(regulation, record["program"])
        taken = {c["code"]: c for c in record.get("courses", [])}
        current = set(record.get("current_courses") or [])
        hours = {code: float(credit) for code, (_, credit) in catalog.items()}

        def row(code: str) -> dict[str, Any]:
            course = taken.get(code)
            name, credit = catalog.get(code, (code, None))
            if course and code not in catalog:
                name, credit = course.get("name") or code, course.get("hours")
            return {
                "code": code,
                "name": name,
                "credits": _num(credit),
                "status": "passed" if course else "in_progress" if code in current else "not_taken",
                "grade": course.get("grade") if course else None,
            }

        groups: list[dict[str, Any]] = []
        for group in degree_groups(catalog=hours, pools=pools, passed=taken, current=current):
            # Electives list only what the student took: the full pool is in the planner.
            codes = (
                group.codes
                if group.id == "required"
                else [c for c in group.codes if c in taken or c in current]
            )
            groups.append(
                {
                    "id": group.id,
                    "unit": group.unit,
                    "required": _num(group.required),
                    "earned": _num(group.earned),
                    "in_progress": _num(group.in_progress),
                    "requires_review": not group.reviewed or group.required is None,
                    "courses": [row(code) for code in codes],
                }
            )
        placed = set(catalog).union(*(pool.codes for pool in pools))
        other = [row(code) for code in sorted(taken) if code not in placed] + [
            {
                "code": c["code"],
                "name": c.get("name") or c["code"],
                "credits": c.get("hours"),
                "status": "passed",
                "grade": None,
            }
            for c in record.get("unrecognized_courses", [])
        ]
        if other:
            groups.append(
                {
                    "id": "other",
                    "unit": "credits",
                    "required": None,
                    "earned": _num(sum(float(r["credits"] or 0) for r in other)) or 0,
                    "in_progress": 0,
                    "requires_review": True,
                    "courses": other,
                }
            )
        return {
            "regulation": regulation.value,
            "program": record["program"],
            "groups": groups,
            "history_coverage": record.get("history_coverage"),
            "authoritative": False,
            "requires_human_review": any(g["requires_review"] for g in groups)
            or record.get("history_coverage") != "COMPLETE",
        }

    def course_history(self, student_id: str) -> list[dict[str, Any]]:
        record = self._record(student_id)
        catalog = self._catalog.courses_for(Regulation(record["regulation"]), record["program"])
        term_rows = {t["term"]: t for t in record.get("terms", [])}
        by_term: dict[str, list[dict[str, Any]]] = {}
        for course in record.get("courses", []):
            fallback = catalog.get(course["code"])
            by_term.setdefault(course["term"], []).append(
                {
                    "code": course["code"],
                    "name_en": course.get("name") or (fallback[0] if fallback else course["code"]),
                    "name_ar": "",  # the SIS paste has no Arabic course names
                    "credits": course["hours"] if course.get("hours") is not None else 0,
                    "grade": course.get("grade"),
                    "status": "PASSED",
                    "attempts": [
                        {
                            "term": a["term"],
                            "grade": a["grade"],
                            "status": {"F": "FAILED", WITHDRAWN_GRADE: "WITHDRAWN"}.get(
                                a["grade"], "PASSED"
                            ),
                        }
                        for a in course.get("attempts", [])
                    ],
                }
            )
        history: list[tuple[tuple[int, int], dict[str, Any]]] = []
        for term in set(by_term) | set(term_rows):
            season, year = term.split()
            row = term_rows.get(term)
            history.append(
                (
                    term_sort_key(term, row["study_year"] if row else None),
                    {
                        "term_id": f"{season.lower()}-{year}",
                        "label_en": term,
                        "label_ar": f"{_ARABIC_SEASONS[season]} {year}",
                        "term_gpa": row["term_gpa"] if row else None,
                        "courses": sorted(by_term.get(term, []), key=lambda c: c["code"]),
                    },
                )
            )
        history.sort(key=lambda item: item[0], reverse=True)
        return [item for _, item in history]


def _name_key(name: str | None) -> str:
    return "".join(ch for ch in (name or "").casefold() if ch.isalnum())


def _latest_term(record: dict[str, Any]) -> dict[str, Any] | None:
    """The newest term, or None when the paste had a newer one we could not read."""

    if record.get("latest_term_unreadable"):
        return None
    return max(
        record.get("terms", []),
        key=lambda t: term_sort_key(t["term"], t["study_year"]),
        default=None,
    )


def _lost_courses(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """Courses of the saved record that the new one does not have."""

    keys = ("courses", "unrecognized_courses")
    kept = {c["code"] for key in keys for c in after.get(key, [])}
    return [
        {"code": c["code"], "name": c.get("name")}
        for key in keys
        for c in before.get(key, [])
        if c["code"] not in kept
    ]


def _same_plan(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return (a.get("regulation"), a.get("program")) == (b.get("regulation"), b.get("program"))


def _all_identical(rows: list[ParsedCourseRow]) -> bool:
    keys = {
        (r.bylaw, r.name, r.hours, r.term, r.last_grade, r.malformed, r.attempts) for r in rows
    }
    return len(keys) == 1
