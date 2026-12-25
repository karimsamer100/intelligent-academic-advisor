"""Explicit prerequisite/corequisite rule-coverage contract (adapter side).

The contract: a missing row, an empty array or a null text field never means
"no rules"; only a reviewed ``COMPLETE_NO_RULES`` record does, and coverage
completeness is independent of approval and verification.
"""

from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from app.planning.domain.course import CourseIdentity, Program, Regulation
from app.planning.domain.eligibility import (
    EligibilityRequest,
    EligibilityStatus,
    RuleSetStatus,
)
from app.planning.domain.reasons import ReasonCode
from app.planning.domain.student import StudentState
from app.planning.domain.version import DatasetVersion
from app.planning.eligibility.service import EligibilityService
from app.planning.policy import ExecutionPolicy
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.repositories.adapters.academic_data_fingerprint import (
    AcademicDatasetFingerprintError,
    fingerprint_academic_dataset,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataConfig,
    AcademicDataDiagnosticCode,
    AcademicDataSourceMode,
)
from app.planning.rules.evaluator import RuleEvaluator

CSE121 = "R23:CAIE:MDP114"  # shipped data: no prerequisite row
# (Every shipped course is reviewed since 2026-12-25; ``_unreviewed`` puts this one back
# to the UNKNOWN statement the pipeline writes for a course nobody reviewed.)
CSE142 = "R23:CAIE:CSE142"  # shipped data: one complete prerequisite rule
CSE241 = "R23:CAIE:CSE241"
SOURCE_ID = "SRC-BYLAW_2023_PDF"


def _package(
    tmp_path: Path,
    academic_data_root: Path,
    coverage: list[dict[str, Any]] | str | None,
) -> Path:
    """Copy the tracked dataset and replace/remove its rule_coverage.json."""

    root = tmp_path / "academic"
    shutil.copytree(academic_data_root / "normalized", root / "normalized")
    target = root / "normalized" / "rule_coverage.json"
    if coverage is None:
        target.unlink(missing_ok=True)
    elif isinstance(coverage, str):
        target.write_text(coverage, encoding="utf-8")
    else:
        target.write_text(json.dumps(coverage), encoding="utf-8")
    return root


def _load(root: Path) -> JsonAcademicDataAdapter:
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert loaded.value is not None, loaded.diagnostics
    return loaded.value


def _shipped(academic_data_root: Path) -> list[dict[str, Any]]:
    return json.loads(
        (academic_data_root / "normalized" / "rule_coverage.json").read_text(
            encoding="utf-8"
        )
    )


def _record(
    shipped: list[dict[str, Any]], course_id: str, kind: str = "PREREQUISITE"
) -> dict[str, Any]:
    return deepcopy(
        next(
            r
            for r in shipped
            if r["course_id"] == course_id and r["relation_kind"] == kind
        )
    )


def _with(
    shipped: list[dict[str, Any]], replacement: dict[str, Any]
) -> list[dict[str, Any]]:
    out = [r for r in shipped if r["coverage_id"] != replacement["coverage_id"]]
    out.append(replacement)
    return out


def _unknown(record: dict[str, Any]) -> dict[str, Any]:
    """The statement the pipeline writes for a course with no row and no review."""

    record.update(
        {
            "coverage_status": "UNKNOWN",
            "coverage_basis": "NO_RECORD_FOUND",
            "rule_ids": [],
            "evidence_note": "Synthetic test record: nothing was extracted.",
            "extraction_method": "NO_RELATION_ROW",
            "reviewed_by": None,
            "reviewed_at": None,
            "verification_status": "NEEDS_VERIFICATION",
            "approval_status": "PENDING_ACADEMIC_REVIEW",
        }
    )
    return record


def _unreviewed(
    tmp_path: Path, academic_data_root: Path, *course_ids: str
) -> Path:
    """The shipped dataset with these courses back to UNKNOWN coverage."""

    coverage = _shipped(academic_data_root)
    for course_id in course_ids or (CSE121,):
        coverage = _with(coverage, _unknown(_record(coverage, course_id)))
    return _package(tmp_path, academic_data_root, coverage)


