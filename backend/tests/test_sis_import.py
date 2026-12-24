"""GROUP 2: SIS paste import, student profile and course history."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

import app.api.deps as api_deps
from app.cli import seed_demo_students
from app.core.config import Settings
from app.core.exceptions import AppError
from app.planning.domain.academic_state import AcademicHistoryCoverage, RegistrationCoverage
from app.planning.domain.course import Program, Regulation
from app.sis_import import parser as sis_parser
from app.sis_import.errors import SisIdentityMismatchError, SisPasteInvalidError
from app.sis_import.repository import ImportedRecordStudentRepository, build_student_state
from app.sis_import.service import AcademicDataCatalog, SisImportService
from app.sis_import.store import InMemoryImportedRecordStore, SqlImportedRecordStore
from app.tools.context import ToolExecutionContext
from tests.test_chat_api import Harness

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).parent / "fixtures" / "sis_export_sample.txt"
DEMO_SIS = ROOT / "data" / "students" / "demo_sis"
SAMPLE = FIXTURE.read_text(encoding="utf-8")
# ASUx11 and ASUx48 are in the course data now (Bylaw 2023 p.41), so the shipped
# sample imports completely. Renaming those two rows to codes that exist nowhere
# keeps a realistic PARTIAL paste for the fail-closed tests.
PARTIAL_SAMPLE = SAMPLE.replace("ASUx11\tUG2023", "ZZZ911\tUG2023").replace(
    "ASUx48\tUG2023", "ZZZ948\tUG2023"
)


def expected_standing(value: str) -> str | None:
    """The standing is shown only once the bylaw warning rule is approved in the data."""

    rules = json.loads((ROOT / "data/academic/normalized/academic_rules.json").read_text(encoding="utf-8"))
    rule = next(r for r in rules if r["rule_id"] == "R23-035")
    return value if rule["approval_status"] == "APPROVED" else None


SECRET = "unit-test-secret-" + "x" * 32

# Fake PII present in the fixture.  None of it may ever leave the parser.
PII = [
    "00000000000000", "01000000000", "01000000001", "test.alpha@example.com",
    "99P0001@example.edu", "parent@example.com", "advisor@example.edu", "Test Parent",
    "Test Advisor Name", "0000/000/2000", "مدرسة تجريبية", "عنوان تجريبي",
    "2000-01-01", "Delayed", "Mechatronics Engineering.", "UEL Code",
]

PASSWORDS = {
    "99P0001": "Demo-Student-1!",
    "99P0002": "Demo-Student-2!",
    "99P0003": "Demo-Student-3!",
    "99P0004": "Demo-Student-4!",
}


class FakeCatalog:
    """Deterministic catalog: R23/CAIE with a handful of courses."""

    def __init__(self) -> None:
        self.codes = {
            "CSE121": ("Introduction to Logic Design", 2.0),
            "CSE141": ("Introduction to Computer Programming", 3.0),
            "PHM111": ("Mathematics (1)", 3.0),
        }

    def courses_for(self, regulation, program_code):
        if (regulation, program_code) == (Regulation.R23, "CAIE"):
            return dict(self.codes)
        return {}

    def elective_pools(self, regulation, program_code):
        return ()

    def required_training_weeks(self, regulation, program_code):
        return 8 if regulation is Regulation.R23 else None


def make_paste(
    rows: list[str],
    *,
    plan: str = "UG2023, Credit Hours, Computer and Artificial Intelligence Engineering",
    uid: str = "99P0001",
    terms: bool = True,
    courses_table: bool = True,
) -> str:
    out = [
        "ASUENG Dashboard", "عربي", "English Name\tTest Student Alpha",
        "Arabic Name\tطالب تجريبي ألفا", f"Code\t{uid}", f"Plan\tUndergraduate Bylaw , {plan}",
        "Training Weeks\tApproved: 4", "National ID\t00000000000000",
    ]
    if courses_table:
        out += [
            " Taken Courses",
            "Code\tBylaw\tName\tMin Degree\tMax Degree\tHours\tLast Grade\tLast Term\t",
            *rows,
        ]
    if terms:
        out += [
            " Study Grades  Success Courses",
            "Study Plan\tTerm\tStudy Year\tLevel\tTerm GPA / Hours\tCumulative GPA / Hours\tPassed Hours\t",
            "Computer and Artificial Intelligence Engineering\tSpring 2024\t2023/2024\tFreshmen"
            "\t3.15 / 8 Hours\t3.15 / 8 Hours\t8 Passed Hours\t",
        ]
    out.append("Copyright , Information Systems Unit")
    return "\n".join(out)


def row(code: str, bylaw: str = "UG2023", name: str = "Some Course", hours: str = "3",
        term: str = "Spring 2024") -> str:
    return f"{code}\t{bylaw}\t{name}\t\t100\t{hours}\tSucceeded\t{term}\t"


# ------------------------------------------------------------------ parser
def test_parser_fixture_profile_and_tables() -> None:
    parsed = sis_parser.parse_sis_paste(SAMPLE)
    p = parsed.profile
    assert (p.english_name, p.university_id, p.plan_bylaw) == ("Test Student Alpha", "99P0001", "UG2023")
    assert p.program_name == "Computer and Artificial Intelligence Engineering"
    assert p.arabic_name == "طالب تجريبي ألفا" and p.training_weeks_approved == 4
    assert len(parsed.courses) == 17 and not any(c.malformed for c in parsed.courses)
    first = parsed.courses[0]
    assert (first.code, first.bylaw, first.hours, first.term) == ("ASUx11", "UG2023", 0.0, "Summer 2025")
    assert len(parsed.terms) == 4 and parsed.malformed_term_rows == 0
    spring = parsed.terms[0]
    assert (spring.term, spring.level, spring.term_gpa, spring.term_hours) == ("Spring 2025", "Sophomore", 3.1, 9.0)
    assert (spring.cumulative_gpa, spring.cumulative_hours, spring.passed_hours) == (2.95, 46.0, 9.0)


def test_parser_result_never_holds_pii() -> None:
    blob = repr(sis_parser.parse_sis_paste(SAMPLE))
    for value in PII:
        assert value not in blob


def test_parser_tolerates_blank_lines_spaces_and_trailing_tabs() -> None:
    noisy = "\n\n".join(SAMPLE.split("\n")).replace("\t\n", "\t\t\t\n")
    noisy = "   \n" + noisy.replace("\nCSE121\t", "\n   CSE121\t")
    a, b = sis_parser.parse_sis_paste(SAMPLE), sis_parser.parse_sis_paste(noisy)
    assert [(c.code, c.hours, c.term) for c in a.courses] == [(c.code, c.hours, c.term) for c in b.courses]
    assert a.terms == b.terms and a.profile == b.profile


def test_parser_normalizes_codes_and_terms() -> None:
    parsed = sis_parser.parse_sis_paste(
        make_paste([row("cse141", term="spring   2024"), row("asux11", term="FALL 2024")])
    )
    assert [c.code for c in parsed.courses] == ["CSE141", "ASUx11"]
    assert [c.term for c in parsed.courses] == ["Spring 2024", "Fall 2024"]


@pytest.mark.parametrize(
    "bad",
    [
        "CSE141\tUG2023\tName\t\t100\tabc\tSucceeded\tSpring 2024\t",  # hours not numeric
        "CSE141\tUG2023\tName\t\t100\t3\tFailed\tSpring 2024\t",  # not Succeeded
        "CSE141\tUG2023\tName\t\t100\t3\tSucceeded\tSomeday\t",  # bad term
        "CSE141\tUG2023",  # truncated
    ],
)
def test_parser_never_drops_a_bad_row_silently(bad: str) -> None:
    parsed = sis_parser.parse_sis_paste(make_paste([bad, row("CSE121")]))
    assert [c.code for c in parsed.courses] == ["CSE141", "CSE121"]
    assert parsed.courses[0].malformed and not parsed.courses[1].malformed


def test_parser_missing_tables_and_junk() -> None:
    no_courses = sis_parser.parse_sis_paste(make_paste([], courses_table=False))
    assert not no_courses.has_courses_table and no_courses.courses == ()
    no_terms = sis_parser.parse_sis_paste(make_paste([row("CSE121")], terms=False))
    assert no_terms.has_courses_table and not no_terms.has_terms_table and no_terms.terms == ()
    junk = sis_parser.parse_sis_paste("hello\nworld\t\t\n\x00\x01 junk")
    assert junk.courses == () and junk.profile.university_id is None
    assert sis_parser.parse_sis_paste("").courses == ()


def test_term_ordering_follows_the_study_year() -> None:
    order = ["Spring 2025", "Fall 2024", "Summer 2024", "Spring 2024"]
    assert sorted(order, key=sis_parser.term_sort_key) == [
        "Spring 2024", "Summer 2024", "Fall 2024", "Spring 2025",
    ]


# ------------------------------------------------------------- validation
def svc(store=None) -> SisImportService:
    return SisImportService(catalog=FakeCatalog(), store=store or InMemoryImportedRecordStore())


def test_validation_issues_table() -> None:
    text = make_paste(
        [
            row("CSE121", hours="2"),
            row("CSE141", bylaw="UG2018"),  # R18 row in an R23 plan
            row("XYZ999"),  # not in the data
            row("PHM111"), row("PHM111"),  # identical repeat: first kept
            row("CSE141", bylaw="UG2023", hours="3"),
        ]
    )
    assert [r.issue for r in svc().validate(text).rows] == [
        None, "BYLAW_MISMATCH", "UNKNOWN_CODE", None, "DUPLICATE", None,
    ]


def test_conflicting_duplicates_are_all_excluded() -> None:
    v = svc().validate(make_paste([row("CSE121", hours="2"), row("CSE121", hours="4"), row("PHM111")]))
    assert [r.issue for r in v.rows] == ["DUPLICATE", "DUPLICATE", None]
    assert v.history_coverage == "PARTIAL"


def test_clean_import_is_complete_and_partial_when_issues() -> None:
    assert svc().validate(make_paste([row("CSE121")])).history_coverage == "COMPLETE"
    # A readable course we do not model affects only itself ...
    assert svc().validate(make_paste([row("NOPE1", name="Pottery")])).history_coverage == "COMPLETE"
    # ... unless its name is a known course (maybe renamed) or cannot be read.
    renamed = make_paste([row("NOPE1", name="introduction to logic-design")])
    assert svc().validate(renamed).history_coverage == "PARTIAL"
    assert svc().validate(make_paste([row("NOPE1", name="")])).history_coverage == "PARTIAL"


@pytest.mark.parametrize("hours", ["nan", "inf", "900"])
def test_impossible_hours_are_not_imported(hours: str) -> None:
    preview = svc().preview(make_paste([row("CSE121", hours=hours)]))
    assert preview["rows"][0]["issue"] == "MALFORMED_ROW" and preview["history_coverage"] == "PARTIAL"


@pytest.mark.parametrize(
    "paste",
    [
        "",  # empty paste
        "junk only\nnothing here",
        make_paste([row("CSE121")], plan="UG2023, Some Unknown Engineering"),  # unknown program
        make_paste([row("CSE121")], plan="UG2018, Computer and Artificial Intelligence Engineering"),
        make_paste([row("CSE121")], plan="UG2030, Computer and Artificial Intelligence Engineering"),
        make_paste([], courses_table=False),  # no course table at all
    ],
)
def test_unusable_pastes_fail_closed_with_422(paste: str) -> None:
    with pytest.raises(AppError) as err:
        svc().validate(paste)
    assert err.value.status_code == 422
    assert "99P0001" not in err.value.message and "Alpha" not in err.value.message


def test_r18_plan_never_borrows_r23_courses() -> None:
    class Both(FakeCatalog):
        def courses_for(self, regulation, program_code):
            if (regulation, program_code) == (Regulation.R18, "CESS"):
                return {"PHM012": ("Mathematics (1)", 3.0)}
            return super().courses_for(regulation, program_code)

    plan = "UG2018, Computer Engineering and Software Systems"
    v = SisImportService(catalog=Both(), store=InMemoryImportedRecordStore()).validate(
        make_paste([row("PHM012", bylaw="UG2018"), row("CSE121", bylaw="UG2018")], plan=plan)
    )
    assert (v.regulation, v.program_code) == (Regulation.R18, "CESS")
    assert [r.issue for r in v.rows] == [None, "UNKNOWN_CODE"]


def test_preview_contract_shape_and_no_grade() -> None:
    preview = svc().preview(make_paste([row("CSE121", name="Introduction to Logic Design", hours="2")]))
    assert set(preview) == {"rows", "terms_found", "issues_count", "history_coverage", "credits_check", "missing_courses", "profile", "terms"}
    assert [dict(r, line=0) for r in preview["rows"]] == [
        {"line": 0, "code": "CSE121", "name": "Introduction to Logic Design",
         "term": "Spring 2024", "grade": None, "credits": 2,
         "issue": "MISSING_GRADE", "severity": "info", "attempts_count": 0, "blocks_answers": False}  # v1: no sub-table
    ]
    assert preview["rows"][0]["line"] > 0
    assert preview["profile"]["plan"]["program_code"] == "CAIE"
    assert preview["profile"]["cumulative_gpa"] == 3.15 and preview["profile"]["level"] == "Freshmen"
    assert preview["terms"][0]["passed_hours"] == 8
    # The SIS total does not match the one course in this paste: the student is told.
    check = preview["credits_check"]
    assert check["counted_hours"] == 2 and check["matches"] is False


def test_identity_mismatch_is_refused_without_echo() -> None:
    with pytest.raises(SisIdentityMismatchError) as err:
        svc().validate(make_paste([row("CSE121")], uid="99P0001"), expected_university_id="99P0002")
    assert "99P000" not in err.value.message


def test_confirm_stores_only_the_whitelist() -> None:
    store = InMemoryImportedRecordStore()
    service = svc(store=store)
    assert service.confirm("S-1", make_paste([row("CSE121", hours="2"), row("NOPE1")])) is True
    record = store.get_active("S-1").record
    blob = json.dumps(record, ensure_ascii=False)
    for value in PII:
        assert value not in blob
    assert [c["code"] for c in record["courses"]] == ["CSE121"]  # the unknown code is not imported
    assert record["history_coverage"] == "COMPLETE" and record["excluded_rows"] == 1
    assert [c["code"] for c in record["unrecognized_courses"]] == ["NOPE1"]
    assert set(record) == {
        "parser_version", "regulation", "program", "profile", "courses", "terms",
        "history_coverage", "excluded_rows", "credits_check", "unrecognized_courses", "latest_term_unreadable",
        "current_courses",
        "planned_courses",
    }
    # same paste again: idempotent; a changed paste supersedes
    assert service.confirm("S-1", make_paste([row("CSE121", hours="2"), row("NOPE1")])) is False
    shorter = make_paste([row("CSE121", hours="2")])
    assert service.confirm("S-1", shorter, accept_missing_courses=True) is True
    assert store.superseded_count == 1


# ------------------------------------------------- student state overlay
def test_student_state_from_import() -> None:
    store = InMemoryImportedRecordStore()
    svc(store=store).confirm("S-1", make_paste([row("CSE121", hours="2"), row("PHM111")]))
    state = build_student_state("S-1", store.get_active("S-1").record)
    assert sorted(c.course_code for c in state.passed_courses) == ["CSE121", "PHM111"]
    assert state.current_courses == frozenset()
    assert state.registration_coverage is RegistrationCoverage.UNAVAILABLE  # never COMPLETE
    assert state.history_coverage is AcademicHistoryCoverage.COMPLETE
    assert (state.gpa, state.earned_credit_hours, state.academic_level) == (3.15, 8, "Freshmen")
    assert state.academic_standing is None
    assert all(a.grade is None and a.passed for a in state.course_attempts)
    assert {a.term for a in state.course_attempts} == {"Spring"}
    assert state.regulation is Regulation.R23


def test_overlay_falls_back_to_base_for_students_without_import() -> None:
    class Base:
        def get_student_state(self, student_id):
            return ("base", student_id)

    store = InMemoryImportedRecordStore()
    svc(store=store).confirm("S-1", make_paste([row("CSE121")]))
    repo = ImportedRecordStudentRepository(Base(), store)
    assert repo.get_student_state("S-2") == ("base", "S-2")
    assert repo.get_student_state("S-1").student_id == "S-1"


# ------------------------------------------------------------------- API
STUDENTS_JSON = ROOT / "data" / "students" / "students.json"


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(
        monkeypatch, auth_mode="demo", auth_secret=SECRET, dev_student_id=None,
        student_data_path=STUDENTS_JSON,
    )


def headers(h: Harness, account_id: str) -> dict[str, str]:
    r = h.client.post(
        "/api/v1/auth/sign-in",
        json={"role": "student", "account_id": account_id, "password": PASSWORDS[account_id]},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def paste_for(code: str) -> str:
    return (DEMO_SIS / f"{code}.txt").read_text(encoding="utf-8")


PREVIEW, CONFIRM = "/api/v1/student/record/preview", "/api/v1/student/record/confirm"
PROFILE, HISTORY, SUMMARY = (
    "/api/v1/student/profile", "/api/v1/student/course-history", "/api/v1/student/summary",
)


def test_preview_saves_nothing_and_confirm_204(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    pre = demo.client.post(PREVIEW, json={"text": SAMPLE}, headers=h)
    assert pre.status_code == 200, pre.text
    body = pre.json()
    assert body["terms_found"] == 4 and body["history_coverage"] in {"COMPLETE", "PARTIAL"}
    assert all(r["grade"] is None for r in body["rows"])
    assert demo.client.get(PROFILE, headers=h).status_code == 404  # nothing saved
    done = demo.client.post(CONFIRM, json={"text": SAMPLE}, headers=h)
    assert done.status_code == 204 and done.content == b""
    assert demo.client.get(PROFILE, headers=h).status_code == 200


def test_first_sign_in_flips_after_confirm(demo: Harness) -> None:
    def first(account: str) -> bool:
        r = demo.client.post(
            "/api/v1/auth/sign-in",
            json={"role": "student", "account_id": account, "password": PASSWORDS[account]},
        )
        return r.json()["account"]["first_sign_in"]

    assert first("99P0001") is True
    demo.client.post(CONFIRM, json={"text": SAMPLE}, headers=headers(demo, "99P0001"))
    assert first("99P0001") is False and first("99P0004") is True


def test_profile_and_course_history(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    demo.client.post(CONFIRM, json={"text": SAMPLE}, headers=h)
    profile = demo.client.get(PROFILE, headers=h).json()
    assert profile["display_name"] == "Test Student Alpha" and profile["first_name"] == "Test"
    assert profile["university_id"] == "99P0001" and profile["level"] == "Sophomore"
    assert profile["gpa"] == 2.95
    assert profile["academic_standing"] == expected_standing("GOOD") and profile["credits_in_progress"] is None
    reason = profile["standing_reason"]
    if profile["academic_standing"] is None:
        assert reason is None
    else:
        assert reason["rule_id"] == "R23-035" and reason["threshold"] == 2.0
        assert reason["cumulative_gpa"] == 2.95
    ft = profile["field_training"]
    assert ft["weeks_completed"] == 4 and ft["opens_at_credits"] is None
    assert ft["weeks_required"] in (None, 8) and ft["status"] in (None, "DONE")

    history = demo.client.get(HISTORY, headers=h).json()
    # Summer 2025 holds ASUx11 (0 CH), now a known course, so it is imported too.
    assert [t["label_en"] for t in history] == [
        "Summer 2025", "Spring 2025", "Fall 2024", "Summer 2024", "Spring 2024",
    ]
    assert [c["code"] for c in history[0]["courses"]] == ["ASUx11"]
    spring25 = history[1]
    assert spring25["term_gpa"] == 3.1 and spring25["label_ar"] == "ربيع 2025"
    assert spring25["term_id"] == "spring-2025"
    assert [c["code"] for c in spring25["courses"]] == ["CSE244", "PHM213"]
    assert spring25["courses"][0] == {
        "code": "CSE244", "name_en": "Database Systems Design", "name_ar": "",
        "credits": 3, "grade": None, "status": "PASSED", "attempts": [],
    }


def test_no_import_means_404_not_a_guess(demo: Harness) -> None:
    h = headers(demo, "99P0004")
    assert demo.client.get(PROFILE, headers=h).status_code == 404
    assert demo.client.get(HISTORY, headers=h).status_code == 404
    assert demo.client.get(SUMMARY, headers=h).status_code == 404


def test_requires_identity_and_student_role(demo: Harness) -> None:
    for method, url in [("post", PREVIEW), ("post", CONFIRM), ("get", PROFILE), ("get", HISTORY)]:
        kwargs = {"json": {"text": SAMPLE}} if method == "post" else {}
        assert getattr(demo.client, method)(url, **kwargs).status_code == 401
    token = demo.client.post(
        "/api/v1/auth/sign-in",
        json={"role": "advisor", "account_id": "ST-0217", "password": "Demo-Advisor-1!"},
    ).json()["token"]
    r = demo.client.post(PREVIEW, json={"text": SAMPLE}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_student_cannot_import_someone_elses_profile(demo: Harness) -> None:
    r = demo.client.post(CONFIRM, json={"text": SAMPLE}, headers=headers(demo, "99P0002"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "SIS_IDENTITY_MISMATCH"
    assert demo.client.get(PROFILE, headers=headers(demo, "99P0002")).status_code == 404


def test_body_cannot_choose_the_student(demo: Harness) -> None:
    r = demo.client.post(
        CONFIRM, json={"text": SAMPLE, "student_id": "DEMO-STUDENT-002"}, headers=headers(demo, "99P0001")
    )
    assert r.status_code == 422  # extra fields are refused


def test_size_limit_413(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    big = SAMPLE + ("x" * (100 * 1024))
    for url in (PREVIEW, CONFIRM):
        r = demo.client.post(url, json={"text": big}, headers=h)
        assert r.status_code == 413 and r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    # at the limit it is parsed (and rejected as "not a SIS page"), not 413
    assert demo.client.post(PREVIEW, json={"text": "x" * (100 * 1024)}, headers=h).status_code == 422


def test_confirm_reparses_and_ignores_any_preview_rows(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    r = demo.client.post(CONFIRM, json={"text": SAMPLE, "rows": [{"code": "CSE999"}]}, headers=h)
    assert r.status_code == 422  # client-supplied rows are not accepted at all
    assert demo.client.post(CONFIRM, json={"text": SAMPLE}, headers=h).status_code == 204
    codes = {c["code"] for t in demo.client.get(HISTORY, headers=h).json() for c in t["courses"]}
    assert "CSE999" not in codes and "CSE121" in codes


def test_import_with_issues_is_partial_and_rows_are_excluded(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    pre = demo.client.post(PREVIEW, json={"text": PARTIAL_SAMPLE}, headers=h).json()
    issues = {r["code"]: r["issue"] for r in pre["rows"] if r["severity"] == "error"}
    assert issues and set(issues.values()) == {"UNKNOWN_CODE"} and pre["history_coverage"] == "PARTIAL"
    assert pre["issues_count"] == len(issues)
    demo.client.post(CONFIRM, json={"text": PARTIAL_SAMPLE}, headers=h)
    imported = {c["code"] for t in demo.client.get(HISTORY, headers=h).json() for c in t["courses"]}
    assert imported.isdisjoint(issues) and len(imported) == 17 - len(issues)


def test_degree_audit_and_eligibility_use_the_import(demo: Harness) -> None:
    h_b, h_g = headers(demo, "99P0002"), headers(demo, "99P0003")
    demo.client.post(CONFIRM, json={"text": paste_for("99P0002")}, headers=h_b)
    demo.client.post(CONFIRM, json={"text": paste_for("99P0003")}, headers=h_g)
    summary_b = demo.client.get(SUMMARY, headers=h_b).json()
    summary_g = demo.client.get(SUMMARY, headers=h_g).json()
    assert summary_b["student_id"] == "DEMO-STUDENT-002" and summary_g["student_id"] == "DEMO-STUDENT-003"
    assert summary_b["regulation"] == "R23" and summary_b["program"] == "CAIE"
    assert summary_b["passed_courses_count"] == 56 and summary_g["passed_courses_count"] == 14
    assert set(summary_g["passed_courses"]) < set(summary_b["passed_courses"])
    assert summary_b["current_courses"] == [] and summary_b["authoritative"] is False
    assert summary_g["credits"]["completed"] == 39 and summary_b["credits"]["completed"] > 100
    assert summary_b["degree_audit"]["status"] is not None
    assert summary_b["credits"]["completed"] > summary_g["credits"]["completed"]

    # eligibility goes through the same overlay repository
    from app.tools.eligibility import CheckCourseEligibilityTool

    static = demo.app.state.advisor_static_dependencies
    tool = CheckCourseEligibilityTool(
        student_repository=static.student_repository,
        academic_data=static.academic_data,
        planning_service=static.planning_service,
    )
    decisions = {}
    for student_id in ("DEMO-STUDENT-002", "DEMO-STUDENT-003"):
        out = tool.execute({"course_code": "CSE341"}, ToolExecutionContext(student_id=student_id))
        decisions[student_id] = json.dumps(out, sort_keys=True, default=str)
    assert decisions["DEMO-STUDENT-002"] != decisions["DEMO-STUDENT-003"]


def test_partial_import_fails_closed_in_the_engine(demo: Harness) -> None:
    """A paste with codes missing from the course data -> PARTIAL.

    The planning engine then treats every pass status as UNKNOWN (never as
    passed), so the summary lists no passed courses and asks for human review.
    """

    h = headers(demo, "99P0001")
    demo.client.post(CONFIRM, json={"text": PARTIAL_SAMPLE}, headers=h)
    summary = demo.client.get(SUMMARY, headers=h).json()
    assert summary["passed_courses"] == [] and summary["requires_human_review"] is True
    assert summary["credits"]["completed"] == 46  # from the Study Grades row
    state = demo.app.state.advisor_static_dependencies.student_repository.get_student_state("DEMO-STUDENT-001")
    assert state.history_coverage is AcademicHistoryCoverage.PARTIAL
    assert len(state.course_attempts) == 15 and state.registration_coverage is RegistrationCoverage.UNAVAILABLE


def test_other_students_are_unaffected_by_an_import(demo: Harness) -> None:
    demo.client.post(CONFIRM, json={"text": SAMPLE}, headers=headers(demo, "99P0001"))
    assert demo.client.get(PROFILE, headers=headers(demo, "99P0002")).status_code == 404
    static = demo.app.state.advisor_static_dependencies
    fixture_state = static.student_repository.get_student_state("DEV-STUDENT-001")
    assert fixture_state is not None and len(fixture_state.passed_courses) == 2  # JSON fixture
    assert static.student_repository.get_student_state("DEMO-STUDENT-002") is None


def test_off_mode_import_for_dev_student(monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(monkeypatch, student_data_path=STUDENTS_JSON, dev_student_id="DEV-STUDENT-001")  # AUTH_MODE=off
    assert h.client.get(SUMMARY).json()["passed_courses_count"] == 2  # the JSON fixture
    assert h.client.post(CONFIRM, json={"text": paste_for("99P0003")}).status_code == 204
    assert h.client.get(PROFILE).json()["university_id"] == "99P0003"
    summary = h.client.get(SUMMARY).json()
    assert summary["passed_courses_count"] == 14  # the import replaced the 2-course fixture


# ---------------------------------------------------------------- privacy
def test_pii_never_in_any_response_or_log(demo: Harness, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    h = headers(demo, "99P0001")
    unsupported = SAMPLE.replace("Computer and Artificial Intelligence Engineering\n", "Nope\n")
    calls = [
        ("post", PREVIEW, {"json": {"text": SAMPLE}}),
        ("post", CONFIRM, {"json": {"text": SAMPLE}}),
        ("get", PROFILE, {}),
        ("get", HISTORY, {}),
        ("get", SUMMARY, {}),
        ("post", PREVIEW, {"json": {"text": unsupported}}),
        ("post", CONFIRM, {"json": {"text": SAMPLE, "x": 1}}),
        ("post", CONFIRM, {"json": {"text": paste_for("99P0002")}}),  # not this account's profile
        ("post", PREVIEW, {"json": {"text": 5}}),
    ]
    texts: list[str] = []
    for method, url, kwargs in calls:
        texts.append(getattr(demo.client, method)(url, headers=h, **kwargs).text)
    texts.append(demo.client.post(CONFIRM, json={"text": SAMPLE}).text)  # no token
    texts.append("\n".join(r.getMessage() for r in caplog.records))
    store = demo.app.state.advisor_static_dependencies.imported_record_store
    texts.append(json.dumps(store.get_active("DEMO-STUDENT-001").record, ensure_ascii=False))
    everything = "\n".join(texts)
    for value in PII:
        assert value not in everything, value
    assert "Taken Courses" not in everything and "Study Grades" not in everything


# ------------------------------------------------------- real academic data
def test_real_data_issues_are_exactly_the_codes_missing_from_the_data(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    pre = demo.client.post(PREVIEW, json={"text": SAMPLE}, headers=h).json()
    static = demo.app.state.advisor_static_dependencies
    in_data = {
        c.identity.course_code
        for c in static.academic_data.list_courses(regulation=Regulation.R23, program=Program("CAIE"))
    }
    flagged = {r["code"] for r in pre["rows"] if r["issue"] == "UNKNOWN_CODE"}
    assert flagged == {r["code"] for r in pre["rows"]} - in_data


def test_demo_pastes_are_valid_and_consistent(demo: Harness) -> None:
    for code, expect_gpa in [("99P0001", 2.95), ("99P0002", 3.05), ("99P0003", 1.85)]:
        h = headers(demo, code)
        assert demo.client.post(CONFIRM, json={"text": paste_for(code)}, headers=h).status_code == 204
        assert demo.client.get(PROFILE, headers=h).json()["gpa"] == expect_gpa
    near = demo.client.get(SUMMARY, headers=headers(demo, "99P0002")).json()
    assert near["credits"]["completed"] > 100
    h3 = headers(demo, "99P0003")
    pre = demo.client.post(PREVIEW, json={"text": paste_for("99P0003")}, headers=h3).json()
    assert pre["issues_count"] == 0 and pre["history_coverage"] == "COMPLETE"


# --------------------------------------------------- migration + SQL store
def _sqlite_engine():
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def _load_migration(pattern: str):
    import importlib.util

    path = next((Path(__file__).resolve().parents[1] / "alembic" / "versions").glob(pattern))
    spec = importlib.util.spec_from_file_location("mig_" + pattern[1:5], path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_0004_up_down_and_models_match() -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect

    from app.db.base import Base

    mig = _load_migration("*0004*.py")
    assert (mig.revision, mig.down_revision) == ("0004", "0003")
    engine = _sqlite_engine()
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mig.upgrade()
        assert "student_imported_records" in inspect(conn).get_table_names()
        # the ORM model and the migration describe the same table
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        relevant = [d for d in diff if "student_imported_records" in repr(d)]
        assert relevant == [], relevant
        cols = {c["name"]: c for c in inspect(conn).get_columns("student_imported_records")}
        assert set(cols) == {"id", "student_id", "imported_at", "parsed", "parser_version", "superseded"}
        assert not cols["parsed"]["nullable"] and not cols["superseded"]["nullable"]
        indexes = {i["name"]: i for i in inspect(conn).get_indexes("student_imported_records")}
        assert indexes["uq_student_imported_records_active"]["unique"]
        with Operations.context(MigrationContext.configure(conn)):
            mig.downgrade()
        assert "student_imported_records" not in inspect(conn).get_table_names()


def test_alembic_chain_keeps_0004_after_0003() -> None:
    import re

    versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    revs: dict[str, str | None] = {}
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        rev = re.search(r'^revision[^=]*=\s*"(\w+)"', text, re.M).group(1)
        down = re.search(r'^down_revision[^=]*=\s*(?:"(\w+)"|None)', text, re.M).group(1)
        revs[rev] = down
    heads = set(revs) - {d for d in revs.values() if d}
    assert heads == {"0007"} and revs["0004"] == "0003"


def test_sql_store_supersedes_never_deletes_and_one_active_row() -> None:
    from sqlalchemy import func, select
    from sqlalchemy.orm import sessionmaker

    from app.db.base import Base
    from app.db.models.student_record import StudentImportedRecordRow

    engine = _sqlite_engine()
    Base.metadata.create_all(engine, tables=[Base.metadata.tables["student_imported_records"]])
    store = SqlImportedRecordStore(sessionmaker(bind=engine, expire_on_commit=False))
    service = svc(store=store)
    assert not store.has_active("S-1")
    assert service.confirm("S-1", make_paste([row("CSE121", hours="2")])) is True
    assert service.confirm("S-1", make_paste([row("CSE121", hours="2")])) is False  # unchanged
    assert service.confirm("S-1", make_paste([row("CSE121", hours="2"), row("PHM111")])) is True
    service.confirm("S-2", make_paste([row("CSE141")]))
    with sessionmaker(bind=engine)() as db:
        total = db.scalar(select(func.count()).select_from(StudentImportedRecordRow))
        active = db.scalar(
            select(func.count()).select_from(StudentImportedRecordRow)
            .where(StudentImportedRecordRow.superseded.is_(False))
        )
    assert (total, active) == (3, 2)
    assert [c["code"] for c in store.get_active("S-1").record["courses"]] == ["CSE121", "PHM111"]
    assert [c["code"] for c in store.get_active("S-2").record["courses"]] == ["CSE141"]


# ------------------------------------------------------------------- seed
def test_seed_dry_run_apply_and_idempotent() -> None:
    from app.orchestration.composition import build_advisor_static_dependencies

    deps = build_advisor_static_dependencies(
        Settings(_env_file=None, app_env="test", student_data_path=STUDENTS_JSON)
    )
    store = InMemoryImportedRecordStore()
    kwargs = dict(
        accounts_path=ROOT / "data" / "students" / "demo_accounts.json",
        sis_dir=DEMO_SIS,
        catalog=AcademicDataCatalog(deps.academic_data),
        store=store,
    )
    lines: list[str] = []
    assert seed_demo_students.seed(**kwargs, apply=False, out=lines.append) == 0
    assert not store.has_active("DEMO-STUDENT-001")
    assert sum("would import" in line for line in lines) == 3
    lines.clear()
    assert seed_demo_students.seed(**kwargs, apply=True, out=lines.append) == 0
    assert [store.has_active(f"DEMO-STUDENT-00{i}") for i in (1, 2, 3, 4)] == [True, True, True, False]
    assert sum(": imported" in line for line in lines) == 3
    lines.clear()
    assert seed_demo_students.seed(**kwargs, apply=True, out=lines.append) == 0
    assert sum("unchanged" in line for line in lines) == 3 and store.superseded_count == 0
    assert any("stays empty" in line for line in lines)
    for value in PII:
        assert value not in "\n".join(lines)


def test_seed_apply_refuses_the_memory_backend(capsys: pytest.CaptureFixture[str]) -> None:
    code = seed_demo_students.main(["--apply"], settings=Settings(_env_file=None, app_env="test"))
    assert code == 2 and "postgres" in capsys.readouterr().err


def test_empty_paste_message_is_generic() -> None:
    with pytest.raises(SisPasteInvalidError) as err:
        svc().validate("")
    assert "SIS" in err.value.message


# ======================================================================
# GROUP 2B: SIS format v2 (grades + earlier attempts)
# ======================================================================
FIXTURE_V2 = Path(__file__).parent / "fixtures" / "sis_export_sample_v2.txt"
SAMPLE_V2 = FIXTURE_V2.read_text(encoding="utf-8")
HEADER = "Course Code\tCourse Name\tTerm\tGrade\tGPA\tCredit Hours"


def sub(code: str, term: str, grade: str, gpa: str = "3", hours: str = "3 Hours", name: str = "N") -> str:
    return f"{code}\t{name}\t{term}\t{grade}\t{gpa}\t{hours}"


def block(course_row: str, *attempts: str) -> list[str]:
    return [course_row, HEADER, *attempts] if attempts else [course_row]


def test_v2_fixture_parses_attempts_and_v1_still_parses_without() -> None:
    parsed = sis_parser.parse_sis_paste(SAMPLE_V2)
    assert sis_parser.PARSER_VERSION == "sis-paste-2"
    assert not parsed.orphan_attempts and not any(c.malformed for c in parsed.courses)
    by_code = {c.code: c for c in parsed.courses}
    p213 = by_code["PHM213"]
    assert [(a.term, a.grade) for a in p213.attempts] == [("Spring 2025", "C"), ("Fall 2024", "F")]
    assert p213.attempts[1].hours == 3.0 and p213.attempts[1].gpa == 0.0
    p = by_code["ASUx11"].attempts[0]
    assert (p.grade, p.gpa, p.hours) == ("P", None, 0.0)
    assert all(c.attempts for c in parsed.courses)
    assert all(not c.attempts for c in sis_parser.parse_sis_paste(SAMPLE).courses)  # v1: none


def test_v2_parser_result_never_holds_pii() -> None:
    blob = repr(sis_parser.parse_sis_paste(SAMPLE_V2))
    for value in PII:
        assert value not in blob


def test_v2_validation_grades_retake_and_p_grade() -> None:
    v = svc().validate(
        make_paste(
            block(row("CSE121", hours="2"), sub("CSE121", "Spring 2024", "B-", "2.7", "2 Hours"))
            + block(
                row("CSE141", term="Spring 2025"),
                sub("CSE141", "Spring 2025", "B"),
                sub("CSE141", "Fall 2024", "F", "0"),
            )
            + block(row("PHM111", hours="0"), sub("PHM111", "Spring 2024", "P", "-", "0 Hours"))
        )
    )
    assert [r.issue for r in v.rows] == [None, None, None]
    assert [r.grade for r in v.rows] == ["B-", "B", "P"]
    assert [r.attempts_count for r in v.rows] == [1, 2, 1]
    retake = v.rows[1]
    assert [(a["term"], a["grade"]) for a in retake.earlier] == [("Fall 2024", "F")]
    assert v.history_coverage == "COMPLETE"


def test_v2_mixed_expanded_and_not_expanded_courses() -> None:
    text = make_paste(
        block(row("CSE121", hours="2"), sub("CSE121", "Spring 2024", "A", "4", "2 Hours"))
        + [row("CSE141")]  # not expanded
    )
    v = svc().validate(text)
    assert [r.grade for r in v.rows] == ["A", None]
    assert v.history_coverage == "COMPLETE" and v.issues_count == 0  # MISSING_GRADE is info only
    pre = svc().preview(text)
    assert [(r["issue"], r["severity"], r["grade"], r["attempts_count"]) for r in pre["rows"]] == [
        (None, None, "A", 1), ("MISSING_GRADE", "info", None, 0),
    ]
    assert pre["issues_count"] == 0


def test_v2_orphan_attempts_are_reported_never_dropped() -> None:
    cases = [
        # attempt for a code that is not the preceding course row
        block(row("CSE121", hours="2"), sub("CSE141", "Spring 2024", "A")),
        # attempt rows before any course row
        [HEADER, sub("CSE121", "Spring 2024", "A")],
        # unreadable line inside a sub-table
        block(row("CSE121", hours="2"), "CSE121\tonly\ttwo"),
    ]
    for rows in cases:
        v = svc().validate(make_paste(rows))
        assert len(v.orphans) == 1, rows
        assert v.history_coverage == "PARTIAL" and v.issues_count == 1
        pre = svc().preview(make_paste(rows))
        assert [r["issue"] for r in pre["rows"]].count("ORPHAN_ATTEMPT") == 1
        assert pre["rows"][-1]["severity"] == "error"


def test_v2_unknown_grade_token_is_flagged_and_never_echoed() -> None:
    text = make_paste(
        block(row("CSE121", hours="2"), sub("CSE121", "Spring 2024", "Z9", "2", "2 Hours"))
        + block(
            row("CSE141"),
            sub("CSE141", "Spring 2024", "B"),
            sub("CSE141", "Fall 2023", "Q?"),
        )
    )
    v = svc().validate(text)
    assert [r.grade for r in v.rows] == [None, "B"]  # unknown final -> null, never guessed
    assert [r.unknown_grade for r in v.rows] == [True, True]
    assert v.history_coverage == "PARTIAL"
    pre = svc().preview(text)
    assert [r["issue"] for r in pre["rows"]] == ["UNKNOWN_GRADE", "UNKNOWN_GRADE"]
    assert "Z9" not in json.dumps(pre) and "Q?" not in json.dumps(pre)
    store = InMemoryImportedRecordStore()
    svc(store=store).confirm("S-1", text)
    record = store.get_active("S-1").record
    assert [c["code"] for c in record["courses"]] == ["CSE121", "CSE141"]  # still imported
    assert "Z9" not in json.dumps(record) and "Q?" not in json.dumps(record)
    assert record["courses"][1]["attempts"] == []


def test_v2_final_f_on_a_succeeded_course_is_not_trusted() -> None:
    v = svc().validate(make_paste(block(row("CSE121", hours="2"), sub("CSE121", "Spring 2024", "F", "0"))))
    assert v.rows[0].grade is None and v.rows[0].unknown_grade
    assert v.history_coverage == "PARTIAL"


def test_v2_stored_record_shape_and_planning_attempts() -> None:
    store = InMemoryImportedRecordStore()
    text = make_paste(
        block(
            row("CSE141", term="Spring 2025"),
            sub("CSE141", "Spring 2025", "B", "3"),
            sub("CSE141", "Fall 2024", "F", "0"),
        )
        + block(row("CSE121", hours="2"), sub("CSE121", "Spring 2024", "A-", "3.7", "2 Hours"))
    )
    svc(store=store).confirm("S-1", text)
    record = store.get_active("S-1").record
    assert record["parser_version"] == "sis-paste-2"
    assert set(record) == {
        "parser_version", "regulation", "program", "profile", "courses", "terms",
        "history_coverage", "excluded_rows", "credits_check", "unrecognized_courses", "latest_term_unreadable",
        "current_courses",
        "planned_courses",
    }
    assert record["courses"][0]["grade"] == "B" and record["courses"][0]["grade_source"] == "sis"
    assert record["courses"][0]["attempts"] == [
        {"term": "Fall 2024", "grade": "F", "gpa": 0.0, "hours": 3}
    ]
    state = build_student_state("S-1", record)
    cid = next(c for c in state.passed_courses if c.course_code == "CSE141")
    attempts = sorted((a for a in state.course_attempts if a.course == cid), key=lambda a: a.attempt_number)
    assert [(a.attempt_number, a.grade, a.passed, a.failed) for a in attempts] == [
        (1, "F", False, True), (2, "B", True, False),
    ]
    assert [a.outcome.value for a in attempts] == ["FAILED", "PASSED"]
    assert cid in state.failed_courses and cid in state.passed_courses  # failed once, then passed
    assert state.history_coverage is AcademicHistoryCoverage.COMPLETE
    assert state.registration_coverage is RegistrationCoverage.UNAVAILABLE
    assert state.current_courses == frozenset()


def test_v1_import_still_has_null_grades_and_single_attempts() -> None:
    store = InMemoryImportedRecordStore()
    svc(store=store).confirm("S-1", make_paste([row("CSE121", hours="2")]))
    state = build_student_state("S-1", store.get_active("S-1").record)
    assert [(a.attempt_number, a.grade) for a in state.course_attempts] == [(1, None)]
    # a record stored by the v1 parser (no grade/attempts keys) still loads
    old = {
        "parser_version": "sis-paste-1", "regulation": "R23", "program": "CAIE",
        "profile": {}, "terms": [], "history_coverage": "COMPLETE", "excluded_rows": 0,
        "courses": [{"code": "CSE121", "name": "x", "hours": 2, "term": "Spring 2024", "bylaw": "UG2023"}],
    }
    assert [a.grade for a in build_student_state("S-1", old).course_attempts] == [None]


def test_v2_duplicate_rows_with_different_grades_conflict() -> None:
    v = svc().validate(
        make_paste(
            block(row("CSE121", hours="2"), sub("CSE121", "Spring 2024", "A", "4", "2 Hours"))
            + block(row("CSE121", hours="2"), sub("CSE121", "Spring 2024", "B", "3", "2 Hours"))
        )
    )
    assert [r.issue for r in v.rows] == ["DUPLICATE", "DUPLICATE"]


def test_v2_tolerates_blank_lines_and_extra_spaces() -> None:
    noisy = "\n\n".join(SAMPLE_V2.split("\n")).replace("\t\n", "\t\t\t\n")
    a, b = sis_parser.parse_sis_paste(SAMPLE_V2), sis_parser.parse_sis_paste(noisy)
    assert [(c.code, [(x.term, x.grade) for x in c.attempts]) for c in a.courses] == [
        (c.code, [(x.term, x.grade) for x in c.attempts]) for c in b.courses
    ]
    assert not b.orphan_attempts


# ---- end to end on the real academic data ----------------------------
def test_v2_fixture_end_to_end(demo: Harness) -> None:
    h = headers(demo, "99P0001")
    pre = demo.client.post(PREVIEW, json={"text": SAMPLE_V2}, headers=h)
    assert pre.status_code == 200
    body = pre.json()
    assert all(r["issue"] != "MISSING_GRADE" for r in body["rows"])
    assert not [r for r in body["rows"] if r["issue"] in {"ORPHAN_ATTEMPT", "UNKNOWN_GRADE"}]
    graded = {r["code"]: r for r in body["rows"]}
    assert graded["PHM213"]["grade"] == "C" and graded["PHM213"]["attempts_count"] == 2
    # ASUx11 (0 CH, Bylaw 2023 p.41) is a known course now: imported with its "P" grade row.
    assert graded["ASUx11"]["issue"] is None
    assert demo.client.post(CONFIRM, json={"text": SAMPLE_V2}, headers=h).status_code == 204
    history = demo.client.get(HISTORY, headers=h).json()
    courses = {c["code"]: c for t in history for c in t["courses"]}
    assert courses["PHM213"]["grade"] == "C" and courses["PHM213"]["status"] == "PASSED"
    assert courses["PHM213"]["attempts"] == [{"term": "Fall 2024", "grade": "F", "status": "FAILED"}]
    assert courses["CSE121"]["attempts"] == [] and courses["CSE121"]["grade"] == "B-"
    spring25 = next(t for t in history if t["label_en"] == "Spring 2025")
    assert spring25["term_gpa"] == 3.1  # never recomputed: comes from Study Grades
    summary = demo.client.get(SUMMARY, headers=h)
    assert summary.status_code == 200


def test_v2_pii_never_in_any_response_store_or_log(demo: Harness, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    h = headers(demo, "99P0001")
    texts = [
        demo.client.post(PREVIEW, json={"text": SAMPLE_V2}, headers=h).text,
        demo.client.post(CONFIRM, json={"text": SAMPLE_V2}, headers=h).text,
        demo.client.get(PROFILE, headers=h).text,
        demo.client.get(HISTORY, headers=h).text,
        demo.client.get(SUMMARY, headers=h).text,
        "\n".join(r.getMessage() for r in caplog.records),
    ]
    store = demo.app.state.advisor_static_dependencies.imported_record_store
    texts.append(json.dumps(store.get_active("DEMO-STUDENT-001").record, ensure_ascii=False))
    everything = "\n".join(texts)
    for value in PII:
        assert value not in everything, value
    assert "Course Code" not in everything and "Taken Courses" not in everything

