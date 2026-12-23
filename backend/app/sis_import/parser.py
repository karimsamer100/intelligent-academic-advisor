"""Pure parser for the SIS "My Profile" page pasted with Ctrl+A / Ctrl+C.

Privacy contract: only the whitelisted fields below are ever extracted.  The
page also carries national id, phones, emails, address, birthdate, parent,
military and advisor data; none of it is read, kept or echoed.  Parse results
never contain raw lines, and errors never quote the pasted text.

The parser is tolerant of blank lines, extra spaces, trailing tabs and the
Arabic UI header lines, and never drops a course row silently: a row it cannot
read is returned as a ``malformed`` row.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace

PARSER_VERSION = "sis-paste-2"
MAX_GPA = 4.0
MAX_COURSE_HOURS = 20  # far above any real course; larger is a corrupted row

# Study-year order inside one academic year (Fall opens the year).
SEASON_ORDER = {"fall": 0, "winter": 1, "spring": 2, "summer": 3}

_TERM_RE = re.compile(r"^(Fall|Winter|Spring|Summer)\s+(\d{4})$", re.IGNORECASE)
_STUDY_YEAR_RE = re.compile(r"^(\d{4})\s*/\s*(\d{4})$")
_BYLAW_RE = re.compile(r"\bUG\s?(\d{4})\b", re.IGNORECASE)
_NUMBER = r"\d+(?:\.\d+)?"
_GPA_HOURS_RE = re.compile(rf"^({_NUMBER})\s*/\s*({_NUMBER})\s*Hours?$", re.IGNORECASE)
_PASSED_HOURS_RE = re.compile(rf"^({_NUMBER})\s*Passed\s*Hours?$", re.IGNORECASE)
_TRAINING_RE = re.compile(r"Approved\s*:\s*(\d+)", re.IGNORECASE)
_CODE_LIKE_RE = re.compile(r"^[A-Za-z]{2,6}\s?\d{1,4}\b")
_COURSE_HEADER_RE = re.compile(r"^Code\t\s*Bylaw\t\s*Name\b", re.IGNORECASE)
_TERM_HEADER_RE = re.compile(r"^Study\s+Plan\t\s*Term\t\s*Study\s+Year\b", re.IGNORECASE)
_SECTION_END_RE = re.compile(r"^(Copyright\b|Study\s+Grades\b)", re.IGNORECASE)
_ATTEMPT_HEADER_RE = re.compile(r"^Course\s+Code\t\s*Course\s+Name\t\s*Term\t\s*Grade\b", re.IGNORECASE)
_ATTEMPT_HOURS_RE = re.compile(rf"^({_NUMBER})\s*Hours?$", re.IGNORECASE)
_BYLAW_TOKEN_RE = re.compile(r"^UG\s?\d{4}$", re.IGNORECASE)
# Letter grades the SIS shows, plus P (pass/fail course).  Anything else is an
# UNKNOWN_GRADE: it is never guessed and never echoed.
KNOWN_GRADES = frozenset({"A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F", "P"})
# An approved withdrawal (bylaw rule R23-027): the student neither passed nor failed.
WITHDRAWN_GRADE = "W"
_LEVELS = frozenset({"freshmen", "freshman", "sophomore", "junior", "senior"})


@dataclass(frozen=True, slots=True)
class ParsedAttempt:
    """One line of the per-course grade sub-table (only Code, Term, Grade, GPA, Hours)."""

    line: int
    code: str  # "?" when the line is unreadable
    term: str | None  # normalized "Fall 2024"
    grade: str | None  # one of KNOWN_GRADES, else None
    grade_known: bool  # False -> the token was not a known grade (never stored)
    gpa: float | None
    hours: float | None
    readable: bool = True


@dataclass(frozen=True, slots=True)
class ParsedCourseRow:
    line: int  # 1-based line number in the pasted text
    code: str
    bylaw: str
    name: str
    hours: float | None
    last_grade: str
    term: str | None  # normalized "Fall 2024"
    malformed: bool = False
    attempts: tuple[ParsedAttempt, ...] = ()  # sub-table rows, newest first as pasted


@dataclass(frozen=True, slots=True)
class ParsedTermRow:
    term: str  # normalized "Fall 2024"
    study_year: str
    level: str
    term_gpa: float
    term_hours: float
    cumulative_gpa: float
    cumulative_hours: float
    passed_hours: float


@dataclass(frozen=True, slots=True)
class ParsedProfile:
    english_name: str | None = None
    arabic_name: str | None = None
    university_id: str | None = None
    plan_bylaw: str | None = None  # "UG2023"
    program_name: str | None = None
    training_weeks_approved: int | None = None


@dataclass(frozen=True, slots=True)
class ParsedSis:
    profile: ParsedProfile
    courses: tuple[ParsedCourseRow, ...]
    terms: tuple[ParsedTermRow, ...]
    has_courses_table: bool
    has_terms_table: bool
    malformed_term_rows: int = 0
    # The newest term row could not be read (or could not be placed), so the readable
    # rows must not stand in for the student's latest GPA.
    latest_term_unreadable: bool = False
    orphan_attempts: tuple[ParsedAttempt, ...] = ()
    warnings: tuple[str, ...] = field(default=())


def normalize_term(value: str) -> str | None:
    match = _TERM_RE.match(" ".join(value.split()))
    if match is None:
        return None
    return f"{match.group(1).capitalize()} {match.group(2)}"


def term_sort_key(term: str, study_year: str | None = None) -> tuple[int, int]:
    """Chronological key: (study-year start, season order).  Fall 2024 opens 2024/2025."""

    season, year = term.split()
    if study_year is not None:
        match = _STUDY_YEAR_RE.match(study_year)
        if match:
            return int(match.group(1)), SEASON_ORDER[season.lower()]
    start = int(year) if season.lower() == "fall" else int(year) - 1
    return start, SEASON_ORDER[season.lower()]


def normalize_course_code(code: str) -> str:
    """Canonical course code: ``ASUx`` keeps its lower-case x, others upper-case."""

    compact = "".join(code.split())
    if re.fullmatch(r"(?i)ASUX\d+", compact):
        return "ASUx" + compact[4:]
    return compact.upper()


# Direction marks a browser copies along with Arabic pages; they print as nothing.
_DIRECTION_MARKS_RE = re.compile("[\u061c\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def parse_sis_paste(text: str) -> ParsedSis:
    text = _DIRECTION_MARKS_RE.sub("", text)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    profile = _parse_profile(lines)

    courses: list[ParsedCourseRow] = []
    buckets: list[list[ParsedAttempt]] = []
    orphans: list[ParsedAttempt] = []
    terms: list[ParsedTermRow] = []
    has_courses = False
    has_terms = False
    malformed_terms = 0
    unread_terms: list[tuple[int, int] | None] = []
    in_attempts = False

    section: str | None = None
    for number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if _COURSE_HEADER_RE.match(raw.strip().replace("\xa0", " ")) or _COURSE_HEADER_RE.match(
            line
        ):
            section, has_courses, in_attempts = "courses", True, False
            continue
        if _TERM_HEADER_RE.match(line):
            section, has_terms, in_attempts = "terms", True, False
            continue
        if not line:
            continue
        if section == "courses":
            if _SECTION_END_RE.match(line):
                section = None
                in_attempts = False
                continue
            if _ATTEMPT_HEADER_RE.match(line):
                in_attempts = True
                continue
            attempt = _parse_attempt_row(number, raw)
            if attempt is None and in_attempts and not _is_course_like(raw):
                attempt = _unreadable_attempt(number, raw)
            if attempt is not None:
                if buckets and attempt.readable and courses[-1].code == attempt.code:
                    buckets[-1].append(attempt)
                else:
                    orphans.append(attempt)  # never dropped silently
                continue
            in_attempts = False
            row = _parse_course_row(number, raw)
            if row is not None:
                courses.append(row)
                buckets.append([])
        elif section == "terms":
            if line.lower().startswith("copyright"):
                section = None
                continue
            term_row = _parse_term_row(raw)
            if term_row is None:
                if "\t" in raw:
                    malformed_terms += 1
                    unread_terms.append(_unread_term_key(raw))
            else:
                terms.append(term_row)

    courses = [
        replace(course, attempts=tuple(bucket)) if bucket else course
        for course, bucket in zip(courses, buckets, strict=True)
    ]
    return ParsedSis(
        profile=profile,
        courses=tuple(courses),
        terms=tuple(terms),
        has_courses_table=has_courses,
        has_terms_table=has_terms,
        malformed_term_rows=malformed_terms,
        latest_term_unreadable=_hides_latest(unread_terms, terms),
        orphan_attempts=tuple(orphans),
    )


# --------------------------------------------------------------------- helpers
def _unread_term_key(raw: str) -> tuple[int, int] | None:
    """When an unreadable term row happened; ``None`` when even that is unknown."""

    parts = _fields(raw)
    term = next((t for t in map(normalize_term, parts) if t), None)
    year = next((p for p in parts if _STUDY_YEAR_RE.match(p)), None)
    return term_sort_key(term, year) if term else None


def _hides_latest(
    unread: list[tuple[int, int] | None], terms: list[ParsedTermRow]
) -> bool:
    if not unread:
        return False
    newest = max((term_sort_key(t.term, t.study_year) for t in terms), default=None)
    return newest is None or any(key is None or key >= newest for key in unread)


def _fields(raw: str) -> list[str]:
    parts = [part.strip() for part in raw.rstrip().split("\t")]
    if len(parts) < 4 and re.search(r"\s{2,}", raw.strip()):
        parts = [part.strip() for part in re.split(r"\s{2,}", raw.strip())]
    return parts


def _parse_profile(lines: list[str]) -> ParsedProfile:
    english = arabic = university_id = bylaw = program = None
    training: int | None = None
    for index, raw in enumerate(lines):
        line = raw.strip()
        key, sep, value = line.partition("\t")
        key, value = key.strip(), value.strip()
        if not sep:
            continue
        if key == "English Name" and english is None and value:
            english = " ".join(value.split())
        elif key == "Arabic Name" and arabic is None and value:
            arabic = " ".join(value.split())
        elif key == "Code" and university_id is None and value and "\t" not in value:
            university_id = value
        elif key == "Plan" and bylaw is None and value:
            match = _BYLAW_RE.search(value)
            if match:
                bylaw = f"UG{match.group(1)}"
                segments = [s.strip() for s in value.split(",") if s.strip()]
                program = segments[-1] if segments else None
        elif key == "Training Weeks" and training is None:
            match = _TRAINING_RE.search(value)
            if match:
                training = int(match.group(1))
    return ParsedProfile(
        english_name=english,
        arabic_name=arabic,
        university_id=university_id,
        plan_bylaw=bylaw,
        program_name=program,
        training_weeks_approved=training,
    )


def _is_course_like(raw: str) -> bool:
    parts = _fields(raw)
    return len(parts) > 1 and bool(_BYLAW_TOKEN_RE.match(parts[1].replace(" ", "")))


def _parse_attempt_row(number: int, raw: str) -> ParsedAttempt | None:
    """``Code, Name, Term, Grade, GPA, "N Hours"``; ``None`` when the line has another shape."""

    parts = _fields(raw)
    while parts and parts[-1] == "":
        parts.pop()
    if len(parts) != 6 or not parts[0] or not _CODE_LIKE_RE.match(parts[0]):
        return None
    term = normalize_term(parts[2])
    hours = _ATTEMPT_HOURS_RE.match(parts[5])
    if term is None or hours is None:
        return None
    token = parts[3].strip().upper()
    known = token in KNOWN_GRADES or token == WITHDRAWN_GRADE
    return ParsedAttempt(
        line=number,
        code=normalize_course_code(parts[0]),
        term=term,
        grade=token if known else None,
        grade_known=known,
        gpa=_number(parts[4]) if parts[4].strip() not in {"", "-"} else None,
        hours=float(hours.group(1)),
    )


def _unreadable_attempt(number: int, raw: str) -> ParsedAttempt:
    first = _fields(raw)[0] if _fields(raw) else ""
    code = normalize_course_code(first) if _CODE_LIKE_RE.match(first) else "?"
    return ParsedAttempt(number, code, None, None, False, None, None, readable=False)


def _number(value: str) -> float | None:
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _parse_course_row(number: int, raw: str) -> ParsedCourseRow | None:
    stripped = raw.strip()
    parts = _fields(raw)
    looks_like_row = len(parts) >= 7 or ("\t" in raw and _CODE_LIKE_RE.match(stripped))
    if not looks_like_row:
        if _CODE_LIKE_RE.match(stripped):
            return ParsedCourseRow(number, normalize_course_code(parts[0].split()[0]), "", "", None, "", None, True)
        return None  # UI noise between the table and the next section
    # Code, Bylaw, Name, Min Degree, Max Degree, Hours, Last Grade, Last Term
    while parts and parts[-1] == "":
        parts.pop()
    code = normalize_course_code(parts[0]) if parts and parts[0] else ""
    if len(parts) < 7 or not code:
        return ParsedCourseRow(number, code or "?", "", "", None, "", None, True)
    bylaw, name = parts[1].upper().replace(" ", ""), parts[2]
    # Min Degree may be empty or absent depending on how tabs were collapsed.
    tail = parts[-3:]
    hours = _number(tail[0])
    last_grade, last_term = tail[1], normalize_term(tail[2])
    malformed = (
        hours is None
        or not 0 <= hours <= MAX_COURSE_HOURS
        or last_term is None
        or last_grade.strip().lower() != "succeeded"
        or not bylaw
    )
    return ParsedCourseRow(
        line=number,
        code=code,
        bylaw=bylaw,
        name=name,
        hours=hours,
        last_grade=last_grade,
        term=last_term,
        malformed=malformed,
    )


def _parse_term_row(raw: str) -> ParsedTermRow | None:
    parts = _fields(raw)
    while parts and parts[-1] == "":
        parts.pop()
    if len(parts) != 7:
        return None
    _plan, term_raw, year_raw, level, term_gh, cum_gh, passed = parts
    term = normalize_term(term_raw)
    year = _STUDY_YEAR_RE.match(year_raw)
    tg, cg, ph = (
        _GPA_HOURS_RE.match(term_gh),
        _GPA_HOURS_RE.match(cum_gh),
        _PASSED_HOURS_RE.match(passed),
    )
    if not (term and year and tg and cg and ph) or level.lower() not in _LEVELS:
        return None
    if float(tg.group(1)) > MAX_GPA or float(cg.group(1)) > MAX_GPA:
        return None  # an impossible GPA: the row is reported as unreadable, not trusted
    return ParsedTermRow(
        term=term,
        study_year=f"{year.group(1)}/{year.group(2)}",
        level=level.capitalize(),
        term_gpa=float(tg.group(1)),
        term_hours=float(tg.group(2)),
        cumulative_gpa=float(cg.group(1)),
        cumulative_hours=float(cg.group(2)),
        passed_hours=float(ph.group(1)),
    )