def _with_placement_conditions(tmp_path: Path, academic_data_root: Path) -> Path:
    """The shipped dataset plus the printed entry conditions the owner removed.

    PHM111 (R23) and MDP081 (R18) get back a condition that no student record can
    answer, and R18 gets a prerequisite that covers a list of courses.  The shipped
    data has none of these since 2026-12-25; the adapter must still fail closed.
    """

    codes = {"R23:CAIE:PHM111", "R18:CESS:MDP081"}
    root = _package(
        tmp_path,
        academic_data_root,
        [r for r in _shipped(academic_data_root) if r["course_id"] not in codes],
    )
    rows_path = root / "normalized" / "prerequisites.json"
    rows = json.loads(rows_path.read_text(encoding="utf-8"))
    template = rows[0]
    for course_id, kind, expression in (
        (
            "R23:CAIE:PHM111",
            "CONDITIONAL_PREREQUISITE",
            {
                "type": "AND",
                "conditions": [
                    {
                        "type": "CONDITIONAL_COURSE_PASSED",
                        "course_id": None,
                        "course_code": code,
                        "external_reference": True,
                        "condition_note": "Synthetic: waived by a placement test.",
                    }
                    for code in ("ASU041", "PHM011")
                ],
            },
        ),
        (
            "R18:CESS:MDP081",
            "ENTRY_REQUIREMENT",
            {"type": "ENTRY_REQUIREMENT", "code": "Eng"},
        ),
    ):
        regulation, program, _ = course_id.split(":")
        rows.append(
            {
                **template,
                "prerequisite_rule_id": f"PRE-{course_id}",
                "course_id": course_id,
                "regulation": 2000 + int(regulation[1:]),
                "program": program,
                "rule_type": kind,
                "expression": expression,
                "source_text": "synthetic entry condition",
                "conflict_ids": [],
            }
        )
    rows_path.write_text(json.dumps(rows), encoding="utf-8")

    rules_path = root / "normalized" / "academic_rules.json"
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    rules.append(
        {
            **next(r for r in rules if r["rule_id"] == "R18-011"),
            "rule_id": "R18-TEST-GLOBAL",
            "rule_type": "GLOBAL_COURSE_PREREQUISITE",
            "conditions": {"course_codes": "MDP011,MDP081"},
            "result": {"required_course_code": "ASU011"},
        }
    )
    rules_path.write_text(json.dumps(rules), encoding="utf-8")
    return root


