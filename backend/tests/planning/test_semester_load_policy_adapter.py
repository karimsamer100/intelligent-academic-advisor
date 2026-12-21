"""Fail-closed SemesterLoadPolicy adapter: unit, golden, and boundary tests.

Populated/approved load rules only ever come from in-test fixtures or from a
temporary copy of the dataset; the tracked academic data is never modified.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.planning.domain.academic_state import (
    AcademicHistoryCoverage,
    RegistrationCoverage,
)
from app.planning.domain.course import Course, CourseIdentity, Program, Regulation
from app.planning.domain.eligibility import (
    CourseEligibilityRuleSet,
    EligibilityDecision,
    RuleSetStatus,
)
from app.planning.domain.lifecycle import ApprovalStatus, VerificationStatus
from app.planning.domain.reasons import ReasonCode
from app.planning.domain.semester import (
    ProposedCourse,
    ProposedSemester,
    SemesterValidationRequest,
    SemesterValidationStatus,
    TermType,
)
from app.planning.domain.student import StudentState
from app.planning.domain.version import DatasetVersion
from app.planning.eligibility.service import EligibilityService
from app.planning.policy import ExecutionPolicy
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataConfig,
    AcademicDataSourceMode,
)
from app.planning.repositories.adapters.academic_json_loader import (
    RawAcademicRuleMetadata,
)
from app.planning.repositories.adapters.semester_load_policy_adapter import (
    LoadPolicyStatus,
    SemesterLoadPolicyAdapter,
    resolve_semester_load_policy,
)
from app.planning.rules.evaluator import RuleEvaluator
from app.planning.semester.service import SemesterValidator

R23 = Regulation.R23
CAIE = Program("CAIE")
SOURCE = "SRC-BYLAW_2023_BRIEF_ICHEP_PDF"


def load_rule(
    rule_id: str,
    *,
    term_type: str = "MAIN",
    gpa_min: float | None = None,
    gpa_max: float | None = None,
    max_credit_hours: object = 21,
    max_courses: object = 8,
    approval_status: str = "APPROVED",
    verification_status: str = "SOURCE_VERIFIED",
    planner_usable: bool | None = True,
    limit_combination: str = "WHICHEVER_GREATER",
    conflict_ids: tuple[str, ...] = (),
    regulation: int = 2023,
    program: str = "ALL_FOE",
) -> RawAcademicRuleMetadata:
    conditions = {"term_type": term_type, "gpa_min": gpa_min, "gpa_max_exclusive": gpa_max}
    result = {
        "max_credit_hours": max_credit_hours,
        "max_courses": max_courses,
        "limit_combination": limit_combination,
        "advisor_approval_required": True,
    }
    return RawAcademicRuleMetadata(
        rule_id=rule_id,
        regulation=regulation,
        program=program,
        rule_type="MAX_CREDIT_LOAD",
        course_scope=None,
        source_id=SOURCE,
        verification_status=verification_status,
        approval_status=approval_status,
        conflict_ids=conflict_ids,
        critical_for_planner=True,
        conditions=tuple(
            sorted((key, value) for key, value in conditions.items() if value is not None)
        ),
        result=tuple(sorted(result.items())),
        source_page=12,
        planner_usable=planner_usable,
    )


def approved_main_rules(**overrides) -> tuple[RawAcademicRuleMetadata, ...]:
    """Section 13 bands: 21 CH/8, 18 CH/7, 14 CH/5, whichever is greater."""

    return (
        load_rule("R23-006", gpa_min=3.0, max_credit_hours=21, max_courses=8, **overrides),
        load_rule(
            "R23-007", gpa_min=2.0, gpa_max=3.0, max_credit_hours=18, max_courses=7,
            **overrides,
        ),
        load_rule("R23-008", gpa_max=2.0, max_credit_hours=14, max_courses=5, **overrides),
    )


def resolve(rules, **kwargs):
    return resolve_semester_load_policy(
        rules, regulation=kwargs.pop("regulation", R23), program=kwargs.pop("program", CAIE),
        **kwargs,
    )


@pytest.fixture(scope="module")
def academic_data(academic_data_root: Path) -> JsonAcademicDataAdapter:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=academic_data_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert loaded.value is not None, loaded.diagnostics
    return loaded.value


# --- fail closed --------------------------------------------------------------


def test_tracked_r23_load_rules_are_owner_approved_and_resolve_three_gpa_bands(
    academic_data: JsonAcademicDataAdapter,
) -> None:
    resolution = SemesterLoadPolicyAdapter(academic_data).resolve(
        regulation=R23, program=CAIE
    )

    assert resolution.status is LoadPolicyStatus.AVAILABLE
    assert resolution.rule_ids == ("R23-006", "R23-007", "R23-008")
    band = resolution.policy.band_for(TermType.MAIN, 3.5)
    assert band is not None
    assert (band.max_credit_hours, band.max_course_count) == (21, 8)
    low = resolution.policy.band_for(TermType.MAIN, 1.5)
    assert low is not None
    assert (low.max_credit_hours, low.max_course_count) == (14, 5)
    assert {citation.rule_id for citation in resolution.citations} == {
        "R23-006",
        "R23-007",
        "R23-008",
    }
    assert all(citation.source_page == 12 for citation in resolution.citations)


def test_loader_retains_load_rule_values_and_owner_approval(
    academic_data: JsonAcademicDataAdapter,
) -> None:
    rules = {
        rule.rule_id: rule
        for rule in academic_data.list_academic_rules(
            regulation=R23, rule_type="MAX_CREDIT_LOAD"
        )
    }

    assert set(rules) == {"R23-006", "R23-007", "R23-008", "R23-009", "R23-010"}
    main_high = rules["R23-006"]
    assert main_high.result_value("max_credit_hours") == 21
    assert main_high.result_value("max_courses") == 8
    assert main_high.condition("gpa_min") == 3.0
    assert main_high.approval_status == "APPROVED"
    assert main_high.planner_usable is True


def test_r18_owner_adopted_load_rules_mirror_r23_without_citing_r23(
    academic_data: JsonAcademicDataAdapter,
) -> None:
    # No 2018 document states a load; the project owner adopted the FoE 2023
    # limits for CESS (R18-023..027) and approved them for planning use.
    resolution = SemesterLoadPolicyAdapter(academic_data).resolve(
        regulation=Regulation.R18, program=Program("CESS")
    )

    assert resolution.status is LoadPolicyStatus.AVAILABLE
    assert resolution.rule_ids == ("R18-023", "R18-024", "R18-025")
    band = resolution.policy.band_for(TermType.MAIN, 2.5)
    assert band is not None
    assert (band.max_credit_hours, band.max_course_count) == (18, 7)
    assert resolution.policy.regulation is Regulation.R18
    assert not any(
        citation.rule_id.startswith("R23") for citation in resolution.citations
    )


@pytest.mark.parametrize(
    ("override", "expected_reason"),
    [
        ({"max_credit_hours": None}, ReasonCode.MISSING_REQUIRED_DATA),
        ({"max_courses": None}, ReasonCode.MISSING_REQUIRED_DATA),
        ({"max_courses": 7.5}, ReasonCode.MISSING_REQUIRED_DATA),
        ({"max_credit_hours": "21"}, ReasonCode.MISSING_REQUIRED_DATA),
        ({"approval_status": "SOURCE_VERIFIED"}, ReasonCode.UNAPPROVED_RULE),
        ({"approval_status": "PENDING_ACADEMIC_REVIEW"}, ReasonCode.UNAPPROVED_RULE),
        ({"planner_usable": False}, ReasonCode.UNAPPROVED_RULE),
        ({"planner_usable": None}, ReasonCode.UNAPPROVED_RULE),
        ({"verification_status": "NEEDS_VERIFICATION"}, ReasonCode.UNVERIFIED_RULE),
        ({"conflict_ids": ("CONFLICT-1",)}, ReasonCode.CONFLICTED_RULE),
        ({"limit_combination": "WHICHEVER_SMALLER"}, ReasonCode.UNSUPPORTED_RULE),
    ],
)
def test_any_null_or_unapproved_band_makes_the_whole_policy_unavailable(
    override: dict[str, object],
    expected_reason: ReasonCode,
) -> None:
    rules = list(approved_main_rules())
    rules[1] = load_rule(
        "R23-007", gpa_min=2.0, gpa_max=3.0,
        **{"max_credit_hours": 18, "max_courses": 7, **override},
    )

    resolution = resolve(rules)

    assert resolution.status is LoadPolicyStatus.UNAVAILABLE
    assert expected_reason in resolution.reason_codes
    assert ReasonCode.LOAD_POLICY_UNRESOLVED in resolution.reason_codes
    assert resolution.policy.main_bands == ()


def test_missing_rules_fail_closed() -> None:
    resolution = resolve(())

    assert resolution.status is LoadPolicyStatus.UNAVAILABLE
    assert resolution.reason_codes == (
        ReasonCode.MISSING_REQUIRED_DATA,
        ReasonCode.LOAD_POLICY_UNRESOLVED,
    )


def test_rules_from_other_regulations_programs_and_terms_are_ignored() -> None:
    rules = (
        load_rule("R18-X", gpa_min=0.0, regulation=2018),
        load_rule("R23-OTHER", gpa_min=0.0, program="OTHER"),
        load_rule("R23-SUMMER", gpa_min=0.0, term_type="SUMMER"),
    )

    assert resolve(rules).status is LoadPolicyStatus.UNAVAILABLE
    assert resolve(rules).rule_ids == ()


# --- populated, approved bands -------------------------------------------------


def test_populated_approved_rules_resolve_the_three_gpa_bands_with_citations() -> None:
    resolution = resolve(approved_main_rules())

    assert resolution.status is LoadPolicyStatus.AVAILABLE
    assert resolution.reason_codes == ()
    assert resolution.limit_combination == "WHICHEVER_GREATER"
    policy = resolution.policy
    assert policy.approval_status is ApprovalStatus.APPROVED
    assert policy.verification_status is VerificationStatus.SOURCE_VERIFIED
    assert policy.provenance is not None and policy.provenance.rule_id == "R23-006"
    assert [(band.max_credit_hours, band.max_course_count) for band in policy.main_bands] == [
        (21, 8),
        (18, 7),
        (14, 5),
    ]
    assert [(item.rule_id, item.source_id, item.source_page) for item in resolution.citations] == [
        ("R23-006", SOURCE, 12),
        ("R23-007", SOURCE, 12),
        ("R23-008", SOURCE, 12),
    ]


@pytest.mark.parametrize(
    ("gpa", "expected"),
    [
        (4.0, (21, 8)),
        (3.0, (21, 8)),
        (2.99, (18, 7)),
        (2.0, (18, 7)),
        (1.99, (14, 5)),
        (0.0, (14, 5)),
    ],
)
def test_gpa_band_selection_boundaries(gpa: float, expected: tuple[int, int]) -> None:
    band = resolve(approved_main_rules()).policy.band_for(TermType.MAIN, gpa)

    assert band is not None
    assert (band.max_credit_hours, band.max_course_count) == expected


def test_dataset_copy_with_approved_rules_resolves_through_the_real_loader(
    academic_data_root: Path,
    tmp_path: Path,
) -> None:
    package = tmp_path / "academic"
    shutil.copytree(academic_data_root, package)
    rules_path = package / "normalized" / "academic_rules.json"
    records = json.loads(rules_path.read_text(encoding="utf-8"))
    for record in records:
        if record["rule_type"] == "MAX_CREDIT_LOAD":
            record["approval_status"] = "APPROVED"
            record["planner_usable"] = True
    rules_path.write_text(json.dumps(records), encoding="utf-8")

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert loaded.value is not None, loaded.diagnostics
    adapter = SemesterLoadPolicyAdapter(loaded.value)

    main = adapter.resolve(regulation=R23, program=CAIE)
    summer = adapter.resolve(regulation=R23, program=CAIE, term_type=TermType.SUMMER)

    assert main.status is LoadPolicyStatus.AVAILABLE
    assert [(b.max_credit_hours, b.max_course_count) for b in main.policy.main_bands] == [
        (21, 8),
        (18, 7),
        (14, 5),
    ]
    assert summer.status is LoadPolicyStatus.AVAILABLE
    assert [(b.max_credit_hours, b.max_course_count) for b in summer.policy.summer_bands] == [
        (9, 3),
        (8, 2),
    ]


# --- golden: "whichever is greater" through the real semester validator ---------


def _student(gpa: float | None) -> StudentState:
    return StudentState(
        student_id="load-policy-student",
        regulation=R23,
        program=CAIE,
        gpa=gpa,
        history_coverage=AcademicHistoryCoverage.COMPLETE,
        registration_coverage=RegistrationCoverage.COMPLETE,
    )


def _validate(gpa: float | None, *, count: int, credits: int, rules):
    identities = [CourseIdentity(R23, CAIE, f"TST{100 + index}") for index in range(count)]
    courses = tuple(
        ProposedCourse(
            Course(
                identity,
                f"Test course {identity.course_code}",
                credits,
                ApprovalStatus.APPROVED,
                VerificationStatus.SOURCE_VERIFIED,
            )
        )
        for identity in identities
    )
    validator = SemesterValidator(
        EligibilityService(
            RuleEvaluator(ExecutionPolicy.development(), DatasetVersion("load-test"))
        )
    )
    return validator.validate(
        SemesterValidationRequest(
            student=_student(gpa),
            semester=ProposedSemester(TermType.MAIN, courses),
            rule_sets=tuple(
                CourseEligibilityRuleSet(identity, RuleSetStatus.COMPLETE, ())
                for identity in identities
            ),
            load_policy=resolve(rules).policy,
        )
    )


# (gpa, max_ch, max_courses) for each band.
BANDS = [(3.5, 21, 8), (2.5, 18, 7), (1.5, 14, 5)]


@pytest.mark.parametrize(("gpa", "max_ch", "max_courses"), BANDS)
def test_credit_hours_over_limit_but_course_count_within_passes(
    gpa: float, max_ch: int, max_courses: int
) -> None:
    credits = max_ch // max_courses + 1  # total = max_courses * credits > max_ch
    assert max_courses * credits > max_ch

    result = _validate(gpa, count=max_courses, credits=credits, rules=approved_main_rules())

    assert result.load_result.status is SemesterValidationStatus.VALID
    assert result.load_result.max_credit_hours == max_ch
    assert result.load_result.max_course_count == max_courses
    assert not result.violations


@pytest.mark.parametrize(("gpa", "max_ch", "max_courses"), BANDS)
def test_course_count_over_limit_but_credit_hours_within_passes(
    gpa: float, max_ch: int, max_courses: int
) -> None:
    count = max_courses + 1
    credits = max_ch // count  # total <= max_ch
    assert count * credits <= max_ch

    result = _validate(gpa, count=count, credits=credits, rules=approved_main_rules())

    assert result.load_result.status is SemesterValidationStatus.VALID


@pytest.mark.parametrize(("gpa", "max_ch", "max_courses"), BANDS)
def test_both_dimensions_over_limit_fail(gpa: float, max_ch: int, max_courses: int) -> None:
    count = max_courses + 1
    credits = max_ch // count + 1
    assert count * credits > max_ch

    result = _validate(gpa, count=count, credits=credits, rules=approved_main_rules())

    assert result.load_result.status is SemesterValidationStatus.INVALID
    assert result.status is SemesterValidationStatus.INVALID
    assert ReasonCode.LOAD_LIMIT_EXCEEDED in result.load_result.reason_codes
    assert [issue.code.value for issue in result.violations] == ["LOAD_LIMIT_EXCEEDED"]


@pytest.mark.parametrize(("gpa", "max_ch", "max_courses"), BANDS)
def test_exactly_at_both_limits_passes(gpa: float, max_ch: int, max_courses: int) -> None:
    result = _validate(gpa, count=1, credits=max_ch, rules=approved_main_rules())

    assert result.load_result.status is SemesterValidationStatus.VALID


def test_unresolved_policy_reports_human_review_while_eligibility_still_runs() -> None:
    unapproved = approved_main_rules(approval_status="SOURCE_VERIFIED", planner_usable=False)

    result = _validate(3.5, count=2, credits=3, rules=unapproved)

    assert result.load_result.status is SemesterValidationStatus.HUMAN_REVIEW_REQUIRED
    assert ReasonCode.LOAD_POLICY_UNRESOLVED in result.load_result.reason_codes
    assert result.load_result.max_credit_hours is None
    assert result.status is SemesterValidationStatus.HUMAN_REVIEW_REQUIRED
    assert [item.eligibility.decision for item in result.course_results] == [
        EligibilityDecision.ELIGIBLE,
        EligibilityDecision.ELIGIBLE,
    ]


def test_missing_gpa_with_resolved_policy_still_requires_review() -> None:
    result = _validate(None, count=2, credits=3, rules=approved_main_rules())

    assert result.load_result.status is SemesterValidationStatus.HUMAN_REVIEW_REQUIRED
