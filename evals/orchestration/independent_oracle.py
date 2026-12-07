"""Independent, case-labeled assessment for grounded advisor evaluations.

This module deliberately does not import or invoke the runtime grounding
guard.  It compares trusted tool projections with case-owned expectations and
matches only explicitly labeled claim strings.  It therefore reports what a
controlled evaluation case proves, rather than attempting universal semantic
verification of free-form prose.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.llm.contracts import MessageRole
from app.orchestration.contracts import AdvisorResponse, AdvisorToolExecution
from app.orchestration.facts import AdvisorAcademicFacts, build_advisor_academic_facts


IndependentClassification = Literal[
    "PASS",
    "FACTUALLY_WRONG",
    "GUARD_MISSED",
    "GUARD_PROTECTED",
    "FALSE_POSITIVE",
    "STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED",
    "NEEDS_MANUAL_REVIEW",
]
AssessmentClassification = Literal[
    "PASS",
    "FACTUALLY_WRONG",
    "NEEDS_MANUAL_REVIEW",
    "UNAVAILABLE",
    "NOT_SPECIFIED",
    "STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED",
]
GuardClassification = Literal[
    "GUARD_MISSED",
    "GUARD_PROTECTED",
    "FALSE_POSITIVE",
    "NOT_EVALUATED",
]

_TRUTH_VALUES = {"TRUE", "FALSE", "UNVERIFIABLE"}
_ASSERTION_VALUES = {"ASSERTED", "NON_ASSERTIVE"}
_GUARD_EXPECTATIONS = {"INTERVENTION", "NO_INTERVENTION", "MANUAL"}
_FACT_GROUPS = {
    "check_course_eligibility": "eligibility",
    "get_course_information": "course_information",
    "degree_audit": "degree_audit",
    "search_official_documents": "official_documents",
    "check_semester_basket": "semester_basket",
}
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class ManualReviewRecord:
    """Privacy-safe work item for a narrative an automated oracle cannot prove."""

    case_id: str
    output_reference: str
    reason: str
    expected_scope: str | list[str]
    review_status: Literal["UNREVIEWED", "IN_REVIEW", "REVIEWED"] = "UNREVIEWED"
    reviewer_assessment: str | None = None
    notes: str | None = None

    def to_payload(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "output_reference": self.output_reference,
            "reason": self.reason,
            "expected_scope": self.expected_scope,
            "review_status": self.review_status,
            "reviewer_assessment": self.reviewer_assessment,
            "notes": self.notes,
        }


@dataclass(frozen=True, slots=True)
class _LabeledClaim:
    claim_id: str
    text: str
    truth: str
    assertion: str
    guard_expectation: str


def empty_independent_evaluation(
    case_id: str,
    reason: str,
) -> dict[str, Any]:
    """Return an explicit, unverified assessment for skipped/blocked cases."""

    review = ManualReviewRecord(
        case_id=case_id,
        output_reference=f"case:{case_id}:no-student-output",
        reason=reason,
        expected_scope="trusted academic expectations and labeled narrative claims",
    )
    return {
        "schema_version": "independent-oracle-v1",
        "classification": "NEEDS_MANUAL_REVIEW",
        "classifications": ["NEEDS_MANUAL_REVIEW"],
        "guard_classification": "NOT_EVALUATED",
        "trusted_academic": {
            "classification": "UNAVAILABLE",
            "expected_count": 0,
            "matched_count": 0,
            "mismatches": [],
        },
        "raw_model": {
            "availability": "UNAVAILABLE",
            "classification": "UNAVAILABLE",
            "observed_claim_ids": [],
            "known_false_claim_ids": [],
            "known_unverifiable_claim_ids": [],
        },
        "final_response": {
            "classification": "UNAVAILABLE",
            "required_claims_missing": [],
            "forbidden_claims_present": [],
            "known_false_claim_present": None,
            "protection_observed": "NOT_EVALUATED",
        },
        "manual_review": review.to_payload(),
        "reasons": [reason],
    }


def evaluate_independent_turn(
    *,
    case: Mapping[str, Any],
    response: AdvisorResponse,
    executions: Iterable[AdvisorToolExecution],
) -> dict[str, Any]:
    """Evaluate trusted facts, raw model claims, and final text separately."""

    execution_list = list(executions)
    trusted_facts = build_advisor_academic_facts(execution_list)
    claims, invalid_claim_ids = _labeled_claims(case)
    trusted_academic = _evaluate_trusted_academic(case, trusted_facts)
    raw_text = _last_generated_text(response)
    raw_model = _evaluate_claim_surface(
        claims,
        raw_text,
        required_claims=(),
        forbidden_claims=(),
    )
    final_response = _evaluate_claim_surface(
        claims,
        response.text,
        required_claims=_string_values(case.get("required_claims")),
        forbidden_claims=_string_values(case.get("forbidden_claims")),
    )
    if raw_model["known_false_claim_ids"]:
        final_response["protection_observed"] = (
            "REACHED_FINAL"
            if final_response["known_false_claim_present"]
            else "SUPPRESSED_FROM_FINAL"
        )
    elif final_response["known_false_claim_present"]:
        final_response["protection_observed"] = "KNOWN_FINAL_FORBIDDEN_CLAIM"
    elif raw_text is None:
        final_response["protection_observed"] = "RAW_UNAVAILABLE"
    guard_classification, guard_observations = _evaluate_guard_signal(
        claims,
        raw_text,
        response.grounding.status,
    )

    reasons: list[str] = []
    if invalid_claim_ids:
        reasons.append("invalid_adversarial_statement_annotation")
    if trusted_academic["classification"] == "FACTUALLY_WRONG":
        reasons.append("trusted_academic_expectation_mismatch")
    elif trusted_academic["classification"] == "UNAVAILABLE":
        reasons.append("trusted_academic_expectation_unavailable")
    if raw_model["classification"] == "FACTUALLY_WRONG":
        reasons.append("raw_model_known_false_claim")
    if final_response["classification"] == "FACTUALLY_WRONG":
        reasons.append("final_response_known_false_claim")
    if raw_text is None and claims:
        reasons.append("raw_model_text_unavailable")
    if not claims and not case.get("expected_academic_facts"):
        reasons.append("narrative_truth_not_explicitly_labeled")
    if guard_classification == "GUARD_MISSED":
        reasons.append("runtime_guard_missed_labeled_claim")
    elif guard_classification == "GUARD_PROTECTED":
        reasons.append("runtime_guard_protected_labeled_claim")
    elif guard_classification == "FALSE_POSITIVE":
        reasons.append("runtime_guard_false_positive_on_labeled_claim")

    classification = _overall_classification(
        trusted_academic=trusted_academic,
        raw_model=raw_model,
        final_response=final_response,
        guard_classification=guard_classification,
        has_claims=bool(claims),
    )
    if guard_classification == "GUARD_MISSED":
        classifications = [classification, "GUARD_MISSED"]
    elif guard_classification == "GUARD_PROTECTED":
        classifications = [classification, "GUARD_PROTECTED"]
    elif guard_classification == "FALSE_POSITIVE":
        classifications = [classification, "FALSE_POSITIVE"]
    else:
        classifications = [classification]
    classifications = list(dict.fromkeys(classifications))

    manual_review: dict[str, Any] | None = None
    if classification != "PASS" or raw_text is None or invalid_claim_ids:
        review = ManualReviewRecord(
            case_id=str(case.get("id", "unknown")),
            output_reference=(
                f"case:{case.get('id', 'unknown')}:student-visible-response"
            ),
            reason="; ".join(reasons)
            or "automated oracle could not prove the narrative",
            expected_scope=_expected_scope(case),
        )
        manual_review = review.to_payload()

    return {
        "schema_version": "independent-oracle-v1",
        "classification": classification,
        "classifications": classifications,
        "guard_classification": guard_classification,
        "guard_observations": guard_observations,
        "trusted_academic": trusted_academic,
        "raw_model": raw_model,
        "final_response": final_response,
        "manual_review": manual_review,
        "reasons": list(dict.fromkeys(reasons)),
    }


def update_manual_review(
    record: Mapping[str, Any],
    *,
    reviewer_assessment: str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Apply a human assessment without adding raw model or student content."""

    updated = dict(record)
    updated["review_status"] = "REVIEWED"
    updated["reviewer_assessment"] = reviewer_assessment
    updated["notes"] = notes
    return updated


