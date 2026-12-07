"""Fail-closed mapping of loaded load-limit rules into a ``SemesterLoadPolicy``.

The adapter never upgrades academic authority.  A band is usable only when its
numeric limits are present and the record is approved, source-verified,
planner-usable, conflict-free, and uses the bylaw's ``WHICHEVER_GREATER``
alternative-cap semantics.  Anything else yields a policy with no bands, which
the semester validator reports as ``HUMAN_REVIEW_REQUIRED`` with
``LOAD_POLICY_UNRESOLVED``; per-course eligibility is unaffected.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from ...domain.course import Program, Regulation
from ...domain.lifecycle import ApprovalStatus, VerificationStatus
from ...domain.provenance import Provenance
from ...domain.reasons import ReasonCode
from ...domain.semester import LoadBand, SemesterLoadPolicy, TermType
from .academic_json_loader import RawAcademicRuleMetadata

LOAD_RULE_TYPE = "MAX_CREDIT_LOAD"
LIMIT_COMBINATION = "WHICHEVER_GREATER"
_ALL_PROGRAMS = "ALL_FOE"


class LoadPolicyStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


@runtime_checkable
class AcademicLoadRuleSource(Protocol):
    """Typed slice of the academic adapter that exposes loaded rule records."""

    def list_academic_rules(
        self,
        *,
        regulation: Regulation,
        rule_type: str | None = None,
    ) -> tuple[RawAcademicRuleMetadata, ...]: ...


@dataclass(frozen=True, slots=True)
class SemesterLoadPolicyResolution:
    """The policy handed to the validator plus why it is (un)available."""

    status: LoadPolicyStatus
    policy: SemesterLoadPolicy
    term_type: TermType
    reason_codes: tuple[ReasonCode, ...]
    rule_ids: tuple[str, ...]
    citations: tuple[Provenance, ...]
    limit_combination: str | None = None

    @property
    def available(self) -> bool:
        return self.status is LoadPolicyStatus.AVAILABLE


def resolve_semester_load_policy(
    rules: Iterable[RawAcademicRuleMetadata],
    *,
    regulation: Regulation,
    program: Program,
    term_type: TermType = TermType.MAIN,
) -> SemesterLoadPolicyResolution:
    """Resolve one term type's load bands from loaded rule records, failing closed."""

    if not isinstance(regulation, Regulation):
        raise TypeError("regulation must be a Regulation")
    if not isinstance(program, Program):
        raise TypeError("program must be a Program")
    if not isinstance(term_type, TermType):
        raise TypeError("term_type must be a TermType")

    scoped = tuple(
        sorted(
            (
                rule
                for rule in rules
                if isinstance(rule, RawAcademicRuleMetadata)
                and rule.rule_type == LOAD_RULE_TYPE
                and rule.regulation == regulation.year
                and rule.program in {_ALL_PROGRAMS, program.value}
                and rule.condition("term_type") == term_type.value
            ),
            key=lambda rule: rule.rule_id,
        )
    )
    citations = tuple(_provenance(rule) for rule in scoped)
    rule_ids = tuple(rule.rule_id for rule in scoped)

    if not scoped:
        return _unavailable(
            regulation,
            program,
            term_type,
            (ReasonCode.MISSING_REQUIRED_DATA, ReasonCode.LOAD_POLICY_UNRESOLVED),
            rule_ids,
            citations,
            ApprovalStatus.PENDING_ACADEMIC_REVIEW,
            VerificationStatus.NEEDS_VERIFICATION,
        )

    reasons: list[ReasonCode] = []
    bands: list[LoadBand] = []
    for rule in scoped:
        band, band_reasons = _band(rule)
        reasons.extend(band_reasons)
        if band is not None:
            bands.append(band)

    approval = _common_approval(scoped)
    verification = _common_verification(scoped)
    if reasons or len(bands) != len(scoped):
        reasons.append(ReasonCode.LOAD_POLICY_UNRESOLVED)
        return _unavailable(
            regulation,
            program,
            term_type,
            tuple(reasons),
            rule_ids,
            citations,
            approval,
            verification,
        )

    try:
        policy = SemesterLoadPolicy(
            policy_id=f"{regulation.value}_{term_type.value}_LOAD_POLICY",
            regulation=regulation,
            program=program,
            main_bands=tuple(bands) if term_type is TermType.MAIN else (),
            summer_bands=tuple(bands) if term_type is TermType.SUMMER else (),
            approval_status=ApprovalStatus.APPROVED,
            verification_status=VerificationStatus.SOURCE_VERIFIED,
            provenance=citations[0],
        )
    except (TypeError, ValueError):
        return _unavailable(
            regulation,
            program,
            term_type,
            (ReasonCode.MISSING_REQUIRED_DATA, ReasonCode.LOAD_POLICY_UNRESOLVED),
            rule_ids,
            citations,
            approval,
            verification,
        )
    return SemesterLoadPolicyResolution(
        status=LoadPolicyStatus.AVAILABLE,
        policy=policy,
        term_type=term_type,
        reason_codes=(),
        rule_ids=rule_ids,
        citations=citations,
        limit_combination=LIMIT_COMBINATION,
    )


