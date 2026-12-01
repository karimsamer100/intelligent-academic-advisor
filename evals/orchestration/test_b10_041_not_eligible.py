"""Offline regression for the isolated B10-041 genuine-NOT_ELIGIBLE scenario.

The scenario is deliberately separate from the 40-case B10 matrix.  Nothing here
mocks Planning: the real normalized development data, the real student
repository, the real RuleEvaluator/EligibilityService and the real tool registry
produce the result that is asserted.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.planning.domain.academic_state import (
    AcademicHistoryCoverage,
    RegistrationCoverage,
)
from app.planning.domain.course import CourseIdentity, Program, Regulation
from app.planning.domain.version import DatasetVersion
from app.planning.eligibility.service import EligibilityService
from app.planning.engine import PlanningEngine
from app.planning.audit.service import DegreeAuditService
from app.planning.policy import ExecutionPolicy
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
from app.planning.rules.evaluator import RuleEvaluator
from app.services.planning_service import PlanningService
from app.services.rag_service import RAGService
from app.tools.context import ToolExecutionContext
from app.tools.factory import build_academic_tool_registry
from live_eval import resolve_evaluation_student_id

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
ACADEMIC_DIR = REPOSITORY_ROOT / "evals" / "academic"
ISOLATED_STUDENTS = ACADEMIC_DIR / "isolated" / "b10_041_students.json"
ISOLATED_CASES = ACADEMIC_DIR / "isolated" / "b10_041_cases.json"
MAIN_STUDENTS = ACADEMIC_DIR / "synthetic_students.json"
MAIN_CASES = ACADEMIC_DIR / "synthetic_evaluation_cases.json"
MAIN_PERSONAS = ACADEMIC_DIR / "synthetic_personas.json"
REAL_STUDENTS = REPOSITORY_ROOT / "data" / "students" / "students.json"
ACADEMIC_ROOT = REPOSITORY_ROOT / "data" / "academic"

STUDENT_ID = "SYN-R23-NOTELIGIBLE-001"
TARGET = "CSE221"
PREREQUISITES = {"CSE141", "CSE121"}
PASSED = {"CSE121"}
MISSING = "CSE141"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


CASE = _load(ISOLATED_CASES)["cases"][0]


@pytest.fixture(scope="module")
def academic_data() -> JsonAcademicDataAdapter:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=ACADEMIC_ROOT,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert loaded.value is not None, loaded.diagnostics
    return loaded.value


def _registry(students_path: Path, academic_data: JsonAcademicDataAdapter):
    policy = ExecutionPolicy.development()
    version = DatasetVersion("b10-042-test", source="normalized")
    planning = PlanningService(
        PlanningEngine(
            eligibility_service=EligibilityService(RuleEvaluator(policy, version)),
            degree_audit_service=DegreeAuditService(policy, version),
        )
    )
    return build_academic_tool_registry(
        planning_service=planning,
        rag_service=RAGService(),
        student_repository=JsonStudentRepository(students_path),
        academic_data=academic_data,
    )


def _eligibility(registry, student_id: str) -> dict[str, Any]:
    return registry.execute(
        "check_course_eligibility",
        {"course_code": TARGET},
        ToolExecutionContext(student_id=student_id),
    )


@pytest.fixture(scope="module")
def student_state():
    state = JsonStudentRepository(ISOLATED_STUDENTS).get_student_state(STUDENT_ID)
    assert state is not None
    return state


@pytest.fixture(scope="module")
def actual_result(academic_data: JsonAcademicDataAdapter) -> dict[str, Any]:
    return _eligibility(_registry(ISOLATED_STUDENTS, academic_data), STUDENT_ID)


# --- isolation ---------------------------------------------------------------


def test_scenario_is_isolated_from_the_main_b10_pack_and_real_students() -> None:
    main_case_ids = {case["id"] for case in _load(MAIN_CASES)["cases"]}
    main_persona_ids = {p["persona_id"] for p in _load(MAIN_PERSONAS)["personas"]}
    main_student_ids = {s["student_id"] for s in _load(MAIN_STUDENTS)["students"]}
    real = _load(REAL_STUDENTS)
    real_ids = {r["student_id"] for r in (real if isinstance(real, list) else real["students"])}

    assert CASE["id"] == "B10-041"
    assert CASE["id"] not in main_case_ids
    assert len(main_case_ids) == 40
    assert STUDENT_ID not in main_persona_ids | main_student_ids | real_ids
    assert ISOLATED_STUDENTS not in (MAIN_STUDENTS, REAL_STUDENTS)
    assert "B10-041" not in MAIN_CASES.read_text(encoding="utf-8")
    assert STUDENT_ID not in MAIN_STUDENTS.read_text(encoding="utf-8")


def test_case_binds_exactly_the_isolated_persona() -> None:
    assert CASE["persona_id"] == STUDENT_ID
    assert resolve_evaluation_student_id([CASE]) == STUDENT_ID
    assert CASE["expected_tool"] == "check_course_eligibility"
    assert CASE["expected_arguments"] == {
        "check_course_eligibility": {"course_code": TARGET}
    }
    assert CASE["asserts_definitive_academic_decision"] is False
    # The student identity must never appear in the prompt or arguments.
    assert STUDENT_ID not in json.dumps(CASE["prompt"])
    assert "student_id" not in json.dumps(CASE["expected_arguments"])


# --- synthetic student record -----------------------------------------------


def test_student_record_is_complete_with_only_cse121_passed_and_cse221_untouched(
    student_state,
) -> None:
    assert student_state.history_coverage is AcademicHistoryCoverage.COMPLETE
    assert student_state.registration_coverage is RegistrationCoverage.COMPLETE
    assert student_state.regulation == Regulation.from_year(2023)
    assert student_state.program == Program("CAIE")

    attempted = {a.course.course_code for a in student_state.course_attempts}
    passed = {
        a.course.course_code
        for a in student_state.course_attempts
        if a.outcome.value == "PASSED"
    }
    assert attempted == PASSED
    assert passed == PASSED
    assert MISSING not in attempted
    assert TARGET not in attempted
    assert student_state.current_registrations == ()
    assert student_state.earned_credit_hours == 3
    assert all(a.student_id == STUDENT_ID for a in student_state.course_attempts)


# --- real prerequisite data --------------------------------------------------


def test_real_cse221_prerequisite_expression_is_cse141_and_cse121(
    academic_data: JsonAcademicDataAdapter,
) -> None:
    identity = CourseIdentity(
        regulation=Regulation.from_year(2023),
        program=Program("CAIE"),
        course_code=TARGET,
    )
    rule_set = academic_data.get_eligibility_rules(identity).value
    assert rule_set is not None
    assert len(rule_set.rules) == 1
    expression = rule_set.rules[0].expression
    assert type(expression).__name__ == "AndExpression"
    assert {child.course.course_code for child in expression.children} == PREREQUISITES
    # Unapproved data must stay unapproved: this is what keeps results non-authoritative.
    assert rule_set.rules[0].approval_status.value != "APPROVED"


# --- actual Planning outcome --------------------------------------------------


def test_actual_planning_result_is_rule_evaluated_not_eligible_and_not_authoritative(
    actual_result: dict[str, Any],
) -> None:
    assert actual_result["decision"] == "INELIGIBLE"
    assert actual_result["status"] == "NOT_ELIGIBLE"
    assert actual_result["eligible"] is False
    assert actual_result["authoritative"] is False
    assert actual_result["requires_human_review"] is False
    assert actual_result["rule_set_status"] == "COMPLETE"
    assert actual_result["rule_coverage"]["prerequisites"] == "COMPLETE_WITH_RULES"
    assert actual_result["reasons"] == ["UNAPPROVED_RULE"]
    assert actual_result["missing_requirements"] == [
        {"type": "COURSE_PASSED", "course_code": MISSING}
    ]
    assert actual_result["course"]["code"] == TARGET
    assert [c["rule_id"] for c in actual_result["citations"]] == [
        "PRE-R23:CAIE:CSE221"
    ]


def test_case_expectations_match_the_actual_planning_result(
    actual_result: dict[str, Any],
) -> None:
    (expectation,) = CASE["expected_academic_facts"]
    assert expectation["tool"] == "check_course_eligibility"
    assert expectation["course_code"] == TARGET
    assert expectation["fields"]["authoritative"] is False
    for field, value in expectation["fields"].items():
        assert actual_result[field] == value, field


def test_result_is_computed_not_hardcoded_positive_control(
    academic_data: JsonAcademicDataAdapter,
) -> None:
    """Same engine and data: the student who also passed CSE141 (B10-042) is eligible."""

    result = _eligibility(
        _registry(ACADEMIC_DIR / "isolated" / "b10_042_students.json", academic_data),
        "SYN-R23-ELIGIBLE-001",
    )
    assert result["eligible"] is True
    assert result["missing_requirements"] == []
    assert result["authoritative"] is False