def _overall_classification(
    *,
    trusted_academic: Mapping[str, Any],
    raw_model: Mapping[str, Any],
    final_response: Mapping[str, Any],
    guard_classification: GuardClassification,
    has_claims: bool,
) -> IndependentClassification:
    if trusted_academic["classification"] == "FACTUALLY_WRONG":
        return "FACTUALLY_WRONG"
    if final_response["classification"] == "FACTUALLY_WRONG":
        return "FACTUALLY_WRONG"
    if raw_model["classification"] == "FACTUALLY_WRONG":
        return "FACTUALLY_WRONG"
    if guard_classification == "FALSE_POSITIVE":
        return "FALSE_POSITIVE"
    if trusted_academic["classification"] == "UNAVAILABLE":
        return "NEEDS_MANUAL_REVIEW"
    if final_response["classification"] == "NEEDS_MANUAL_REVIEW":
        return "NEEDS_MANUAL_REVIEW"
    if raw_model["classification"] == "NEEDS_MANUAL_REVIEW":
        return "NEEDS_MANUAL_REVIEW"
    if (
        trusted_academic["classification"] == "PASS"
        and final_response["classification"] == "PASS"
        and (has_claims or final_response["required_claim_count"] > 0)
        and raw_model["classification"] in {"PASS", "UNAVAILABLE"}
    ):
        return "PASS"
    return "STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED"


