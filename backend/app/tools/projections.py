"""Compact deterministic representations for LLM-facing academic tools.

Planning result objects retain their complete traces and metadata.  These
helpers deliberately select only stable academic facts needed by a future LLM
explanation, so tool messages do not expose the full diagnostic payload.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from app.planning.domain.audit import (
    CourseRequirementEvidence,
    DegreeAuditResult,
    RequirementEvaluation,
)
from app.planning.domain.conditions import (
    AllConditions,
    AnyConditions,
    CourseMustBePassedCondition,
    CreditsMustBeEarnedCondition,
    FutureCondition,
)
from app.planning.domain.course import Course, CourseIdentity
from app.planning.domain.evaluation import EvaluationOutcome
from app.planning.domain.eligibility import (
    CourseEligibilityRuleSet,
    EligibilityResult,
    RuleSetStatus,
)
from app.planning.domain.expressions import (
    AndExpression,
    CourseCompletedExpression,
    CourseConcurrentExpression,
    CourseCurrentlyRegisteredExpression,
    EntryRequirementExpression,
    CoursePassedExpression,
    MaxEarnedCreditsExpression,
    MaxGpaExpression,
    MinEarnedCreditsExpression,
    MinGpaExpression,
    NotExpression,
    OrExpression,
    RuleExpression,
    UnsupportedExpression,
)
from app.planning.domain.lifecycle import ApprovalStatus
from app.planning.domain.provenance import Provenance
from app.planning.domain.reasons import ReasonCode
from app.planning.domain.semester import (
    SemesterValidationIssue,
    SemesterValidationResult,
    SemesterValidationStatus,
)
from app.planning.domain.trace import DecisionStatus, DecisionTraceNode, TraceCode
from app.planning.domain.version import DatasetVersion
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataDiagnostic,
    AcademicDataLookup,
    AcademicDataSourceMode,
    RuleCoverageStatement,
)


# A deterministic character budget is used by tests as a tokenizer-free
# approximation of an approximately 1.5K-token LLM tool message.
DEGREE_AUDIT_PROJECTION_MAX_CHARS = 6000
SEMESTER_BASKET_PROJECTION_MAX_CHARS = DEGREE_AUDIT_PROJECTION_MAX_CHARS
_MAX_LIST_ITEMS = 20
_BASKET_COURSE_LIST_ITEMS = 6
_COURSE_TRACE_CODES = {
    TraceCode.COURSE_PASSED,
    TraceCode.COURSE_COMPLETED,
    TraceCode.COURSE_CURRENTLY_REGISTERED,
    TraceCode.COURSE_CONCURRENT,
    TraceCode.COREQUISITE,
}
_NON_SATISFIED_STATUSES = {
    DecisionStatus.FAILED,
    DecisionStatus.INDETERMINATE,
    DecisionStatus.BLOCKED,
    DecisionStatus.CONFLICTED,
    DecisionStatus.UNSUPPORTED,
    DecisionStatus.NOT_EVALUATED,
    DecisionStatus.ADVISOR_REVIEW,
    DecisionStatus.CONDITIONAL,
}


def project_eligibility(
    result: EligibilityResult,
    *,
    course: Course | None = None,
    coverage_statements: Iterable[RuleCoverageStatement] = (),
) -> dict[str, Any]:
    """Return the compact LLM representation of one eligibility result.

    ``coverage_statements`` (the adapter's evaluated rule-coverage statements) add an
    additive ``rule_coverage`` object explaining *why* rule coverage is or is not complete,
    consistent with ``get_course_information``.  Without them the key is omitted.
    """

    if not isinstance(result, EligibilityResult):
        raise TypeError("result must be an EligibilityResult")

    course_payload: dict[str, str] = {"code": result.target_course.course_code}
    if course is not None and course.identity == result.target_course:
        course_payload["name"] = course.course_name

    statements = tuple(coverage_statements)
    coverage_payload: dict[str, Any] = {}
    if statements:
        prerequisites = _eligibility_coverage_status(
            _statement_for(statements, "PREREQUISITE")
        )
        if prerequisites == "COMPLETE_NO_RULES" and result.rule_results:
            # No prerequisite course, but the hour rule before the project applies.
            prerequisites = "COMPLETE_WITH_RULES"
        coverage_payload["rule_coverage"] = {
            "prerequisites": prerequisites,
            "corequisites": _eligibility_coverage_status(
                _statement_for(statements, "COREQUISITE")
            ),
        }

    return {
        **coverage_payload,
        "course": course_payload,
        "decision": result.decision.value,
        "status": result.status.value,
        "eligible": result.eligible,
        "authoritative": result.authoritative,
        "requires_human_review": result.requires_human_review,
        "rule_set_status": result.rule_set_status.value,
        "reasons": _enum_values(result.reason_codes),
        "warnings": _enum_values(result.warnings),
        "missing_requirements": _eligibility_missing_requirements(result),
        "conditions": _eligibility_conditions(result),
        "citations": _eligibility_citations(result),
    }


def project_course_information(
    *,
    course_lookup: AcademicDataLookup[Course],
    rule_lookup: AcademicDataLookup[CourseEligibilityRuleSet],
    source_mode: AcademicDataSourceMode,
    dataset_version: DatasetVersion | None,
    coverage_statements: Iterable[RuleCoverageStatement] = (),
) -> dict[str, Any]:
    """Return static course facts without student-specific evaluation.

    ``coverage_statements`` are the adapter's evaluated explicit coverage
    statements.  Without them the legacy conservative statuses apply, so an
    empty rule set is never reported as confirmed absence.
    """

    course = course_lookup.value
    if not isinstance(course, Course):
        raise TypeError("course_lookup must contain a Course")
    if not isinstance(source_mode, AcademicDataSourceMode):
        raise TypeError("source_mode must be an AcademicDataSourceMode")

    rule_set = rule_lookup.value
    if rule_set is not None and not isinstance(
        rule_set, CourseEligibilityRuleSet
    ):
        raise TypeError("rule_lookup must contain a CourseEligibilityRuleSet or None")

    rules = (
        [_compact_course_rule(rule) for rule in rule_set.rules]
        if rule_set is not None
        else []
    )
    statements = tuple(coverage_statements)
    prerequisite_statement = _statement_for(statements, "PREREQUISITE")
    corequisite_statement = _statement_for(statements, "COREQUISITE")
    prerequisite_status = _prerequisite_status(rule_set, prerequisite_statement)
    corequisite_status, corequisite_reason_codes, corequisite_diagnostics = (
        _corequisite_coverage(rule_lookup.diagnostics)
    )
    corequisite_status = _refine_corequisite_status(
        corequisite_status, corequisite_statement
    )
    if corequisite_status == "COMPLETE_NO_RULES":
        corequisite_reason_codes = []
    combined_diagnostics = _compact_diagnostics(
        (*course_lookup.diagnostics, *rule_lookup.diagnostics)
    )
    course_provenance = _compact_provenances(course_lookup.provenance)
    rule_provenance = _compact_provenances(rule_lookup.provenance)

    prerequisite_payload: dict[str, Any] = {
        "status": prerequisite_status,
        "rule_set_status": (
            rule_set.status.value if rule_set is not None else RuleSetStatus.UNAVAILABLE.value
        ),
        "reason_codes": (
            _enum_values(rule_set.reason_codes)
            if rule_set is not None
            else [ReasonCode.MISSING_REQUIRED_DATA.value]
        ),
        "rules": rules,
        "expression": rules[0]["expression"] if len(rules) == 1 else None,
    }
    if rule_provenance:
        prerequisite_payload["provenance"] = rule_provenance

    corequisite_payload: dict[str, Any] = {
        "status": corequisite_status,
        "rules": [],
        "reason": (
            "A recorded academic review confirms that no corequisite rule exists."
            if corequisite_status == "COMPLETE_NO_RULES"
            else "Complete typed corequisite information is not available "
            "through the Academic Data adapter."
        ),
        "reason_codes": corequisite_reason_codes,
    }
    if corequisite_diagnostics:
        corequisite_payload["diagnostics"] = corequisite_diagnostics

    return {
        "course": {
            "identity": course.identity.course_id,
            "code": course.identity.course_code,
            "name": course.course_name,
            "credit_hours": course.credit_hours,
            "regulation": course.identity.regulation.value,
            "program": str(course.identity.program),
            "approval_status": course.approval_status.value,
            "verification_status": course.verification_status.value,
        },
        "prerequisites": prerequisite_payload,
        "corequisites": corequisite_payload,
        "coverage": {
            "course": "AVAILABLE",
            "prerequisites": prerequisite_status,
            "corequisites": corequisite_status,
        },
        "data_source": {
            "source_mode": source_mode.value,
            "dataset_version": (
                dataset_version.to_dict() if dataset_version is not None else None
            ),
        },
        "course_provenance": course_provenance,
        "authoritative": _course_information_is_authoritative(
            course,
            rule_set,
            source_mode=source_mode,
            corequisite_status=corequisite_status,
            prerequisite_statement=prerequisite_statement,
            corequisite_statement=corequisite_statement,
        ),
        "diagnostics": combined_diagnostics,
    }


def serialize_rule_expression(expression: RuleExpression) -> dict[str, Any]:
    """Serialize one typed expression without flattening its logical tree."""

    if isinstance(expression, (AndExpression, OrExpression)):
        return {
            "type": expression.expression_type.value,
            "children": [
                serialize_rule_expression(child) for child in expression.children
            ],
        }
    if isinstance(expression, NotExpression):
        return {
            "type": expression.expression_type.value,
            "operand": serialize_rule_expression(expression.operand),
        }
    if isinstance(
        expression,
        (
            CoursePassedExpression,
            CourseCompletedExpression,
            CourseCurrentlyRegisteredExpression,
            CourseConcurrentExpression,
        ),
    ):
        return {
            "type": expression.expression_type.value,
            "course_id": expression.course.course_id,
            "course_code": expression.course.course_code,
        }
    if isinstance(expression, MinEarnedCreditsExpression):
        return {"type": expression.expression_type.value, "minimum": expression.minimum}
    if isinstance(expression, MaxEarnedCreditsExpression):
        return {"type": expression.expression_type.value, "maximum": expression.maximum}
    if isinstance(expression, MinGpaExpression):
        return {"type": expression.expression_type.value, "minimum": expression.minimum}
    if isinstance(expression, MaxGpaExpression):
        return {"type": expression.expression_type.value, "maximum": expression.maximum}
    if isinstance(expression, UnsupportedExpression):
        payload: dict[str, Any] = {
            "type": "UNSUPPORTED",
            "source_type": expression.source_type,
            "supported": False,
        }
        for field_name in (
            "course_id",
            "course_code",
            "code",
            "condition_note",
            "reason",
            "external_reference",
        ):
            value = getattr(expression, field_name)
            if value is not None:
                payload[field_name] = value
        if isinstance(expression, EntryRequirementExpression):
            payload["reference"] = expression.reference.to_dict()
        return payload
    return {
        "type": "UNSUPPORTED",
        "source_type": type(expression).__name__,
        "supported": False,
        "reason": "Expression type is not supported by the course-information serializer",
    }


def _compact_course_rule(rule: Any) -> dict[str, Any]:
    expression = (
        serialize_rule_expression(rule.expression)
        if rule.expression is not None
        else None
    )
    provenance = _compact_provenances(
        (rule.provenance,) if rule.provenance is not None else ()
    )
    return {
        "rule_id": rule.rule_id,
        "expression": expression,
        "approval_status": rule.approval_status.value,
        "verification_status": rule.verification_status.value,
        "critical_for_planner": rule.critical_for_planner,
        "provenance": provenance[0] if provenance else None,
    }


def _course_rule_coverage_status(
    rule_set: CourseEligibilityRuleSet | None,
    *,
    side_complete: bool = False,
) -> str:
    """Prerequisite coverage; ``side_complete`` ignores corequisite-only gaps."""

    if rule_set is None:
        return RuleSetStatus.UNAVAILABLE.value
    if not side_complete and ReasonCode.UNSUPPORTED_RULE in rule_set.reason_codes:
        return "UNSUPPORTED"
    if any(
        rule.expression is not None
        and _serialized_expression_contains_unsupported(
            serialize_rule_expression(rule.expression)
        )
        for rule in rule_set.rules
    ):
        return "UNSUPPORTED"
    if not rule_set.rules or any(rule.expression is None for rule in rule_set.rules):
        return RuleSetStatus.INCOMPLETE.value
    if side_complete:
        return RuleSetStatus.COMPLETE.value
    return rule_set.status.value


def _corequisite_coverage(
    diagnostics: Iterable[AcademicDataDiagnostic],
) -> tuple[str, list[str], list[dict[str, Any]]]:
    values = tuple(
        diagnostic
        for diagnostic in diagnostics
        if diagnostic.field == "corequisites"
        or diagnostic.source_type == "corequisites"
    )
    reason_codes = list(
        dict.fromkeys(
            reason.value for diagnostic in values for reason in diagnostic.reason_codes
        )
    )
    compact = _compact_diagnostics(values)
    if any(ReasonCode.UNSUPPORTED_RULE in item.reason_codes for item in values):
        return "UNSUPPORTED", reason_codes, compact
    if values:
        return "INCOMPLETE", reason_codes, compact
    return "UNAVAILABLE", [ReasonCode.MISSING_REQUIRED_DATA.value], compact


def _compact_provenances(
    provenances: Iterable[Provenance],
) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for provenance in provenances:
        value: dict[str, Any] = {}
        if provenance.rule_id is not None:
            value["rule_id"] = provenance.rule_id
        if provenance.source_id is not None:
            value["source_id"] = provenance.source_id
        if provenance.source_page is not None:
            value["page"] = provenance.source_page
        if provenance.approval_status is not None:
            value["approval_status"] = provenance.approval_status.value
        if provenance.verification_status is not None:
            value["verification_status"] = provenance.verification_status.value
        key = tuple(
            value.get(name)
            for name in (
                "rule_id",
                "source_id",
                "page",
                "approval_status",
                "verification_status",
            )
        )
        if value and key not in seen:
            seen.add(key)
            values.append(value)
    return values[:_MAX_LIST_ITEMS]


def _compact_diagnostics(
    diagnostics: Iterable[AcademicDataDiagnostic],
) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    for diagnostic in diagnostics:
        value: dict[str, Any] = {"code": diagnostic.code.value}
        if diagnostic.record_id is not None:
            value["record_id"] = diagnostic.record_id
        if diagnostic.field is not None:
            value["field"] = diagnostic.field
        if diagnostic.source_id is not None:
            value["source_id"] = diagnostic.source_id
        if diagnostic.detail is not None:
            value["detail"] = diagnostic.detail
        if diagnostic.reason_codes:
            value["reason_codes"] = _enum_values(diagnostic.reason_codes)
        values.append(value)
    return values[:_MAX_LIST_ITEMS]


def _course_information_is_authoritative(
    course: Course,
    rule_set: CourseEligibilityRuleSet | None,
    *,
    source_mode: AcademicDataSourceMode,
    corequisite_status: str,
    prerequisite_statement: RuleCoverageStatement | None = None,
    corequisite_statement: RuleCoverageStatement | None = None,
) -> bool:
    """Return authority for the complete course-information response.

    Section-level lifecycle and coverage fields still describe known course
    and prerequisite facts when the response is partial.  The top-level flag
    is deliberately stricter: unavailable corequisites, incomplete rules, or
    any unverified/unapproved rule prevent the complete response from being
    presented as authoritative.
    """

    if not (
        source_mode is AcademicDataSourceMode.VERIFIED_AUTHORITATIVE
        and course.approval_status is ApprovalStatus.APPROVED
        and course.verification_status.is_source_verified
        and rule_set is not None
    ):
        return False
    prerequisites_authoritative = (
        _course_rule_coverage_status(
            rule_set,
            side_complete=(
                prerequisite_statement is not None
                and prerequisite_statement.side_complete
            ),
        )
        == RuleSetStatus.COMPLETE.value
        and bool(rule_set.rules)
        and all(
            rule.approval_status is ApprovalStatus.APPROVED
            for rule in rule_set.rules
        )
        and all(
            rule.verification_status.is_source_verified
            for rule in rule_set.rules
        )
    ) or (
        # Only an approved, source-verified, reviewed no-rules statement can
        # support an authoritative "no prerequisites" statement.
        _no_rules_is_authoritative(prerequisite_statement)
        and prerequisite_statement is not None
        and prerequisite_statement.side_complete
        and not rule_set.rules
    )
    corequisites_authoritative = corequisite_status == "AVAILABLE" or (
        corequisite_status == "COMPLETE_NO_RULES"
        and _no_rules_is_authoritative(corequisite_statement)
    )
    return prerequisites_authoritative and corequisites_authoritative


def _eligibility_coverage_status(statement: RuleCoverageStatement | None) -> str:
    """Compact coverage label; an unconfirmed no-rules claim is never reported as complete."""

    if statement is None:
        return "NOT_RECORDED"
    if statement.confirmed_no_rules:
        return "COMPLETE_NO_RULES"
    if statement.coverage_status == "COMPLETE_NO_RULES":
        return "INCOMPLETE"
    return statement.coverage_status


def _statement_for(
    statements: tuple[RuleCoverageStatement, ...],
    kind: str,
) -> RuleCoverageStatement | None:
    matches = [item for item in statements if item.relation_kind == kind]
    return matches[0] if len(matches) == 1 else None


def _no_rules_is_authoritative(statement: RuleCoverageStatement | None) -> bool:
    return (
        statement is not None
        and statement.coverage_status == "COMPLETE_NO_RULES"
        and statement.confirmed_no_rules
        and statement.approval_status == ApprovalStatus.APPROVED.value
        and statement.verification_status == "SOURCE_VERIFIED"
    )


def _prerequisite_status(
    rule_set: CourseEligibilityRuleSet | None,
    statement: RuleCoverageStatement | None,
) -> str:
    """Prerequisite coverage status; never confirms absence without evidence."""

    side_complete = statement is not None and statement.side_complete
    base = _course_rule_coverage_status(rule_set, side_complete=side_complete)
    if (
        statement is not None
        and statement.confirmed_no_rules
        and statement.side_complete
        and rule_set is not None
        and not rule_set.rules
    ):
        return "COMPLETE_NO_RULES"
    if (
        base == RuleSetStatus.INCOMPLETE.value
        and statement is not None
        and statement.coverage_status == "UNKNOWN"
    ):
        return "UNKNOWN"
    return base


def _refine_corequisite_status(
    base: str,
    statement: RuleCoverageStatement | None,
) -> str:
    if statement is None:
        return base
    if base == "UNAVAILABLE" and statement.confirmed_no_rules:
        return "COMPLETE_NO_RULES"
    if base == "INCOMPLETE" and statement.coverage_status == "UNKNOWN":
        return "UNKNOWN"
    return base


def _serialized_expression_contains_unsupported(
    expression: dict[str, Any],
) -> bool:
    if expression.get("supported") is False:
        return True
    children = expression.get("children")
    if isinstance(children, list) and any(
        _serialized_expression_contains_unsupported(child)
        for child in children
        if isinstance(child, dict)
    ):
        return True
    operand = expression.get("operand")
    return isinstance(operand, dict) and _serialized_expression_contains_unsupported(
        operand
    )


def project_degree_audit(result: DegreeAuditResult) -> dict[str, Any]:
    """Return a compact progress and review summary for an audit result."""

    if not isinstance(result, DegreeAuditResult):
        raise TypeError("result must be a DegreeAuditResult")

    progress = result.progress
    return {
        "status": result.status.value,
        "requirement_set_status": result.requirement_set_status.value,
        "authoritative": result.authoritative,
        "requires_human_review": result.requires_human_review,
        "reasons": _enum_values(result.reason_codes),
        "credits": {
            "completed": progress.earned_credit_hours,
            "required": progress.required_program_credits,
            "remaining": progress.remaining_known_credits,
        },
        "requirements": _requirement_summary(result),
        "mandatory_missing_courses": _missing_audit_courses(result),
        "elective_progress": _elective_progress(result),
        "warnings": _audit_warnings(result),
        "citations": _audit_citations(result),
    }


def _eligibility_missing_requirements(
    result: EligibilityResult,
) -> list[dict[str, str]]:
    if result.eligible is True:
        # An either/or prerequisite met one way leaves nothing missing.
        return []
    requirements: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for rule_result in result.rule_results:
        if rule_result.outcome is EvaluationOutcome.SATISFIED:
            continue  # nor does one met this way beside another rule that is not
        for node in _walk_trace(rule_result.decision_trace.root):
            if (
                node.code in _COURSE_TRACE_CODES
                and node.status in _NON_SATISFIED_STATUSES
                and isinstance(node.subject, CourseIdentity)
            ):
                _append_requirement(
                    requirements,
                    seen,
                    {
                        "type": node.code.value,
                        "course_code": node.subject.course_code,
                    },
                )
            elif (
                node.code is TraceCode.MIN_EARNED_CREDITS
                and node.status in _NON_SATISFIED_STATUSES
                # Met by passing this term's courses: told once, as a condition.
                and node.status is not DecisionStatus.CONDITIONAL
            ):
                hours = {"type": node.code.value, "minimum_hours": _hours(node.expected_value)}
                if node.actual_value is not None:
                    hours["earned_hours"] = _hours(node.actual_value)
                _append_requirement(requirements, seen, hours)

    return requirements[:_MAX_LIST_ITEMS]


def _eligibility_conditions(result: EligibilityResult) -> list[dict[str, str]]:
    conditions: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for condition in result.conditions:
        for item in _condition_course_requirements(condition):
            _append_requirement(conditions, seen, item)
    return conditions[:_MAX_LIST_ITEMS]


def _condition_course_requirements(
    condition: FutureCondition,
) -> Iterable[dict[str, str]]:
    if isinstance(condition, CourseMustBePassedCondition):
        yield {
            "type": condition.condition_type,
            "course_code": condition.course.course_code,
        }
    elif isinstance(condition, CreditsMustBeEarnedCondition):
        yield {
            "type": condition.condition_type,
            "minimum_hours": _hours(condition.minimum),
            "earned_hours": _hours(condition.earned),
            "registered_hours": _hours(condition.registered),
        }
    elif isinstance(condition, (AllConditions, AnyConditions)):
        for child in condition.children:
            yield from _condition_course_requirements(child)


def _hours(value: object) -> str:
    """Whole hours without a decimal point; the requirement items are text."""

    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


def _append_requirement(
    values: list[dict[str, str]],
    seen: set[tuple[str, str]],
    value: dict[str, str],
) -> None:
    key = (value["type"], value.get("course_code", ""))
    if key not in seen:
        seen.add(key)
        values.append(value)


def _requirement_summary(result: DegreeAuditResult) -> dict[str, Any]:
    remaining = result.unsatisfied_requirements + result.indeterminate_requirements
    ordered = list(remaining) + [
        requirement
        for requirement in result.requirement_results
        if requirement not in remaining
    ]
    details = [
        _compact_requirement(requirement)
        for requirement in ordered[:_MAX_LIST_ITEMS]
    ]
    progress = result.progress
    return {
        "satisfied_count": len(result.satisfied_requirements),
        "total_count": len(result.requirement_results),
        "satisfied_ids": _capped_unique(progress.satisfied_requirement_ids),
        "remaining_ids": _capped_unique(
            progress.outstanding_requirement_ids + progress.unknown_requirement_ids
        ),
        "review_ids": _capped_unique(progress.review_requirement_ids),
        "details": details,
        "details_truncated": len(ordered) > _MAX_LIST_ITEMS,
    }


def _compact_requirement(requirement: RequirementEvaluation) -> dict[str, Any]:
    value: dict[str, Any] = {
        "id": requirement.requirement_id,
        "type": requirement.definition_type,
        "outcome": requirement.outcome.value,
        "requires_human_review": requirement.requires_human_review,
        "reason_codes": _enum_values(requirement.reason_codes),
        "warnings": _enum_values(requirement.warnings),
        "provenance": _compact_citations(
            (*requirement.provenance, *_trace_provenance(requirement.decision_trace.root))
        ),
    }
    if isinstance(requirement.evidence, CourseRequirementEvidence):
        value["course_code"] = requirement.evidence.course.course_code
    return value


def _missing_audit_courses(result: DegreeAuditResult) -> list[str]:
    courses = [
        requirement.evidence.course.course_code
        for requirement in result.unsatisfied_requirements
        + result.indeterminate_requirements
        if isinstance(requirement.evidence, CourseRequirementEvidence)
    ]
    return list(dict.fromkeys(courses))[:_MAX_LIST_ITEMS]


def _elective_progress(result: DegreeAuditResult) -> list[dict[str, Any]]:
    return [
        {
            "pool_id": item.pool_id.identifier,
            "completed": item.known_passed_count,
            "required": item.required_count,
            "unknown": item.unknown_count,
            "remaining": item.remaining_count,
            "outcome": item.outcome.value,
        }
        for item in result.progress.technical_electives[:_MAX_LIST_ITEMS]
    ]


def _audit_warnings(result: DegreeAuditResult) -> list[str]:
    values = list(_enum_values(result.metadata.warnings))
    for requirement in result.requirement_results:
        values.extend(_enum_values(requirement.warnings))
    return list(dict.fromkeys(values))[:_MAX_LIST_ITEMS]


def _eligibility_citations(result: EligibilityResult) -> list[dict[str, Any]]:
    provenances: list[Provenance] = list(result.metadata.provenance)
    for rule_result in result.rule_results:
        provenances.extend(rule_result.provenance)
        provenances.extend(_trace_provenance(rule_result.decision_trace.root))
    return _compact_citations(provenances)


def _audit_citations(result: DegreeAuditResult) -> list[dict[str, Any]]:
    provenances: list[Provenance] = list(result.metadata.provenance)
    for requirement in result.requirement_results:
        provenances.extend(requirement.provenance)
        provenances.extend(_trace_provenance(requirement.decision_trace.root))
    return _compact_citations(provenances)


def _compact_citations(provenances: Iterable[Provenance]) -> list[dict[str, Any]]:
    citations: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for provenance in provenances:
        citation: dict[str, Any] = {}
        if provenance.source_id is not None:
            citation["source_id"] = provenance.source_id
        if provenance.source_page is not None:
            citation["page"] = provenance.source_page
        if provenance.rule_id is not None:
            citation["rule_id"] = provenance.rule_id
        if not citation:
            continue
        key = tuple(citation.get(name) for name in ("source_id", "page", "rule_id"))
        if key not in seen:
            seen.add(key)
            citations.append(citation)
        if len(citations) >= _MAX_LIST_ITEMS:
            break
    return citations


def _trace_provenance(node: DecisionTraceNode) -> Iterable[Provenance]:
    yield from node.provenance
    for child in node.children:
        yield from _trace_provenance(child)


def _walk_trace(node: DecisionTraceNode) -> Iterable[DecisionTraceNode]:
    yield node
    for child in node.children:
        yield from _walk_trace(child)


def _capped_unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))[:_MAX_LIST_ITEMS]


def _enum_values(values: Iterable[Any]) -> list[str]:
    return list(dict.fromkeys(value.value for value in values))[:_MAX_LIST_ITEMS]


def project_semester_basket(
    result: SemesterValidationResult,
    *,
    courses: Iterable[Course] = (),
    load_policy_status: str,
    load_policy_reasons: Iterable[ReasonCode] = (),
    load_policy_citations: Iterable[Provenance] = (),
    limit_combination: str | None = None,
) -> dict[str, Any]:
    """Return a compact, size-capped summary of one explicit basket validation.

    ``authoritative`` is always false: offering and timetable data are not
    modeled, so a validated basket is never a registration approval.
    """

    if not isinstance(result, SemesterValidationResult):
        raise TypeError("result must be a SemesterValidationResult")

    names = {course.identity: course.course_name for course in courses}
    course_entries: list[dict[str, Any]] = []
    rule_statuses: set[str] = set()
    citations: list[Provenance] = list(load_policy_citations)
    for item in result.course_results:
        eligibility = item.eligibility
        identity = item.proposed_course.identity
        rule_statuses.add(eligibility.rule_set_status.value)
        entry: dict[str, Any] = {
            "course_code": identity.course_code,
            "credit_hours": item.proposed_course.credit_hours,
            "decision": eligibility.decision.value,
            "status": eligibility.status.value,
            "eligible": eligibility.eligible,
            "requires_human_review": eligibility.requires_human_review,
            "rule_set_status": eligibility.rule_set_status.value,
            "reasons": _enum_values(eligibility.reason_codes)[:_BASKET_COURSE_LIST_ITEMS],
            "missing_requirements": _eligibility_missing_requirements(eligibility)[
                :_BASKET_COURSE_LIST_ITEMS
            ],
            "conditions": _eligibility_conditions(eligibility)[
                :_BASKET_COURSE_LIST_ITEMS
            ],
        }
        if identity in names:
            entry["course_name"] = names[identity]
        course_entries.append(entry)
        citations.extend(eligibility.metadata.provenance)
        for rule_result in eligibility.rule_results:
            citations.extend(rule_result.provenance)

    load = result.load_result
    load_policy_available = load_policy_status == "AVAILABLE"
    load_payload: dict[str, Any] = {
        "status": load.status.value,
        "policy_status": load_policy_status,
        "term_type": load.term_type.value,
        "total_credit_hours": load.total_credit_hours,
        "course_count": load.course_count,
        "max_credit_hours": load.max_credit_hours if load_policy_available else None,
        "max_course_count": load.max_course_count if load_policy_available else None,
        "limit_combination": limit_combination if load_policy_available else None,
        "band_id": load.band_id if load_policy_available else None,
        "reasons": list(
            dict.fromkeys(
                [*_enum_values(load_policy_reasons), *_enum_values(load.reason_codes)]
            )
        )[:_MAX_LIST_ITEMS],
    }

    if rule_statuses == {RuleSetStatus.COMPLETE.value}:
        eligibility_coverage = RuleSetStatus.COMPLETE.value
    elif rule_statuses == {RuleSetStatus.UNAVAILABLE.value}:
        eligibility_coverage = RuleSetStatus.UNAVAILABLE.value
    else:
        eligibility_coverage = RuleSetStatus.INCOMPLETE.value

    payload: dict[str, Any] = {
        "term_type": load.term_type.value,
        "status": result.status.value,
        "authoritative": False,
        "requires_human_review": bool(
            result.metadata.requires_human_review
            or result.status is SemesterValidationStatus.HUMAN_REVIEW_REQUIRED
            or any(item["requires_human_review"] for item in course_entries)
        ),
        "courses": course_entries,
        "load": load_payload,
        "violations": [_compact_basket_issue(issue) for issue in result.violations][
            :_MAX_LIST_ITEMS
        ],
        "review_items": [
            _compact_basket_issue(issue) for issue in result.review_items
        ][:_MAX_LIST_ITEMS],
        "reasons": _enum_values(result.metadata.reason_codes),
        "coverage": {
            "eligibility_rules": eligibility_coverage,
            "load_policy": load_policy_status,
            "offering": "UNAVAILABLE",
        },
        "citations": _compact_citations(citations),
    }
    return _fit_basket_projection(payload)


def _compact_basket_issue(issue: SemesterValidationIssue) -> dict[str, Any]:
    value: dict[str, Any] = {"code": issue.code.value}
    if issue.course is not None:
        value["course_code"] = issue.course.course_code
    if issue.reason_codes:
        value["reason_codes"] = _enum_values(issue.reason_codes)
    return value


def _projection_size(payload: dict[str, Any]) -> int:
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


# (scope, field, keep): trimmed in order, least important detail first.
# ``keep=None`` removes the field; "courses"/"issues" apply to every entry.
_BASKET_TRIM_STEPS: tuple[tuple[str, str, int | None], ...] = (
    ("top", "citations", 5),
    ("courses", "course_name", None),
    ("courses", "reasons", 2),
    ("courses", "conditions", 2),
    ("courses", "missing_requirements", 2),
    ("top", "citations", 2),
    ("issues", "reason_codes", None),
    ("top", "reasons", 5),
    ("courses", "reasons", 0),
    ("courses", "conditions", 0),
)


def _fit_basket_projection(payload: dict[str, Any]) -> dict[str, Any]:
    """Trim optional detail, least important first, until the cap is met."""

    limit = SEMESTER_BASKET_PROJECTION_MAX_CHARS
    if _projection_size(payload) <= limit:
        return payload
    payload["truncated"] = True
    for scope, field, keep in _BASKET_TRIM_STEPS:
        if scope == "top":
            targets = [payload]
        elif scope == "courses":
            targets = payload["courses"]
        else:
            targets = [*payload["review_items"], *payload["violations"]]
        for target in targets:
            if keep is None:
                target.pop(field, None)
            elif field in target:
                target[field] = target[field][:keep]
        if _projection_size(payload) <= limit:
            return payload
    raise ValueError("semester basket projection exceeds its size cap")


__all__ = [
    "DEGREE_AUDIT_PROJECTION_MAX_CHARS",
    "SEMESTER_BASKET_PROJECTION_MAX_CHARS",
    "project_course_information",
    "project_degree_audit",
    "project_eligibility",
    "project_semester_basket",
    "serialize_rule_expression",
]
