"""Explicit rule-coverage assessment for prerequisite and corequisite rules.

The Academic Data Foundation can state how completely a course's rules are
known (``rule_coverage.json``).  This module turns one such statement into
adapter-level coverage gaps.  It is intentionally *restrictive*:

* a missing coverage record, an empty array or a missing rule row never means
  "no rules" -- only a reviewed ``COMPLETE_NO_RULES`` record does;
* ``UNKNOWN``, ``INCOMPLETE``, ``UNSUPPORTED`` and unreadable records always
  make the relevant rule set incomplete;
* coverage completeness is independent of approval and verification: those
  statuses keep their own reason codes and are never inferred from coverage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ...domain.course import CourseIdentity
from ...domain.errors import PlanningErrorCode
from ...domain.lifecycle import ApprovalStatus, VerificationStatus
from ...domain.reasons import ReasonCode
from .academic_data_types import (
    AcademicDataDiagnostic,
    AcademicDataDiagnosticCode,
    AcademicDataSourceMode,
    RuleCoverageStatement,
)
from .academic_json_loader import INVALID_COVERAGE_STATUS, RawRuleCoverageRecord

RelationKind = Literal["PREREQUISITE", "COREQUISITE"]

_NO_RULE_BASES = frozenset({"EXPLICIT_NONE_STATEMENT", "ACADEMIC_REVIEW_CONFIRMED_NONE"})
_UNSAFE_APPROVALS = frozenset(
    {ApprovalStatus.BLOCKED, ApprovalStatus.CONFLICTED, ApprovalStatus.SUPERSEDED}
)
_UNREVIEWED_APPROVALS = frozenset(
    {ApprovalStatus.EXTRACTED, ApprovalStatus.PENDING_ACADEMIC_REVIEW}
)


@dataclass(frozen=True, slots=True)
class CoverageAssessment:
    """Outcome of applying one coverage statement to one course and kind."""

    statement_found: bool = False
    incomplete: bool = False
    no_rules_confirmed: bool = False
    reason_codes: tuple[ReasonCode, ...] = ()
    diagnostics: tuple[AcademicDataDiagnostic, ...] = ()
    statement: RuleCoverageStatement | None = None


def find_coverage(
    records: tuple[RawRuleCoverageRecord, ...],
    course_id: str,
    kind: RelationKind,
) -> RawRuleCoverageRecord | None:
    matches = [
        item
        for item in records
        if item.course_id == course_id and item.relation_kind == kind
    ]
    if not matches:
        return None
    if len(matches) > 1:
        # Duplicate statements are ambiguous: treat as unreadable, never pick one.
        return RawRuleCoverageRecord(
            coverage_id=matches[0].coverage_id,
            course_id=course_id,
            relation_kind=kind,
            coverage_status=INVALID_COVERAGE_STATUS,
            coverage_basis=None,
            rule_ids=(),
            source_id=None,
            source_page=None,
            reviewed_by=None,
            reviewed_at=None,
            verification_status=None,
            approval_status=None,
            conflict_ids=(),
        )
    return matches[0]


def assess_rule_coverage(
    *,
    kind: RelationKind,
    target: CourseIdentity,
    records: tuple[RawRuleCoverageRecord, ...],
    available: bool,
    valid: bool,
    source_mode: AcademicDataSourceMode,
    source_ids: frozenset[str],
    rule_row_ids: frozenset[str],
) -> CoverageAssessment:
    """Assess the explicit coverage statement for ``target`` and ``kind``."""

    # Authoritative decisions need an explicit, approved coverage statement for BOTH
    # relation kinds; development data keeps the legacy per-kind behavior.
    authoritative_gate = (
        source_mode is AcademicDataSourceMode.VERIFIED_AUTHORITATIVE
    )
    if not available and not authoritative_gate:
        return CoverageAssessment()

    field = "prerequisites" if kind == "PREREQUISITE" else "corequisites"
    source_type = "rule_coverage" if kind == "PREREQUISITE" else "corequisites"

    def gap(
        reasons: tuple[ReasonCode, ...],
        detail: str,
        *,
        record: RawRuleCoverageRecord | None,
        planning_code: PlanningErrorCode = PlanningErrorCode.DATA_NOT_FOUND,
        conflict_ids: tuple[str, ...] = (),
    ) -> AcademicDataDiagnostic:
        return AcademicDataDiagnostic(
            code=AcademicDataDiagnosticCode.ELIGIBILITY_COVERAGE_GAP,
            planning_code=planning_code,
            reason_codes=reasons,
            record_id=record.coverage_id if record is not None else None,
            course_id=target,
            source_id=record.source_id if record is not None else None,
            source_type=source_type,
            field=field,
            conflict_ids=conflict_ids,
            detail=detail,
            requires_human_review=True,
        )

    if not available:
        # Authoritative corequisite decisions need an explicit coverage statement.
        return CoverageAssessment(
            incomplete=True,
            reason_codes=(ReasonCode.MISSING_REQUIRED_DATA,),
            diagnostics=(
                gap(
                    (ReasonCode.MISSING_REQUIRED_DATA,),
                    f"authoritative data has no explicit {kind.lower()} coverage "
                    "(rule_coverage.json is unavailable)",
                    record=None,
                ),
            ),
        )

    if not valid:
        return CoverageAssessment(
            statement_found=True,
            incomplete=True,
            reason_codes=(ReasonCode.MISSING_REQUIRED_DATA,),
            diagnostics=(
                gap(
                    (ReasonCode.MISSING_REQUIRED_DATA,),
                    "rule_coverage.json is present but unreadable",
                    record=None,
                ),
            ),
        )

    record = find_coverage(records, target.course_id, kind)
    if record is None:
        if authoritative_gate:
            return CoverageAssessment(
                incomplete=True,
                reason_codes=(ReasonCode.MISSING_REQUIRED_DATA,),
                diagnostics=(
                    gap(
                        (ReasonCode.MISSING_REQUIRED_DATA,),
                        f"authoritative data has no explicit {kind.lower()} coverage "
                        "statement for this course",
                        record=None,
                    ),
                ),
            )
        # No explicit statement: legacy behavior applies (never "no rules").
        return CoverageAssessment()

    reasons: list[ReasonCode] = []
    diagnostics: list[AcademicDataDiagnostic] = []
    incomplete = False

    if record.conflict_ids:
        reasons.append(ReasonCode.CONFLICTED_RULE)
        diagnostics.append(
            AcademicDataDiagnostic(
                code=AcademicDataDiagnosticCode.CONFLICT_PRESENT,
                planning_code=PlanningErrorCode.CONFLICTED_RULE,
                reason_codes=(ReasonCode.CONFLICTED_RULE,),
                record_id=record.coverage_id,
                course_id=target,
                source_id=record.source_id,
                source_type=source_type,
                field=field,
                conflict_ids=record.conflict_ids,
                requires_human_review=True,
            )
        )
        incomplete = True

    approval = _parse_approval(record.approval_status)
    verification = _parse_verification(record.verification_status)
    if approval is None or verification is None:
        reasons.append(ReasonCode.MISSING_REQUIRED_DATA)
        diagnostics.append(
            gap(
                (ReasonCode.MISSING_REQUIRED_DATA,),
                f"{kind.lower()} coverage lifecycle status is unreadable",
                record=record,
                planning_code=PlanningErrorCode.INVALID_REQUEST,
            )
        )
        return CoverageAssessment(
            statement_found=True,
            incomplete=True,
            reason_codes=_unique(reasons),
            diagnostics=tuple(diagnostics),
        )
    if approval in _UNSAFE_APPROVALS:
        reasons.append(
            ReasonCode.CONFLICTED_RULE
            if approval is ApprovalStatus.CONFLICTED
            else ReasonCode.BLOCKED_RULE
            if approval is ApprovalStatus.BLOCKED
            else ReasonCode.UNAPPROVED_RULE
        )
        incomplete = True

    status = record.coverage_status
    if status == "COMPLETE_WITH_RULES":
        if authoritative_gate and (
            approval is not ApprovalStatus.APPROVED
            or verification is not VerificationStatus.SOURCE_VERIFIED
        ):
            incomplete = True
            reasons.append(ReasonCode.UNAPPROVED_RULE)
            diagnostics.append(
                gap(
                    (ReasonCode.UNAPPROVED_RULE,),
                    f"authoritative {kind.lower()} coverage must be approved "
                    "and source verified",
                    record=record,
                    planning_code=PlanningErrorCode.UNAPPROVED_RULE,
                )
            )
        if not rule_row_ids or rule_row_ids != frozenset(record.rule_ids):
            incomplete = True
            reasons.append(ReasonCode.MISSING_REQUIRED_DATA)
            diagnostics.append(
                gap(
                    (ReasonCode.MISSING_REQUIRED_DATA,),
                    f"{kind.lower()} coverage claims complete rules that do not "
                    "match the loaded rule rows",
                    record=record,
                    planning_code=PlanningErrorCode.INVALID_REQUEST,
                )
            )
    elif status == "COMPLETE_NO_RULES":
        problem = _no_rules_problem(
            record,
            rule_row_ids=rule_row_ids,
            source_mode=source_mode,
            source_ids=source_ids,
            approval=approval,
            verification=verification,
        )
        if problem is not None:
            incomplete = True
            reasons.append(ReasonCode.MISSING_REQUIRED_DATA)
            diagnostics.append(
                gap(
                    (ReasonCode.MISSING_REQUIRED_DATA,),
                    f"{kind.lower()} no-rules coverage rejected: {problem}",
                    record=record,
                    planning_code=PlanningErrorCode.INVALID_REQUEST,
                )
            )
        elif not incomplete:
            # Completeness is not approval: keep the lifecycle reasons visible.
            if approval is not ApprovalStatus.APPROVED:
                reasons.append(ReasonCode.UNAPPROVED_RULE)
            if verification is not VerificationStatus.SOURCE_VERIFIED:
                reasons.append(ReasonCode.UNVERIFIED_RULE)
            return CoverageAssessment(
                statement_found=True,
                incomplete=False,
                no_rules_confirmed=True,
                reason_codes=_unique(reasons),
                diagnostics=tuple(diagnostics),
                statement=_statement(record, kind, confirmed=True),
            )
    elif status == "UNSUPPORTED":
        incomplete = True
        reasons.append(ReasonCode.UNSUPPORTED_RULE)
        diagnostics.append(
            gap(
                (ReasonCode.UNSUPPORTED_RULE,),
                f"{kind.lower()} coverage is UNSUPPORTED",
                record=record,
                planning_code=PlanningErrorCode.UNSUPPORTED_RULE,
            )
        )
    else:  # UNKNOWN, INCOMPLETE, INVALID (and anything unexpected): fail closed.
        incomplete = True
        if not rule_row_ids or status != "INCOMPLETE":
            # Known-but-incomplete rows already carry their own reasons.
            reasons.append(ReasonCode.MISSING_REQUIRED_DATA)
        diagnostics.append(
            gap(
                (ReasonCode.MISSING_REQUIRED_DATA,),
                f"{kind.lower()} coverage is {status}",
                record=record,
            )
        )

    return CoverageAssessment(
        statement_found=True,
        incomplete=incomplete,
        reason_codes=_unique(reasons),
        diagnostics=tuple(diagnostics),
        statement=_statement(record, kind, confirmed=False),
    )


def _statement(
    record: RawRuleCoverageRecord,
    kind: RelationKind,
    *,
    confirmed: bool,
) -> RuleCoverageStatement:
    return RuleCoverageStatement(
        relation_kind=kind,
        coverage_status=record.coverage_status,
        confirmed_no_rules=confirmed,
        approval_status=record.approval_status,
        verification_status=record.verification_status,
        record_id=record.coverage_id,
        source_id=record.source_id,
    )


def _no_rules_problem(
    record: RawRuleCoverageRecord,
    *,
    rule_row_ids: frozenset[str],
    source_mode: AcademicDataSourceMode,
    source_ids: frozenset[str],
    approval: ApprovalStatus,
    verification: VerificationStatus,
) -> str | None:
    if rule_row_ids or record.rule_ids:
        return "rule rows exist for a course declared to have none"
    if record.coverage_basis not in _NO_RULE_BASES:
        return "missing explicit no-rule evidence basis"
    if not record.reviewed_by or not record.reviewed_at:
        return "missing recorded reviewer or review date"
    if record.source_id is None or record.source_id not in source_ids:
        return "missing or unknown source"
    if record.source_page is None:
        return "missing source page"
    if verification is not VerificationStatus.SOURCE_VERIFIED:
        return "evidence is not source verified"
    if approval in _UNREVIEWED_APPROVALS:
        return "coverage has not been academically reviewed"
    if (
        source_mode is AcademicDataSourceMode.VERIFIED_AUTHORITATIVE
        and approval is not ApprovalStatus.APPROVED
    ):
        return "authoritative data requires approved coverage"
    return None


def _parse_approval(value: str | None) -> ApprovalStatus | None:
    if value is None:
        return None
    try:
        return ApprovalStatus.from_raw(value)
    except ValueError:
        return None


def _parse_verification(value: str | None) -> VerificationStatus | None:
    if value is None:
        return None
    try:
        return VerificationStatus.from_raw(value)
    except ValueError:
        return None


def _unique(reasons: list[ReasonCode]) -> tuple[ReasonCode, ...]:
    return tuple(dict.fromkeys(reasons))


__all__ = ["CoverageAssessment", "assess_rule_coverage", "find_coverage"]