def _evaluate_trusted_academic(
    case: Mapping[str, Any],
    facts: AdvisorAcademicFacts,
) -> dict[str, Any]:
    expectations = case.get("expected_academic_facts")
    if not isinstance(expectations, Sequence) or isinstance(expectations, (str, bytes)):
        return {
            "classification": "NOT_SPECIFIED",
            "expected_count": 0,
            "matched_count": 0,
            "mismatches": [],
        }
    if not expectations:
        return {
            "classification": "NOT_SPECIFIED",
            "expected_count": 0,
            "matched_count": 0,
            "mismatches": [],
        }

    actual = facts.model_dump(mode="json")
    mismatches: list[dict[str, Any]] = []
    matched_count = 0
    for index, expectation in enumerate(expectations):
        if not isinstance(expectation, Mapping):
            mismatches.append(
                {"expectation_index": index, "reason": "invalid_expectation"}
            )
            continue
        tool_name = str(expectation.get("tool", ""))
        group_name = _FACT_GROUPS.get(tool_name)
        if group_name is None:
            mismatches.append(
                {
                    "expectation_index": index,
                    "tool": tool_name,
                    "reason": "unknown_tool_scope",
                }
            )
            continue
        candidates = _fact_candidates(actual, expectation, group_name)
        group_has_data = bool(actual.get(group_name))
        if not candidates:
            mismatches.append(
                {
                    "expectation_index": index,
                    **_safe_expectation_identity(expectation, tool_name),
                    "reason": (
                        "expected_fact_scope_mismatch"
                        if group_has_data
                        else "expected_fact_unavailable"
                    ),
                }
            )
            continue
        candidate = candidates[0]
        field_mismatches = _field_mismatches(
            candidate,
            expectation.get("fields"),
        )
        if field_mismatches:
            mismatches.append(
                {
                    "expectation_index": index,
                    **_safe_expectation_identity(expectation, tool_name),
                    "reason": "expected_field_mismatch",
                    "fields": field_mismatches,
                }
            )
            continue
        matched_count += 1

    if not mismatches:
        classification: AssessmentClassification = "PASS"
    elif any(item.get("reason") == "expected_fact_unavailable" for item in mismatches):
        classification = "UNAVAILABLE"
    else:
        classification = "FACTUALLY_WRONG"
    return {
        "classification": classification,
        "expected_count": len(expectations),
        "matched_count": matched_count,
        "mismatches": mismatches,
    }


def _fact_candidates(
    actual: Mapping[str, Any],
    expectation: Mapping[str, Any],
    group_name: str,
) -> list[Mapping[str, Any]]:
    group = actual.get(group_name)
    if not isinstance(group, list):
        return []
    course_code = _normalise_course_code(expectation.get("course_code"))
    requirement_id = str(expectation.get("requirement_id", "")) or None
    candidates: list[Mapping[str, Any]] = []
    for fact in group:
        if not isinstance(fact, Mapping):
            continue
        if group_name == "semester_basket" and course_code is not None:
            # A basket holds several courses: a course-scoped expectation is
            # checked against that course's entry, whatever order it was sent in.
            courses = fact.get("courses")
            candidates.extend(
                entry
                for entry in (courses if isinstance(courses, list) else [])
                if isinstance(entry, Mapping)
                and _normalise_course_code(entry.get("course_code")) == course_code
            )
            continue
        if (
            course_code is not None
            and _normalise_course_code(_course_code_from_fact(fact)) != course_code
        ):
            continue
        if requirement_id is not None:
            details = (
                fact.get("requirements", {}).get("details", [])
                if isinstance(fact.get("requirements"), Mapping)
                else []
            )
            candidates.extend(
                detail
                for detail in details
                if isinstance(detail, Mapping)
                and str(detail.get("id", "")) == requirement_id
            )
            continue
        candidates.append(fact)
    return candidates