@dataclass(frozen=True, slots=True)
class SemesterLoadPolicyAdapter:
    """Resolve the load policy for a student scope from one loaded dataset."""

    source: AcademicLoadRuleSource

    def __post_init__(self) -> None:
        if not isinstance(self.source, AcademicLoadRuleSource):
            raise TypeError("source must expose list_academic_rules")

    def resolve(
        self,
        *,
        regulation: Regulation,
        program: Program,
        term_type: TermType = TermType.MAIN,
    ) -> SemesterLoadPolicyResolution:
        return resolve_semester_load_policy(
            self.source.list_academic_rules(
                regulation=regulation, rule_type=LOAD_RULE_TYPE
            ),
            regulation=regulation,
            program=program,
            term_type=term_type,
        )


def _band(
    rule: RawAcademicRuleMetadata,
) -> tuple[LoadBand | None, tuple[ReasonCode, ...]]:
    reasons: list[ReasonCode] = []
    if rule.conflict_ids or rule.approval_status == ApprovalStatus.CONFLICTED.value:
        reasons.append(ReasonCode.CONFLICTED_RULE)
    if rule.approval_status != ApprovalStatus.APPROVED.value:
        reasons.append(ReasonCode.UNAPPROVED_RULE)
    if rule.verification_status != VerificationStatus.SOURCE_VERIFIED.value:
        reasons.append(ReasonCode.UNVERIFIED_RULE)
    if rule.planner_usable is not True:
        reasons.append(ReasonCode.UNAPPROVED_RULE)
    if rule.result_value("limit_combination") != LIMIT_COMBINATION:
        reasons.append(ReasonCode.UNSUPPORTED_RULE)

    max_credit_hours = rule.result_value("max_credit_hours")
    max_courses = rule.result_value("max_courses")
    gpa_min = rule.condition("gpa_min")
    gpa_max = rule.condition("gpa_max_exclusive")
    if not _finite_number(max_credit_hours) or not (
        isinstance(max_courses, int) and not isinstance(max_courses, bool)
    ):
        reasons.append(ReasonCode.MISSING_REQUIRED_DATA)
    if gpa_min is None and gpa_max is None:
        reasons.append(ReasonCode.MISSING_REQUIRED_DATA)
    for bound in (gpa_min, gpa_max):
        if bound is not None and not _finite_number(bound):
            reasons.append(ReasonCode.MISSING_REQUIRED_DATA)
    if reasons:
        return None, tuple(dict.fromkeys(reasons))
    try:
        return (
            LoadBand(
                band_id=rule.rule_id,
                gpa_min=gpa_min,
                gpa_max_exclusive=gpa_max,
                max_credit_hours=max_credit_hours,
                max_course_count=max_courses,
            ),
            (),
        )
    except (TypeError, ValueError):
        return None, (ReasonCode.MISSING_REQUIRED_DATA,)


def _unavailable(
    regulation: Regulation,
    program: Program,
    term_type: TermType,
    reasons: tuple[ReasonCode, ...],
    rule_ids: tuple[str, ...],
    citations: tuple[Provenance, ...],
    approval: ApprovalStatus,
    verification: VerificationStatus,
) -> SemesterLoadPolicyResolution:
    # No bands: the validator cannot select a limit and reports human review.
    policy = SemesterLoadPolicy(
        policy_id=f"{regulation.value}_{term_type.value}_LOAD_POLICY_UNRESOLVED",
        regulation=regulation,
        program=program,
        main_bands=(),
        summer_bands=(),
        approval_status=approval,
        verification_status=verification,
        provenance=citations[0] if citations else None,
    )
    return SemesterLoadPolicyResolution(
        status=LoadPolicyStatus.UNAVAILABLE,
        policy=policy,
        term_type=term_type,
        reason_codes=tuple(dict.fromkeys(reasons)),
        rule_ids=rule_ids,
        citations=citations,
    )


def _common_approval(rules: tuple[RawAcademicRuleMetadata, ...]) -> ApprovalStatus:
    values = {rule.approval_status for rule in rules}
    if any(rule.conflict_ids for rule in rules):
        return ApprovalStatus.CONFLICTED
    if len(values) == 1:
        try:
            return ApprovalStatus(next(iter(values)))
        except ValueError:
            pass
    return ApprovalStatus.PENDING_ACADEMIC_REVIEW


def _common_verification(
    rules: tuple[RawAcademicRuleMetadata, ...],
) -> VerificationStatus:
    if all(
        rule.verification_status == VerificationStatus.SOURCE_VERIFIED.value
        for rule in rules
    ):
        return VerificationStatus.SOURCE_VERIFIED
    return VerificationStatus.NEEDS_VERIFICATION


def _provenance(rule: RawAcademicRuleMetadata) -> Provenance:
    def parse(enum_type, value):
        try:
            return enum_type(value) if value is not None else None
        except ValueError:
            return None

    return Provenance(
        rule_id=rule.rule_id,
        source_id=rule.source_id,
        source_page=rule.source_page,
        approval_status=parse(ApprovalStatus, rule.approval_status),
        verification_status=parse(VerificationStatus, rule.verification_status),
    )


def _finite_number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


__all__ = [
    "AcademicLoadRuleSource",
    "LIMIT_COMBINATION",
    "LOAD_RULE_TYPE",
    "LoadPolicyStatus",
    "SemesterLoadPolicyAdapter",
    "SemesterLoadPolicyResolution",
    "resolve_semester_load_policy",
]
