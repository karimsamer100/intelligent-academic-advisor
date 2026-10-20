"""Offline validation for the B10 synthetic-student evaluation pack."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from app.planning.domain.academic_state import (
    AcademicHistoryCoverage,
    RegistrationCoverage,
)
from app.planning.domain.course import CourseIdentity, Program, Regulation
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataConfig,
    AcademicDataSourceMode,
)
from app.planning.repositories.adapters.student_json_repository import (
    JsonStudentRepository,
)
from live_eval import (
    EvaluationBlocked,
    resolve_evaluation_student_id,
    run_evaluation,
)
from manifest import case_set_sha256


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PERSONAS_PATH = REPOSITORY_ROOT / "evals" / "academic" / "synthetic_personas.json"
STUDENTS_PATH = REPOSITORY_ROOT / "evals" / "academic" / "synthetic_students.json"
CASES_PATH = REPOSITORY_ROOT / "evals" / "academic" / "synthetic_evaluation_cases.json"
REAL_STUDENTS_PATH = REPOSITORY_ROOT / "data" / "students" / "students.json"
ACADEMIC_ROOT = REPOSITORY_ROOT / "data" / "academic"

VALID_LANGUAGES = {"en", "ar", "egyptian_ar", "mixed"}
VALID_CLASSES = {
    "VERIFIED_STRUCTURAL",
    "ACADEMIC_EXPECTATION_LIMITED",
    "UNSUPPORTED_OR_REVIEW",
}
VALID_RAG_EXPECTATIONS = {
    "NOT_APPLICABLE",
    "EVIDENCE_ONLY",
    "NO_EVIDENCE_IS_NOT_ABSENCE",
    "RETRIEVAL_FAILURE_SEPARATE",
}
VALID_CATEGORIES = {
    "eligibility",
    "prerequisites",
    "concurrent_conditions",
    "course_information",
    "degree_progress",
    "human_review",
    "unsupported_academic_capability",
    "incomplete_academic_record",
    "gpa_context",
    "failed_or_repeated_course",
    "current_registration",
    "regulation_boundary",
    "official_regulations",
    "rag_no_evidence",
    "rag_failure",
    "multi_tool",
    "clarification",
    "misleading_user_claim",
    "trusted_context_security",
    "provider_failure",
    "partial_tool_failure",
    "output_timeout",
}
KNOWN_TOOLS = {
    "check_course_eligibility",
    "degree_audit",
    "get_course_information",
    "search_official_documents",
}
COURSE_CODE_RE = re.compile(r"\b[A-Z]{2,6}\s?\d{3}\b")


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


PERSONA_PAYLOAD = _load(PERSONAS_PATH)
STUDENT_PAYLOAD = _load(STUDENTS_PATH)
CASE_PAYLOAD = _load(CASES_PATH)
PERSONAS = tuple(PERSONA_PAYLOAD["personas"])
STUDENTS = tuple(STUDENT_PAYLOAD["students"])
CASES = tuple(CASE_PAYLOAD["cases"])


@pytest.fixture(scope="module")
def student_repository() -> JsonStudentRepository:
    return JsonStudentRepository(STUDENTS_PATH)


@pytest.fixture(scope="module")
def academic_data() -> JsonAcademicDataAdapter:
    result = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=ACADEMIC_ROOT,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert result.value is not None, result.diagnostics
    return result.value


def test_synthetic_pack_is_versioned_and_minimum_sized() -> None:
    assert PERSONA_PAYLOAD["schema_version"] == "b10-synthetic-personas-v1"
    assert CASE_PAYLOAD["schema_version"] == "b10-synthetic-evaluation-v1"
    assert PERSONA_PAYLOAD["source"] == "synthetic_only"
    assert CASE_PAYLOAD["source"] == "synthetic_only"
    assert len(PERSONAS) >= 8
    assert len(CASES) >= 40


def test_persona_ids_are_unique_synthetic_and_not_real_students() -> None:
    persona_ids = [persona["persona_id"] for persona in PERSONAS]
    student_ids = [student["student_id"] for student in STUDENTS]
    real_payload = _load(REAL_STUDENTS_PATH)
    real_rows = real_payload if isinstance(real_payload, list) else real_payload["students"]
    real_ids = {row["student_id"] for row in real_rows}

    assert len(persona_ids) == len(set(persona_ids))
    assert len(student_ids) == len(set(student_ids))
    assert set(persona_ids) == set(student_ids)
    assert all(identifier.startswith("SYN-") for identifier in persona_ids)
    assert not set(persona_ids) & real_ids
    assert "DEV-STUDENT-001" not in json.dumps(PERSONA_PAYLOAD)
    assert "DEV-STUDENT-001" not in json.dumps(STUDENT_PAYLOAD)


def test_personas_load_through_the_real_student_repository(
    student_repository: JsonStudentRepository,
) -> None:
    by_id = {persona["persona_id"]: persona for persona in PERSONAS}

    for persona_id, persona in by_id.items():
        state = student_repository.get_student_state(persona_id)
        assert state is not None, persona_id
        assert state.student_id == persona_id
        assert state.regulation.year == persona["regulation"]
        assert state.program.value == persona["program"]
        assert state.history_coverage is AcademicHistoryCoverage(
            persona["history_coverage"]
        )
        assert state.registration_coverage is RegistrationCoverage(
            persona["registration_coverage"]
        )
        assert all(
            attempt.student_id == persona_id for attempt in state.course_attempts
        )
        assert all(
            registration.student_id == persona_id
            for registration in state.current_registrations
        )
        assert all(
            attempt.course.regulation == state.regulation
            and attempt.course.program == state.program
            for attempt in state.course_attempts
        )
        assert all(
            registration.course.regulation == state.regulation
            and registration.course.program == state.program
            for registration in state.current_registrations
        )
        assert sum(
            attempt.outcome.value == "PASSED" for attempt in state.course_attempts
        ) == persona["completed_attempts"]
        assert sum(
            attempt.outcome.value == "FAILED" for attempt in state.course_attempts
        ) == persona["failed_attempts"]
        assert sum(
            attempt.repeated is True
            or attempt.purpose.value in {"REPEAT", "IMPROVEMENT"}
            for attempt in state.course_attempts
        ) == persona["repeated_attempts"]
        assert [
            registration.course.course_code
            for registration in state.current_registrations
        ] == persona["current_registrations"]
        assert state.gpa == persona["gpa"]
        assert state.earned_credit_hours == persona["earned_credit_hours"]

        attempts_by_course: dict[str, list[int]] = {}
        for attempt in state.course_attempts:
            attempts_by_course.setdefault(attempt.course.course_id, []).append(
                attempt.attempt_number
            )
        for attempt_numbers in attempts_by_course.values():
            assert attempt_numbers == sorted(attempt_numbers)
            assert attempt_numbers == list(range(1, len(attempt_numbers) + 1))


def test_synthetic_courses_are_present_in_the_scoped_tracked_catalog(
    student_repository: JsonStudentRepository,
    academic_data: JsonAcademicDataAdapter,
) -> None:
    for persona in PERSONAS:
        state = student_repository.get_student_state(persona["persona_id"])
        assert state is not None
        records = [*state.course_attempts, *state.current_registrations]
        for record in records:
            lookup = academic_data.get_course(record.course)
            assert lookup.value is not None, record.course.course_id
            assert lookup.value.identity == record.course


def test_original_student_fixture_is_not_reused_or_overwritten() -> None:
    assert STUDENTS_PATH != REAL_STUDENTS_PATH
    assert STUDENTS_PATH.read_bytes() != REAL_STUDENTS_PATH.read_bytes()
    assert REAL_STUDENTS_PATH.exists()


def test_matrix_has_unique_valid_cases_and_persona_scopes() -> None:
    persona_by_id = {persona["persona_id"]: persona for persona in PERSONAS}
    case_ids = [case["id"] for case in CASES]

    assert len(case_ids) == len(set(case_ids))
    assert all(case["persona_id"] in persona_by_id for case in CASES)
    assert all(case["language_expected"] in VALID_LANGUAGES for case in CASES)
    assert all(case["category"] in VALID_CATEGORIES for case in CASES)
    assert all(case["evaluation_class"] in VALID_CLASSES for case in CASES)
    assert all(case["prompt"].strip() for case in CASES)

    for case in CASES:
        persona = persona_by_id[case["persona_id"]]
        assert case["regulation"] == persona["regulation"]
        assert case["program"] == persona["program"]
        assert case["expected_uncertainty_or_review"]
        assert case["known_limitations"]
        assert isinstance(case["b11_references"], list)
        assert isinstance(case["authority_expectation"], dict)
        assert case["rag_expectation"] in VALID_RAG_EXPECTATIONS
        assert isinstance(case["independent_oracle"], dict)
        assert case["independent_oracle"].get("reference")
        if case["evaluation_class"] == "UNSUPPORTED_OR_REVIEW":
            assert case["asserts_definitive_academic_decision"] is False
        for expectation in case.get("expected_academic_facts", []):
            assert expectation["tool"] in KNOWN_TOOLS
            assert isinstance(expectation["fields"], dict)
            assert expectation["fields"].get("authoritative") is False
        for tool_name in case.get("required_tools", []):
            assert tool_name in KNOWN_TOOLS
        expected_tool = case.get("expected_tool")
        if expected_tool is not None:
            assert expected_tool in KNOWN_TOOLS


def test_matrix_course_codes_are_scoped_or_explicitly_unknown(
    academic_data: JsonAcademicDataAdapter,
) -> None:
    persona_by_id = {persona["persona_id"]: persona for persona in PERSONAS}
    for case in CASES:
        course_code = case.get("course_code")
        if not course_code:
            continue
        persona = persona_by_id[case["persona_id"]]
        identity = CourseIdentity(
            regulation=Regulation.from_year(persona["regulation"]),
            program=Program(persona["program"]),
            course_code=course_code,
        )
        lookup = academic_data.get_course(identity)
        expectation = case["course_code_expectation"]
        if expectation == "KNOWN_IN_SCOPED_CATALOG":
            assert lookup.value is not None, case["id"]
        elif expectation == "UNKNOWN_IN_SCOPED_CATALOG":
            assert lookup.value is None, case["id"]
        elif expectation == "OUTSIDE_PERSONA_SCOPE":
            other_identity = CourseIdentity(
                regulation=Regulation.from_year(
                    case["course_code_regulation"]
                ),
                program=Program(case["course_code_program"]),
                course_code=course_code,
            )
            assert academic_data.get_course(other_identity).value is not None
            assert lookup.value is None
        else:
            raise AssertionError(f"unknown course expectation: {expectation}")


def test_b11_references_exist_and_unsupported_cases_cannot_claim_verified_pass() -> None:
    coverage = _load(REPOSITORY_ROOT / "evals" / "academic" / "golden_case_coverage.json")
    coverage_ids = {item["test_id"] for item in coverage["cases"]}

    for case in CASES:
        assert set(case["b11_references"]) <= coverage_ids, case["id"]
        if case["evaluation_class"] == "UNSUPPORTED_OR_REVIEW":
            assert case["asserts_definitive_academic_decision"] is False
            assert not case.get("expected_academic_facts")


def test_case_set_hash_is_stable_and_sensitive_to_case_changes() -> None:
    first = case_set_sha256(CASES)
    second = case_set_sha256(json.loads(json.dumps(CASES)))
    changed = [dict(case) for case in CASES]
    changed[0]["prompt"] += " Please preserve the uncertainty notice."

    assert first == second
    assert first == sha256(
        json.dumps(
            [dict(case) for case in CASES],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert case_set_sha256(changed) != first


def test_matrix_does_not_persist_private_student_payloads() -> None:
    serialized = json.dumps(CASE_PAYLOAD, ensure_ascii=False)
    # Persona references are intentionally present so the runner can bind one
    # configured synthetic profile.  The matrix must not duplicate the raw
    # student repository payload or real identifiers.
    assert all(persona["persona_id"] in serialized for persona in PERSONAS)
    real_payload = _load(REAL_STUDENTS_PATH)
    real_rows = real_payload if isinstance(real_payload, list) else real_payload["students"]
    for row in real_rows:
        assert row["student_id"] not in serialized
    for forbidden_key in (
        '"student_id"',
        '"academic_history"',
        '"course_attempts"',
        '"current_registrations"',
        '"academic_snapshot"',
        '"gpa"',
    ):
        assert forbidden_key not in serialized


def test_live_runner_requires_one_explicit_profile_for_multi_persona_batches() -> None:
    with pytest.raises(EvaluationBlocked, match="multiple synthetic profiles"):
        resolve_evaluation_student_id(CASES)

    selected = resolve_evaluation_student_id(
        [case for case in CASES if case["persona_id"] == "SYN-R23-PROGRESS-001"],
    )
    assert selected == "SYN-R23-PROGRESS-001"

    with pytest.raises(EvaluationBlocked, match="does not match"):
        resolve_evaluation_student_id(
            [case for case in CASES if case["persona_id"] == "SYN-R23-PROGRESS-001"],
            "SYN-R18-HIGH-001",
        )


def test_multi_persona_live_run_is_blocked_before_dependencies_and_redacted() -> None:
    payload = run_evaluation(
        CASES_PATH,
        case_ids=["B10-001", "B10-003"],
        repetitions=1,
    )

    assert payload["status"] == "BLOCKED"
    assert "multiple synthetic profiles" in payload["discovery"]["reason"]
    assert "SYN-R23-NEW-001" not in json.dumps(payload)
    assert "SYN-R23-PROGRESS-001" not in json.dumps(payload)
