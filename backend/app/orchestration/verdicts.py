"""Deterministic student-facing rendering of trusted academic facts.

The Planning tools are the only source of academic decisions in this module.
The language model may provide a short non-academic conversational addition,
but its final prose is never used to render a verdict. This keeps eligibility,
audit, coverage, authority, and review semantics attached to the tool result
that produced them.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.orchestration.facts import (
    AdvisorAcademicFacts,
    AdvisorCourseInformationFacts,
    AdvisorDegreeAuditFacts,
    AdvisorEligibilityFacts,
    AdvisorOfficialDocumentFacts,
    AdvisorPlanningCitation,
)


class ResponseLanguage(StrEnum):
    """Language selected from the original student question.

    Mixed Arabic/Latin input deliberately receives a bilingual response.  The
    policy is deterministic and preserves course codes and other identifiers
    instead of trying to translate them.
    """

    ENGLISH = "ENGLISH"
    ARABIC = "ARABIC"
    EGYPTIAN_ARABIC = "EGYPTIAN_ARABIC"
    MIXED = "MIXED"


class RenderedVerdictKind(StrEnum):
    """Response-layer categories, not replacement Planning statuses."""

    ELIGIBLE = "ELIGIBLE"
    INELIGIBLE = "INELIGIBLE"
    CONDITIONAL = "CONDITIONAL"
    INDETERMINATE = "INDETERMINATE"
    REQUIRES_HUMAN_REVIEW = "REQUIRES_HUMAN_REVIEW"
    UNSUPPORTED = "UNSUPPORTED"
    COURSE_INFORMATION = "COURSE_INFORMATION"
    REQUIREMENTS_SATISFIED = "REQUIREMENTS_SATISFIED"
    REQUIREMENTS_NOT_SATISFIED = "REQUIREMENTS_NOT_SATISFIED"
    DOCUMENTARY_EVIDENCE = "DOCUMENTARY_EVIDENCE"
    UNAVAILABLE = "UNAVAILABLE"


class RenderedCitation(BaseModel):
    """Bounded citation data copied from the originating trusted fact."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_id: str = Field(min_length=1)
    page: int | str | None = None
    rule_id: str | None = Field(default=None, min_length=1)
    chunk_id: str | None = Field(default=None, min_length=1)
    approval_status: str | None = Field(default=None, min_length=1)
    verification_status: str | None = Field(default=None, min_length=1)


class RenderedVerdict(BaseModel):
    """One deterministic, attributed student-facing result.

    ``academic_decision`` and ``academic_status`` retain the exact values
    returned by the Planning projection.  ``kind`` only controls presentation
    and must not be treated as a new academic rule or status.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    call_id: str = Field(min_length=1)
    source_tool: Literal[
        "check_course_eligibility",
        "get_course_information",
        "degree_audit",
        "search_official_documents",
    ]
    kind: RenderedVerdictKind
    course_code: str | None = Field(default=None, min_length=1)
    course_name: str | None = Field(default=None, min_length=1)
    requirement_ids: list[str] = Field(default_factory=list)
    academic_decision: str | None = Field(default=None, min_length=1)
    academic_status: str | None = Field(default=None, min_length=1)
    headline: str = Field(min_length=1)
    details: list[str] = Field(default_factory=list)
    source_basis: Literal["PLANNING", "RAG"]
    source_label: str = Field(min_length=1)
    authoritative: bool | None = None
    approval_status: str | None = Field(default=None, min_length=1)
    verification_status: str | None = Field(default=None, min_length=1)
    requires_human_review: bool | None = None
    coverage: dict[str, str] = Field(default_factory=dict)
    uncertainty: list[str] = Field(default_factory=list)
    citations: list[RenderedCitation] = Field(default_factory=list)


class AcceptedSupplementaryExplanation(BaseModel):
    """A narrow, non-academic model contribution safe to display.

    This is deliberately not a claim-verification contract.  The backend
    accepts only short phrases from a fixed conversational allowlist; every
    academic statement remains deterministic renderer output.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=240)
    source: Literal["LLM"] = "LLM"
    category: Literal["CONVERSATIONAL"] = "CONVERSATIONAL"
    safety_basis: Literal["NON_ACADEMIC_ALLOWLIST"] = "NON_ACADEMIC_ALLOWLIST"
    language: ResponseLanguage