def _reviewed_no_rules(record: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    record.update(
        {
            "coverage_status": "COMPLETE_NO_RULES",
            "coverage_basis": "EXPLICIT_NONE_STATEMENT",
            "rule_ids": [],
            "evidence_note": "Synthetic test review: source states there is none.",
            "source_id": SOURCE_ID,
            "source_page": 161,
            "reviewed_by": "Test Reviewer",
            "reviewed_at": "2026-01-01",
            "verification_status": "SOURCE_VERIFIED",
            "approval_status": "ACADEMICALLY_REVIEWED",
            "conflict_ids": [],
        }
    )
    record.update(overrides)
    return record


def _lookup(adapter: JsonAcademicDataAdapter, course_id: str):
    return adapter.get_eligibility_rules(CourseIdentity.parse(course_id))


def _service() -> EligibilityService:
    return EligibilityService(
        RuleEvaluator(
            ExecutionPolicy.development(),
            DatasetVersion("academic-data-normalized-development", source="normalized"),
        )
    )


def _check(adapter: JsonAcademicDataAdapter, course_id: str, *passed: str):
    identity = CourseIdentity.parse(course_id)
    course = adapter.get_course(identity).value
    rule_set = adapter.get_eligibility_rules(identity).value
    assert course is not None and rule_set is not None
    return _service().check(
        EligibilityRequest(
            student=StudentState(
                student_id="coverage-test-student",
                regulation=Regulation.R23,
                program=Program("CAIE"),
                passed_courses=frozenset(CourseIdentity.parse(c) for c in passed),
            ),
            course=course,
            rule_set=rule_set,
        )
    )


# --------------------------------------------------------------------------
# Absence never means "no rules"
# --------------------------------------------------------------------------


def test_missing_coverage_artifact_keeps_rowless_course_incomplete(
    tmp_path: Path, academic_data_root: Path
) -> None:
    adapter = _load(_package(tmp_path, academic_data_root, None))

    rule_set = _lookup(adapter, CSE121).value

    assert rule_set.status is RuleSetStatus.INCOMPLETE
    assert rule_set.rules == ()
    assert ReasonCode.MISSING_REQUIRED_DATA in rule_set.reason_codes


def test_empty_coverage_array_does_not_establish_no_rules(
    tmp_path: Path, academic_data_root: Path
) -> None:
    adapter = _load(_package(tmp_path, academic_data_root, []))

    rule_set = _lookup(adapter, CSE121).value

    assert rule_set.status is RuleSetStatus.INCOMPLETE
    assert rule_set.rules == ()


def test_null_prerequisite_text_does_not_establish_no_rules(
    tmp_path: Path, academic_data_root: Path
) -> None:
    courses = json.loads(
        (academic_data_root / "normalized" / "courses.json").read_text(
            encoding="utf-8"
        )
    )
    course = next(c for c in courses if c["course_id"] == CSE121)
    assert course["prerequisites_text"] is None

    adapter = _load(_unreviewed(tmp_path, academic_data_root))
    assert _lookup(adapter, CSE121).value.status is RuleSetStatus.INCOMPLETE


def test_unknown_coverage_is_explicit_incomplete_with_provenance(
    tmp_path: Path, academic_data_root: Path
) -> None:
    adapter = _load(_unreviewed(tmp_path, academic_data_root))

    lookup = _lookup(adapter, CSE121)

    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    coverage_gaps = [
        d for d in lookup.diagnostics if d.source_type == "rule_coverage"
    ]
    assert len(coverage_gaps) == 1
    assert coverage_gaps[0].record_id == f"COV-PRE-{CSE121}"
    assert coverage_gaps[0].source_id == SOURCE_ID
    assert "UNKNOWN" in (coverage_gaps[0].detail or "")


def test_unknown_coverage_course_still_requires_human_review(
    tmp_path: Path, academic_data_root: Path
) -> None:
    adapter = _load(_unreviewed(tmp_path, academic_data_root))

    result = _check(adapter, CSE121)

    assert result.status is EligibilityStatus.HUMAN_REVIEW_REQUIRED
    assert result.eligible is None
    assert result.metadata.authoritative is False
    assert result.metadata.requires_human_review is True
    assert ReasonCode.MISSING_REQUIRED_DATA in result.metadata.reason_codes


# --------------------------------------------------------------------------
# Reviewed COMPLETE_NO_RULES
# --------------------------------------------------------------------------


def test_reviewed_no_rules_maps_to_complete_rule_set_without_approval(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = _with(shipped, _reviewed_no_rules(_record(shipped, CSE121)))
    adapter = _load(_package(tmp_path, academic_data_root, coverage))

    rule_set = _lookup(adapter, CSE121).value
    result = _check(adapter, CSE121)

    assert rule_set.status is RuleSetStatus.COMPLETE
    assert rule_set.rules == ()
    # Completeness is not approval: the lifecycle reason stays visible.
    assert ReasonCode.UNAPPROVED_RULE in rule_set.reason_codes
    assert result.status is EligibilityStatus.ELIGIBLE
    assert result.eligible is True
    assert result.metadata.authoritative is False
    assert ReasonCode.UNAPPROVED_RULE in result.metadata.reason_codes


@pytest.mark.parametrize(
    "overrides",
    [
        {"coverage_basis": "NO_RECORD_FOUND"},
        {"coverage_basis": None},
        {"reviewed_by": None},
        {"reviewed_at": None},
        {"source_id": "SRC-DOES-NOT-EXIST"},
        {"source_id": None},
        {"source_page": None},
        {"verification_status": "NEEDS_VERIFICATION"},
        {"approval_status": "PENDING_ACADEMIC_REVIEW"},
        {"approval_status": "EXTRACTED"},
        {"approval_status": "BLOCKED"},
        {"conflict_ids": ["CF-TEST"]},
        {"rule_ids": ["PRE-R23:CAIE:CSE141"]},
    ],
)
def test_no_rules_without_complete_evidence_fails_closed(
    tmp_path: Path, academic_data_root: Path, overrides: dict[str, Any]
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = _with(
        shipped, _reviewed_no_rules(_record(shipped, CSE121), **overrides)
    )
    adapter = _load(_package(tmp_path, academic_data_root, coverage))

    rule_set = _lookup(adapter, CSE121).value

    assert rule_set.status is RuleSetStatus.INCOMPLETE
    assert _check(adapter, CSE121).status is EligibilityStatus.HUMAN_REVIEW_REQUIRED


def test_no_rules_claim_is_rejected_when_rule_rows_exist(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = _with(shipped, _reviewed_no_rules(_record(shipped, CSE142)))
    adapter = _load(_package(tmp_path, academic_data_root, coverage))

    lookup = _lookup(adapter, CSE142)

    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    assert lookup.value.rules  # the rule row is still mapped and visible


def _approved(record: dict[str, Any]) -> dict[str, Any]:
    record.update(
        approval_status="APPROVED",
        approved_by="Test Approver",
        approved_at="2026-01-02",
    )
    return record


def _verified(
    tmp_path: Path,
    academic_data_root: Path,
    coverage: list[dict[str, Any]] | None,
    *,
    approve_course: str | None = CSE121,
) -> JsonAcademicDataAdapter:
    """Authoritative-mode copy of the tracked dataset with one approved course."""

    root = tmp_path / "verified-root"
    shutil.copytree(academic_data_root / "normalized", root / "verified")
    target = root / "verified" / "rule_coverage.json"
    if coverage is None:
        target.unlink()
    else:
        target.write_text(json.dumps(coverage), encoding="utf-8")
    if approve_course is not None:
        courses_path = root / "verified" / "courses.json"
        courses = json.loads(courses_path.read_text(encoding="utf-8"))
        for course in courses:
            if course["course_id"] == approve_course:
                course.update(
                    approval_status="APPROVED",
                    verification_status="SOURCE_VERIFIED",
                    approved_by="Test Approver",
                    approved_at="2026-01-02",
                )
        courses_path.write_text(json.dumps(courses), encoding="utf-8")
    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=root,
            source_mode=AcademicDataSourceMode.VERIFIED_AUTHORITATIVE,
        )
    )
    assert loaded.value is not None, loaded.diagnostics
    return loaded.value


def _no_rules_pair(
    shipped: list[dict[str, Any]], *, approve_prerequisite=True, approve_corequisite=True
) -> list[dict[str, Any]]:
    prerequisite = _reviewed_no_rules(_record(shipped, CSE121))
    corequisite = _reviewed_no_rules(_coreq(shipped, CSE121))
    if approve_prerequisite:
        _approved(prerequisite)
    if approve_corequisite:
        _approved(corequisite)
    return [*_with(shipped, prerequisite), corequisite]


def test_authoritative_mode_requires_approved_no_rules_coverage(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)

    unapproved = _verified(
        tmp_path / "u",
        academic_data_root,
        _no_rules_pair(shipped, approve_prerequisite=False),
    )
    approved = _verified(tmp_path / "a", academic_data_root, _no_rules_pair(shipped))

    assert _lookup(unapproved, CSE121).value.status is RuleSetStatus.INCOMPLETE
    assert _lookup(approved, CSE121).value.status is RuleSetStatus.COMPLETE


def test_authoritative_mode_rejects_missing_corequisite_coverage(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    prerequisite_only = _with(
        shipped, _approved(_reviewed_no_rules(_record(shipped, CSE121)))
    )

    no_statement = _verified(tmp_path / "a", academic_data_root, prerequisite_only)
    no_artifact = _verified(tmp_path / "b", academic_data_root, None)

    lookup = _lookup(no_statement, CSE121)
    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    assert any(d.field == "corequisites" for d in lookup.diagnostics)
    assert any(d.field == "corequisites" for d in _lookup(no_artifact, CSE142).diagnostics)
    assert _lookup(no_artifact, CSE142).value.status is RuleSetStatus.INCOMPLETE


@pytest.mark.parametrize(
    "overrides",
    [
        {"coverage_status": "UNKNOWN", "coverage_basis": "NO_RECORD_FOUND"},
        {"coverage_status": "INCOMPLETE"},
        {"coverage_status": "UNSUPPORTED"},
        {"approval_status": "ACADEMICALLY_REVIEWED"},  # reviewed, not approved
        {"approval_status": "PENDING_ACADEMIC_REVIEW"},
        {"reviewed_by": None},
    ],
)
def test_authoritative_mode_rejects_non_approved_or_incomplete_corequisites(
    tmp_path: Path, academic_data_root: Path, overrides: dict[str, Any]
) -> None:
    shipped = _shipped(academic_data_root)
    pair = _no_rules_pair(shipped)
    pair[-1].update(overrides)
    adapter = _verified(tmp_path, academic_data_root, pair)

    assert _lookup(adapter, CSE121).value.status is RuleSetStatus.INCOMPLETE


def test_authoritative_eligibility_needs_approved_corequisite_coverage(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)

    def authoritative_check(adapter: JsonAcademicDataAdapter):
        identity = CourseIdentity.parse(CSE121)
        course = adapter.get_course(identity).value
        rule_set = adapter.get_eligibility_rules(identity).value
        service = EligibilityService(
            RuleEvaluator(
                ExecutionPolicy.authoritative(),
                DatasetVersion("coverage-test-verified", source="verified"),
            )
        )
        return service.check(
            EligibilityRequest(
                student=StudentState(
                    student_id="coverage-test-student",
                    regulation=Regulation.R23,
                    program=Program("CAIE"),
                    passed_courses=frozenset(),
                ),
                course=course,
                rule_set=rule_set,
            )
        )

    approved = authoritative_check(
        _verified(tmp_path / "a", academic_data_root, _no_rules_pair(shipped))
    )
    missing = authoritative_check(
        _verified(
            tmp_path / "b",
            academic_data_root,
            _with(shipped, _approved(_reviewed_no_rules(_record(shipped, CSE121)))),
        )
    )

    assert approved.status is EligibilityStatus.ELIGIBLE
    assert approved.metadata.authoritative is True
    assert missing.status is EligibilityStatus.HUMAN_REVIEW_REQUIRED
    assert missing.metadata.authoritative is False


def test_authoritative_mode_requires_approved_prerequisite_coverage_too(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    corequisite = _approved(_reviewed_no_rules(_coreq(shipped, CSE142)))

    # Rule rows exist but the explicit prerequisite statement is only SOURCE_VERIFIED.
    unapproved = _verified(
        tmp_path / "u", academic_data_root, [*shipped, corequisite], approve_course=CSE142
    )
    approved_statement = _approved(_record(shipped, CSE142))
    approved = _verified(
        tmp_path / "a",
        academic_data_root,
        [*_with(shipped, approved_statement), corequisite],
        approve_course=CSE142,
    )
    # No prerequisite statement at all for a course that has rule rows.
    no_statement = _verified(
        tmp_path / "n",
        academic_data_root,
        [r for r in [*shipped, corequisite] if r["coverage_id"] != approved_statement["coverage_id"]],
        approve_course=CSE142,
    )

    unapproved_lookup = _lookup(unapproved, CSE142)
    assert unapproved_lookup.value.status is RuleSetStatus.INCOMPLETE
    assert ReasonCode.UNAPPROVED_RULE in unapproved_lookup.value.reason_codes
    assert _lookup(approved, CSE142).value.status is RuleSetStatus.COMPLETE
    assert _lookup(no_statement, CSE142).value.status is RuleSetStatus.INCOMPLETE


def test_development_mode_prerequisite_behavior_is_unchanged_by_the_gate(
    academic_data_root: Path,
) -> None:
    lookup = _lookup(_load(academic_data_root), CSE142)

    assert lookup.value.status is RuleSetStatus.COMPLETE
    assert not any(d.source_type == "rule_coverage" for d in lookup.diagnostics)


def test_development_mode_corequisite_behavior_is_unchanged(
    academic_data_root: Path,
) -> None:
    adapter = _load(academic_data_root)

    lookup = _lookup(adapter, CSE142)

    assert lookup.value.status is RuleSetStatus.COMPLETE
    assert not any(d.field == "corequisites" for d in lookup.diagnostics)


# --------------------------------------------------------------------------
# Rules, incomplete, unsupported
# --------------------------------------------------------------------------


def test_complete_with_rules_matches_legacy_rule_mapping(
    tmp_path: Path, academic_data_root: Path
) -> None:
    with_coverage = _lookup(_load(academic_data_root), CSE142).value
    without = _lookup(
        _load(_package(tmp_path, academic_data_root, None)), CSE142
    ).value

    assert with_coverage.status is RuleSetStatus.COMPLETE
    assert with_coverage.rules == without.rules
    assert with_coverage.reason_codes == without.reason_codes


def test_complete_with_rules_that_disagrees_with_rows_fails_closed(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    record = _record(shipped, CSE142)
    record["rule_ids"] = ["PRE-R23:CAIE:SOMETHING-ELSE"]
    adapter = _load(
        _package(tmp_path, academic_data_root, _with(shipped, record))
    )

    assert _lookup(adapter, CSE142).value.status is RuleSetStatus.INCOMPLETE


@pytest.mark.parametrize("status", ["INCOMPLETE", "UNKNOWN", "UNSUPPORTED"])
def test_non_complete_coverage_makes_a_clean_rule_set_incomplete(
    tmp_path: Path, academic_data_root: Path, status: str
) -> None:
    shipped = _shipped(academic_data_root)
    record = _record(shipped, CSE142)
    record["coverage_status"] = status
    adapter = _load(
        _package(tmp_path, academic_data_root, _with(shipped, record))
    )

    lookup = _lookup(adapter, CSE142)

    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    assert lookup.value.rules  # visible, never dropped
    if status == "UNSUPPORTED":
        assert ReasonCode.UNSUPPORTED_RULE in lookup.value.reason_codes
    assert _check(adapter, CSE142, "R23:CAIE:CSE141").eligible is None


def test_coverage_completeness_does_not_imply_course_approval(
    academic_data_root: Path,
) -> None:
    adapter = _load(academic_data_root)

    result = _check(adapter, CSE142, "R23:CAIE:CSE141")

    assert result.status is EligibilityStatus.ELIGIBLE
    assert result.metadata.authoritative is False
    assert ReasonCode.UNAPPROVED_RULE in result.metadata.reason_codes


def test_unknown_status_value_and_duplicate_records_fail_closed(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    bad = _record(shipped, CSE142)
    bad["coverage_status"] = "PROBABLY_NONE"
    adapter = _load(_package(tmp_path / "a", academic_data_root, _with(shipped, bad)))
    assert _lookup(adapter, CSE142).value.status is RuleSetStatus.INCOMPLETE

    duplicate = [*shipped, _record(shipped, CSE142)]
    adapter = _load(_package(tmp_path / "b", academic_data_root, duplicate))
    assert _lookup(adapter, CSE142).value.status is RuleSetStatus.INCOMPLETE


@pytest.mark.parametrize("content", ["{not json", '{"not": "an array"}'])
def test_unreadable_coverage_artifact_refuses_to_load_the_dataset(
    tmp_path: Path, academic_data_root: Path, content: str
) -> None:
    """A present-but-malformed artifact is never silently ignored."""

    loaded = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=_package(tmp_path, academic_data_root, content),
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )

    assert loaded.value is None
    assert any(
        d.code is AcademicDataDiagnosticCode.DATASET_FINGERPRINT_INVALID
        and "rule_coverage.json" in (d.detail or "")
        for d in loaded.diagnostics
    )


# --------------------------------------------------------------------------
# Corequisites are independent
# --------------------------------------------------------------------------


def _coreq(shipped: list[dict[str, Any]], course_id: str, **fields: Any):
    prereq = _record(shipped, course_id)
    record = {
        **prereq,
        "coverage_id": f"COV-COREQ-{course_id}",
        "relation_kind": "COREQUISITE",
        "coverage_status": "UNKNOWN",
        "coverage_basis": "NO_RECORD_FOUND",
        "rule_ids": [],
        "approval_status": "PENDING_ACADEMIC_REVIEW",
        "verification_status": "NEEDS_VERIFICATION",
    }
    record.update(fields)
    return record


def test_corequisite_coverage_is_independent_of_prerequisite_coverage(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = [*shipped, _coreq(shipped, CSE142)]
    adapter = _load(_package(tmp_path, academic_data_root, coverage))

    lookup = _lookup(adapter, CSE142)
    unrelated = _lookup(adapter, CSE241)

    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    assert any(d.field == "corequisites" for d in lookup.diagnostics)
    assert unrelated.value.status is RuleSetStatus.COMPLETE
    assert not any(d.field == "corequisites" for d in unrelated.diagnostics)


def test_no_prerequisites_review_does_not_imply_no_corequisites(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = [
        *_with(shipped, _reviewed_no_rules(_record(shipped, CSE121))),
        _coreq(shipped, CSE121),
    ]
    adapter = _load(_package(tmp_path, academic_data_root, coverage))

    lookup = _lookup(adapter, CSE121)

    assert lookup.value.status is RuleSetStatus.INCOMPLETE
    assert any(d.field == "corequisites" for d in lookup.diagnostics)
    assert not any(d.source_type == "rule_coverage" for d in lookup.diagnostics)


def test_reviewed_no_corequisites_with_prerequisite_no_rules_is_complete(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = [
        *_with(shipped, _reviewed_no_rules(_record(shipped, CSE121))),
        _reviewed_no_rules(
            _coreq(shipped, CSE121), coverage_basis="ACADEMIC_REVIEW_CONFIRMED_NONE"
        ),
    ]
    adapter = _load(_package(tmp_path, academic_data_root, coverage))

    assert _lookup(adapter, CSE121).value.status is RuleSetStatus.COMPLETE


def test_corequisite_no_rules_without_review_fails_closed(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = [
        *shipped,
        _reviewed_no_rules(_coreq(shipped, CSE142), reviewed_by=None),
    ]
    adapter = _load(_package(tmp_path, academic_data_root, coverage))

    assert _lookup(adapter, CSE142).value.status is RuleSetStatus.INCOMPLETE


# --------------------------------------------------------------------------
# No accidental behavior change; identity; shipped artifact integrity
# --------------------------------------------------------------------------


def test_shipped_coverage_changes_only_reviewed_no_rule_courses(
    tmp_path: Path, academic_data_root: Path
) -> None:
    with_coverage = _load(academic_data_root)
    without = _load(_package(tmp_path, academic_data_root, None))
    reviewed_none = {
        r["course_id"]
        for r in _shipped(academic_data_root)
        if r["relation_kind"] == "PREREQUISITE"
        and r["coverage_status"] == "COMPLETE_NO_RULES"
    }

    compared = 0
    changed = set()
    for regulation, program in (
        (Regulation.R18, Program("CESS")),
        (Regulation.R23, Program("CAIE")),
    ):
        for course in with_coverage.list_courses(
            regulation=regulation, program=program
        ):
            new = with_coverage.get_eligibility_rules(course.identity).value
            old = without.get_eligibility_rules(course.identity).value
            compared += 1
            if course.identity.course_id in reviewed_none:
                # A reviewed, source-cited "no prerequisites" statement is the only
                # thing that may turn a missing rule set into a complete empty one.
                assert new.status is RuleSetStatus.COMPLETE
                # Only the hours before a graduation course may still apply.
                assert {rule.rule_id for rule in new.rules} <= {"R18-011", "R23-014"}
                assert new.rules == old.rules
                assert old.status is not RuleSetStatus.COMPLETE
                changed.add(course.identity.course_id)
                continue
            assert (new.status, new.rules, new.reason_codes) == (
                old.status,
                old.rules,
                old.reason_codes,
            ), course.identity.course_id
    assert compared == 188
    assert changed == reviewed_none


def test_coverage_artifact_changes_dataset_fingerprint_only_when_present(
    tmp_path: Path, academic_data_root: Path
) -> None:
    present = fingerprint_academic_dataset(academic_data_root / "normalized")
    root = _package(tmp_path, academic_data_root, None)
    absent = fingerprint_academic_dataset(root / "normalized")
    again = fingerprint_academic_dataset(academic_data_root / "normalized")

    assert present != absent
    assert present == again

    (root / "normalized" / "rule_coverage.json").write_text("{bad", encoding="utf-8")
    with pytest.raises(AcademicDatasetFingerprintError):
        fingerprint_academic_dataset(root / "normalized")


def test_shipped_coverage_artifact_satisfies_the_contract(
    academic_data_root: Path,
) -> None:
    shipped = _shipped(academic_data_root)
    courses = json.loads(
        (academic_data_root / "normalized" / "courses.json").read_text(
            encoding="utf-8"
        )
    )
    prerequisites = {
        p["prerequisite_rule_id"]: p
        for p in json.loads(
            (academic_data_root / "normalized" / "prerequisites.json").read_text(
                encoding="utf-8"
            )
        )
    }
    course_ids = {c["course_id"] for c in courses if c["record_type"] == "COURSE"}

    assert len({r["coverage_id"] for r in shipped}) == len(shipped)
    assert {
        r["course_id"] for r in shipped if r["relation_kind"] == "PREREQUISITE"
    } == course_ids
    for record in shipped:
        # Reviewed-no-rules only with a recorded, source-cited review; never approved.
        assert record["approval_status"] != "APPROVED"
        if record["coverage_status"] == "COMPLETE_NO_RULES":
            assert record["coverage_basis"] in {
                "EXPLICIT_NONE_STATEMENT",
                "ACADEMIC_REVIEW_CONFIRMED_NONE",
            }
            assert record["reviewed_by"] and record["reviewed_at"]
            assert record["source_id"] and record["source_page"]
            assert record["rule_ids"] == []
        else:
            assert record["reviewed_by"] is None
        for rule_id in record["rule_ids"]:
            assert prerequisites[rule_id]["course_id"] == record["course_id"]
        if record["coverage_status"] == "COMPLETE_WITH_RULES":
            assert record["rule_ids"]
        if record["coverage_status"] == "UNKNOWN":
            assert record["rule_ids"] == []
            assert record["coverage_basis"] == "NO_RECORD_FOUND"

    rowless = {
        c["course_id"]
        for c in courses
        if c["record_type"] == "COURSE"
        and c["course_id"]
        not in {p["course_id"] for p in prerequisites.values()}
    }
    unknown = {
        r["course_id"]
        for r in shipped
        if r["relation_kind"] == "PREREQUISITE" and r["coverage_status"] == "UNKNOWN"
    }
    reviewed_none = {
        r["course_id"]
        for r in shipped
        if r["relation_kind"] == "PREREQUISITE"
        and r["coverage_status"] == "COMPLETE_NO_RULES"
    }
    assert unknown == rowless - reviewed_none == set()
    assert "R23:CAIE:CSE121" in reviewed_none


def test_shipped_coverage_validates_against_json_schema(
    academic_data_root: Path,
) -> None:
    import jsonschema
    schema = json.loads(
        (academic_data_root / "schemas" / "rule_coverage.schema.json").read_text(
            encoding="utf-8"
        )
    )
    validator = jsonschema.Draft202012Validator(schema)
    shipped = _shipped(academic_data_root)

    assert not [e.message for r in shipped for e in validator.iter_errors(r)]

    # The schema itself rejects an unevidenced COMPLETE_NO_RULES statement.
    unevidenced = _unknown(_record(shipped, CSE121))
    unevidenced["coverage_status"] = "COMPLETE_NO_RULES"
    assert list(validator.iter_errors(unevidenced))
    assert not list(
        validator.iter_errors(_reviewed_no_rules(_record(shipped, CSE121)))
    )