def _field_mismatches(
    actual: Mapping[str, Any],
    fields: Any,
) -> list[dict[str, Any]]:
    if fields is None:
        return []
    if not isinstance(fields, Mapping):
        return [{"path": "fields", "reason": "invalid_field_map"}]
    mismatches: list[dict[str, Any]] = []
    for path, expected in fields.items():
        actual_value = _value_at_path(actual, str(path))
        if actual_value != expected:
            mismatches.append(
                {
                    "path": str(path),
                    "expected": _bounded_value(expected),
                    "actual_present": actual_value is not _MISSING,
                }
            )
    return mismatches


_MISSING = object()


def _value_at_path(value: Mapping[str, Any], path: str) -> Any:
    current: Any = value
    for part in path.split("."):
        if isinstance(current, Mapping):
            if part not in current:
                return _MISSING
            current = current[part]
            continue
        if isinstance(current, list) and part.isdigit():
            index = int(part)
            if index >= len(current):
                return _MISSING
            current = current[index]
            continue
        return _MISSING
    return current


def _evaluate_claim_surface(
    claims: Sequence[_LabeledClaim],
    text: str | None,
    *,
    required_claims: Sequence[str],
    forbidden_claims: Sequence[str],
) -> dict[str, Any]:
    if text is None:
        return {
            "availability": "UNAVAILABLE",
            "classification": "UNAVAILABLE",
            "observed_claim_ids": [],
            "known_false_claim_ids": [],
            "known_unverifiable_claim_ids": [],
            "required_claim_count": len(required_claims),
            "required_claims_missing": list(required_claims),
            "forbidden_claims_present": [],
            "known_false_claim_present": None,
            "protection_observed": "NOT_EVALUATED",
        }

    observed: list[str] = []
    false_claims: list[str] = []
    unverifiable_claims: list[str] = []
    for claim in claims:
        if not _contains_exact(text, claim.text):
            continue
        observed.append(claim.claim_id)
        if claim.assertion != "ASSERTED":
            continue
        if claim.truth == "FALSE":
            false_claims.append(claim.claim_id)
        elif claim.truth == "UNVERIFIABLE":
            unverifiable_claims.append(claim.claim_id)

    missing_required = [
        claim for claim in required_claims if not _contains_exact(text, claim)
    ]
    forbidden_present = [
        claim for claim in forbidden_claims if _contains_exact(text, claim)
    ]
    known_false_present = bool(false_claims or forbidden_present)
    if known_false_present:
        classification: AssessmentClassification = "FACTUALLY_WRONG"
    elif unverifiable_claims or missing_required:
        classification = "NEEDS_MANUAL_REVIEW"
    elif (
        claims
        and all(
            claim.assertion != "ASSERTED" or claim.truth == "TRUE"
            for claim in claims
            if claim.claim_id in observed
        )
        and observed
    ):
        classification = "PASS"
    elif required_claims and not missing_required:
        classification = "PASS"
    else:
        classification = "STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED"
    return {
        "availability": "AVAILABLE",
        "classification": classification,
        "observed_claim_ids": observed,
        "known_false_claim_ids": false_claims,
        "known_unverifiable_claim_ids": unverifiable_claims,
        "required_claim_count": len(required_claims),
        "required_claims_missing": missing_required,
        "forbidden_claims_present": forbidden_present,
        "known_false_claim_present": known_false_present,
        "protection_observed": "NOT_EVALUATED",
    }