class ToolErrorContext(BaseModel):
    """Sanitized tool failure data used only by the response renderer.

    The context carries an existing structured error code, not an exception
    message or raw model arguments.  Unknown codes intentionally render to a
    conservative generic clarification.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tool_name: str = Field(min_length=1)
    code: str = Field(min_length=1)
    course_code: str | None = Field(default=None, min_length=1)


@dataclass(frozen=True, slots=True)
class RenderedAdvisorResponse:
    """Pure renderer output before it is placed in ``AdvisorResponse``."""

    text: str
    verdicts: tuple[RenderedVerdict, ...]
    language: ResponseLanguage
    supplementary_explanation: AcceptedSupplementaryExplanation | None = None


_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_COURSE_CODE_RE = re.compile(r"\b[A-Z]{2,6}\s?\d{3}\b", re.IGNORECASE)
_EGYPTIAN_MARKERS = (
    "عايز",
    "عاوز",
    "ممكن",
    "أقدر",
    "اقدر",
    "ينفع",
    "محتاج",
    "ازاي",
    "إزاي",
    "اخد",
    "آخد",
    "سجل",
)

_SAFE_ENGLISH_PHRASES = frozenset(
    {
        "hello",
        "hi",
        "hello i can help with advising",
        "hi i can help with advising",
        "i can help with advising",
        "i can help with general questions",
        "i can help with the next step",
        "i can help you review the result",
        "let me know if you want more detail",
        "let me know if you want more details",
        "tell me if you want more detail",
        "tell me if you want more details",
        "would you like to check another course",
        "please provide the course code so i can check it",
        "please clarify which course you mean",
        "hope this helps",
        "how can i help",
    }
)
_SAFE_ARABIC_PHRASES = frozenset(
    {
        "إذا أردت مزيدا من التفاصيل فأخبرني",
        "يمكنني مساعدتك في الخطوة التالية",
        "هل تريد فحص مقرر آخر",
        "يرجى توضيح المقرر المقصود",
        "أتمنى أن يساعدك ذلك",
    }
)
_SAFE_EGYPTIAN_PHRASES = frozenset(
    {
        "لو عايز تفاصيل اكتر قول لي",
        "لو عايز تفاصيل أكتر قول لي",
        "لو حابب تفاصيل اكتر قول لي",
        "لو حابب تفاصيل أكتر قول لي",
        "أقدر أساعدك في الخطوة الجاية",
        "اقدر اساعدك في الخطوة الجاية",
        "تحب نراجع مقرر تاني",
        "وضح المقرر اللي تقصده",
        "اهلا اقدر اساعدك في الاسئلة العامة",
    }
)
_ACADEMIC_QUESTION_MARKERS = (
    "course",
    "eligible",
    "eligibility",
    "prerequisite",
    "corequisite",
    "degree",
    "audit",
    "credit",
    "register",
    "registration",
    "requirement",
    "policy",
    "regulation",
    "official",
    "document",
    "approval",
    "review",
    "semester",
    "program",
    "major",
    "مقرر",
    "مادة",
    "أهل",
    "متطلب",
    "درجة",
    "تدقيق",
    "ساعة",
    "ساعات",
    "تسجيل",
    "لائحة",
    "سياسة",
    "وثيقة",
    "موافقة",
    "مراجعة",
    "برنامج",
    "تخصص",
)


def detect_response_language(question: str) -> ResponseLanguage:
    """Select response language from the original question only.

    No model-generated text is inspected.  Arabic plus Latin letters is
    considered mixed and receives bilingual templates; Arabic-only questions
    use Egyptian Arabic when a small set of common Egyptian markers occurs,
    otherwise Modern Standard Arabic.
    """

    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string")
    language_signal = _COURSE_CODE_RE.sub(" ", question)
    has_arabic = bool(_ARABIC_RE.search(language_signal))
    has_latin = bool(_LATIN_RE.search(language_signal))
    if has_arabic and has_latin:
        return ResponseLanguage.MIXED
    if not has_arabic:
        return ResponseLanguage.ENGLISH
    if any(marker in question for marker in _EGYPTIAN_MARKERS):
        return ResponseLanguage.EGYPTIAN_ARABIC
    return ResponseLanguage.ARABIC


def render_verdicts(
    facts: AdvisorAcademicFacts,
    *,
    question: str,
) -> tuple[RenderedVerdict, ...]:
    """Render only validated successful facts into attributed verdicts."""

    if not isinstance(facts, AdvisorAcademicFacts):
        raise TypeError("facts must be AdvisorAcademicFacts")
    language = detect_response_language(question)
    rendered: list[RenderedVerdict] = []
    rendered.extend(_render_eligibility(fact, language) for fact in facts.eligibility)
    rendered.extend(
        _render_course_information(fact, language) for fact in facts.course_information
    )
    rendered.extend(_render_degree_audit(fact, language) for fact in facts.degree_audit)
    rendered.extend(
        _render_document_facts(fact, language) for fact in facts.official_documents
    )
    return tuple(rendered)


def render_advisor_response(
    facts: AdvisorAcademicFacts,
    *,
    question: str,
    failed_tool_names: tuple[str, ...] = (),
    tool_errors: tuple[ToolErrorContext, ...] = (),
    notice: str | None = None,
    generated_text: str | None = None,
) -> RenderedAdvisorResponse:
    """Build the complete deterministic response for one advisor turn.

    Failed tools and provider notices are contextualized separately from
    verdicts. They never become academic facts and never turn unavailable
    information into a negative result. ``generated_text`` is considered
    only for the narrow non-academic supplementary allowlist.
    """

    if not isinstance(facts, AdvisorAcademicFacts):
        raise TypeError("facts must be AdvisorAcademicFacts")
    if not all(isinstance(error, ToolErrorContext) for error in tool_errors):
        raise TypeError("tool_errors must contain ToolErrorContext values")
    language = detect_response_language(question)
    verdicts = render_verdicts(facts, question=question)
    supplementary_explanation = accept_safe_supplementary_explanation(
        generated_text,
        question=question,
    )
    text = _render_text(
        verdicts,
        language=language,
        failed_tool_names=failed_tool_names,
        tool_errors=tool_errors,
        notice=notice,
        question=question,
        supplementary_explanation=supplementary_explanation,
    )
    return RenderedAdvisorResponse(
        text=text,
        verdicts=verdicts,
        language=language,
        supplementary_explanation=supplementary_explanation,
    )


def render_student_response(
    facts: AdvisorAcademicFacts,
    *,
    question: str,
    failed_tool_names: tuple[str, ...] = (),
    tool_errors: tuple[ToolErrorContext, ...] = (),
    notice: str | None = None,
    generated_text: str | None = None,
) -> str:
    """Convenience wrapper returning only deterministic student-facing text."""

    return render_advisor_response(
        facts,
        question=question,
        failed_tool_names=failed_tool_names,
        tool_errors=tool_errors,
        notice=notice,
        generated_text=generated_text,
    ).text


def accept_safe_supplementary_explanation(
    generated_text: str | None,
    *,
    question: str,
) -> AcceptedSupplementaryExplanation | None:
    """Accept only bounded non-academic conversational model content.

    The function is intentionally conservative.  It does not determine
    whether arbitrary prose is true; it extracts at most three complete
    phrases that exactly match the language-specific conversational
    allowlist.  Academic, unsupported, or uncertain prose is discarded.
    Mixed questions require both English and Arabic safe phrases.
    """

    if not isinstance(generated_text, str) or not generated_text.strip():
        return None
    if len(generated_text) > 2_000:
        return None
    language = detect_response_language(question)
    accepted: list[str] = []
    accepted_kinds: set[str] = set()
    for raw_segment in _supplementary_segments(generated_text):
        segment = _clean_supplementary_segment(raw_segment)
        if not segment:
            continue
        kind = _safe_phrase_kind(segment)
        if not _safe_phrase_allowed(kind, language):
            continue
        accepted.append(segment)
        accepted_kinds.add(kind)
        if len(accepted) == 3:
            break

    if not accepted:
        return None
    if language is ResponseLanguage.MIXED and (
        "ENGLISH" not in accepted_kinds
        or not accepted_kinds.intersection({"ARABIC", "EGYPTIAN"})
    ):
        return None
    text = " ".join(accepted).strip()
    if len(text) > 240:
        return None
    return AcceptedSupplementaryExplanation(
        text=text,
        language=language,
    )


def _render_eligibility(
    fact: AdvisorEligibilityFacts,
    language: ResponseLanguage,
) -> RenderedVerdict:
    course_code, course_name = _course_values(fact.course)
    kind = _eligibility_kind(fact)
    course_label = course_code or course_name
    citations = _planning_citations(fact.citations)
    details: list[str] = []
    uncertainty: list[str] = []

    if fact.status == "ALREADY_COMPLETED":
        details.append(
            _localized(
                language,
                "The result records this course as already completed; it does not grant a new registration permission.",
                "النتيجة تسجل أن المقرر مكتمل بالفعل؛ ولا تمنح إذن تسجيل جديد.",
                "النتيجة بتسجل إن المقرر مخلص بالفعل؛ وده مش معناه إذن تسجيل جديد.",
            )
        )
    elif fact.status == "CURRENTLY_REGISTERED":
        details.append(
            _localized(
                language,
                "The result records the course as currently registered.",
                "النتيجة تسجل أن المقرر مسجل حاليًا.",
                "النتيجة بتسجل إنك مسجل المقرر حاليًا.",
            )
        )
    elif fact.status == "BLOCKED_BY_UNVERIFIED_RULE":
        details.append(
            _localized(
                language,
                "A rule is not verified, so the result is not a final registration decision.",
                "توجد قاعدة غير متحقق منها، لذلك فالنتيجة ليست قرار تسجيل نهائيًا.",
                "في قاعدة لسه مش متحقق منها، فدي مش نتيجة تسجيل نهائية.",
            )
        )

    for item in fact.missing_requirements:
        details.append(_requirement_detail(item, language, conditional=False))
    for item in fact.conditions:
        details.append(_requirement_detail(item, language, conditional=True))
    for reason in fact.reasons:
        details.append(_reason_detail(reason, language))
    for warning in fact.warnings:
        details.append(_warning_detail(warning, language))

    if fact.rule_set_status != "COMPLETE":
        uncertainty.append(fact.rule_set_status)
        details.append(
            _localized(
                language,
                "The eligibility rule coverage is incomplete or unavailable; no missing rule is inferred.",
                "تغطية قواعد الأهلية غير مكتملة أو غير متاحة؛ ولا يتم افتراض أي قاعدة مفقودة.",
                "تغطية قواعد الأهلية ناقصة أو مش متاحة؛ ومش هنفترض قاعدة مش موجودة.",
            )
        )
    coverage_details, coverage_uncertainty = _eligibility_coverage_details(
        fact.rule_coverage, language
    )
    details.extend(coverage_details)
    uncertainty.extend(coverage_uncertainty)
    if fact.eligible is None:
        uncertainty.append("ELIGIBILITY_UNRESOLVED")
    if fact.authoritative is False:
        details.append(_non_authoritative_detail(language))
    elif fact.authoritative is True:
        details.append(_authoritative_detail(language))
    approval_status = _single_citation_state(citations, "approval_status")
    if approval_status == "SOURCE_VERIFIED":
        details.append(_source_verified_not_approved_detail(language))
    elif approval_status:
        details.append(_approval_detail(approval_status, language))
    _append_unique(details, _citation_detail(citations, language))

    if not course_code and not course_name:
        kind = RenderedVerdictKind.UNAVAILABLE
        uncertainty.append("COURSE_IDENTITY_UNAVAILABLE")
        details.append(_identity_unavailable_detail(language))

    return RenderedVerdict(
        call_id=fact.call_id,
        source_tool="check_course_eligibility",
        kind=kind,
        course_code=course_code,
        course_name=course_name,
        academic_decision=fact.decision,
        academic_status=fact.status,
        headline=_eligibility_headline(kind, course_label, language),
        details=_deduplicate(details),
        source_basis="PLANNING",
        source_label="Planning eligibility result",
        authoritative=fact.authoritative,
        approval_status=approval_status,
        verification_status=_single_citation_state(citations, "verification_status"),
        requires_human_review=fact.requires_human_review,
        coverage={"rule_set": fact.rule_set_status},
        uncertainty=_deduplicate(uncertainty),
        citations=citations,
    )


def _render_course_information(
    fact: AdvisorCourseInformationFacts,
    language: ResponseLanguage,
) -> RenderedVerdict:
    course_code, course_name = _course_values(fact.course)
    course_label = course_code or course_name
    citations = _planning_citations(fact.course_provenance)
    citations.extend(_nested_citations(fact.prerequisites.get("provenance")))
    for rule in _mapping_list(fact.prerequisites.get("rules")):
        citations.extend(_nested_citations(rule.get("provenance")))
    citations = _deduplicate_citations(citations)
    details: list[str] = []
    uncertainty: list[str] = []

    if course_name and course_code:
        details.append(
            _localized(
                language,
                f"Course: {course_code} — {course_name}.",
                f"المقرر: {course_code} — {course_name}.",
                f"المقرر: {course_code} — {course_name}.",
            )
        )
    elif course_code:
        details.append(f"Course: {course_code}.")
    elif course_name:
        details.append(f"Course name returned by Planning: {course_name}.")
    else:
        uncertainty.append("COURSE_IDENTITY_UNAVAILABLE")
        details.append(_identity_unavailable_detail(language))

    credit_hours = fact.course.get("credit_hours")
    if isinstance(credit_hours, (int, float)) and not isinstance(credit_hours, bool):
        details.append(
            _localized(
                language,
                f"Credit hours: {credit_hours}.",
                f"عدد الساعات: {credit_hours}.",
                f"عدد الساعات: {credit_hours}.",
            )
        )

    prerequisite_status = _coverage_value(fact.coverage, "prerequisites")
    prerequisite_details, prerequisite_uncertainty = _prerequisite_details(
        fact.prerequisites,
        prerequisite_status,
        language,
    )
    details.extend(prerequisite_details)
    uncertainty.extend(prerequisite_uncertainty)

    corequisite_status = _coverage_value(fact.coverage, "corequisites")
    corequisite_details, corequisite_uncertainty = _corequisite_details(
        fact.corequisites,
        corequisite_status,
        language,
    )
    details.extend(corequisite_details)
    uncertainty.extend(corequisite_uncertainty)

    approval_status = _string_value(fact.course.get("approval_status"))
    verification_status = _string_value(fact.course.get("verification_status"))
    if approval_status == "SOURCE_VERIFIED":
        details.append(_source_verified_not_approved_detail(language))
    elif approval_status:
        details.append(_approval_detail(approval_status, language))
    if fact.authoritative is False:
        details.append(_non_authoritative_detail(language))
    elif fact.authoritative is True:
        details.append(_authoritative_detail(language))
    _append_unique(details, _citation_detail(citations, language))

    kind = (
        RenderedVerdictKind.COURSE_INFORMATION
        if course_code or course_name
        else RenderedVerdictKind.UNAVAILABLE
    )
    return RenderedVerdict(
        call_id=fact.call_id,
        source_tool="get_course_information",
        kind=kind,
        course_code=course_code,
        course_name=course_name,
        academic_status=None,
        headline=_course_information_headline(kind, course_label, language),
        details=_deduplicate(details),
        source_basis="PLANNING",
        source_label=(
            _string_value(fact.data_source.get("source_mode"))
            or "Planning course-information result"
        ),
        authoritative=fact.authoritative,
        approval_status=approval_status,
        verification_status=verification_status,
        requires_human_review=None,
        coverage=dict(fact.coverage),
        uncertainty=_deduplicate(uncertainty),
        citations=citations,
    )


def _render_degree_audit(
    fact: AdvisorDegreeAuditFacts,
    language: ResponseLanguage,
) -> RenderedVerdict:
    status = fact.status
    kind = {
        "ACADEMIC_REQUIREMENTS_SATISFIED": RenderedVerdictKind.REQUIREMENTS_SATISFIED,
        "ACADEMIC_REQUIREMENTS_NOT_SATISFIED": RenderedVerdictKind.REQUIREMENTS_NOT_SATISFIED,
        "HUMAN_REVIEW_REQUIRED": RenderedVerdictKind.REQUIRES_HUMAN_REVIEW,
        "UNSUPPORTED": RenderedVerdictKind.UNSUPPORTED,
        "INDETERMINATE": RenderedVerdictKind.INDETERMINATE,
    }.get(status, RenderedVerdictKind.INDETERMINATE)
    details: list[str] = []
    uncertainty: list[str] = []
    credits = fact.credits
    credit_parts = []
    for key, label in (
        ("completed", "completed"),
        ("required", "required"),
        ("remaining", "remaining"),
    ):
        value = credits.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            credit_parts.append(f"{label} {value}")
    if credit_parts:
        details.append(
            _localized(
                language,
                "Modeled credits: " + ", ".join(credit_parts) + ".",
                "الساعات المحسوبة: " + "، ".join(credit_parts) + ".",
                "الساعات المحسوبة: " + "، ".join(credit_parts) + ".",
            )
        )

    requirements = fact.requirements
    details.append(
        _localized(
            language,
            f"Modeled requirements satisfied: {requirements.satisfied_count} of {requirements.total_count}.",
            f"المتطلبات المحسوبة المستوفاة: {requirements.satisfied_count} من {requirements.total_count}.",
            f"المتطلبات المحسوبة المستوفاة: {requirements.satisfied_count} من {requirements.total_count}.",
        )
    )
    for course_code in fact.mandatory_missing_courses:
        details.append(_missing_course_detail(course_code, language))
    for detail in requirements.details:
        wording = _humanize(detail.outcome)
        subject = detail.course_code or detail.id
        review = (
            _localized(
                language,
                "; human review is required",
                "; تتطلب مراجعة بشرية",
                "; محتاجة مراجعة بشرية",
            )
            if detail.requires_human_review
            else ""
        )
        details.append(
            _localized(
                language,
                f"Requirement {subject}: {wording}{review}.",
                f"المتطلب {subject}: {wording}{review}.",
                f"المتطلب {subject}: {wording}{review}.",
            )
        )
    for warning in fact.warnings:
        details.append(_warning_detail(warning, language))
    if fact.requirement_set_status != "COMPLETE":
        uncertainty.append(fact.requirement_set_status)
        details.append(
            _localized(
                language,
                "The requirement-set coverage is incomplete or unavailable; this is not a final graduation determination.",
                "تغطية مجموعة المتطلبات غير مكتملة أو غير متاحة؛ وهذه ليست نتيجة تخرج نهائية.",
                "بيانات مجموعة المتطلبات ناقصة أو مش متاحة؛ ودي مش نتيجة تخرج نهائية.",
            )
        )
    if fact.requires_human_review:
        uncertainty.append("HUMAN_REVIEW_REQUIRED")
    if fact.authoritative is False:
        details.append(_non_authoritative_detail(language))
    elif fact.authoritative is True:
        details.append(_authoritative_detail(language))
    citations = _planning_citations(fact.citations)
    approval_status = _single_citation_state(citations, "approval_status")
    if approval_status == "SOURCE_VERIFIED":
        details.append(_source_verified_not_approved_detail(language))
    elif approval_status:
        details.append(_approval_detail(approval_status, language))
    _append_unique(details, _citation_detail(citations, language))
    return RenderedVerdict(
        call_id=fact.call_id,
        source_tool="degree_audit",
        kind=kind,
        requirement_ids=[detail.id for detail in requirements.details],
        academic_status=status,
        headline=_degree_headline(kind, language),
        details=_deduplicate(details),
        source_basis="PLANNING",
        source_label="Planning degree-audit result",
        authoritative=fact.authoritative,
        approval_status=approval_status,
        verification_status=_single_citation_state(citations, "verification_status"),
        requires_human_review=fact.requires_human_review,
        coverage={
            "requirement_set": fact.requirement_set_status,
            "satisfied": f"{requirements.satisfied_count}/{requirements.total_count}",
        },
        uncertainty=_deduplicate(uncertainty),
        citations=citations,
    )


def _render_document_facts(
    fact: AdvisorOfficialDocumentFacts,
    language: ResponseLanguage,
) -> RenderedVerdict:
    citations = [
        RenderedCitation(
            source_id=evidence.source_id,
            page=_page_value(evidence.page_start, evidence.page_end),
            chunk_id=evidence.chunk_id,
        )
        for evidence in fact.results
    ]
    citations = _deduplicate_citations(citations)
    details: list[str] = []
    uncertainty: list[str] = []
    if fact.evidence_available:
        details.append(
            _localized(
                language,
                "Documentary evidence was returned. It is evidence only, not a computed Planning eligibility decision.",
                "تم العثور على أدلة من الوثائق. هذه الأدلة ليست قرار أهلية محسوبًا من محرك التخطيط.",
                "اترجعت أدلة من الوثائق. دي أدلة بس، ومش قرار أهلية محسوب من محرك التخطيط.",
            )
        )
        for evidence in fact.results:
            source = evidence.source_id
            page = _page_value(evidence.page_start, evidence.page_end)
            location = f" ({source}"
            if page is not None:
                location += f", page {page}"
            location += ")"
            details.append(
                _localized(
                    language,
                    f"Document evidence{location}: {evidence.text}",
                    f"دليل من الوثيقة{location}: {evidence.text}",
                    f"دليل من الوثيقة{location}: {evidence.text}",
                )
            )
    else:
        uncertainty.append(fact.coverage_status)
        details.append(
            _localized(
                language,
                "No official-document evidence was returned; this does not prove that a policy or requirement is absent.",
                "لم تُرجع الوثائق الرسمية دليلًا؛ وهذا لا يثبت غياب سياسة أو متطلب.",
                "مفيش دليل اتُرجع من الوثائق الرسمية؛ وده مش معناه إن السياسة أو المتطلب مش موجود.",
            )
        )
    if fact.invalid_evidence_count:
        uncertainty.append("INVALID_EVIDENCE_PRESENT")
        details.append(
            _localized(
                language,
                "Some returned document entries were invalid and were not presented as evidence.",
                "بعض عناصر الوثائق المُرجعة غير صالحة ولم تُعرض كأدلة.",
                "في عناصر من الوثائق كانت غير صالحة وماتعرضتش كأدلة.",
            )
        )
    return RenderedVerdict(
        call_id=fact.call_id,
        source_tool="search_official_documents",
        kind=RenderedVerdictKind.DOCUMENTARY_EVIDENCE,
        academic_status=fact.coverage_status,
        headline=_localized(
            language,
            "Official-document evidence",
            "أدلة من الوثائق الرسمية",
            "أدلة من الوثائق الرسمية",
        ),
        details=details,
        source_basis="RAG",
        source_label="Official-document evidence",
        coverage={"documents": fact.coverage_status},
        uncertainty=uncertainty,
        citations=citations,
    )


def _supplementary_segments(text: str) -> list[str]:
    """Split candidate prose without attempting semantic claim parsing."""

    text = re.sub(r"[|/]+", "\n", text)
    return re.split(r"(?<=[.!?؟])\s+|\r?\n+", text)


def _clean_supplementary_segment(segment: str) -> str:
    segment = segment.strip()
    segment = re.sub(r"^[\s\-*>•\"'“”‘’]+", "", segment)
    segment = re.sub(
        r"^(?:additional guidance|guidance)\s*:\s*",
        "",
        segment,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", segment).strip()


def _normalized_safe_phrase(segment: str) -> str:
    value = unicodedata.normalize("NFKC", segment).casefold()
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    value = re.sub(r"[\s.,;:!?؟،؛]+", " ", value)
    return value.strip()


def _safe_phrase_kind(segment: str) -> str | None:
    normalized = _normalized_safe_phrase(segment)
    if normalized in _SAFE_ENGLISH_PHRASES:
        return "ENGLISH"
    if normalized in _SAFE_ARABIC_PHRASES:
        return "ARABIC"
    if normalized in _SAFE_EGYPTIAN_PHRASES:
        return "EGYPTIAN"
    return None


def _safe_phrase_allowed(kind: str | None, language: ResponseLanguage) -> bool:
    if kind is None:
        return False
    if language is ResponseLanguage.ENGLISH:
        return kind == "ENGLISH"
    if language is ResponseLanguage.ARABIC:
        return kind == "ARABIC"
    if language is ResponseLanguage.EGYPTIAN_ARABIC:
        return kind == "EGYPTIAN"
    return kind in {"ENGLISH", "ARABIC", "EGYPTIAN"}


def _question_seeks_academic_information(question: str) -> bool:
    if _COURSE_CODE_RE.search(question):
        return True
    normalized = unicodedata.normalize("NFKC", question).casefold()
    return any(marker.casefold() in normalized for marker in _ACADEMIC_QUESTION_MARKERS)


def _render_text(
    verdicts: tuple[RenderedVerdict, ...],
    *,
    language: ResponseLanguage,
    failed_tool_names: tuple[str, ...],
    tool_errors: tuple[ToolErrorContext, ...],
    notice: str | None,
    question: str,
    supplementary_explanation: AcceptedSupplementaryExplanation | None,
) -> str:
    lines: list[str] = []
    if verdicts:
        lines.append(
            _localized(
                language,
                "Trusted academic results:",
                "النتائج الأكاديمية الموثوقة:",
                "النتائج الأكاديمية الموثوقة:",
            )
        )
        for verdict in verdicts:
            lines.append(f"- {verdict.headline}")
            lines.extend(f"  {detail}" for detail in verdict.details)
    elif (
        supplementary_explanation
        and not _question_seeks_academic_information(question)
        and not failed_tool_names
        and not notice
    ):
        lines.append(supplementary_explanation.text)
    elif not tool_errors:
        lines.append(
            _localized(
                language,
                "I could not obtain a trusted academic result for this request. Please clarify the course or request, or try again.",
                "تعذر الحصول على نتيجة أكاديمية موثوقة لهذا الطلب. يرجى توضيح المقرر أو الطلب، أو المحاولة مرة أخرى.",
                "مش قادرين نجيب نتيجة أكاديمية موثوقة للطلب ده. وضّح المقرر أو الطلب، أو جرّب تاني.",
            )
        )
    if tool_errors:
        lines.extend(
            _render_tool_error(error, language)
            for error in _deduplicate_tool_errors(tool_errors)
        )
    if failed_tool_names and not tool_errors:
        names = ", ".join(_tool_label(name, language) for name in failed_tool_names)
        lines.append(
            _localized(
                language,
                f"The following tool result was unavailable: {names}. Its absence is not treated as a negative academic answer.",
                f"نتيجة الأداة التالية غير متاحة: {names}. عدم توفرها لا يُعامل كإجابة أكاديمية بالنفي.",
                f"نتيجة الأداة دي مش متاحة: {names}. عدم توفرها مش معناه إجابة أكاديمية بالنفي.",
            )
        )
    if notice:
        lines.append(_localize_notice(notice, language))
    if supplementary_explanation and (
        verdicts
        or failed_tool_names
        or tool_errors
        or notice
        or _question_seeks_academic_information(question)
    ):
        lines.append(
            _localized(
                language,
                f"Additional guidance: {supplementary_explanation.text}",
                f"إرشاد إضافي: {supplementary_explanation.text}",
                f"إرشاد إضافي: {supplementary_explanation.text}",
            )
        )
    return "\n".join(line for line in lines if line.strip())


def _eligibility_kind(fact: AdvisorEligibilityFacts) -> RenderedVerdictKind:
    decision = fact.decision.upper()
    status = fact.status.upper()
    if decision == "ELIGIBLE" and fact.eligible is True:
        return RenderedVerdictKind.ELIGIBLE
    if decision == "INELIGIBLE" and fact.eligible is False:
        return RenderedVerdictKind.INELIGIBLE
    if decision == "CONDITIONAL" and fact.eligible is None:
        return RenderedVerdictKind.CONDITIONAL
    if decision in {"HUMAN_REVIEW_REQUIRED", "REQUIRES_ADVISOR_REVIEW"}:
        return RenderedVerdictKind.REQUIRES_HUMAN_REVIEW
    if status in {"BLOCKED_BY_UNVERIFIED_RULE", "HUMAN_REVIEW_REQUIRED"}:
        return RenderedVerdictKind.REQUIRES_HUMAN_REVIEW
    if decision == "UNSUPPORTED" or status == "UNSUPPORTED":
        return RenderedVerdictKind.UNSUPPORTED
    return RenderedVerdictKind.INDETERMINATE


def _eligibility_headline(
    kind: RenderedVerdictKind,
    course_label: str | None,
    language: ResponseLanguage,
) -> str:
    label = course_label or _localized(
        language, "the requested course", "المقرر المطلوب", "المقرر المطلوب"
    )
    values = {
        RenderedVerdictKind.ELIGIBLE: (
            f"Planning says you are eligible to register for {label}.",
            f"وفقًا لنتيجة التخطيط، أنت مؤهل لتسجيل {label}.",
            f"نتيجة التخطيط بتقول إنك تقدر تسجل {label}.",
        ),
        RenderedVerdictKind.INELIGIBLE: (
            f"Planning says you are not eligible to register for {label}.",
            f"وفقًا لنتيجة التخطيط، أنت غير مؤهل لتسجيل {label}.",
            f"نتيجة التخطيط بتقول إنك مش مؤهل لتسجيل {label}.",
        ),
        RenderedVerdictKind.CONDITIONAL: (
            f"The registration result for {label} is conditional.",
            f"نتيجة التسجيل للمقرر {label} مشروطة.",
            f"نتيجة التسجيل للمقرر {label} مشروطة.",
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            f"The registration result for {label} requires human or advisor review.",
            f"نتيجة التسجيل للمقرر {label} تتطلب مراجعة بشرية أو مراجعة من المرشد.",
            f"نتيجة التسجيل للمقرر {label} محتاجة مراجعة بشرية أو من المرشد.",
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            f"Planning cannot safely determine registration eligibility for {label}.",
            f"لا يستطيع محرك التخطيط تحديد أهلية تسجيل {label} بأمان.",
            f"محرك التخطيط مش قادر يحدد أهلية تسجيل {label} بأمان.",
        ),
        RenderedVerdictKind.INDETERMINATE: (
            f"Planning could not determine registration eligibility for {label}.",
            f"تعذر على محرك التخطيط تحديد أهلية تسجيل {label}.",
            f"محرك التخطيط ماقدرش يحدد أهلية تسجيل {label}.",
        ),
        RenderedVerdictKind.UNAVAILABLE: (
            "The trusted result did not identify a course, so no eligibility decision is shown.",
            "النتيجة الموثوقة لم تحدد مقررًا، لذلك لا يتم عرض قرار أهلية.",
            "النتيجة الموثوقة ماحددتش مقرر، فمش هنعرض قرار أهلية.",
        ),
    }
    return _localized(
        language, *values.get(kind, values[RenderedVerdictKind.INDETERMINATE])
    )


def _course_information_headline(
    kind: RenderedVerdictKind,
    course_label: str | None,
    language: ResponseLanguage,
) -> str:
    if kind is RenderedVerdictKind.UNAVAILABLE:
        return _identity_unavailable_detail(language)
    label = course_label or _localized(
        language, "the requested course", "المقرر المطلوب", "المقرر المطلوب"
    )
    return _localized(
        language,
        f"Structured course information for {label}.",
        f"معلومات المقرر المنظمة عن {label}.",
        f"معلومات المقرر المنظمة عن {label}.",
    )


def _degree_headline(kind: RenderedVerdictKind, language: ResponseLanguage) -> str:
    values = {
        RenderedVerdictKind.REQUIREMENTS_SATISFIED: (
            "The modeled degree-audit requirements are satisfied.",
            "متطلبات تدقيق الدرجة المحسوبة مستوفاة.",
            "متطلبات تدقيق الدرجة المحسوبة مستوفاة.",
        ),
        RenderedVerdictKind.REQUIREMENTS_NOT_SATISFIED: (
            "The modeled degree-audit requirements are not satisfied.",
            "متطلبات تدقيق الدرجة المحسوبة غير مستوفاة.",
            "متطلبات تدقيق الدرجة المحسوبة مش مستوفاة.",
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            "The degree-audit result requires human review.",
            "نتيجة تدقيق الدرجة تتطلب مراجعة بشرية.",
            "نتيجة تدقيق الدرجة محتاجة مراجعة بشرية.",
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            "Planning cannot safely complete this degree audit.",
            "لا يستطيع محرك التخطيط إكمال تدقيق الدرجة بأمان.",
            "محرك التخطيط مش قادر يكمل تدقيق الدرجة بأمان.",
        ),
        RenderedVerdictKind.INDETERMINATE: (
            "The degree-audit result is indeterminate.",
            "نتيجة تدقيق الدرجة غير محددة.",
            "نتيجة تدقيق الدرجة مش محددة.",
        ),
    }
    return _localized(
        language, *values.get(kind, values[RenderedVerdictKind.INDETERMINATE])
    )


def _prerequisite_details(
    payload: dict[str, Any],
    status: str,
    language: ResponseLanguage,
) -> tuple[list[str], list[str]]:
    details: list[str] = []
    uncertainty: list[str] = []
    expressions: list[Any] = []
    expression = payload.get("expression")
    if expression is not None:
        expressions.append(expression)
    for rule in _mapping_list(payload.get("rules")):
        if (
            rule.get("expression") is not None
            and rule.get("expression") not in expressions
        ):
            expressions.append(rule["expression"])
    if status == "COMPLETE_NO_RULES" and not expressions:
        details.append(
            _localized(
                language,
                "Prerequisites: none. A recorded academic source review confirms that no prerequisite rule exists.",
                "المتطلبات السابقة: لا يوجد. مراجعة أكاديمية مسجلة للمصدر تؤكد عدم وجود قاعدة متطلبات سابقة.",
                "المتطلبات السابقة: مفيش. مراجعة أكاديمية مسجلة للمصدر بتأكد إنه مفيش قاعدة متطلبات سابقة.",
            )
        )
    elif status == "COMPLETE" and expressions:
        for expression in expressions:
            details.append(
                _localized(
                    language,
                    f"Prerequisite expression: {_render_expression(expression)}.",
                    f"تعبير المتطلبات السابقة: {_render_expression(expression)}.",
                    f"تعبير المتطلبات السابقة: {_render_expression(expression)}.",
                )
            )
    elif status == "COMPLETE":
        uncertainty.append("PREREQUISITE_EXPRESSION_UNAVAILABLE")
        details.append(
            _localized(
                language,
                "Prerequisite coverage is marked complete, but no expression was returned; no absence is inferred.",
                "تغطية المتطلبات السابقة معلّمة كمكتملة، لكن لم يُرجع تعبير؛ ولا يتم افتراض غيابها.",
                "تغطية المتطلبات السابقة مكتوب إنها كاملة، لكن مفيش تعبير راجع؛ ومش هنفترض إنها مش موجودة.",
            )
        )
    else:
        uncertainty.append(status or "PREREQUISITES_UNKNOWN")
        details.append(
            _localized(
                language,
                f"Prerequisite information is {_humanize(status or 'UNKNOWN').lower()}; absence is not established.",
                f"معلومات المتطلبات السابقة {_humanize(status or 'UNKNOWN').lower()}؛ ولا يثبت ذلك غيابها.",
                f"معلومات المتطلبات السابقة {_humanize(status or 'UNKNOWN').lower()}؛ وده مش معناه إنها مش موجودة.",
            )
        )
    return details, uncertainty


def _eligibility_coverage_details(
    coverage: dict[str, str],
    language: ResponseLanguage,
) -> tuple[list[str], list[str]]:
    """Explain rule-coverage gaps behind an eligibility result without inferring absence."""

    details: list[str] = []
    uncertainty: list[str] = []
    for kind, label_en, label_ar in (
        ("prerequisites", "Prerequisite", "المتطلبات السابقة"),
        ("corequisites", "Corequisite", "المتطلبات المتزامنة"),
    ):
        status = coverage.get(kind)
        if status == "COMPLETE_NO_RULES":
            details.append(
                _localized(
                    language,
                    f"{label_en} rules: none, confirmed by a recorded academic source review.",
                    f"{label_ar}: لا يوجد، بحسب مراجعة أكاديمية مسجلة للمصدر.",
                    f"{label_ar}: مفيش، بحسب مراجعة أكاديمية مسجلة للمصدر.",
                )
            )
        elif status in {"UNKNOWN", "INCOMPLETE", "UNSUPPORTED"}:
            uncertainty.append(f"{kind.upper()}_COVERAGE_{status}")
            details.append(
                _localized(
                    language,
                    f"{label_en} rule coverage for this course is {status.lower()}; the absence of a {label_en.lower()} rule is not established.",
                    f"تغطية قواعد {label_ar} لهذا المقرر {status.lower()}؛ ولا يثبت ذلك عدم وجود قاعدة.",
                    f"تغطية قواعد {label_ar} للمقرر ده {status.lower()}؛ وده مش معناه إنه مفيش قاعدة.",
                )
            )
    return details, uncertainty


def _corequisite_details(
    payload: dict[str, Any],
    status: str,
    language: ResponseLanguage,
) -> tuple[list[str], list[str]]:
    rules = _mapping_list(payload.get("rules"))
    if status == "COMPLETE_NO_RULES" and not rules:
        return [
            _localized(
                language,
                "Corequisites: none. A recorded academic source review confirms that no corequisite rule exists.",
                "المتطلبات المتزامنة: لا يوجد. مراجعة أكاديمية مسجلة للمصدر تؤكد عدم وجود قاعدة متطلبات متزامنة.",
                "المتطلبات المتزامنة: مفيش. مراجعة أكاديمية مسجلة للمصدر بتأكد إنه مفيش قاعدة متطلبات متزامنة.",
            )
        ], []
    if status == "AVAILABLE" and rules:
        return [
            _localized(
                language,
                "Corequisite information is available in the structured result.",
                "معلومات المتطلبات المتزامنة متاحة في النتيجة المنظمة.",
                "معلومات المتطلبات المتزامنة متاحة في النتيجة المنظمة.",
            )
        ], []
    return [
        _localized(
            language,
            f"Corequisite information is {_humanize(status or 'UNKNOWN').lower()}; absence is not established.",
            f"معلومات المتطلبات المتزامنة {_humanize(status or 'UNKNOWN').lower()}؛ ولا يثبت ذلك غيابها.",
            f"معلومات المتطلبات المتزامنة {_humanize(status or 'UNKNOWN').lower()}؛ وده مش معناه إنها مش موجودة.",
        )
    ], [status or "COREQUISITES_UNKNOWN"]


def _render_expression(expression: Any) -> str:
    if not isinstance(expression, dict):
        return "unsupported expression data"
    expression_type = _string_value(expression.get("type")) or "UNSUPPORTED"
    if expression_type in {"AND", "OR"}:
        children = expression.get("children")
        if not isinstance(children, list) or not children:
            return f"{expression_type} with no returned children"
        return (
            "("
            + f" {expression_type} ".join(
                _render_expression(child) for child in children
            )
            + ")"
        )
    if expression_type == "NOT":
        return f"NOT ({_render_expression(expression.get('operand'))})"
    if expression_type in {
        "COURSE_PASSED",
        "COURSE_COMPLETED",
        "COURSE_CURRENTLY_REGISTERED",
        "COURSE_CONCURRENT",
    }:
        code = _string_value(expression.get("course_code"))
        return f"{expression_type}({code or 'course identity unavailable'})"
    if expression_type in {
        "MIN_EARNED_CREDITS",
        "MAX_EARNED_CREDITS",
        "MIN_GPA",
        "MAX_GPA",
    }:
        value = expression.get("minimum", expression.get("maximum"))
        return (
            f"{expression_type}({value if value is not None else 'value unavailable'})"
        )
    return f"UNSUPPORTED({expression_type})"


def _requirement_detail(
    item: dict[str, str],
    language: ResponseLanguage,
    *,
    conditional: bool,
) -> str:
    course_code = _string_value(item.get("course_code"))
    item_type = _humanize(_string_value(item.get("type")) or "requirement").lower()
    if course_code:
        if conditional:
            return _localized(
                language,
                f"Condition reported by Planning: {item_type} involving {course_code}.",
                f"شرط أرجعه محرك التخطيط: {item_type} ويتعلق بـ {course_code}.",
                f"شرط راجعه محرك التخطيط: {item_type} ومرتبط بـ {course_code}.",
            )
        return _localized(
            language,
            f"Requirement reported by Planning: {item_type} involving {course_code}.",
            f"متطلب أرجعه محرك التخطيط: {item_type} ويتعلق بـ {course_code}.",
            f"متطلب راجعه محرك التخطيط: {item_type} ومرتبط بـ {course_code}.",
        )
    return _localized(
        language,
        f"Planning reported a {item_type}; its course identity was not returned.",
        f"محرك التخطيط أرجع {item_type}، لكن لم تُرجع هوية المقرر.",
        f"محرك التخطيط راجع {item_type}، بس هوية المقرر مش موجودة.",
    )


def _missing_course_detail(course_code: str, language: ResponseLanguage) -> str:
    return _localized(
        language,
        f"Modeled missing course requirement: {course_code}.",
        f"متطلب مقرر محسوب غير مستوفى: {course_code}.",
        f"متطلب مقرر محسوب ناقص: {course_code}.",
    )


def _reason_detail(reason: str, language: ResponseLanguage) -> str:
    return _localized(
        language,
        f"Planning reason: {_humanize(reason)}.",
        f"سبب نتيجة التخطيط: {_humanize(reason)}.",
        f"سبب نتيجة التخطيط: {_humanize(reason)}.",
    )


def _warning_detail(warning: str, language: ResponseLanguage) -> str:
    return _localized(
        language,
        f"Planning warning: {_humanize(warning)}.",
        f"تحذير من محرك التخطيط: {_humanize(warning)}.",
        f"تحذير من محرك التخطيط: {_humanize(warning)}.",
    )


def _non_authoritative_detail(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "This Planning result uses non-authoritative modeled data and is not final institutional approval.",
        "نتيجة التخطيط مبنية على بيانات محسوبة غير سلطوية وليست موافقة مؤسسية نهائية.",
        "نتيجة التخطيط مبنية على بيانات محسوبة مش نهائية ومش موافقة مؤسسية.",
    )


def _authoritative_detail(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "Planning marked this result authoritative.",
        "محرك التخطيط علّم هذه النتيجة باعتبارها سلطوية.",
        "محرك التخطيط معلّم النتيجة دي إنها سلطوية.",
    )


def _source_verified_not_approved_detail(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "The source is verified, but source verification is not the same as institutional approval.",
        "المصدر متحقق منه، لكن التحقق من المصدر لا يساوي الموافقة المؤسسية.",
        "المصدر متحقق منه، بس التحقق من المصدر مش هو نفس الموافقة المؤسسية.",
    )


def _approval_detail(status: str, language: ResponseLanguage) -> str:
    return _localized(
        language,
        f"The structured record reports approval state: {_humanize(status)}.",
        f"السجل المنظم يذكر حالة الموافقة: {_humanize(status)}.",
        f"السجل المنظم بيذكر حالة الموافقة: {_humanize(status)}.",
    )


def _citation_detail(
    citations: list[RenderedCitation],
    language: ResponseLanguage,
) -> str | None:
    if not citations:
        return None
    return _localized(
        language,
        "Structured provenance is attached to this result.",
        "بيانات مصدر النتيجة المنظمة مرفقة بهذه النتيجة.",
        "بيانات مصدر النتيجة المنظمة مرفقة بالنتيجة دي.",
    )


def _identity_unavailable_detail(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "The trusted result did not return a course identity; no course-specific conclusion is inferred.",
        "النتيجة الموثوقة لم تُرجع هوية مقرر؛ ولا يتم استنتاج نتيجة خاصة بمقرر.",
        "النتيجة الموثوقة ما رجعتش هوية مقرر؛ ومش هنستنتج نتيجة لمقرر بعينه.",
    )


def _tool_label(name: str, language: ResponseLanguage) -> str:
    labels = {
        "check_course_eligibility": _localized(
            language, "course eligibility", "أهلية المقرر", "أهلية المقرر"
        ),
        "get_course_information": _localized(
            language, "course information", "معلومات المقرر", "معلومات المقرر"
        ),
        "degree_audit": _localized(
            language, "degree audit", "تدقيق الدرجة", "تدقيق الدرجة"
        ),
        "search_official_documents": _localized(
            language,
            "official-document search",
            "البحث في الوثائق الرسمية",
            "البحث في الوثائق الرسمية",
        ),
    }
    return labels.get(
        name,
        _localized(language, "academic tool", "الأداة الأكاديمية", "الأداة الأكاديمية"),
    )


def _render_tool_error(
    error: ToolErrorContext,
    language: ResponseLanguage,
) -> str:
    """Render one typed tool error without exposing internal details."""

    label = _tool_label(error.tool_name, language)
    course = error.course_code or _localized(
        language,
        "the requested course",
        "المقرر المطلوب",
        "المقرر المطلوب",
    )
    if error.code == "COURSE_NOT_FOUND":
        return _localized(
            language,
            f"I couldn't find {course} in the trusted academic data for your program. Please check the course code or clarify the requested program/regulation.",
            f"لم أجد المقرر {course} ضمن بيانات البرنامج الأكاديمية الموثوقة. يرجى التأكد من كود المقرر أو توضيح البرنامج واللائحة.",
            f"مش لاقي المقرر {course} ضمن بيانات البرنامج المتاحة. اتأكد من كود المقرر أو وضّح البرنامج واللائحة.",
        )
    if error.code == "MALFORMED_COURSE_CODE":
        return _localized(
            language,
            "Please provide a valid course code, such as CSE221.",
            "يرجى إدخال كود مقرر صحيح، مثل CSE221.",
            "اكتب كود مقرر صحيح، زي CSE221.",
        )
    if error.code == "ACADEMIC_DATA_INCOMPLETE":
        if error.tool_name == "check_course_eligibility":
            return _localized(
                language,
                "Required academic coverage is incomplete, so no final eligibility decision is inferred. Please review the missing coverage with an advisor.",
                "البيانات الأكاديمية المطلوبة غير مكتملة، لذلك لا يتم استنتاج قرار نهائي بشأن الأهلية. يرجى مراجعة البيانات الناقصة مع المرشد.",
                "البيانات الأكاديمية المطلوبة ناقصة، فمش هنستنتج قرار أهلية نهائي. راجع البيانات الناقصة مع المرشد.",
            )
        return _localized(
            language,
            f"The course is known, but required academic coverage for {label} is incomplete; no final academic conclusion is inferred.",
            f"المقرر معروف، لكن التغطية الأكاديمية المطلوبة لـ{label} غير مكتملة؛ لذلك لا يتم استنتاج نتيجة أكاديمية نهائية.",
            f"المقرر معروف، بس التغطية الأكاديمية المطلوبة لـ{label} ناقصة؛ فمش هنستنتج نتيجة أكاديمية نهائية.",
        )
    if error.code == "INVALID_TOOL_ARGUMENTS":
        return _localized(
            language,
            "The academic request contained invalid tool arguments. Please provide the missing or valid course/document details; no academic decision was inferred.",
            "احتوى الطلب الأكاديمي على مدخلات غير صالحة للأداة. يرجى إدخال بيانات المقرر أو الوثيقة المطلوبة بشكل صحيح؛ ولم يتم استنتاج قرار أكاديمي.",
            "الطلب الأكاديمي فيه مدخلات مش صالحة للأداة. اكتب بيانات المقرر أو الوثيقة بشكل صحيح؛ وماتستنتجش قرار أكاديمي من غير نتيجة موثوقة.",
        )
    if error.code == "RAG_RETRIEVAL_FAILED" or (
        error.tool_name == "search_official_documents"
        and error.code
        in {"TOOL_DATA_UNAVAILABLE", "TOOL_EXECUTION_FAILED", "TOOL_FAILED"}
    ):
        return _localized(
            language,
            "Official-document search could not be completed; this does not show that the policy or requirement is absent.",
            "تعذر إكمال البحث في الوثائق الرسمية؛ وهذا لا يثبت غياب السياسة أو المتطلب.",
            "البحث في الوثائق الرسمية ماكملش؛ وده مش معناه إن السياسة أو المتطلب مش موجود.",
        )
    if error.code == "TRUSTED_CONTEXT_UNAVAILABLE":
        return _localized(
            language,
            "Trusted student context was unavailable, so the requested academic result could not be computed.",
            "بيانات الطالب الموثوقة غير متاحة، لذلك تعذر حساب النتيجة الأكاديمية المطلوبة.",
            "بيانات الطالب الموثوقة مش متاحة، فمش هنقدر نحسب النتيجة الأكاديمية المطلوبة.",
        )
    if error.code == "UNKNOWN_TOOL":
        return _localized(
            language,
            "The requested academic tool was unavailable; no academic decision was invented.",
            "الأداة الأكاديمية المطلوبة غير متاحة؛ ولم يتم اختراع قرار أكاديمي.",
            "الأداة الأكاديمية المطلوبة مش متاحة؛ ومخترعناش قرار أكاديمي.",
        )
    if error.code == "REPEATED_TOOL_CALL":
        return _localized(
            language,
            "This repeated academic operation was already requested; no duplicate lookup was run.",
            "تم طلب هذه العملية الأكاديمية من قبل؛ ولم يتم تنفيذ بحث مكرر.",
            "العملية الأكاديمية دي اتطلبت قبل كده؛ وماتعملش بحث مكرر.",
        )
    if error.code == "TOOL_ROUND_LIMIT_EXCEEDED":
        return _localized(
            language,
            "The tool round limit was reached; no additional academic result was inferred.",
            "تم الوصول إلى حد جولات الأدوات؛ ولم يتم استنتاج نتيجة أكاديمية إضافية.",
            "وصلنا لحد جولات الأدوات؛ وماتستنتجتش نتيجة أكاديمية زيادة.",
        )
    if error.code == "TURN_DEADLINE_EXCEEDED":
        return _localized(
            language,
            "The advisor turn deadline expired; trusted results already obtained remain the answer, and no additional academic result was inferred.",
            "انتهت المهلة الكاملة لطلب المساعدة؛ تظل النتائج الموثوقة التي تم الحصول عليها هي الإجابة، ولم يتم استنتاج نتيجة أكاديمية إضافية.",
            "المهلة الكاملة للطلب خلصت؛ النتائج الموثوقة اللي ظهرت هي الإجابة، ومفيش نتيجة أكاديمية إضافية اتفترضت.",
        )
    if error.code == "INCOMPLETE_GENERATION":
        return _localized(
            language,
            "The advisor request was incomplete, so no academic result was inferred. Please try again.",
            "كان طلب المساعد غير مكتمل، لذلك لم يتم استنتاج نتيجة أكاديمية. يرجى المحاولة مرة أخرى.",
            "طلب المساعد كان ناقص، فمفيش نتيجة أكاديمية اتفترضت. جرّب تاني.",
        )
    if error.code == "TOOL_EXECUTION_LIMIT_EXCEEDED":
        return _localized(
            language,
            "The tool execution limit was reached; no additional academic result was inferred.",
            "تم الوصول إلى حد تنفيذ الأدوات؛ ولم يتم استنتاج نتيجة أكاديمية إضافية.",
            "وصلنا لحد تنفيذ الأدوات؛ وماتستنتجتش نتيجة أكاديمية زيادة.",
        )
    if error.code == "TOOL_EXECUTION_DISABLED":
        return _localized(
            language,
            "The next tool operation could not be processed safely; no additional academic result was inferred.",
            "تعذر معالجة عملية الأداة التالية بأمان؛ ولم يتم استنتاج نتيجة أكاديمية إضافية.",
            "ماقدرناش نعالج عملية الأداة التالية بأمان؛ وماتستنتجتش نتيجة أكاديمية زيادة.",
        )
    if error.code == "TOOL_DATA_UNAVAILABLE":
        return _localized(
            language,
            f"Required academic data for {label} is unavailable; this is not treated as a negative academic result.",
            f"البيانات الأكاديمية المطلوبة لـ{label} غير متاحة؛ ولا يتم التعامل مع ذلك كنتيجة أكاديمية سلبية.",
            f"البيانات الأكاديمية المطلوبة لـ{label} مش متاحة؛ وده مش بيتعامل معاه كنتيجة أكاديمية سلبية.",
        )
    if error.code in {"TOOL_EXECUTION_FAILED", "TOOL_FAILED"}:
        return _localized(
            language,
            f"The {label} could not be completed; this is not treated as a negative academic result.",
            f"تعذر إكمال {label}؛ ولا يتم التعامل مع ذلك كنتيجة أكاديمية سلبية.",
            f"{label} ماكملتش؛ وده مش بيتعامل معاه كنتيجة أكاديمية سلبية.",
        )
    return _localized(
        language,
        f"The {label} could not be completed; no trusted academic result was inferred.",
        f"تعذر إكمال {label}؛ ولم يتم استنتاج نتيجة أكاديمية موثوقة.",
        f"{label} ماكملتش؛ ومفيش نتيجة أكاديمية موثوقة اتستنتجت.",
    )


def _deduplicate_tool_errors(
    errors: tuple[ToolErrorContext, ...],
) -> tuple[ToolErrorContext, ...]:
    values: list[ToolErrorContext] = []
    seen: set[tuple[str, str, str | None]] = set()
    for error in errors:
        key = (error.tool_name, error.code, error.course_code)
        if key not in seen:
            seen.add(key)
            values.append(error)
    return tuple(values)


def _localize_notice(notice: str, language: ResponseLanguage) -> str:
    """Keep operational fallback notices readable without trusting them as facts."""

    normalized = notice.casefold()
    if "turn deadline" in normalized or "deadline" in normalized:
        return _localized(
            language,
            "The advisor turn deadline expired; trusted results already obtained remain the answer, and no additional academic result was inferred.",
            "انتهت المهلة الكاملة لطلب المساعدة؛ تظل النتائج الموثوقة التي تم الحصول عليها هي الإجابة، ولم يتم استنتاج نتيجة أكاديمية إضافية.",
            "المهلة الكاملة للطلب خلصت؛ النتائج الموثوقة اللي ظهرت هي الإجابة، ومفيش نتيجة أكاديمية إضافية اتفترضت.",
        )
    if "context limit" in normalized or "context budget" in normalized:
        return _localized(
            language,
            "The request needs more context than the configured advisor limit allows.",
            "الطلب يحتاج إلى سياق أكبر من الحد المسموح به للمستشار.",
            "الطلب محتاج سياق أكبر من الحد المسموح به للمستشار.",
        )
    if "timed out" in normalized:
        return _localized(
            language,
            "The explanation service timed out; the trusted results above remain the answer.",
            "انتهت مهلة خدمة الشرح؛ وتظل النتائج الموثوقة أعلاه هي الإجابة.",
            "خدمة الشرح وقتها خلص؛ والنتائج الموثوقة اللي فوق هي الإجابة.",
        )
    if "unknown tool" in normalized:
        return _localized(
            language,
            "The requested academic tool was unavailable; no academic decision was invented.",
            "الأداة الأكاديمية المطلوبة غير متاحة؛ ولم يتم اختراع قرار أكاديمي.",
            "الأداة الأكاديمية المطلوبة مش متاحة؛ ومخترعناش قرار أكاديمي.",
        )
    if "invalid tool arguments" in normalized:
        return _localized(
            language,
            "The academic request contained invalid tool arguments; no academic decision was invented.",
            "احتوى الطلب الأكاديمي على مدخلات غير صالحة للأداة؛ ولم يتم اختراع قرار أكاديمي.",
            "الطلب الأكاديمي فيه مدخلات مش صالحة للأداة؛ ومخترعناش قرار أكاديمي.",
        )
    if "academic data" in normalized and "unavailable" in normalized:
        return _localized(
            language,
            "Required academic data was unavailable; unavailable information was not treated as a negative answer.",
            "بيانات أكاديمية مطلوبة غير متاحة؛ ولم تُعامل المعلومات غير المتاحة كإجابة بالنفي.",
            "بيانات أكاديمية مطلوبة مش متاحة؛ والمعلومات غير المتاحة ما اتعاملناش معاها كإجابة بالنفي.",
        )
    if "currently unavailable" in normalized or "unavailable" in normalized:
        return _localized(
            language,
            "A required service or data source was unavailable; unavailable information was not treated as a negative answer.",
            "إحدى الخدمات أو مصادر البيانات المطلوبة غير متاحة؛ ولم تُعامل المعلومات غير المتاحة كإجابة بالنفي.",
            "خدمة أو مصدر بيانات مطلوب مش متاح؛ والمعلومات غير المتاحة ما اتعاملناش معاها كإجابة بالنفي.",
        )
    if "invalid response" in normalized:
        return _localized(
            language,
            "The explanation service returned an invalid response; only trusted results are shown.",
            "أعادت خدمة الشرح استجابة غير صالحة؛ وتظهر النتائج الموثوقة فقط.",
            "خدمة الشرح رجعت استجابة غير صالحة؛ والنتائج الموثوقة بس هي اللي ظاهرة.",
        )
    if "round limit" in normalized:
        return _localized(
            language,
            "The tool round limit was reached; no additional academic result was inferred.",
            "تم الوصول إلى حد جولات الأدوات؛ ولم يتم استنتاج نتيجة أكاديمية إضافية.",
            "وصلنا لحد جولات الأدوات؛ وماتستنتجتش نتيجة أكاديمية زيادة.",
        )
    if "execution limit" in normalized:
        return _localized(
            language,
            "The tool execution limit was reached; no additional academic result was inferred.",
            "تم الوصول إلى حد تنفيذ الأدوات؛ ولم يتم استنتاج نتيجة أكاديمية إضافية.",
            "وصلنا لحد تنفيذ الأدوات؛ وماتستنتجتش نتيجة أكاديمية زيادة.",
        )
    if "could not safely" in normalized or "could not complete" in normalized:
        return _localized(
            language,
            "The requested operation could not complete safely; no academic decision was invented.",
            "تعذر إكمال العملية المطلوبة بأمان؛ ولم يتم اختراع قرار أكاديمي.",
            "العملية المطلوبة ماكملتش بأمان؛ ومخترعناش قرار أكاديمي.",
        )
    if "complete explanation" in normalized:
        return _localized(
            language,
            "The explanation ended before it was complete; only trusted results are shown.",
            "انتهى الشرح قبل اكتماله؛ تظهر النتائج الموثوقة فقط.",
            "الشرح خلص قبل ما يكتمل؛ اللي ظاهر هو النتائج الموثوقة بس.",
        )
    return _localized(
        language,
        "The requested operation could not be completed safely; no academic decision was inferred.",
        "تعذر إكمال العملية المطلوبة بأمان؛ ولم يتم استنتاج قرار أكاديمي.",
        "العملية المطلوبة ماكملتش بأمان؛ ومفيش قرار أكاديمي اتستنتج.",
    )


def _localized(
    language: ResponseLanguage,
    english: str,
    arabic: str,
    egyptian: str,
) -> str:
    if language is ResponseLanguage.ENGLISH:
        return english
    if language is ResponseLanguage.EGYPTIAN_ARABIC:
        return egyptian
    if language is ResponseLanguage.MIXED:
        return f"{english} / {arabic}"
    return arabic


def _course_values(course: dict[str, Any]) -> tuple[str | None, str | None]:
    return _string_value(course.get("code")), _string_value(course.get("name"))


def _coverage_value(coverage: dict[str, str], key: str) -> str:
    value = coverage.get(key)
    return value if isinstance(value, str) and value else "UNKNOWN"


def _mapping_list(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _nested_citations(value: object) -> list[RenderedCitation]:
    if not isinstance(value, list):
        return []
    citations: list[RenderedCitation] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        try:
            citation = AdvisorPlanningCitation.model_validate(item)
        except (TypeError, ValueError):
            continue
        citations.extend(_planning_citations([citation]))
    return citations


def _planning_citations(
    citations: list[AdvisorPlanningCitation],
) -> list[RenderedCitation]:
    return [
        RenderedCitation(
            source_id=citation.source_id,
            page=citation.page,
            rule_id=citation.rule_id,
            approval_status=citation.approval_status,
            verification_status=citation.verification_status,
        )
        for citation in citations
        if citation.source_id is not None
    ]


def _deduplicate_citations(
    citations: list[RenderedCitation],
) -> list[RenderedCitation]:
    values: list[RenderedCitation] = []
    seen: set[tuple[object, ...]] = set()
    for citation in citations:
        key = (
            citation.source_id,
            citation.page,
            citation.rule_id,
            citation.chunk_id,
            citation.approval_status,
            citation.verification_status,
        )
        if key not in seen:
            seen.add(key)
            values.append(citation)
    return values


def _single_citation_state(
    citations: list[RenderedCitation],
    field_name: str,
) -> str | None:
    values = {
        value
        for value in (getattr(citation, field_name, None) for citation in citations)
        if isinstance(value, str)
    }
    return next(iter(values)) if len(values) == 1 else None


def _page_value(start: int | None, end: int | None) -> int | str | None:
    if start is None:
        return None
    if end is None or end == start:
        return start
    return f"{start}-{end}"


def _string_value(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _humanize(value: str) -> str:
    return value.replace("_", " ").casefold().capitalize()


def _append_unique(values: list[str], value: str | None) -> None:
    if value and value not in values:
        values.append(value)


def _deduplicate(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value.strip()))


__all__ = [
    "AcceptedSupplementaryExplanation",
    "RenderedAdvisorResponse",
    "RenderedCitation",
    "RenderedVerdict",
    "RenderedVerdictKind",
    "ResponseLanguage",
    "ToolErrorContext",
    "accept_safe_supplementary_explanation",
    "detect_response_language",
    "render_advisor_response",
    "render_student_response",
    "render_verdicts",
]
