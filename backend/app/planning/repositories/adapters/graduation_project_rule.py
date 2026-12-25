"""The hours a student needs before the graduation courses (R23-014, R18-011).

The rule record names its courses (``conditions.course_codes``) and states the
threshold as earned hours, or as a share of the program total. A rule that names
the course but cannot be turned into hours stays in the rule set as unsupported,
so the course is reviewed by a person instead of opening early.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from ...domain.course import CourseIdentity
from ...domain.expressions import (
    MinEarnedCreditsExpression,
    RuleExpression,
    UnsupportedExpression,
)
from ...domain.lifecycle import ApprovalStatus, VerificationStatus
from ...domain.provenance import Provenance
from ...domain.requirements import ProgramRequirement, TotalProgramCreditsRequirement
from ...domain.rules import AcademicRule
from .academic_json_loader import RawAcademicRuleMetadata

RULE_TYPE = "GRAD_PROJECT_ELIGIBILITY"


def graduation_project_rules(
    course: CourseIdentity,
    rules: Iterable[RawAcademicRuleMetadata],
    requirements: Iterable[ProgramRequirement],
) -> tuple[AcademicRule, ...]:
    """The hour rules that name ``course``; empty for every other course."""

    named = [rule for rule in rules if _names(rule, course)]
    if not named:
        return ()
    total = _program_total(course, requirements)
    return tuple(_rule(rule, course, total) for rule in named)


def _names(rule: RawAcademicRuleMetadata, course: CourseIdentity) -> bool:
    if (
        rule.rule_type != RULE_TYPE
        or rule.regulation != course.regulation.year
        or rule.program not in {course.program.value, "ALL_FOE"}
    ):
        return False
    codes = rule.condition("course_codes")
    return isinstance(codes, str) and course.course_code in {
        code.strip() for code in codes.split(",")
    }


def _program_total(
    course: CourseIdentity, requirements: Iterable[ProgramRequirement]
) -> int | float | None:
    totals = {
        item.definition.required_credit_hours
        for item in requirements
        if item.regulation is course.regulation
        and item.program == course.program
        and isinstance(item.definition, TotalProgramCreditsRequirement)
    }
    return totals.pop() if len(totals) == 1 else None


def _rule(
    raw: RawAcademicRuleMetadata, course: CourseIdentity, total: int | float | None
) -> AcademicRule:
    try:
        approval = ApprovalStatus.from_raw(raw.approval_status)
    except (TypeError, ValueError):
        approval = ApprovalStatus.BLOCKED
    try:
        verification = VerificationStatus.from_raw(raw.verification_status)
    except (TypeError, ValueError):
        verification = VerificationStatus.NEEDS_VERIFICATION
    if raw.conflict_ids:
        approval = ApprovalStatus.CONFLICTED
    return AcademicRule(
        rule_id=raw.rule_id,
        regulation=course.regulation,
        program=course.program,
        approval_status=approval,
        verification_status=verification,
        critical_for_planner=True,
        provenance=Provenance(
            rule_id=raw.rule_id,
            source_id=raw.source_id,
            source_page=raw.source_page,
            approval_status=approval,
            verification_status=verification,
        ),
        expression=_expression(raw, total),
    )


def _expression(
    raw: RawAcademicRuleMetadata, total: int | float | None
) -> RuleExpression:
    hours = raw.result_value("min_earned_credit_hours")
    if _positive(hours):
        return MinEarnedCreditsExpression(hours)
    percent = raw.result_value("min_program_completion_percent")
    if _positive(percent) and _positive(total):
        # Credit hours are whole numbers: 70% of 144 is 100.8, so 101 hours.
        return MinEarnedCreditsExpression(math.ceil(round(percent * total / 100, 6)))
    return UnsupportedExpression(
        source_type=RULE_TYPE, reason="the hour threshold could not be read"
    )


def _positive(value: object) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
    )


__all__ = ["RULE_TYPE", "graduation_project_rules"]
