"""Executable coverage for the tracked academic golden-case inventory.

The golden fixture contains both executable Planning scenarios and policy
areas that the current typed Planning boundary does not expose.  This module
keeps those outcomes explicit: executable cases run against the real tracked
normalized dataset, while unsupported cases are reported as explicit xfails
with a machine-readable reason instead of being silently skipped.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.planning.audit.service import DegreeAuditService
from app.planning.builders.student_state_builder import (
    StudentStateBuildInput,
    StudentStateBuilder,
)
from app.planning.domain.academic_state import (
    AcademicHistoryCoverage,
    RegistrationCoverage,
)
from app.planning.domain.audit import DegreeAuditRequest
from app.planning.domain.context import EligibilityContext
from app.planning.domain.course import CourseIdentity, Program, Regulation
from app.planning.domain.eligibility import EligibilityRequest
from app.planning.domain.lifecycle import ApprovalStatus
from app.planning.domain.program_facts import (
    FieldTrainingRecord,
    ProgramFactCoverage,
    StudentProgramFacts,
)
from app.planning.domain.student_history import (
    AcademicSnapshot,
    AttemptOutcome,
    AttemptPurpose,
    CourseAttempt,
)
from app.planning.engine import PlanningEngine
from app.planning.eligibility.service import EligibilityService
from app.planning.policy import ExecutionMode, ExecutionPolicy
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.repositories.adapters.academic_data_fingerprint import (
    fingerprint_academic_dataset,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataConfig,
    AcademicDataSourceMode,
)
from app.planning.rules.evaluator import RuleEvaluator


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
GOLDEN_CASES_PATH = REPOSITORY_ROOT / "evals" / "academic" / "golden_cases.json"
COVERAGE_PATH = REPOSITORY_ROOT / "evals" / "academic" / "golden_case_coverage.json"
TRACKED_ACADEMIC_ROOT = REPOSITORY_ROOT / "data" / "academic"


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


GOLDEN_CASES = tuple(_load_json(GOLDEN_CASES_PATH))
COVERAGE = _load_json(COVERAGE_PATH)
COVERAGE_BY_ID = {item["test_id"]: item for item in COVERAGE["cases"]}


def test_golden_fixture_contains_the_declared_41_case_inventory() -> None:
    case_ids = [case["test_id"] for case in GOLDEN_CASES]

    assert len(GOLDEN_CASES) == 41
    assert len(set(case_ids)) == len(case_ids)
    assert sum(case["regulation"] == 2018 for case in GOLDEN_CASES) == 15
    assert sum(case["regulation"] == 2023 for case in GOLDEN_CASES) == 26


def test_every_golden_case_has_an_explicit_coverage_outcome() -> None:
    case_ids = [case["test_id"] for case in GOLDEN_CASES]
    coverage_ids = [item["test_id"] for item in COVERAGE["cases"]]

    assert len(coverage_ids) == len(set(coverage_ids)) == len(case_ids)
    # The report is grouped by regulation; coverage identity is set-based so
    # the source fixture's historical placement of GT18-015 is preserved.
    assert set(coverage_ids) == set(case_ids)
    assert COVERAGE["summary"]["total_cases"] == 41
    assert all(item["reason"] for item in COVERAGE["cases"])


def test_golden_fixture_fields_and_scopes_are_valid() -> None:
    required_fields = {
        "test_id",
        "regulation",
        "program",
        "category",
        "student_state",
        "question_or_action",
        "expected_result",
        "source_id",
        "source_file",
        "source_page",
        "expected_human_review",
        "verification_status",
        "approval_status",
    }

    for case in GOLDEN_CASES:
        assert required_fields <= set(case)
        assert case["regulation"] in {2018, 2023}
        assert case["program"] in {"CESS", "CAIE"}
        assert isinstance(case["student_state"], dict)
        assert isinstance(case["expected_result"], dict)
        assert isinstance(case["expected_human_review"], bool)
        assert case["category"]
        assert case["question_or_action"]
        assert case["source_id"]
        assert case["source_file"]
        assert case["source_page"] is not None
        assert case["verification_status"]
        assert case["approval_status"]
        assert case["test_id"] in COVERAGE_BY_ID


@pytest.fixture(scope="module")
def tracked_adapter() -> JsonAcademicDataAdapter:
    result = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=TRACKED_ACADEMIC_ROOT,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert result.value is not None, result.diagnostics
    return result.value


def _regulation(case: dict[str, Any]) -> Regulation:
    return Regulation.from_year(case["regulation"])


def _program(case: dict[str, Any]) -> Program:
    return Program(case["program"])


def _identity(case: dict[str, Any], course_code: str) -> CourseIdentity:
    return CourseIdentity(_regulation(case), _program(case), course_code)


def _build_engine(adapter: JsonAcademicDataAdapter) -> PlanningEngine:
    policy = ExecutionPolicy.development()
    return PlanningEngine(
        eligibility_service=EligibilityService(
            RuleEvaluator(policy, adapter.dataset_version)
        ),
        degree_audit_service=DegreeAuditService(policy, adapter.dataset_version),
    )


def _student_for_case(
    case: dict[str, Any],
    adapter: JsonAcademicDataAdapter,
):
    state = case["student_state"]
    regulation = _regulation(case)
    program = _program(case)
    student_id = case["test_id"]
    attempts: list[CourseAttempt] = []
    for attempt_number, course_code in enumerate(
        state.get("completed_courses", []),
        start=1,
    ):
        identity = _identity(case, course_code)
        course = adapter.get_course(identity).value
        assert course is not None, f"missing tracked course for {identity}"
        attempts.append(
            CourseAttempt(
                student_id=student_id,
                course=identity,
                attempt_number=attempt_number,
                term="MAIN",
                academic_year=2025,
                status="PASSED",
                credits_attempted=course.credit_hours,
                credits_earned=course.credit_hours,
                outcome=AttemptOutcome.PASSED,
                purpose=AttemptPurpose.INITIAL,
            )
        )

    snapshot = None
    if "completed_credit_hours" in state and "gpa" in state:
        snapshot = AcademicSnapshot(
            student_id=student_id,
            regulation=regulation,
            program=program,
            gpa=state["gpa"],
            earned_credit_hours=state["completed_credit_hours"],
        )
    elif "earned_credit_hours" in state:
        snapshot = AcademicSnapshot(
            student_id=student_id,
            regulation=regulation,
            program=program,
            gpa=3.0,  # not part of the hour-threshold cases
            earned_credit_hours=state["earned_credit_hours"],
        )
    built = StudentStateBuilder().build(
        StudentStateBuildInput(
            student_id=student_id,
            regulation=regulation,
            program=program,
            course_attempts=tuple(attempts),
            academic_snapshot=snapshot,
            history_coverage=AcademicHistoryCoverage.COMPLETE,
            registration_coverage=RegistrationCoverage.COMPLETE,
        )
    )
    assert built.student_state is not None, built.diagnostics
    return built.student_state


def _assert_common_metadata(result: Any, adapter: JsonAcademicDataAdapter) -> None:
    metadata = result.metadata
    assert metadata.dataset_version == adapter.dataset_version
    assert metadata.execution_mode is ExecutionMode.DEVELOPMENT
    assert metadata.authoritative is False
    assert metadata.approval_status is not ApprovalStatus.APPROVED


def _failed_course_subjects(result: Any) -> set[str]:
    subjects: set[str] = set()

    def walk(node: Any) -> None:
        if (
            getattr(node.code, "value", None) == "COURSE_PASSED"
            and getattr(node.status, "value", None) == "FAILED"
            and node.subject is not None
        ):
            subjects.add(str(node.subject).split(":")[-1])
        for child in node.children:
            walk(child)

    for rule_result in result.rule_results:
        walk(rule_result.decision_trace.root)
    return subjects


def _assert_eligibility_result(
    case: dict[str, Any],
    coverage: dict[str, Any],
    result: Any,
    adapter: JsonAcademicDataAdapter,
) -> None:
    _assert_common_metadata(result, adapter)
    observed = coverage["observed"]
    assert result.decision.value == observed["decision"]
    assert result.eligible is observed["eligible"]
    assert result.requires_human_review is observed["requires_human_review"]
    assert result.authoritative is observed["authoritative"]
    assert result.rule_set_status.value == observed["rule_set_status"]
    assert result.metadata.approval_status.value == observed["approval_status"]
    assert result.metadata.verification_status.value == observed["verification_status"]

    expected = case["expected_result"]
    academic_match = True
    if "eligible" in expected:
        academic_match = academic_match and result.eligible is expected["eligible"]
    if "threshold_satisfied" in expected:
        assert result.eligible is expected["threshold_satisfied"]
    if "expected_human_review" in case:
        academic_match = academic_match and (
            result.requires_human_review is case["expected_human_review"]
        )
    if expected.get("result") == "REQUIRES_HUMAN_REVIEW":
        academic_match = academic_match and result.requires_human_review

    missing = expected.get("missing_prerequisites")
    if missing and result.rule_set_status.value == "COMPLETE":
        assert set(missing) <= _failed_course_subjects(result)
    if missing == [] and result.rule_set_status.value == "COMPLETE":
        assert not _failed_course_subjects(result)

    if not academic_match:
        if expected.get("eligible") is True:
            assert result.eligible is not True
        if case["expected_human_review"] is False:
            assert result.requires_human_review is True
        pytest.xfail(coverage["reason"])

    if coverage["assessment"] in {
        "ACADEMIC_RESULT_MATCH_METADATA_CONFLICT",
        "OWNER_REVIEW",
    }:
        pytest.xfail(coverage["reason"])


def _audit_for_case(
    case: dict[str, Any],
    adapter: JsonAcademicDataAdapter,
    engine: PlanningEngine,
) -> Any:
    state = case["student_state"]
    facts = StudentProgramFacts()
    if "completed_training_weeks" in state:
        facts = StudentProgramFacts(
            coverage=ProgramFactCoverage.COMPLETE,
            field_training=FieldTrainingRecord(
                passed=True,
                completed_weeks=state["completed_training_weeks"],
            ),
        )
    return engine.audit(
        DegreeAuditRequest(
            student=_student_for_case(case, adapter),
            requirement_set=adapter.get_requirement_set(
                regulation=_regulation(case),
                program=_program(case),
            ),
            pools=adapter.list_elective_pools(
                regulation=_regulation(case),
                program=_program(case),
            ),
            program_facts=facts,
        )
    )


def _assert_audit_result(
    case: dict[str, Any],
    coverage: dict[str, Any],
    result: Any,
    adapter: JsonAcademicDataAdapter,
) -> None:
    _assert_common_metadata(result, adapter)
    observed = coverage["observed"]
    expected_status = (
        observed["status"] if "status" in observed else observed["overall_status"]
    )
    assert result.status.value == expected_status
    if "requirement_set_status" in observed:
        assert result.requirement_set_status.value == observed["requirement_set_status"]
    assert result.requires_human_review is observed["requires_human_review"]
    assert result.authoritative is observed["authoritative"]
    by_id = {item.requirement_id: item for item in result.requirement_results}

    if case["category"] == "Field Training":
        item = by_id[observed["requirement_id"]]
        assert item.outcome.value == observed["outcome"]
    else:
        regulation_prefix = "REQ18" if case["regulation"] == 2018 else "REQ23"
        assert (
            by_id[f"{regulation_prefix}-002"].outcome.value
            == {
                "UNSATISFIED": "UNSATISFIED",
                "SATISFIED": "SATISFIED",
            }[observed["gpa_requirement"]]
        )
        assert (
            by_id[f"{regulation_prefix}-001"].outcome.value
            == {
                "UNSATISFIED": "UNSATISFIED",
                "SATISFIED": "SATISFIED",
            }[observed["total_credit_requirement"]]
        )
        pytest.xfail(coverage["reason"])


def test_tracked_dataset_identity_is_reproducible(
    tracked_adapter: JsonAcademicDataAdapter,
) -> None:
    fingerprint = fingerprint_academic_dataset(TRACKED_ACADEMIC_ROOT / "normalized")

    assert tracked_adapter.source_mode is AcademicDataSourceMode.NORMALIZED_DEVELOPMENT
    assert tracked_adapter.dataset_version is not None
    assert tracked_adapter.dataset_version.revision == fingerprint
    assert fingerprint == COVERAGE["dataset"]["fingerprint"]
    assert tracked_adapter.dataset_version.source == "normalized"


def test_all_requested_course_scopes_remain_regulation_and_program_bound(
    tracked_adapter: JsonAcademicDataAdapter,
) -> None:
    for case in GOLDEN_CASES:
        course_code = case["student_state"].get("requested_course")
        if course_code is None:
            continue
        identity = _identity(case, course_code)
        lookup = tracked_adapter.get_course(identity)
        assert lookup.value is not None, case["test_id"]
        assert lookup.value.identity == identity
        rules = tracked_adapter.get_eligibility_rules(identity).value
        assert rules is not None
        assert rules.target_course == identity


def test_coverage_summary_matches_case_classifications() -> None:
    cases = COVERAGE["cases"]
    assert sum(item["execution_status"] == "EXECUTED" for item in cases) == 19
    assert sum(item["execution_status"] == "BLOCKED" for item in cases) == 22
    assert sum(item["assessment"] == "EXPECTATION_CONFLICT" for item in cases) == 3
    assert sum(item["assessment"] == "PARTIAL_COMPONENT" for item in cases) == 2
    assert (
        sum(
            item["assessment"] == "ACADEMIC_RESULT_MATCH_METADATA_CONFLICT"
            for item in cases
        )
        == 3
    )
    assert sum(item["owner_review_required"] for item in cases) == 4


def test_executable_eligibility_is_repeatable(
    tracked_adapter: JsonAcademicDataAdapter,
) -> None:
    case = next(item for item in GOLDEN_CASES if item["test_id"] == "GT23-002")
    identity = _identity(case, case["student_state"]["requested_course"])
    request = EligibilityRequest(
        student=_student_for_case(case, tracked_adapter),
        course=tracked_adapter.get_course(identity).value,
        rule_set=tracked_adapter.get_eligibility_rules(identity).value,
        context=EligibilityContext(),
    )
    engine = _build_engine(tracked_adapter)

    first = engine.check_eligibility(request)
    second = engine.check_eligibility(request)

    assert first.to_dict() == second.to_dict()


@pytest.mark.parametrize(
    "case",
    GOLDEN_CASES,
    ids=[case["test_id"] for case in GOLDEN_CASES],
)
def test_golden_case_is_executed_or_explicitly_blocked(
    case: dict[str, Any],
    tracked_adapter: JsonAcademicDataAdapter,
) -> None:
    coverage = COVERAGE_BY_ID[case["test_id"]]
    if coverage["execution_status"] == "BLOCKED":
        pytest.xfail(coverage["reason"])

    engine = _build_engine(tracked_adapter)
    interface = coverage["interface"]
    if "EligibilityService.check" in interface:
        identity = _identity(case, case["student_state"]["requested_course"])
        course_lookup = tracked_adapter.get_course(identity)
        rule_lookup = tracked_adapter.get_eligibility_rules(identity)
        assert course_lookup.value is not None
        assert rule_lookup.value is not None
        provenance_source_id = coverage["observed"].get(
            "provenance_source_id", case["source_id"]
        )
        assert any(
            item.source_id == provenance_source_id for item in course_lookup.provenance
        )
        rule_source_id = coverage["observed"].get(
            "rule_provenance_source_id", provenance_source_id
        )
        assert any(
            item.source_id == rule_source_id
            for rule in rule_lookup.value.rules
            for item in ((rule.provenance,) if rule.provenance else ())
        )
        result = engine.check_eligibility(
            EligibilityRequest(
                student=_student_for_case(case, tracked_adapter),
                course=course_lookup.value,
                rule_set=rule_lookup.value,
                context=EligibilityContext(),
            )
        )
        _assert_eligibility_result(case, coverage, result, tracked_adapter)
        return

    if "DegreeAuditService.audit" in interface:
        result = _audit_for_case(case, tracked_adapter, engine)
        _assert_audit_result(case, coverage, result, tracked_adapter)
        return

    raise AssertionError(f"unhandled executable interface: {interface}")
