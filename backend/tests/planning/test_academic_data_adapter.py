from dataclasses import FrozenInstanceError
import json
import shutil
from pathlib import Path

import pytest

from app.planning.domain.course import CourseIdentity, Program, Regulation
from app.planning.domain.eligibility import (
    EligibilityRequest,
    EligibilityStatus,
    RuleSetStatus,
)
from app.planning.domain.evaluation import EvaluationOutcome
from app.planning.domain.expressions import (
    AndExpression,
    CoursePassedExpression,
    CourseConcurrentExpression,
    OrExpression,
    UnsupportedExpression,
)
from app.planning.domain.lifecycle import ApprovalStatus, VerificationStatus
from app.planning.domain.reasons import ReasonCode
from app.planning.domain.requirements import RequirementSetStatus
from app.planning.domain.student import StudentState
from app.planning.domain.version import DatasetVersion
from app.planning.eligibility.service import EligibilityService
from app.planning.policy import ExecutionMode, ExecutionPolicy
from app.planning.repositories.adapters.academic_data_source import (
    AcademicEligibilityDataSource,
)
from app.planning.repositories.adapters.academic_data_fingerprint import (
    fingerprint_academic_dataset,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataConfig,
    AcademicDataDiagnostic,
    AcademicDataDiagnosticCode,
    AcademicDataSourceMode,
)
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.rules.evaluator import RuleEvaluator
from tests.planning.test_rule_coverage_adapter import (
    _unreviewed,
    _with_placement_conditions,
)


def test_source_mode_is_separate_from_execution_mode(
    academic_data_root: Path,
) -> None:
    config = AcademicDataConfig(
        package_root=academic_data_root,
        source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
    )

    assert config.source_mode is AcademicDataSourceMode.NORMALIZED_DEVELOPMENT


def test_diagnostic_is_typed_immutable_and_preserves_conflict_ids() -> None:
    diagnostic = AcademicDataDiagnostic(
        code=AcademicDataDiagnosticCode.CONFLICT_PRESENT,
        record_id="PRE-R23:CAIE:CSE486",
        conflict_ids=("CF-2023-019",),
        requires_human_review=True,
    )

    assert diagnostic.code is AcademicDataDiagnosticCode.CONFLICT_PRESENT
    assert diagnostic.conflict_ids == ("CF-2023-019",)
    with pytest.raises(FrozenInstanceError):
        diagnostic.code = AcademicDataDiagnosticCode.SOURCE_UNAVAILABLE


def test_normalized_load_assigns_content_revision_without_rewriting_manifest_version(
    academic_data_root: Path,
) -> None:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=academic_data_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert loaded.value is not None
    assert loaded.dataset_version is not None
    assert loaded.dataset_version.version == "academic-data-normalized-development"
    assert loaded.dataset_version.source == "normalized"
    assert loaded.dataset_version.revision == fingerprint_academic_dataset(
        academic_data_root / "normalized"
    )
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.MANIFEST_MISSING_OR_INVALID
        for diagnostic in loaded.diagnostics
    )


def test_verified_load_is_unavailable_without_normalized_fallback(
    academic_data_root: Path,
) -> None:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=academic_data_root,
            source_mode=AcademicDataSourceMode.VERIFIED_AUTHORITATIVE,
        )
    )

    assert loaded.value is None
    assert loaded.dataset_version is None
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.SOURCE_UNAVAILABLE
        for diagnostic in loaded.diagnostics
    )


def test_normalized_data_cannot_be_selected_for_authoritative_execution(
    academic_data_root: Path,
) -> None:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=academic_data_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
            requested_execution_mode=ExecutionMode.AUTHORITATIVE,
        )
    )

    assert loaded.value is None
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.DATASET_MODE_MISMATCH
        for diagnostic in loaded.diagnostics
    )