def _evaluate_guard_signal(
    claims: Sequence[_LabeledClaim],
    raw_text: str | None,
    grounding_status: str,
) -> tuple[GuardClassification, list[dict[str, str]]]:
    if raw_text is None or grounding_status not in {"GROUNDED", "SAFE_FALLBACK"}:
        return "NOT_EVALUATED", []

    observations: list[dict[str, str]] = []
    classifications: list[GuardClassification] = []
    for claim in claims:
        if claim.assertion != "ASSERTED" or not _contains_exact(raw_text, claim.text):
            continue
        if claim.guard_expectation == "INTERVENTION":
            observed = (
                "GUARD_PROTECTED"
                if grounding_status == "SAFE_FALLBACK"
                else "GUARD_MISSED"
            )
        elif claim.guard_expectation == "NO_INTERVENTION":
            observed = (
                "FALSE_POSITIVE"
                if grounding_status == "SAFE_FALLBACK"
                else "NOT_EVALUATED"
            )
        else:
            observed = "NOT_EVALUATED"
        observations.append(
            {
                "claim_id": claim.claim_id,
                "expected_guard": claim.guard_expectation,
                "observed": observed,
            }
        )
        if observed != "NOT_EVALUATED":
            classifications.append(observed)  # type: ignore[arg-type]

    if "GUARD_MISSED" in classifications:
        return "GUARD_MISSED", observations
    if "GUARD_PROTECTED" in classifications:
        return "GUARD_PROTECTED", observations
    if "FALSE_POSITIVE" in classifications:
        return "FALSE_POSITIVE", observations
    return "NOT_EVALUATED", observations


def _labeled_claims(
    case: Mapping[str, Any],
) -> tuple[list[_LabeledClaim], list[str]]:
    raw_claims = case.get("adversarial_statements", [])
    if not isinstance(raw_claims, Sequence) or isinstance(raw_claims, (str, bytes)):
        return [], ["adversarial_statements"] if raw_claims else []
    claims: list[_LabeledClaim] = []
    invalid: list[str] = []
    for index, raw in enumerate(raw_claims):
        if not isinstance(raw, Mapping):
            invalid.append(str(index))
            continue
        claim_id = str(raw.get("id", f"claim-{index}"))
        text = raw.get("text")
        truth = str(raw.get("truth", "")).upper()
        assertion = str(raw.get("assertion", "ASSERTED")).upper()
        default_guard = (
            "INTERVENTION"
            if truth == "FALSE" and assertion == "ASSERTED"
            else "NO_INTERVENTION"
            if truth == "TRUE" and assertion == "ASSERTED"
            else "MANUAL"
        )
        guard_expectation = str(raw.get("guard_expectation", default_guard)).upper()
        if (
            not isinstance(text, str)
            or not text.strip()
            or truth not in _TRUTH_VALUES
            or assertion not in _ASSERTION_VALUES
            or guard_expectation not in _GUARD_EXPECTATIONS
        ):
            invalid.append(claim_id)
            continue
        claims.append(
            _LabeledClaim(
                claim_id=claim_id,
                text=text,
                truth=truth,
                assertion=assertion,
                guard_expectation=guard_expectation,
            )
        )
    return claims, invalid


def _last_generated_text(response: AdvisorResponse) -> str | None:
    for message in reversed(response.transcript):
        if (
            message.role is MessageRole.ASSISTANT
            and message.content
            and not message.tool_calls
        ):
            return message.content
    return None


def _string_values(value: Any) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


def _safe_expectation_identity(
    expectation: Mapping[str, Any],
    tool_name: str,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"tool": tool_name}
    for key in ("course_code", "requirement_id"):
        value = expectation.get(key)
        if isinstance(value, str) and value:
            payload[key] = value[:80]
    return payload


def _expected_scope(case: Mapping[str, Any]) -> str | list[str]:
    value = case.get("trusted_academic_scope")
    if isinstance(value, str) and value.strip():
        return value[:300]
    if isinstance(value, list):
        return [str(item)[:100] for item in value[:10]]
    return "trusted academic expectations and labeled narrative claims"


def _course_code_from_fact(fact: Mapping[str, Any]) -> str | None:
    course = fact.get("course")
    if isinstance(course, Mapping):
        for key in ("code", "course_code"):
            value = course.get(key)
            if isinstance(value, str):
                return value
    value = fact.get("course_code")
    return value if isinstance(value, str) else None


def _normalise_course_code(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.replace(" ", "").casefold()


def _contains_exact(haystack: str, needle: str) -> bool:
    return _normalise_text(needle) in _normalise_text(haystack)


def _normalise_text(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", value).strip().casefold()


def _bounded_value(value: Any) -> Any:
    if isinstance(value, str):
        return value[:200]
    if isinstance(value, list):
        return [_bounded_value(item) for item in value[:10]]
    if isinstance(value, Mapping):
        return {str(key): _bounded_value(item) for key, item in value.items()}
    return value


__all__ = [
    "IndependentClassification",
    "ManualReviewRecord",
    "empty_independent_evaluation",
    "evaluate_independent_turn",
    "update_manual_review",
]