def test_requirement_set_lookup_preserves_incomplete_source_coverage(
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized(academic_data_root)

    requirement_set = adapter.get_requirement_set(
        regulation=Regulation.R23,
        program=Program("CAIE"),
    )

    assert requirement_set.status is RequirementSetStatus.INCOMPLETE
    assert requirement_set.dataset_version is not None
    assert requirement_set.dataset_version.revision == adapter.dataset_version.revision
    assert any(
        requirement.requirement_id == "REQ23-001"
        for requirement in requirement_set.requirements
    )


def _load_normalized(academic_data_root: Path) -> JsonAcademicDataAdapter:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=academic_data_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert loaded.value is not None
    return loaded.value


def _test_corequisite_record(
    academic_data_root: Path,
    target_course_id: str,
    partner_course_id: str,
) -> dict[str, object]:
    prerequisites = json.loads(
        (academic_data_root / "normalized" / "prerequisites.json").read_text(
            encoding="utf-8"
        )
    )
    template = next(
        record for record in prerequisites if record["course_id"] == target_course_id
    )
    record = dict(template)
    record["prerequisite_rule_id"] = f"COREQ-TEST-{target_course_id}"
    record["rule_type"] = "COREQUISITE"
    record["expression"] = {
        "type": "CONCURRENT_COURSE",
        "course_id": partner_course_id,
        "course_code": partner_course_id.rsplit(":", 1)[-1],
    }
    return record


def _load_normalized_with_corequisites(
    tmp_path: Path,
    academic_data_root: Path,
    relationships: tuple[tuple[str, str], ...],
) -> JsonAcademicDataAdapter:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    records = [
        _test_corequisite_record(academic_data_root, target, partner)
        for target, partner in relationships
    ]
    (normalized_root / "corequisites.json").write_text(
        json.dumps(records),
        encoding="utf-8",
    )
    return _load_normalized(package_root)


def test_known_non_course_entities_are_diagnosed_but_do_not_poison_load(
    academic_data_root: Path,
) -> None:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=academic_data_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    slot_diagnostics = tuple(
        diagnostic
        for diagnostic in loaded.diagnostics
        if diagnostic.code is AcademicDataDiagnosticCode.UNSUPPORTED_ENTITY_KIND
    )

    assert loaded.value is not None
    assert len(slot_diagnostics) == 19
    assert all(
        ":SLOT:" in (diagnostic.record_id or "") for diagnostic in slot_diagnostics
    )
    assert loaded.value.corequisites_loaded is True
    assert loaded.value.corequisite_count == 0
    assert loaded.value.course_count == 188
    asu_lookup = loaded.value.get_course(CourseIdentity.parse("R23:CAIE:ASUx31"))
    assert asu_lookup.value is not None
    assert asu_lookup.value.approval_status is ApprovalStatus.SOURCE_VERIFIED
    assert not any(
        diagnostic.code is AcademicDataDiagnosticCode.MALFORMED_IDENTITY
        and diagnostic.record_id == "R23:CAIE:ASUx31"
        for diagnostic in loaded.diagnostics
    )


def test_cse112_course_and_direct_prerequisite_are_mapped_from_real_data(
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized(academic_data_root)
    target = CourseIdentity.parse("R18:CESS:CSE112")

    course_lookup = adapter.get_course(target)
    rule_lookup = adapter.get_eligibility_rules(target)

    assert course_lookup.value is not None
    assert course_lookup.value.identity == target
    assert course_lookup.value.approval_status is ApprovalStatus.SOURCE_VERIFIED
    assert course_lookup.value.verification_status is VerificationStatus.SOURCE_VERIFIED
    assert course_lookup.provenance[0].source_id == "SRC-CESS_NEW_BYLAW_2018_PDF"

    assert rule_lookup.value is not None
    assert rule_lookup.value.target_course == target
    assert rule_lookup.value.status is RuleSetStatus.COMPLETE
    assert len(rule_lookup.value.rules) == 1
    expression = rule_lookup.value.rules[0].expression
    assert isinstance(expression, AndExpression)
    assert expression.children == (
        CoursePassedExpression(CourseIdentity.parse("R18:CESS:CSE111")),
        CoursePassedExpression(CourseIdentity.parse("R18:CESS:CSE131")),
    )
    assert rule_lookup.provenance[0].rule_id == "PRE-R18:CESS:CSE112"
    # CSE112 is a specialization course: the faculty-scoped placement rules
    # (R18-016, R18-022) do not apply to it.
    assert not any(
        diagnostic.code is AcademicDataDiagnosticCode.ELIGIBILITY_COVERAGE_GAP
        for diagnostic in rule_lookup.diagnostics
    )


def test_cse486_requires_only_probability_and_statistics_after_owner_resolution(
    academic_data_root: Path,
) -> None:
    # Bylaw 2023 truncates CSE486 after "PHM113 AND"; CF-2023-019 is resolved to
    # PHM113 only (batch Prerequisites doc, confirmed by the project owner).
    adapter = _load_normalized(academic_data_root)
    target = CourseIdentity.parse("R23:CAIE:CSE486")

    course_lookup = adapter.get_course(target)
    rule_lookup = adapter.get_eligibility_rules(target)

    assert course_lookup.value is not None
    assert course_lookup.value.approval_status is ApprovalStatus.SOURCE_VERIFIED
    assert not any(
        diagnostic.code is AcademicDataDiagnosticCode.CONFLICT_PRESENT
        for diagnostic in course_lookup.diagnostics
    )
    assert rule_lookup.value is not None
    assert rule_lookup.value.status is RuleSetStatus.COMPLETE
    expression = rule_lookup.value.rules[0].expression
    assert isinstance(expression, CoursePassedExpression)
    assert expression.course == CourseIdentity.parse("R23:CAIE:PHM113")


def test_cse493_allows_cse392_passed_or_concurrent_from_final_study_plan(
    academic_data_root: Path,
) -> None:
    # Final CAIE study plan (Sep 2025): CSE493 prerequisite is "CSE392 or concurrent".
    adapter = _load_normalized(academic_data_root)

    target = CourseIdentity.parse("R23:CAIE:CSE493")
    cse392 = CourseIdentity.parse("R23:CAIE:CSE392")

    lookup = adapter.get_eligibility_rules(target)

    assert lookup.value is not None
    assert lookup.value.status is RuleSetStatus.COMPLETE
    prerequisite, hours = lookup.value.rules
    assert (hours.rule_id, hours.expression.minimum) == ("R23-014", 101)
    expression = prerequisite.expression
    assert isinstance(expression, OrExpression)
    assert isinstance(expression.children[0], CoursePassedExpression)
    assert isinstance(expression.children[1], CourseConcurrentExpression)
    assert expression.children[0].course == cse392
    assert expression.children[1].course == cse392
    assert prerequisite.approval_status is ApprovalStatus.SOURCE_VERIFIED
    assert not any(
        diagnostic.code is AcademicDataDiagnosticCode.CONFLICT_PRESENT
        for diagnostic in lookup.diagnostics
    )


def test_conditional_and_entry_prerequisites_remain_unsupported(
    tmp_path: Path, academic_data_root: Path
) -> None:
    adapter = _load_normalized(
        _with_placement_conditions(tmp_path, academic_data_root)
    )

    conditional = adapter.get_eligibility_rules(CourseIdentity.parse("R23:CAIE:PHM111"))
    entry_requirement = adapter.get_eligibility_rules(
        CourseIdentity.parse("R18:CESS:MDP081")
    )

    assert conditional.value is not None
    assert conditional.value.status is RuleSetStatus.INCOMPLETE
    assert isinstance(conditional.value.rules[0].expression, AndExpression)
    assert all(
        isinstance(child, UnsupportedExpression)
        for child in conditional.value.rules[0].expression.children
    )
    assert entry_requirement.value is not None
    assert entry_requirement.value.status is RuleSetStatus.INCOMPLETE
    assert isinstance(
        entry_requirement.value.rules[0].expression, UnsupportedExpression
    )
    assert (
        entry_requirement.value.rules[0].expression.source_type == "ENTRY_REQUIREMENT"
    )
    assert ReasonCode.UNSUPPORTED_RULE in entry_requirement.value.reason_codes
    assert (
        ReasonCode.ENTRY_REQUIREMENT_UNRESOLVED in entry_requirement.value.reason_codes
    )


def test_missing_prerequisite_row_is_incomplete_not_complete_empty(
    tmp_path: Path, academic_data_root: Path
) -> None:
    adapter = _load_normalized(_unreviewed(tmp_path, academic_data_root))
    lookup = adapter.get_eligibility_rules(CourseIdentity.parse("R23:CAIE:MDP114"))

    assert lookup.value is not None
    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    assert lookup.value.rules == ()
    assert ReasonCode.MISSING_REQUIRED_DATA in lookup.value.reason_codes


def test_a_global_prerequisite_gates_only_the_courses_it_names(
    tmp_path: Path, academic_data_root: Path
) -> None:
    adapter = _load_normalized(
        _with_placement_conditions(tmp_path, academic_data_root)
    )
    named = adapter.get_eligibility_rules(CourseIdentity.parse("R18:CESS:MDP011"))
    other = adapter.get_eligibility_rules(CourseIdentity.parse("R18:CESS:CSE111"))

    assert named.value is not None
    assert named.value.status is RuleSetStatus.INCOMPLETE
    assert {
        diagnostic.record_id
        for diagnostic in named.diagnostics
        if diagnostic.code is AcademicDataDiagnosticCode.ELIGIBILITY_COVERAGE_GAP
    } == {"R18-TEST-GLOBAL"}
    assert other.value is not None
    assert other.value.status is RuleSetStatus.COMPLETE
    assert other.value.rules == ()


@pytest.mark.parametrize(
    "course_id",
    [
        "R23:CAIE:PHM111",
        "R23:CAIE:PHM121",
        "R23:CAIE:PHM122",
        "R23:CAIE:PHM131",
        "R23:CAIE:PHM141",
        "R18:CESS:PHM012",
        "R18:CESS:PHM021",
        "R18:CESS:PHM022",
        "R18:CESS:PHM031",
        "R18:CESS:PHM041",
        "R18:CESS:MDP081",
        "R18:CESS:MDP011",
    ],
)
def test_first_year_courses_have_no_prerequisite(
    academic_data_root: Path, course_id: str
) -> None:
    # Project owner, 2026-12-25: nobody takes the placement courses.
    rule_set = (
        _load_normalized(academic_data_root)
        .get_eligibility_rules(CourseIdentity.parse(course_id))
        .value
    )
    assert rule_set is not None
    assert rule_set.status is RuleSetStatus.COMPLETE
    assert rule_set.rules == ()


def test_supported_r23_prerequisite_can_be_complete_when_coverage_is_known(
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized(academic_data_root)
    lookup = adapter.get_eligibility_rules(CourseIdentity.parse("R23:CAIE:CSE142"))

    assert lookup.value is not None
    assert lookup.value.status is RuleSetStatus.COMPLETE
    assert len(lookup.value.rules) == 1
    assert isinstance(lookup.value.rules[0].expression, CoursePassedExpression)


def test_isolated_corequisite_does_not_incomplete_unrelated_course(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized_with_corequisites(
        tmp_path,
        academic_data_root,
        (("R23:CAIE:CSE493", "R23:CAIE:CSE392"),),
    )
    lookup = adapter.get_eligibility_rules(CourseIdentity.parse("R23:CAIE:CSE142"))

    assert lookup.value is not None
    assert lookup.value.status is RuleSetStatus.COMPLETE
    assert not any(diagnostic.field == "corequisites" for diagnostic in lookup.diagnostics)


def test_corequisite_coverage_is_attached_to_the_target_course(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized_with_corequisites(
        tmp_path,
        academic_data_root,
        (("R23:CAIE:CSE493", "R23:CAIE:CSE392"),),
    )
    target = CourseIdentity.parse("R23:CAIE:CSE493")
    lookup = adapter.get_eligibility_rules(target)

    assert lookup.value is not None
    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    assert any(
        diagnostic.course_id == target and diagnostic.field == "corequisites"
        for diagnostic in lookup.diagnostics
    )


def test_multiple_unrelated_courses_remain_complete_with_one_corequisite_record(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized_with_corequisites(
        tmp_path,
        academic_data_root,
        (("R23:CAIE:CSE493", "R23:CAIE:CSE392"),),
    )

    for course_id in ("R23:CAIE:CSE142", "R23:CAIE:PHM213"):
        lookup = adapter.get_eligibility_rules(CourseIdentity.parse(course_id))
        assert lookup.value is not None
        assert lookup.value.status is RuleSetStatus.COMPLETE
        assert not any(
            diagnostic.field == "corequisites" for diagnostic in lookup.diagnostics
        )


def test_empty_corequisite_dataset_preserves_complete_course_behavior(
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized(academic_data_root)
    lookup = adapter.get_eligibility_rules(CourseIdentity.parse("R23:CAIE:CSE142"))

    assert adapter.corequisite_count == 0
    assert lookup.value is not None
    assert lookup.value.status is RuleSetStatus.COMPLETE
    assert not any(diagnostic.field == "corequisites" for diagnostic in lookup.diagnostics)


def test_multiple_corequisite_records_remain_scoped_to_their_targets(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized_with_corequisites(
        tmp_path,
        academic_data_root,
        (
            ("R23:CAIE:CSE493", "R23:CAIE:CSE392"),
            ("R23:CAIE:CSE494", "R23:CAIE:CSE493"),
        ),
    )

    for course_id in ("R23:CAIE:CSE493", "R23:CAIE:CSE494"):
        lookup = adapter.get_eligibility_rules(CourseIdentity.parse(course_id))
        assert any(diagnostic.field == "corequisites" for diagnostic in lookup.diagnostics)

    unrelated = adapter.get_eligibility_rules(CourseIdentity.parse("R23:CAIE:CSE142"))
    assert unrelated.value is not None
    assert unrelated.value.status is RuleSetStatus.COMPLETE
    assert not any(
        diagnostic.field == "corequisites" for diagnostic in unrelated.diagnostics
    )


def test_isolated_corequisite_does_not_remove_unrelated_eligible_result(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized_with_corequisites(
        tmp_path,
        academic_data_root,
        (("R23:CAIE:CSE493", "R23:CAIE:CSE392"),),
    )
    target = CourseIdentity.parse("R23:CAIE:CSE142")
    course = adapter.get_course(target).value
    rule_set = adapter.get_eligibility_rules(target).value

    assert course is not None
    assert rule_set is not None
    result = _adapter_eligibility_service().check(
        EligibilityRequest(
            student=StudentState(
                student_id="adapter-caie-student",
                regulation=Regulation.R23,
                program=Program("CAIE"),
                passed_courses=frozenset({CourseIdentity.parse("R23:CAIE:CSE141")}),
            ),
            course=course,
            rule_set=rule_set,
        )
    )

    assert result.status is EligibilityStatus.ELIGIBLE
    assert result.eligible is True


def test_missing_corequisite_artifact_is_not_treated_as_empty(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    (normalized_root / "corequisites.json").unlink()

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert loaded.value is None
    assert loaded.dataset_version is None
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.DATASET_FINGERPRINT_INVALID
        and "corequisites.json" in (diagnostic.detail or "")
        for diagnostic in loaded.diagnostics
    )


def test_corrupt_normalized_file_fails_closed_with_actionable_diagnostic(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    (normalized_root / "courses.json").write_text("{not valid json", encoding="utf-8")

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert loaded.value is None
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.DATASET_FINGERPRINT_INVALID
        and "courses.json" in (diagnostic.detail or "")
        for diagnostic in loaded.diagnostics
    )


def test_invalid_manifest_keeps_explicit_development_dataset_identity(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    (normalized_root / "dataset_manifest.json").write_text(
        json.dumps({"dataset_version": None}),
        encoding="utf-8",
    )

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert loaded.value is not None
    assert loaded.dataset_version is not None
    assert loaded.dataset_version.version == "academic-data-normalized-development"
    assert loaded.dataset_version.revision == fingerprint_academic_dataset(
        normalized_root
    )
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.MANIFEST_MISSING_OR_INVALID
        for diagnostic in loaded.diagnostics
    )


def test_normalized_manifest_source_hash_is_not_used_as_content_revision(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    (normalized_root / "dataset_manifest.json").write_text(
        json.dumps(
            {
                "dataset_version": "normalized-2026.10",
                "source_hash": "legacy-pipeline-hash",
            }
        ),
        encoding="utf-8",
    )

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert loaded.value is not None
    assert loaded.dataset_version is not None
    assert loaded.dataset_version.version == "normalized-2026.10"
    assert loaded.dataset_version.source == "normalized"
    assert loaded.dataset_version.revision == fingerprint_academic_dataset(
        normalized_root
    )
    assert loaded.dataset_version.revision != "legacy-pipeline-hash"


def test_matching_manifest_content_fingerprint_is_accepted(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    content_fingerprint = fingerprint_academic_dataset(normalized_root)
    (normalized_root / "dataset_manifest.json").write_text(
        json.dumps(
            {
                "dataset_version": "normalized-2026.10",
                "content_fingerprint": content_fingerprint,
                "source_hash": "legacy-pipeline-hash",
            }
        ),
        encoding="utf-8",
    )

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert loaded.value is not None
    assert loaded.dataset_version is not None
    assert loaded.dataset_version.revision == content_fingerprint


def test_mismatched_manifest_content_fingerprint_fails_closed(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    (normalized_root / "dataset_manifest.json").write_text(
        json.dumps(
            {
                "dataset_version": "normalized-2026.10",
                "content_fingerprint": "0" * 64,
            }
        ),
        encoding="utf-8",
    )

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert loaded.value is None
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.DATASET_FINGERPRINT_INVALID
        and "content_fingerprint" in (diagnostic.detail or "")
        for diagnostic in loaded.diagnostics
    )


def test_reloading_normalized_data_recomputes_content_revision(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)

    first = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    courses_path = normalized_root / "courses.json"
    courses = json.loads(courses_path.read_text(encoding="utf-8"))
    courses[0]["course_name"] = "Changed only for reload coverage"
    courses_path.write_text(json.dumps(courses), encoding="utf-8")
    second = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert first.dataset_version is not None
    assert second.dataset_version is not None
    assert first.dataset_version.version == second.dataset_version.version
    assert first.dataset_version.source == second.dataset_version.source
    assert first.dataset_version.revision != second.dataset_version.revision


def test_authoritative_manifest_revision_is_preserved(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    verified_root = package_root / "verified"
    shutil.copytree(academic_data_root / "normalized", verified_root)
    (verified_root / "dataset_manifest.json").write_text(
        json.dumps(
            {
                "dataset_version": "verified-2026.10",
                "source_hash": "legacy-authoritative-hash",
            }
        ),
        encoding="utf-8",
    )

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.VERIFIED_AUTHORITATIVE,
        )
    )

    assert loaded.value is not None
    assert loaded.dataset_version is not None
    assert loaded.dataset_version.version == "verified-2026.10"
    assert loaded.dataset_version.revision == "legacy-authoritative-hash"


def test_incomplete_child_preserves_supported_siblings_in_expression_tree(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    package_root = tmp_path / "academic"
    normalized_root = package_root / "normalized"
    shutil.copytree(academic_data_root / "normalized", normalized_root)
    prerequisite_path = normalized_root / "prerequisites.json"
    prerequisites = json.loads(prerequisite_path.read_text(encoding="utf-8"))
    cse112 = next(
        record for record in prerequisites if record["course_id"] == "R18:CESS:CSE112"
    )
    cse112["expression"]["conditions"][1] = {}
    prerequisite_path.write_text(json.dumps(prerequisites), encoding="utf-8")

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=package_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert loaded.value is not None
    lookup = loaded.value.get_eligibility_rules(CourseIdentity.parse("R18:CESS:CSE112"))

    assert lookup.value is not None
    assert len(lookup.value.rules) == 1
    expression = lookup.value.rules[0].expression
    assert isinstance(expression, AndExpression)
    assert isinstance(expression.children[0], CoursePassedExpression)
    assert isinstance(expression.children[1], UnsupportedExpression)
    assert expression.children[1].source_type == "INCOMPLETE_EXPRESSION"
    assert any(
        diagnostic.code is AcademicDataDiagnosticCode.INCOMPLETE_EXPRESSION
        for diagnostic in lookup.diagnostics
    )


def test_reordered_source_records_produce_identical_typed_lookups(
    tmp_path: Path,
    academic_data_root: Path,
) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    source_root = academic_data_root / "normalized"
    shutil.copytree(source_root, first_root / "normalized")
    shutil.copytree(source_root, second_root / "normalized")
    for root in (first_root, second_root):
        for filename in ("courses.json", "prerequisites.json", "academic_rules.json"):
            path = root / "normalized" / filename
            values = json.loads(path.read_text(encoding="utf-8"))
            values.reverse()
            path.write_text(json.dumps(values), encoding="utf-8")

    first = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=first_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    second = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=second_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert first.value is not None
    assert second.value is not None
    target = CourseIdentity.parse("R18:CESS:CSE112")
    assert first.value.get_course(target).value == second.value.get_course(target).value
    assert (
        first.value.get_eligibility_rules(target).value
        == second.value.get_eligibility_rules(target).value
    )
    assert (
        first.value.get_eligibility_rules(target).diagnostics
        == second.value.get_eligibility_rules(target).diagnostics
    )


def test_json_adapter_matches_narrow_typed_data_source_boundary(
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized(academic_data_root)

    assert isinstance(adapter, AcademicEligibilityDataSource)


def _adapter_eligibility_service() -> EligibilityService:
    """Use an explicitly test-scoped version, not an invented adapter version."""

    return EligibilityService(
        RuleEvaluator(
            ExecutionPolicy.development(),
            DatasetVersion("adapter-test-only"),
        )
    )


def _student_with_passes(*course_ids: str) -> StudentState:
    return StudentState(
        student_id="adapter-student",
        regulation=Regulation.R18,
        program=Program("CESS"),
        passed_courses=frozenset(
            CourseIdentity.parse(course_id) for course_id in course_ids
        ),
    )


def test_real_cse112_missing_direct_prerequisite_is_definitively_not_eligible(
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized(academic_data_root)
    target = CourseIdentity.parse("R18:CESS:CSE112")
    course = adapter.get_course(target).value
    rule_set = adapter.get_eligibility_rules(target).value

    assert course is not None
    assert rule_set is not None
    result = _adapter_eligibility_service().check(
        EligibilityRequest(
            student=_student_with_passes("R18:CESS:CSE111"),
            course=course,
            rule_set=rule_set,
        )
    )

    assert result.status is EligibilityStatus.NOT_ELIGIBLE
    assert result.eligible is False
    assert result.requires_human_review is False
    assert result.rule_results[0].outcome is EvaluationOutcome.UNSATISFIED
    assert ReasonCode.MISSING_REQUIRED_DATA not in result.reason_codes


def test_real_cse112_satisfied_direct_prerequisite_is_definitively_eligible(
    academic_data_root: Path,
) -> None:
    adapter = _load_normalized(academic_data_root)

    target = CourseIdentity.parse("R18:CESS:CSE112")
    course = adapter.get_course(target).value
    rule_set = adapter.get_eligibility_rules(target).value

    assert course is not None
    assert rule_set is not None
    result = _adapter_eligibility_service().check(
        EligibilityRequest(
            student=_student_with_passes(
                "R18:CESS:CSE111",
                "R18:CESS:CSE131",
            ),
            course=course,
            rule_set=rule_set,
        )
    )

    assert result.status is EligibilityStatus.ELIGIBLE
    assert result.eligible is True
    assert result.rule_results[0].outcome is EvaluationOutcome.SATISFIED
    assert result.requires_human_review is False
