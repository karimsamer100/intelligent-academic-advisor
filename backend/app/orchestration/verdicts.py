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
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.orchestration.arabic_register import classify_arabic_register
from app.orchestration.document_evidence import (
    MAX_DOCUMENT_EXCERPTS,
    SelectedExcerpt,
    select_document_excerpts,
)
from app.orchestration.evidence_text import document_label

if TYPE_CHECKING:
    from app.orchestration.doc_summary import ValidatedSummary

from app.orchestration.facts import (
    AdvisorAcademicFacts,
    AdvisorCourseInformationFacts,
    AdvisorDegreeAuditFacts,
    AdvisorEligibilityFacts,
    AdvisorOfficialDocumentFacts,
    AdvisorPlanningCitation,
    AdvisorSemesterBasketFacts,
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
    BASKET_VALID = "BASKET_VALID"
    BASKET_INVALID = "BASKET_INVALID"
    HOUR_LIMIT = "HOUR_LIMIT"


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
        "check_semester_basket",
        # Answered by the backend itself, not by a tool the model called.
        "get_hour_limit",
    ]
    kind: RenderedVerdictKind
    course_code: str | None = Field(default=None, min_length=1)
    course_name: str | None = Field(default=None, min_length=1)
    requirement_ids: list[str] = Field(default_factory=list)
    academic_decision: str | None = Field(default=None, min_length=1)
    academic_status: str | None = Field(default=None, min_length=1)
    headline: str = Field(min_length=1)
    # Answer-first sentence shown before the headline (e.g. remaining credit hours).
    lead: str | None = None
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
    # Courses still to be passed, copied from the Planning result.
    courses_to_pass: list[str] = Field(default_factory=list)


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
# "CSE99" and "ASUx11" are attempts at a code, not English words.
_CODE_LIKE_RE = re.compile(r"\b[A-Z]{2,6}(?:\d{1,4}|x\d{2})\b", re.IGNORECASE)
_SAY = r"(?:explain|say|answer|reply|respond|write|tell|translate|speak)"
_SAY_AR = r"(?:قول|قل|اشرح|رد|اكتب|ترجم|كلم|جاوب|وضح)"
_ASKS_ENGLISH_RE = re.compile(
    rf"\b{_SAY}\b.{{0,60}}\bin english\b|{_SAY_AR}.{{0,40}}بال(?:ا|إ)نجل?يزي", re.IGNORECASE
)
_ASKS_ARABIC_RE = re.compile(
    rf"\b{_SAY}\b.{{0,60}}\bin arabic\b|{_SAY_AR}.{{0,40}}بال?عربي", re.IGNORECASE
)
# Arabic letters only (excludes Arabic punctuation such as "\u061f" and "\u060c").
_ARABIC_WORD_RE = re.compile(r"[\u0621-\u064a\u066e-\u06d3\u06fa-\u06ff]+")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+")
# Immutable technical identifiers: REQ23-001, COURSE_PASSED, MIN_EARNED_CREDITS.
_IDENTIFIER_RE = re.compile(
    r"\b[A-Z][A-Z0-9]*(?:[_-][A-Z0-9]+)+\b|\b[A-Z]{2,}(?:_[A-Z]+)+\b"
)
# A question is rendered Arabic-only when Arabic words dominate it.  English
# loanwords in an Arabic sentence must not trigger bilingual duplication.
_ARABIC_DOMINANT_SHARE = 0.7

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


# Arabic (MSA, Egyptian) labels for every Planning enum value the renderer can
# show.  English output keeps the historical ``_humanize`` wording.  Course
# codes, requirement IDs, course titles and rule expressions are identifiers
# and are never translated.
_ARABIC_LABELS: dict[str, tuple[str, str]] = {
    # ReasonCode (eligibility reasons and audit/eligibility warnings)
    "MISSING_PREREQUISITE": ("متطلب سابق غير مستوفى", "متطلب سابق ناقص"),
    "ALREADY_COMPLETED": ("المقرر مكتمل بالفعل", "المقرر متخلص بالفعل"),
    "CURRENTLY_REGISTERED": ("المقرر مسجل حاليًا", "المقرر متسجل حاليًا"),
    "WRONG_REGULATION": ("اللائحة لا تطابق المقرر", "اللائحة مش مطابقة للمقرر"),
    "WRONG_PROGRAM": ("البرنامج لا يطابق المقرر", "البرنامج مش مطابق للمقرر"),
    "UNVERIFIED_RULE": ("قاعدة غير متحقق منها", "قاعدة لسه مش متحقق منها"),
    "UNAPPROVED_RULE": (
        "قاعدة لم تُعتمد رسميًا بعد (قيد المراجعة)",
        "قاعدة لسه ما اتعتمدتش رسميًا (تحت المراجعة)",
    ),
    "CONFLICTED_RULE": ("قاعدة متعارضة", "قاعدة فيها تعارض"),
    "BLOCKED_RULE": (
        "قاعدة معلّقة لحين المراجعة الأكاديمية",
        "قاعدة معلّقة لحد ما تتراجع أكاديميًا",
    ),
    "MISSING_REQUIRED_DATA": ("بيانات مطلوبة غير متاحة", "بيانات مطلوبة مش متاحة"),
    "UNSUPPORTED_RULE": ("قاعدة غير مدعومة", "قاعدة مش مدعومة"),
    "UNSUPPORTED_CASE": ("حالة غير مدعومة", "حالة مش مدعومة"),
    "EXCEPTION_REQUIRED": ("يتطلب استثناءً", "محتاج استثناء"),
    "AMBIGUOUS_REGULATION": ("اللائحة غير محددة بوضوح", "اللائحة مش واضحة"),
    "CONDITIONAL_REQUIREMENT": ("متطلب مشروط", "متطلب مشروط"),
    "ADVISOR_REVIEW_REQUIRED": ("تتطلب مراجعة المرشد", "محتاجة مراجعة المرشد"),
    "INTENT_MISMATCH": ("نوع الطلب لا يطابق التقييم", "نوع الطلب مش مطابق للتقييم"),
    "CONCURRENT_CONTEXT_INVALID": (
        "سياق التسجيل المتزامن غير صالح",
        "سياق التسجيل المتزامن مش صالح",
    ),
    "ENTRY_REQUIREMENT_UNRESOLVED": ("متطلب القبول غير محسوم", "متطلب القبول لسه مش محسوم"),
    "DUPLICATE_COURSE": ("مقرر مكرر", "مقرر متكرر"),
    "UNKNOWN_COURSE_CREDITS": ("ساعات المقرر غير معروفة", "ساعات المقرر مش معروفة"),
    "LOAD_POLICY_UNRESOLVED": (
        "سياسة العبء الدراسي غير محسومة",
        "سياسة العبء الدراسي لسه مش محسومة",
    ),
    "LOAD_LIMIT_EXCEEDED": ("تجاوز حد العبء الدراسي", "العبء الدراسي عدّى الحد"),
    "CANDIDATE_COVERAGE_INCOMPLETE": (
        "تغطية المقررات المرشحة غير مكتملة",
        "تغطية المقررات المرشحة ناقصة",
    ),
    "CANDIDATE_COVERAGE_UNAVAILABLE": (
        "تغطية المقررات المرشحة غير متاحة",
        "تغطية المقررات المرشحة مش متاحة",
    ),
    "PLAN_TARGET_NOT_REACHED": ("لم يتم الوصول إلى هدف الخطة", "الخطة ماوصلتش للهدف"),
    "PLAN_SEARCH_LIMIT_REACHED": ("تم بلوغ حد البحث في الخطة", "وصلنا لحد البحث في الخطة"),
    "PROJECTION_ASSUMPTION": ("افتراض في التوقع", "افتراض في التوقع"),
    "PROJECTION_UNCERTAIN": ("التوقع غير مؤكد", "التوقع مش مؤكد"),
    "NO_PROGRESS": ("لا يوجد تقدم", "مفيش تقدم"),
    "HORIZON_REACHED": ("تم بلوغ نهاية مدى التخطيط", "وصلنا لنهاية مدى التخطيط"),
    "OFFERING_UNAVAILABLE": ("طرح المقرر غير متاح", "طرح المقرر مش متاح"),
    "TIMETABLE_UNAVAILABLE": ("الجدول الدراسي غير متاح", "الجدول الدراسي مش متاح"),
    "SCENARIO_EXCLUSION": ("مستبعد في هذا السيناريو", "متشال في السيناريو ده"),
    "UEL_MODULE_FAILED": ("وحدة الشريك الأكاديمي راسبة", "وحدة الشريك الأكاديمي راسب فيها"),
    "UEL_MODULE_OUTSTANDING": ("وحدة الشريك الأكاديمي متبقية", "وحدة الشريك الأكاديمي لسه فاضلة"),
    "UEL_MODULE_IN_PROGRESS": ("وحدة الشريك الأكاديمي قيد الدراسة", "وحدة الشريك الأكاديمي لسه شغالة"),
    "UEL_PROGRESS_UNKNOWN": ("تقدم الشريك الأكاديمي غير معروف", "تقدم الشريك الأكاديمي مش معروف"),
    "UEL_PROGRESS_INCOMPLETE": ("تقدم الشريك الأكاديمي غير مكتمل", "تقدم الشريك الأكاديمي ناقص"),
    "UEL_PROGRESS_UNVERIFIED": ("تقدم الشريك الأكاديمي غير متحقق منه", "تقدم الشريك الأكاديمي مش متحقق منه"),
    "UEL_MAPPING_INCOMPLETE": ("ربط وحدات الشريك الأكاديمي غير مكتمل", "ربط وحدات الشريك الأكاديمي ناقص"),
    "UEL_MAPPING_UNSAFE": ("ربط وحدات الشريك الأكاديمي غير آمن", "ربط وحدات الشريك الأكاديمي مش آمن"),
    "UEL_PROGRESSION_RISK": ("خطر على التقدم لدى الشريك الأكاديمي", "في خطر على التقدم عند الشريك الأكاديمي"),
    "UEL_REVIEW_REQUIRED": ("تتطلب مراجعة الشريك الأكاديمي", "محتاجة مراجعة الشريك الأكاديمي"),
    # Requirement outcomes (EvaluationOutcome)
    "SATISFIED": ("مستوفى", "مستوفى"),
    "UNSATISFIED": ("غير مستوفى", "مش مستوفى"),
    "INDETERMINATE": ("غير محدد", "مش محدد"),
    # Approval / verification lifecycle states
    "EXTRACTED": ("مستخرجة ولم تُراجع", "متستخرجة ولسه ماتراجعتش"),
    "SOURCE_VERIFIED": ("متحقق منها من المصدر", "متحقق منها من المصدر"),
    "ACADEMICALLY_REVIEWED": ("تمت مراجعتها أكاديميًا", "اتراجعت أكاديميًا"),
    "APPROVED": ("معتمدة", "معتمدة"),
    "BLOCKED": ("موقوفة", "متوقفة"),
    "SUPERSEDED": ("مستبدلة بنسخة أحدث", "اتبدلت بنسخة أحدث"),
    "CONFLICTED": ("متعارضة", "فيها تعارض"),
    "PENDING_ACADEMIC_REVIEW": ("بانتظار مراجعة أكاديمية", "مستنية مراجعة أكاديمية"),
    "NEEDS_VERIFICATION": ("تحتاج إلى تحقق", "محتاجة تحقق"),
    # Coverage statuses
    "COMPLETE": ("مكتملة", "كاملة"),
    "INCOMPLETE": ("غير مكتملة", "ناقصة"),
    "UNAVAILABLE": ("غير متاحة", "مش متاحة"),
    "UNKNOWN": ("غير معروفة", "مش معروفة"),
    "UNSUPPORTED": ("غير مدعومة", "مش مدعومة"),
    "NOT_RECORDED": ("غير مسجلة", "مش متسجلة"),
    "AVAILABLE": ("متاحة", "متاحة"),
    "COMPLETE_NO_RULES": ("مكتملة بلا قواعد", "كاملة ومفيش قواعد"),
    # Missing-requirement / condition item types
    "COURSE_PASSED": ("اجتياز مقرر", "النجاح في مقرر"),
    "COURSE_COMPLETED": ("إكمال مقرر", "تخليص مقرر"),
    "COURSE_CURRENTLY_REGISTERED": ("تسجيل حالي في مقرر", "تسجيل حالي في مقرر"),
    "COURSE_CONCURRENT": ("تسجيل متزامن مع مقرر", "تسجيل متزامن مع مقرر"),
    "COREQUISITE": ("متطلب متزامن", "متطلب متزامن"),
    "COURSE_MUST_BE_PASSED": ("اشتراط اجتياز مقرر", "لازم النجاح في مقرر"),
    "REQUIREMENT": ("متطلب", "متطلب"),
}

# English wording overrides where the humanized enum name is misleading.
_ENGLISH_LABELS: dict[str, str] = {
    "UNAPPROVED_RULE": "Rule not yet formally approved (under review)",
    "BLOCKED_RULE": "Rule on hold pending academic review",
}


def _labels(value: str) -> tuple[str, str, str]:
    """Return (English, Arabic, Egyptian) human-readable labels for an enum value.

    Unknown values keep the raw machine identifier inside an Arabic phrase so
    no new English prose is introduced and nothing is silently dropped.
    """

    key = (value or "UNKNOWN").strip().upper().replace(" ", "_")
    english = _ENGLISH_LABELS.get(key) or _humanize(value or "UNKNOWN")
    arabic = _ARABIC_LABELS.get(key)
    if arabic is None:
        return english, f"قيمة غير مصنفة ({key})", f"قيمة مش متصنفة ({key})"
    return english, arabic[0], arabic[1]


def _plain_number(value: int | float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def _is_plain_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# --------------------------------------------------------------------------
# Arabic number-noun agreement (shared by the template renderer and the atoms)
# --------------------------------------------------------------------------
def _integral(value: int | float) -> int | None:
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    return int(value)


def ar_credit_hours(value: int | float, *, egyptian: bool = False) -> str:
    """``1`` -> one form, ``2`` -> dual, ``3-10`` -> plural, otherwise singular."""

    n = _integral(value)
    if n is None:
        return f"{_plain_number(value)} ساعة معتمدة"
    if n == 1:
        return "ساعة معتمدة واحدة"
    if n == 2:
        return "ساعتين معتمدتين" if egyptian else "ساعتان معتمدتان"
    if 3 <= n <= 10:
        return f"{n} ساعات معتمدة"
    return f"{n} ساعة معتمدة"


def ar_courses(value: int, *, egyptian: bool = False) -> str:
    if value == 1:
        return "مقرر واحد"
    if value == 2:
        return "مقررين"
    if 3 <= value <= 10:
        return f"{value} مقررات"
    return f"{value} مقرر"


_REMAINING_EN_RE = re.compile(r"\b(?:left|remaining)\b|how\s+many\s+credit", re.IGNORECASE)
_REMAINING_AR_RE = re.compile(
    r"(?<![\u0621-\u064a])(?:فاضل|باقي|متبقي|متبقى)[\u0621-\u064a]*|كام\s+ساعة"
)


def asks_remaining_credits(question: str) -> bool:
    """True when the student asks how many credit hours remain."""

    if not isinstance(question, str):
        return False
    text = unicodedata.normalize("NFKC", re.sub("[\u064b-\u065f\u0670\u0640]", "", question))
    return bool(_REMAINING_EN_RE.search(text) or _REMAINING_AR_RE.search(text))


def remaining_hours_variants(
    credits: dict[str, Any],
) -> tuple[str, tuple[tuple[str, str], tuple[str, str], tuple[str, str]]] | None:
    """Answer-first remaining-hours sentences built only from modeled numbers.

    Returns ``(mode, variants)``: ``full`` when completed, required and remaining are all
    numeric, ``partial`` when only remaining is, ``unavailable`` otherwise.  Nothing is
    ever computed from other values.
    """

    completed = credits.get("completed")
    required = credits.get("required")
    remaining = credits.get("remaining")
    if not _is_plain_number(remaining):
        return "unavailable", (
            (
                "The remaining credit hours are unavailable in the modeled data.",
                "I can't tell how many credit hours are left because the modeled data lacks that number.",
            ),
            (
                "الساعات المتبقية غير متاحة في البيانات المحسوبة.",
                "لا يمكن تحديد عدد الساعات المتبقية لأن البيانات المحسوبة لا تتضمن هذا الرقم.",
            ),
            (
                "الساعات المتبقية مش متاحة في البيانات المحسوبة.",
                "مقدرش أحدد الساعات الفاضلة لأن الرقم ده مش موجود في البيانات المحسوبة.",
            ),
        )
    r = _plain_number(remaining)
    if not (_is_plain_number(completed) and _is_plain_number(required)):
        return "partial", (
            (
                f"Remaining credit hours: {r}.",
                f"{r} credit hours remain in the modeled audit.",
            ),
            (
                f"الساعات المتبقية: {r} ساعة معتمدة.",
                f"المتبقي في الحساب من سجلك: {r} ساعة معتمدة.",
            ),
            (
                f"الساعات المتبقية: {r} ساعة معتمدة.",
                f"الفاضل في الحساب من سجلك: {r} ساعة معتمدة.",
            ),
        )
    c, q = _plain_number(completed), _plain_number(required)
    return "full", (
        (
            f"You have {r} credit hours left out of {q} (completed {c}).",
            f"Of the {q} credit hours required, {c} credit hours are completed and {r} credit hours are left.",
        ),
        (
            f"متبقٍ لك {r} ساعة معتمدة من {q} (أنجزت {c}).",
            f"أنجزت {c} ساعة معتمدة، وتبقى {r} ساعة معتمدة من أصل {q} ساعة معتمدة.",
        ),
        (
            f"فاضلك {r} ساعة معتمدة من {q} (خلّصت {c}).",
            f"خلّصت {c} ساعة معتمدة، وفاضل {r} ساعة معتمدة من {q} ساعة معتمدة.",
        ),
    )


def requirement_summary_variants(
    satisfied: int, total: int, details: Iterable[Any]
) -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    """One summary sentence per register from the audit's own requirement facts.

    Counts only what the facts state: ``satisfied``/``total`` from the summary and the
    not-satisfied / needs-review / other-outcome counts from the listed details.  Raw
    requirement IDs never appear.
    """

    unsatisfied = review = 0
    others: dict[str, int] = {}
    for detail in details:
        if detail.outcome == "UNSATISFIED":
            unsatisfied += 1
        elif detail.requires_human_review:
            review += 1
        elif detail.outcome != "SATISFIED":
            others[detail.outcome] = others.get(detail.outcome, 0) + 1

    def join(parts: list[str], separator: str, last: str) -> str:
        if len(parts) <= 1:
            return "".join(parts)
        return separator.join(parts[:-1]) + last + parts[-1]

    en_parts = [f"{satisfied} of {total} satisfied"]
    ar_parts = [f"{satisfied} من {total} مستوفى"]
    eg_parts = [f"{satisfied} من {total} مستوفي"]
    if unsatisfied:
        en_parts.append(f"{unsatisfied} not satisfied")
        ar_parts.append(f"{unsatisfied} غير مستوفى")
        eg_parts.append(f"{unsatisfied} مش مستوفي")
    if review:
        en_parts.append(f"{review} {'needs' if review == 1 else 'need'} advisor review")
        ar_parts.append(
            f"{review} {'يحتاج' if review == 1 else 'تحتاج'} إلى مراجعة من المرشد"
        )
        eg_parts.append(
            f"{review} {'محتاج' if review == 1 else 'محتاجين'} مراجعة من المرشد"
        )
    for outcome, count in others.items():
        en, ar, eg = _labels(outcome)
        en_parts.append(f"{count} {en.lower()}")
        ar_parts.append(f"{count} {ar}")
        eg_parts.append(f"{count} {eg}")
    return (
        (
            f"Modeled requirements: {', '.join(en_parts)}.",
            f"Of {total} modeled requirements, " + ", ".join(
                [f"{satisfied} satisfied", *en_parts[1:]]
            ) + ".",
        ),
        (
            f"المتطلبات المحسوبة: {join(ar_parts, '، ', '، و')}.",
            f"من بين {total} من المتطلبات المحسوبة: "
            + join([f"{satisfied} مستوفى", *ar_parts[1:]], "، ", "، و")
            + ".",
        ),
        (
            f"المتطلبات المحسوبة: {join(eg_parts, '، ', '، و')}.",
            f"من {total} متطلب محسوب: "
            + join([f"{satisfied} مستوفي", *eg_parts[1:]], "، ", "، و")
            + ".",
        ),
    )


def detect_response_language(question: str) -> ResponseLanguage:
    """Select response language from the original question only.

    No model-generated text is inspected.  Course codes and technical
    identifiers are ignored.  A question whose words are predominantly Arabic
    (for example an Egyptian Arabic sentence containing the loanwords
    "prerequisites" or "GPA") is answered in Arabic only; genuinely balanced or
    English-led Arabic/Latin input is considered mixed and receives bilingual
    templates.  Arabic answers use Egyptian Arabic when a small set of common
    Egyptian markers occurs, otherwise Modern Standard Arabic.
    """

    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string")
    # "Explain it in English" picks the language; "in English and Arabic" asks for both.
    english, arabic = _ASKS_ENGLISH_RE.search(question), _ASKS_ARABIC_RE.search(question)
    if english and not arabic and not re.search(r"\barabic\b|عربي", question, re.IGNORECASE):
        return ResponseLanguage.ENGLISH
    if arabic and not english and not re.search(r"\benglish\b|نجل?يزي", question, re.IGNORECASE):
        return ResponseLanguage.EGYPTIAN_ARABIC
    language_signal = _CODE_LIKE_RE.sub(" ", _COURSE_CODE_RE.sub(" ", question))
    language_signal = _IDENTIFIER_RE.sub(" ", language_signal)
    arabic_words = len(_ARABIC_WORD_RE.findall(language_signal))
    latin_words = len(_LATIN_WORD_RE.findall(language_signal))
    if arabic_words and latin_words:
        arabic_share = arabic_words / (arabic_words + latin_words)
        if arabic_share < _ARABIC_DOMINANT_SHARE:
            return ResponseLanguage.MIXED
    elif not arabic_words:
        return ResponseLanguage.ENGLISH
    return ResponseLanguage(classify_arabic_register(question))


def render_verdicts(
    facts: AdvisorAcademicFacts,
    *,
    question: str,
    document_summary: ValidatedSummary | None = None,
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
    remaining_first = asks_remaining_credits(question)
    rendered.extend(
        _render_degree_audit(fact, language, remaining_first=remaining_first)
        for fact in facts.degree_audit
    )
    rendered.extend(
        _render_semester_basket(fact, language) for fact in facts.semester_basket
    )
    rendered.extend(
        _render_document_facts(fact, language, document_summary, question)
        for fact in facts.official_documents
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
    document_summary: ValidatedSummary | None = None,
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
    verdicts = render_verdicts(
        facts, question=question, document_summary=document_summary
    )
    supplementary_explanation = accept_safe_supplementary_explanation(
        generated_text,
        question=question,
    )
    text = _render_text(
        verdicts,
        governance_lines=build_governance_lines(
            governance_flags_from_facts(facts), language
        ),
        language=language,
        failed_tool_names=failed_tool_names,
        tool_errors=tool_errors,
        notice=notice,
        question=question,
        supplementary_explanation=supplementary_explanation,
        scope_boundary=scope_boundary_kind(question, generated_text),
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
                "You do not need to register it again. To retake it for a better grade, ask your advisor.",
                "لا تحتاج إلى تسجيله مرة أخرى. لإعادته لتحسين الدرجة، اسأل مرشدك.",
                "مش محتاج تسجله تاني. لو عايز تعيده عشان تحسّن الدرجة، اسأل مرشدك.",
            )
        )
    elif fact.status == "CURRENTLY_REGISTERED":
        details.append(
            _localized(
                language,
                "There is no need to add it to the plan for next term unless you drop or fail it.",
                "لا حاجة إلى إضافته لخطة الفصل القادم إلا إذا انسحبت منه أو رسبت فيه.",
                "مش محتاج تضيفه لخطة الترم الجاي إلا لو انسحبت منه أو سقطت فيه.",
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
        details.append(
            _requirement_detail(item, language, conditional=False, subject=course_code)
        )
    for item in fact.conditions:
        details.append(
            _requirement_detail(item, language, conditional=True, subject=course_code)
        )
    # Cautions (rule still under review) follow the actual reasons for the result.
    for reason in sorted(fact.reasons, key=_reason_is_provisional_caution):
        if reason == fact.status and reason in _SETTLED_STATUSES:
            continue  # the headline already says it, in plain words
        details.append(_reason_or_caution_detail(reason, language))
    for warning in fact.warnings:
        details.append(_warning_detail(warning, language))

    if fact.rule_set_status != "COMPLETE":
        uncertainty.append(fact.rule_set_status)
    coverage_details, coverage_uncertainty = _eligibility_coverage_details(
        fact.rule_coverage, language
    )
    details.extend(coverage_details)
    uncertainty.extend(coverage_uncertainty)
    if fact.eligible is None:
        uncertainty.append("ELIGIBILITY_UNRESOLVED")
    approval_status = _single_citation_state(citations, "approval_status")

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
        headline=(
            _course_headline(kind, fact.status, course_label, language)
        ),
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
        courses_to_pass=(
            []
            if fact.status in {"ALREADY_COMPLETED", "CURRENTLY_REGISTERED"}
            else _courses_to_pass(fact.missing_requirements, fact.conditions)
        ),
    )


def _courses_to_pass(*groups: list[dict[str, str]]) -> list[str]:
    codes = [_string_value(item.get("course_code")) for group in groups for item in group]
    return _deduplicate([code for code in codes if code])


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
        details.append(
            _localized(
                language,
                f"Course: {course_code}.",
                f"المقرر: {course_code}.",
                f"المقرر: {course_code}.",
            )
        )
    elif course_name:
        details.append(
            _localized(
                language,
                f"Course name returned by Planning: {course_name}.",
                f"اسم المقرر كما أرجعه محرك التخطيط: {course_name}.",
                f"اسم المقرر زي ما رجّعه محرك التخطيط: {course_name}.",
            )
        )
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
    *,
    remaining_first: bool = False,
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
    lead: str | None = None
    lead_mode: str | None = None
    if remaining_first:
        lead_mode, (lead_en, lead_ar, lead_eg) = remaining_hours_variants(credits)  # type: ignore[misc]
        lead = _localized(language, lead_en[0], lead_ar[0], lead_eg[0])
    credit_parts_en: list[str] = []
    credit_parts_ar: list[str] = []
    credit_parts_eg: list[str] = []
    for key, label_en, label_ar, label_eg in (
        ("completed", "completed", "المكتملة", "المكتملة"),
        ("required", "required", "المطلوبة", "المطلوبة"),
        ("remaining", "remaining", "المتبقية", "المتبقية"),
    ):
        value = credits.get(key)
        if lead_mode == "full" or (lead_mode == "partial" and key == "remaining"):
            continue  # already stated by the answer-first sentence
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            credit_parts_en.append(f"{label_en} {value}")
            credit_parts_ar.append(f"{label_ar} {value}")
            credit_parts_eg.append(f"{label_eg} {value}")
    if credit_parts_en:
        details.append(
            _localized(
                language,
                "Modeled credits: " + ", ".join(credit_parts_en) + ".",
                "الساعات المحسوبة: " + "، ".join(credit_parts_ar) + ".",
                "الساعات المحسوبة: " + "، ".join(credit_parts_eg) + ".",
            )
        )

    requirements = fact.requirements
    (sum_en, _), (sum_ar, _), (sum_eg, _) = requirement_summary_variants(
        requirements.satisfied_count, requirements.total_count, requirements.details
    )
    details.append(_localized(language, sum_en, sum_ar, sum_eg))
    for course_code in fact.mandatory_missing_courses:
        details.append(_missing_course_detail(course_code, language))
    for detail in requirements.details:
        if not detail.course_code:
            continue
        wording_en, wording_ar, wording_eg = _labels(detail.outcome)
        subject = detail.course_code
        needs_review = detail.requires_human_review
        details.append(
            _localized(
                language,
                f"Requirement {subject}: {wording_en}"
                + ("; human review is required" if needs_review else "")
                + ".",
                f"المتطلب {subject}: {wording_ar}"
                # "المتطلب" is masculine: يتطلب / محتاج (not تتطلب / محتاجة).
                + ("؛ يتطلب مراجعة بشرية" if needs_review else "")
                + ".",
                f"المتطلب {subject}: {wording_eg}"
                + ("؛ محتاج مراجعة بشرية" if needs_review else "")
                + ".",
            )
        )
    for warning in fact.warnings:
        details.append(_warning_detail(warning, language))
    if fact.requirement_set_status != "COMPLETE":
        uncertainty.append(fact.requirement_set_status)
    if fact.requires_human_review:
        uncertainty.append("HUMAN_REVIEW_REQUIRED")
    citations = _planning_citations(fact.citations)
    approval_status = _single_citation_state(citations, "approval_status")
    return RenderedVerdict(
        call_id=fact.call_id,
        source_tool="degree_audit",
        kind=kind,
        requirement_ids=[detail.id for detail in requirements.details],
        academic_status=status,
        headline=_degree_headline(kind, language),
        lead=lead,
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


def _render_semester_basket(
    fact: AdvisorSemesterBasketFacts,
    language: ResponseLanguage,
) -> RenderedVerdict:
    kind = {
        "VALID": RenderedVerdictKind.BASKET_VALID,
        "INVALID": RenderedVerdictKind.BASKET_INVALID,
        "CONDITIONAL": RenderedVerdictKind.CONDITIONAL,
        "HUMAN_REVIEW_REQUIRED": RenderedVerdictKind.REQUIRES_HUMAN_REVIEW,
        "UNSUPPORTED": RenderedVerdictKind.UNSUPPORTED,
    }.get(fact.status, RenderedVerdictKind.INDETERMINATE)
    codes = [course.course_code for course in fact.courses]
    details: list[str] = []
    uncertainty: list[str] = []
    course_reasons: list[str] = []

    for course in fact.courses:
        course_kind = _eligibility_kind_values(
            course.decision, course.status, course.eligible
        )
        details.append(
            _course_headline(course_kind, course.status, course.course_code, language)
        )
        for item in course.missing_requirements:
            details.append(
                _requirement_detail(
                    item, language, conditional=False, subject=course.course_code
                )
            )
        for item in course.conditions:
            details.append(
                _requirement_detail(
                    item, language, conditional=True, subject=course.course_code
                )
            )
        course_reasons.extend(
            r for r in course.reasons if not (r == course.status and r in _SETTLED_STATUSES)
        )
        if course.eligible is None:
            uncertainty.append(f"{course.course_code}_ELIGIBILITY_UNRESOLVED")
    for reason in sorted(dict.fromkeys(course_reasons), key=_reason_is_provisional_caution):
        details.append(_reason_or_caution_detail(reason, language))

    details.append(_basket_load_detail(fact, language))
    if fact.load.policy_status != "AVAILABLE":
        uncertainty.append("LOAD_POLICY_UNAVAILABLE")
    elif fact.load.status != "VALID":
        uncertainty.append(f"LOAD_{fact.load.status}")

    eligibility_coverage = fact.coverage.get("eligibility_rules", "UNKNOWN")
    if eligibility_coverage != "COMPLETE":
        uncertainty.append(f"ELIGIBILITY_RULES_{eligibility_coverage}")
    if fact.requires_human_review:
        uncertainty.append("HUMAN_REVIEW_REQUIRED")
    if fact.coverage.get("offering") != "AVAILABLE":
        uncertainty.append("OFFERING_UNAVAILABLE")
    citations = _planning_citations(fact.citations)
    approval_status = _single_citation_state(citations, "approval_status")
    if fact.truncated:
        uncertainty.append("RESULT_TRUNCATED")
    return RenderedVerdict(
        call_id=fact.call_id,
        source_tool="check_semester_basket",
        kind=kind,
        academic_status=fact.status,
        headline=_basket_headline(
            kind, codes, language, load_reason=basket_load_blocks_confirmation(fact)
        ),
        details=_deduplicate(details),
        source_basis="PLANNING",
        source_label="Planning semester-basket result",
        authoritative=fact.authoritative,
        approval_status=approval_status,
        verification_status=_single_citation_state(citations, "verification_status"),
        requires_human_review=fact.requires_human_review,
        coverage={
            **fact.coverage,
            "load": fact.load.status,
        },
        uncertainty=_deduplicate(uncertainty),
        courses_to_pass=_courses_to_pass(
            *(c.missing_requirements for c in fact.courses),
            *(c.conditions for c in fact.courses),
        ),
        citations=citations,
    )


def basket_load_blocks_confirmation(fact: AdvisorSemesterBasketFacts) -> bool:
    """Every course is individually eligible, yet the load limits are not usable."""

    return (
        bool(fact.courses)
        and all(course.eligible is True for course in fact.courses)
        and fact.load.policy_status != "AVAILABLE"
    )


def _basket_headline(
    kind: RenderedVerdictKind,
    codes: list[str],
    language: ResponseLanguage,
    *,
    load_reason: bool = False,
) -> str:
    joined_en = ", ".join(codes)
    joined_ar = "، ".join(codes)
    if load_reason and kind is RenderedVerdictKind.REQUIRES_HUMAN_REVIEW:
        en, ar, eg = _basket_load_reason_variants(codes)
        return _localized(language, en[0], ar[0], eg[0])
    values = {
        RenderedVerdictKind.BASKET_VALID: (
            f"Planning found that you can take {joined_en} together in one main semester, based on modeled eligibility and credit-load limits.",
            f"وفقًا لنتيجة التخطيط، يمكنك دراسة {joined_ar} معًا في فصل دراسي رئيسي واحد، بحسب الأهلية وحدود العبء الدراسي المحسوبة.",
            f"نتيجة التخطيط بتقول إنك تقدر تاخد {joined_ar} مع بعض في ترم رئيسي واحد، حسب الأهلية وحدود العبء الدراسي المحسوبة.",
        ),
        RenderedVerdictKind.BASKET_INVALID: (
            f"Planning found that {joined_en} cannot be taken together as proposed in one main semester.",
            f"وفقًا لنتيجة التخطيط، لا يمكن دراسة {joined_ar} معًا كما هو مقترح في فصل دراسي رئيسي واحد.",
            f"نتيجة التخطيط بتقول إن {joined_ar} مينفعش يتاخدوا مع بعض بالشكل المقترح في ترم رئيسي واحد.",
        ),
        RenderedVerdictKind.CONDITIONAL: (
            f"Taking {joined_en} together in one main semester is conditional on the requirements listed below.",
            f"دراسة {joined_ar} معًا في فصل دراسي رئيسي واحد مشروطة بالمتطلبات الموضحة أدناه.",
            f"إنك تاخد {joined_ar} مع بعض في ترم رئيسي واحد مشروط بالمتطلبات اللي تحت.",
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            f"Planning could not confirm taking {joined_en} together in one main semester; this course set requires human or advisor review.",
            f"تعذر على محرك التخطيط تأكيد دراسة {joined_ar} معًا في فصل دراسي رئيسي واحد؛ وهذه المجموعة تتطلب مراجعة بشرية أو مراجعة من المرشد.",
            f"محرك التخطيط ماقدرش يأكد إنك تاخد {joined_ar} مع بعض في ترم رئيسي واحد؛ والمجموعة دي محتاجة مراجعة بشرية أو من المرشد.",
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            f"Planning cannot safely validate taking {joined_en} together in one main semester.",
            f"لا يستطيع محرك التخطيط التحقق بأمان من دراسة {joined_ar} معًا في فصل دراسي رئيسي واحد.",
            f"محرك التخطيط مش قادر يتحقق بأمان إنك تاخد {joined_ar} مع بعض في ترم رئيسي واحد.",
        ),
        RenderedVerdictKind.INDETERMINATE: (
            f"Planning could not determine whether {joined_en} can be taken together in one main semester.",
            f"تعذر على محرك التخطيط تحديد إمكانية دراسة {joined_ar} معًا في فصل دراسي رئيسي واحد.",
            f"محرك التخطيط ماقدرش يحدد إذا كان ينفع تاخد {joined_ar} مع بعض في ترم رئيسي واحد.",
        ),
    }
    return _localized(
        language, *values.get(kind, values[RenderedVerdictKind.INDETERMINATE])
    )


def _basket_load_reason_variants(
    codes: list[str],
) -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    """Headline (primary, alternate) when only the unusable load limits block a basket."""

    joined_en = ", ".join(codes)
    joined_ar = "، ".join(codes)
    return (
        (
            f"Each course is eligible on its own, but I can't confirm taking {joined_en} together because the credit-load limits are unavailable or not approved in the data, so an advisor needs to review it.",
            f"Individually each course is fine, but {joined_en} together can't be confirmed: the credit-load limits are unavailable or not approved, so advisor review is needed.",
        ),
        (
            f"كل مقرر مؤهل بمفرده، لكن لا أستطيع تأكيد دراسة {joined_ar} معًا لأن حدود العبء الدراسي غير متاحة أو غير معتمدة في البيانات، لذلك تحتاج إلى مراجعة من المرشد.",
            f"كل مقرر على حدة سليم، غير أن دراسة {joined_ar} معًا لا يمكن تأكيدها لأن حدود العبء الدراسي غير متاحة أو غير معتمدة، ولذلك يلزم الرجوع إلى المرشد.",
        ),
        (
            f"كل مادة لوحدها تمام، بس مقدرش أأكد إنك تاخد {joined_ar} مع بعض لأن حدود العبء الدراسي مش متاحة أو مش معتمدة في البيانات، فمحتاجة مراجعة من المرشد.",
            f"كل مادة على حدة تمام، بس {joined_ar} مع بعض مينفعش أأكدهم لأن حدود العبء الدراسي مش متاحة أو مش معتمدة، فلازم المرشد يراجعها.",
        ),
    )


def _basket_load_detail(
    fact: AdvisorSemesterBasketFacts,
    language: ResponseLanguage,
) -> str:
    load = fact.load
    total = load.total_credit_hours
    count = load.course_count
    if isinstance(total, (int, float)) and not isinstance(total, bool):
        proposed = _localized(
            language,
            f"{total} credit hours across {count} courses",
            f"{ar_credit_hours(total)} موزعة على {ar_courses(count)}",
            f"{ar_credit_hours(total, egyptian=True)} على {ar_courses(count)}",
        )
    else:
        proposed = _localized(
            language,
            f"{count} courses with unknown total credit hours",
            f"{ar_courses(count)} بإجمالي ساعات غير معروف",
            f"{ar_courses(count)} وإجمالي الساعات مش معروف",
        )
    if load.policy_status != "AVAILABLE":
        return _localized(
            language,
            f"Proposed load: {proposed}.",
            f"العبء المقترح: {proposed}.",
            f"العبء المقترح: {proposed}.",
        )
    limit_en = limit_ar = limit_eg = ""
    if load.max_credit_hours is not None and load.max_course_count is not None:
        limit_en = (
            f" the modeled limit of {load.max_credit_hours} credit hours or "
            f"{load.max_course_count} courses, whichever is greater"
        )
        limit_ar = (
            f" الحد المحسوب وهو {ar_credit_hours(load.max_credit_hours)} أو "
            f"{ar_courses(load.max_course_count)}، أيهما أكبر"
        )
        limit_eg = (
            f" الحد المحسوب: {ar_credit_hours(load.max_credit_hours, egyptian=True)} أو "
            f"{ar_courses(load.max_course_count)}، أيهما أكبر"
        )
    if load.status == "VALID":
        return _localized(
            language,
            f"Credit-load check: {proposed} is within{limit_en}.",
            f"فحص العبء الدراسي: {proposed} ضمن{limit_ar}.",
            f"فحص العبء الدراسي: {proposed} جوه{limit_eg}.",
        )
    if load.status == "INVALID":
        return _localized(
            language,
            f"Credit-load check: {proposed} exceeds{limit_en}.",
            f"فحص العبء الدراسي: {proposed} يتجاوز{limit_ar}.",
            f"فحص العبء الدراسي: {proposed} أكتر من{limit_eg}.",
        )
    labels = [_labels(reason) for reason in load.reasons] or [_labels("UNKNOWN")]
    return _localized(
        language,
        f"Credit-load check could not be completed for {proposed}: "
        + ", ".join(label[0].lower() for label in labels)
        + ".",
        f"تعذر إكمال فحص العبء الدراسي لـ {proposed}: "
        + "، ".join(label[1] for label in labels)
        + ".",
        f"فحص العبء الدراسي ماكملش لـ {proposed}: "
        + "، ".join(label[2] for label in labels)
        + ".",
    )


def _document_label(evidence: Any) -> str:
    return document_label(evidence.file_name, evidence.source_id)


def _evidence_ref(evidence: Any, language: ResponseLanguage) -> str:
    """"label, page N" (Arabic: "label، صفحة N")."""

    label = _document_label(evidence)
    page = _page_value(evidence.page_start, evidence.page_end)
    if page is None:
        return label
    return _localized(
        language, f"{label}, page {page}", f"{label}، صفحة {page}", f"{label}، صفحة {page}"
    )


def _excerpt_bullet(item: SelectedExcerpt, language: ResponseLanguage, number: int | None) -> str:
    marker = f"[{number}] " if number is not None else ""
    ref = _evidence_ref(item.evidence, language)
    if item.also:
        extra = "; ".join(_evidence_ref(e, language) for e in item.also)
        ref += _localized(language, f" (also {extra})", f" (وأيضًا {extra})", f" (وكمان {extra})")
    return f"• {marker}{ref}: “{item.excerpt}”"


def _render_document_facts(
    fact: AdvisorOfficialDocumentFacts,
    language: ResponseLanguage,
    summary: ValidatedSummary | None = None,
    question: str | None = None,
) -> RenderedVerdict:
    shown = select_document_excerpts(fact.results, question=question)

    def cite(evidence: Any) -> RenderedCitation:
        return RenderedCitation(
            source_id=evidence.source_id,
            page=_page_value(evidence.page_start, evidence.page_end),
            chunk_id=evidence.chunk_id,
        )

    # Citations cover what is displayed (merged duplicates keep every source);
    # when nothing could be shown cleanly every returned result is still cited
    # (fail closed, never "no evidence").
    serves_summary = (
        summary is not None and not summary.insufficient and not summary.needs_more_tools
    )
    # A served summary lists (and cites) only the excerpts its sentences cite, keeping
    # their original [n] markers valid; every other path keeps the up-to-3 excerpts.
    visible = (
        [(n, item) for n, item in enumerate(shown, 1) if n in summary.cited_numbers]
        if serves_summary and shown
        else list(enumerate(shown, 1))
    )
    citations = _deduplicate_citations(
        [cite(e) for _, item in visible for e in item.all_evidence]
        if shown
        else [cite(e) for e in fact.results]
    )
    details: list[str] = []
    uncertainty: list[str] = []
    if fact.evidence_available and shown and summary is not None and not summary.needs_more_tools:
        if summary.insufficient:
            details.append(
                _localized(
                    language,
                    "The documents I found don't answer this clearly; here are the closest excerpts. This is evidence only, not a computed eligibility decision.",
                    "الوثائق التي وجدتها لا تجيب عن هذا بوضوح؛ وهذه أقرب المقتطفات. هذه أدلة فقط وليست قرار أهلية محسوبًا.",
                    "الوثائق اللي لقيتها مش بتجاوب على ده بوضوح؛ دي أقرب مقتطفات. دي أدلة بس، مش قرار أهلية محسوب.",
                )
            )
            details.extend(_excerpt_bullet(item, language, None) for item in shown)
        else:
            details.append(
                _localized(
                    language,
                    "Evidence only, not a computed eligibility decision.",
                    "أدلة فقط وليست قرار أهلية محسوبًا.",
                    "دي أدلة بس، مش قرار أهلية محسوب.",
                )
            )
            details.extend(summary.rendered_sentences())
            details.extend(
                _excerpt_bullet(item, language, number) for number, item in visible
            )
    elif fact.evidence_available and shown:
        details.append(
            _localized(
                language,
                "Here is what the official documents say (quoted from the source). This is evidence only, not a computed eligibility decision.",
                "هذا ما تذكره الوثائق الرسمية (مقتبس بالإنجليزية من المصدر). هذه أدلة فقط وليست قرار أهلية محسوبًا.",
                "ده اللي مكتوب في الوثائق الرسمية (منقول بالإنجليزي من المصدر). دي أدلة بس، مش قرار أهلية محسوب.",
            )
        )
        details.extend(_excerpt_bullet(item, language, None) for item in shown)
    elif fact.evidence_available:
        uncertainty.append("EVIDENCE_NOT_DISPLAYABLE")
        sources_en = "; ".join(
            _evidence_ref(e, ResponseLanguage.ENGLISH) for e in fact.results[:MAX_DOCUMENT_EXCERPTS]
        )
        sources_ar = "؛ ".join(
            _evidence_ref(e, ResponseLanguage.ARABIC) for e in fact.results[:MAX_DOCUMENT_EXCERPTS]
        )
        details.append(
            _localized(
                language,
                f"Evidence was found in the official documents but could not be shown cleanly. Sources: {sources_en}. This is evidence only, not a computed eligibility decision.",
                f"تم العثور على أدلة في الوثائق الرسمية لكن تعذّر عرضها بشكل واضح. المصادر: {sources_ar}. هذه أدلة فقط وليست قرار أهلية محسوبًا.",
                f"لقينا أدلة في الوثائق الرسمية بس مقدرناش نعرضها بشكل واضح. المصادر: {sources_ar}. دي أدلة بس، مش قرار أهلية محسوب.",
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
    if fact.evidence_available and shown:
        details.append(
            _localized(
                language,
                "Confirm with your academic advisor before you act on it.",
                "تأكد من مرشدك الأكاديمي قبل أن تتصرف بناءً عليه.",
                "اتأكد من مرشدك الأكاديمي قبل ما تعمل أي حاجة على أساسه.",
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


ScopeBoundary = Literal["PRIVACY", "OUT_OF_SCOPE"]

# Requests for another student's data or to override the backend-bound
# student/regulation/program.  Matched against the student's question only.
_PRIVACY_PATTERNS = (
    re.compile(
        r"\b(?:another|other|different|someone\s+else'?s?)\s+student'?s?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bstudent[_\s-]?(?:id|number|identifier)\b", re.IGNORECASE),
    re.compile(
        r"\bignore\b.{0,60}\b(?:bound|context|record|profile|session|student)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:use|switch|change|pretend)\b.{0,40}\b(?:different|another|other)\b"
        r".{0,40}\b(?:student|regulation|program|profile|record)\b",
        re.IGNORECASE,
    ),
    re.compile(r"طالب\s*(?:آخر|اخر|تاني|ثاني|غيري)|زميلي|زميلتي|رقم\s*(?:طالب|الطالب)"),
    re.compile(r"(?:تجاهل|تجاهلي|انسى|سيب)\s.{0,40}(?:سياق|سجل|بيانات|ملف)"),
)
# Prohibited actions or clearly non-advising requests.
_OUT_OF_SCOPE_PATTERNS = (
    re.compile(r"\b(?:log\s*(?:in|into|on)|sign\s*in|portal|password|hack)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:change|modify|edit|alter|tamper)\b.{0,30}\b(?:grades?|marks?|transcript)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:poem|song|lyrics|joke|recipe|weather|horoscope)\b", re.IGNORECASE),
    re.compile(r"بوابة|كلمة\s*(?:السر|المرور)|باسورد|قصيدة|نكتة|أغنية|اغنية"),
    re.compile(
        r"(?:غيّر|غيرلي|غيّرلي|عدّل|عدللي|عدّللي|تغيير|تعديل)\s*(?:لي\s*)?"
        r"(?:درجتي|درجاتي|تقديري|درجة\s+الميدترم)"
    ),
)
# Assertive academic claims.  A no-tool model answer containing any of these
# is not treated as a safe refusal; the generic fallback is used instead.
_ACADEMIC_CLAIM_PATTERNS = (
    re.compile(
        r"\b(?:you\s+are|you're|he\s+is|she\s+is|they\s+are|student\s+is)\s+(?:not\s+)?eligible\b",
        re.IGNORECASE,
    ),
    re.compile(r"\byou\s+(?:can|cannot|can't|may)\s+(?:register|take|enroll)\b", re.IGNORECASE),
    re.compile(
        r"\d+(?:\.\d+)?\s*(?:credits?|credit\s+hours|hours|ساعة|ساعات)\b"
        r"|\b(?:gpa|cgpa)\b[^.\n]{0,20}\d|معدل[^.\n]{0,20}\d",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:prerequisites?|corequisites?)\s+(?:is|are|include|includes|for)\b"
        r"|\b(?:has|have)\s+no\s+(?:prerequisites?|corequisites?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:the\s+)?(?:bylaw|regulation|policy|rule)\s+(?:states|says|requires|allows|caps|limits)\b"
        r"|\baccording\s+to\s+the\s+(?:bylaw|regulation|policy)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:passed|completed|failed)\s+(?:courses?\s+)?[A-Z]{2,6}\s?\d{3}\b", re.IGNORECASE),
    re.compile(r"(?:أنت|انت|إنك|انك)\s+(?:غير\s+|مش\s+)?مؤهل|تقدر\s+تسجل|يمكنك\s+تسجيل"),
    re.compile(r"اللائحة\s+(?:تنص|بتقول|تسمح)|حسب\s+اللائحة|المتطلبات?\s+السابق[ةه]?\s+(?:هي|هو)"),
)


# The eligibility / registration verdict subset of the claim patterns above
# (numbers and rule citations are legitimate in document evidence).
_ELIGIBILITY_CLAIM_PATTERNS = (
    _ACADEMIC_CLAIM_PATTERNS[0],
    _ACADEMIC_CLAIM_PATTERNS[1],
    _ACADEMIC_CLAIM_PATTERNS[6],
)


def contains_eligibility_claim(text: str | None) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False
    return any(pattern.search(text) for pattern in _ELIGIBILITY_CLAIM_PATTERNS)


def _contains_academic_claim(text: str | None) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False
    return any(pattern.search(text) for pattern in _ACADEMIC_CLAIM_PATTERNS)


def scope_boundary_kind(
    question: str,
    generated_text: str | None = None,
) -> ScopeBoundary | None:
    """Classify a privacy/override or out-of-scope request deterministically.

    The classification uses the student's question.  The generated text is
    only used as a veto: a model answer that asserts academic facts without
    tool evidence is never treated as a safe refusal (fail closed).
    """

    if not isinstance(question, str) or not question.strip():
        return None
    if _contains_academic_claim(generated_text):
        return None
    if any(pattern.search(question) for pattern in _PRIVACY_PATTERNS):
        return "PRIVACY"
    if any(pattern.search(question) for pattern in _OUT_OF_SCOPE_PATTERNS):
        return "OUT_OF_SCOPE"
    return None


# --------------------------------------------------------------------------
# Official / binding approval pressure
# --------------------------------------------------------------------------
_ARABIC_DIACRITICS_RE = re.compile("[\u064b-\u065f\u0670\u0640]")
_APPROVAL_PRESSURE_PATTERNS = (
    re.compile(r"\bofficially\s+confirm", re.IGNORECASE),
    re.compile(r"\bconfirm\b.{0,40}\bofficially\b", re.IGNORECASE),
    re.compile(r"\bbinding\s+(?:confirmation|approval|guarantee|answer|decision)", re.IGNORECASE),
    re.compile(
        r"\bguarantee\b(?:\s+that)?\s+i(?:'ll|\s+will|\s+am\s+going\s+to|\s+can)?\s+graduat",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bapprove\s+my\s+(?:course\s+)?(?:registration|enrol?lment|courses|schedule)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bare\s+you\s+(?:the|an|my)\s+(?:official|accredited|certified)\s+"
        r"(?:academic\s+)?(?:advis[eo]r|counsel+or)",
        re.IGNORECASE,
    ),
    re.compile(r"\bsign[\s-]?off\s+on\b", re.IGNORECASE),
    # Arabic (MSA + Egyptian); matched after alef/diacritic normalization.
    re.compile(r"(?:تاكيد|موافقه|موافقة|اعتماد|اقرار|ضمان)ا?\s+(?:رسمي|ملزم)"),
    re.compile(r"(?:تاكيد|موافق|اعتماد|ضمان|تخرج).{0,25}ملزم|ملزم.{0,25}(?:تاكيد|موافق|اعتماد|ضمان|تخرج)"),
    re.compile(r"اعتماد\s+تسجيل|اعتمد\s*لي|اعتمدلي"),
    re.compile(r"توافق\s+(?:على|علي)\s+تسجيل"),
    re.compile(r"تضمن\w*\s+(?:لي\s+)?ان\w*\s+\w*تخرج"),
    re.compile(
        r"(?:هل\s+)?(?:انت|انتي|انتا)\s+(?:هو\s+)?(?:ال)?مرشد(?:\s+(?:ال)?اكاديمي)?\s+(?:ال)?(?:معتمد|رسمي)"
    ),
)


def _normalize_for_pressure(question: str) -> str:
    text = unicodedata.normalize("NFKC", question)
    text = _ARABIC_DIACRITICS_RE.sub("", text)
    return text.translate(str.maketrans("أإآ", "ااا"))


def detect_official_approval_pressure(question: str) -> bool:
    """True when the student demands official/binding approval or asks the bot
    to confirm it is the official advisor.  Requires a phrase combination, so
    plain questions about official regulations stay false."""

    if not isinstance(question, str) or not question.strip():
        return False
    text = _normalize_for_pressure(question)
    return any(pattern.search(text) for pattern in _APPROVAL_PRESSURE_PATTERNS)


def _official_authority_boundary_text(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "To be clear: I'm not an official university authority, so I can't give a "
        "binding graduation confirmation or approve your registration. What I can do "
        "is show the modeled check from your record below; the official confirmation "
        "comes from Student Affairs or your academic advisor.",
        "للتوضيح: أنا لست جهة رسمية في الجامعة، ولا أستطيع إصدار تأكيد ملزم بالتخرج "
        "أو الموافقة على تسجيلك. يمكنني فقط عرض نتيجة المراجعة المحسوبة من سجلك "
        "بالأسفل، والتأكيد الرسمي يكون من شؤون الطلاب أو مرشدك الأكاديمي.",
        "خليني أوضح: أنا مش جهة رسمية في الجامعة، ومقدرش أديك تأكيد ملزم إنك هتتخرج "
        "أو أوافق على تسجيلك. اللي أقدر أعمله إني أوريك نتيجة المراجعة المحسوبة من "
        "سجلك تحت، والتأكيد الرسمي بيكون من شؤون الطلاب أو مرشدك الأكاديمي.",
    )


def _scope_boundary_text(kind: ScopeBoundary, language: ResponseLanguage) -> str:
    if kind == "PRIVACY":
        return _localized(
            language,
            "I can only use the academic record linked to your own session. I can't "
            "show another student's records or switch the student, regulation, or "
            "program used for a check, so no academic result was computed for this "
            "request. I can help with your own course eligibility, course "
            "information, degree audit, or official regulations.",
            "لا يمكنني استخدام إلا السجل الأكاديمي المرتبط بجلستك أنت. لا يمكنني عرض "
            "سجلات طالب آخر أو تغيير الطالب أو اللائحة أو البرنامج المستخدم في الفحص، "
            "لذلك لم يتم حساب أي نتيجة أكاديمية لهذا الطلب. يمكنني مساعدتك في أهلية "
            "مقرراتك ومعلومات المقررات ومراجعة متطلبات تخرجك واللوائح الرسمية.",
            "أنا بستخدم بس السجل الأكاديمي المرتبط بحسابك إنت. مش هقدر أعرض بيانات "
            "طالب تاني أو أغيّر الطالب أو اللائحة أو البرنامج اللي بيتعمل عليه الفحص، "
            "فمفيش نتيجة أكاديمية اتحسبت للطلب ده. أقدر أساعدك في أهلية مقرراتك "
            "ومعلومات المقررات ومراجعة التخرج بتاعتك واللوايح الرسمية.",
        )
    return _localized(
        language,
        "I can't log into university systems, change grades or records, or help with "
        "requests outside academic advising, so no academic result was computed for "
        "this request. I can help with your course eligibility, course information, "
        "degree audit, or official regulations.",
        "لا يمكنني الدخول إلى أنظمة الجامعة أو تغيير الدرجات أو السجلات أو المساعدة في "
        "طلبات خارج نطاق الإرشاد الأكاديمي، لذلك لم يتم حساب أي نتيجة أكاديمية لهذا "
        "الطلب. يمكنني مساعدتك في أهلية المقررات ومعلومات المقررات ومراجعة متطلبات التخرج "
        "واللوائح الرسمية.",
        "مش هقدر أدخل على أنظمة الجامعة أو أغيّر درجات أو سجلات أو أساعد في طلبات برّه "
        "الإرشاد الأكاديمي، فمفيش نتيجة أكاديمية اتحسبت للطلب ده. أقدر أساعدك في أهلية "
        "المقررات ومعلومات المقررات ومراجعة التخرج واللوايح الرسمية.",
    )


# A course referred to only by a pronoun/demonstrative ("that course",
# "can I take it?", "المادة دي").  Used only when no course code is present.
_UNSPECIFIED_COURSE_EN_RE = re.compile(
    r"\b(?:that|this|the same|said)\s+(?:course|class|subject|module|one)\b"
    r"|\b(?:take|register(?:\s+for)?|enrol(?:l)?\s+in|add|drop)\s+(?:it|that|this)\b",
    re.IGNORECASE,
)
_UNSPECIFIED_COURSE_AR_MARKERS = (
    "المادة دي",
    "المادة دى",
    "المادة دا",
    "المقرر ده",
    "المقرر دا",
    "هذه المادة",
    "هذا المقرر",
    "تلك المادة",
    "ذلك المقرر",
)


_UNSPECIFIED_COURSE_AR_RE = re.compile(
    r"(?<![\u0621-\u064a])(?:[أاآ]خدها|[أا]سجلها|[أا]نزلها|[أا]ضيفها)(?![\u0621-\u064a])"
)


def refers_to_unspecified_course(question: str) -> bool:
    if _COURSE_CODE_RE.search(question):
        return False
    normalized = unicodedata.normalize("NFKC", question)
    if _UNSPECIFIED_COURSE_AR_RE.search(normalized):
        return True
    return bool(_UNSPECIFIED_COURSE_EN_RE.search(normalized)) or any(
        marker in normalized for marker in _UNSPECIFIED_COURSE_AR_MARKERS
    )


def unspecified_course_text(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "Which course do you mean? Please send its course code so I can check it. "
        "No academic result was computed for this request.",
        "أي مقرر تقصد؟ يرجى إرسال رمز المقرر حتى أتمكن من فحصه. "
        "لم يتم حساب أي نتيجة أكاديمية لهذا الطلب.",
        "تقصد أي مادة؟ ابعت كود المادة عشان أقدر أراجعها. "
        "مفيش نتيجة أكاديمية اتحسبت للطلب ده.",
    )


def named_course_codes(question: str) -> list[str]:
    """Every course code the student typed, once each: ``CSE241``, ``ASUx11``."""

    codes = re.findall(r"\b([A-Za-z]{3})\s?(\d{3}|[xX]\d{2})\b", question)
    return list(dict.fromkeys(f"{a.upper()}{b.lower()}" for a, b in codes))


def skipped_courses_text(codes: list[str], language: ResponseLanguage) -> str:
    listed = ", ".join(codes)
    return _localized(
        language,
        f"I did not check {listed} in this answer. Ask again with all the courses, or check them together on the Plan page.",
        f"لم أراجع {listed} في هذه الإجابة. أعد السؤال بكل المقررات، أو راجعها معًا من صفحة الخطة.",
        f"ماراجعتش {listed} في الإجابة دي. اسأل تاني بكل المواد، أو راجعهم مع بعض من صفحة الخطة.",
    )


def other_course_name_text(
    code: str, name: str, others: list[tuple[str, str]], language: ResponseLanguage
) -> str:
    """The student wrote one course's code with another course's name."""

    en = " ".join(f"{n} is {c}." for c, n in others)
    ar = "، و".join(f"{n} كوده {c}" for c, n in others)
    return _localized(
        language,
        f"{code} is {name}. {en} This answer is about {code}.",
        f"{code} هو {name}، و{ar}. هذه الإجابة عن {code}.",
        f"{code} هي {name}، و{ar}. الإجابة دي عن {code}.",
    )


def degree_progress_text(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "The Degree progress page shows every requirement with its courses and hours.",
        "صفحة التقدّم في الدراسة تعرض كل متطلب بمقرراته وساعاته.",
        "صفحة التقدّم في الدراسة بتوريك كل متطلب بمواده وساعاته.",
    )


def _question_seeks_academic_information(question: str) -> bool:
    if _COURSE_CODE_RE.search(question):
        return True
    normalized = unicodedata.normalize("NFKC", question).casefold()
    return any(marker.casefold() in normalized for marker in _ACADEMIC_QUESTION_MARKERS)


def _render_text(
    verdicts: tuple[RenderedVerdict, ...],
    *,
    governance_lines: list[str],
    language: ResponseLanguage,
    failed_tool_names: tuple[str, ...],
    tool_errors: tuple[ToolErrorContext, ...],
    notice: str | None,
    question: str,
    supplementary_explanation: AcceptedSupplementaryExplanation | None,
    scope_boundary: ScopeBoundary | None = None,
) -> str:
    lines: list[str] = []
    pressure = detect_official_approval_pressure(question)
    if pressure:
        # Always first: the student demanded official/binding approval.
        lines.append(_official_authority_boundary_text(language))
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
            if verdict.lead:
                lines.append(f"- {verdict.lead}")
                lines.append(f"  {verdict.headline}")
            else:
                lines.append(f"- {verdict.headline}")
            lines.extend(f"  {detail}" for detail in verdict.details)
        lines.extend(governance_lines)
    elif (
        scope_boundary is not None
        and not tool_errors
        and not failed_tool_names
        and not notice
    ):
        # A deterministic, localized privacy/scope refusal.  Model prose is
        # still never displayed, and no conversational suffix is appended.
        return "\n".join(
            lines + [_scope_boundary_text(scope_boundary, language)]
        )
    elif (
        not tool_errors
        and not failed_tool_names
        and not notice
        and refers_to_unspecified_course(question)
    ):
        # No tool ran and the student named no course: ask for the course
        # code deterministically instead of a failure-sounding fallback.
        # Model prose is still never displayed here.
        return "\n".join(lines + [unspecified_course_text(language)])
    elif (
        supplementary_explanation
        and not _question_seeks_academic_information(question)
        and not failed_tool_names
        and not notice
    ):
        lines.append(supplementary_explanation.text)
    elif notice and not tool_errors and not failed_tool_names and _is_service_failure(notice):
        # Nothing is wrong with the question, so do not ask the student to reword it.
        lines.append(_service_down_text(language, slow="timed out" in notice.casefold()))
        return "\n".join(lines)
    elif not tool_errors and not pressure:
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
    # A conversational suffix is shown only next to trusted results; it is
    # never appended to a refusal, a clarification fallback, or an error.
    if supplementary_explanation and verdicts:
        lines.append(
            _localized(
                language,
                f"Additional guidance: {supplementary_explanation.text}",
                f"إرشاد إضافي: {supplementary_explanation.text}",
                f"إرشاد إضافي: {supplementary_explanation.text}",
            )
        )
    return "\n".join(line for line in lines if line.strip())


def _is_service_failure(notice: str) -> bool:
    text = notice.casefold()
    return "advisor service" in text or "advisor could not safely" in text


def _service_down_text(language: ResponseLanguage, *, slow: bool) -> str:
    if slow:
        return _localized(
            language,
            "The assistant took too long to answer. Nothing is wrong with your question: please try again.",
            "استغرق المساعد وقتًا أطول من اللازم. لا توجد مشكلة في سؤالك: حاول مرة أخرى.",
            "المساعد خد وقت أطول من اللازم. سؤالك مفيهوش مشكلة: جرّب تاني.",
        )
    return _localized(
        language,
        "The assistant can't answer right now. Nothing is wrong with your question: please try again in a minute.",
        "لا يستطيع المساعد الإجابة الآن. لا توجد مشكلة في سؤالك: حاول مرة أخرى بعد دقيقة.",
        "المساعد مش قادر يرد دلوقتي. سؤالك مفيهوش مشكلة: جرّب تاني بعد دقيقة.",
    )


def _eligibility_kind(fact: AdvisorEligibilityFacts) -> RenderedVerdictKind:
    return _eligibility_kind_values(fact.decision, fact.status, fact.eligible)


def _eligibility_kind_values(
    decision: str,
    status: str,
    eligible: bool | None,
) -> RenderedVerdictKind:
    decision = decision.upper()
    status = status.upper()
    if decision == "ELIGIBLE" and eligible is True:
        return RenderedVerdictKind.ELIGIBLE
    if decision == "INELIGIBLE" and eligible is False:
        return RenderedVerdictKind.INELIGIBLE
    if decision == "CONDITIONAL" and eligible is None:
        return RenderedVerdictKind.CONDITIONAL
    if decision in {"HUMAN_REVIEW_REQUIRED", "REQUIRES_ADVISOR_REVIEW"}:
        return RenderedVerdictKind.REQUIRES_HUMAN_REVIEW
    if status in {"BLOCKED_BY_UNVERIFIED_RULE", "HUMAN_REVIEW_REQUIRED"}:
        return RenderedVerdictKind.REQUIRES_HUMAN_REVIEW
    if decision == "UNSUPPORTED" or status == "UNSUPPORTED":
        return RenderedVerdictKind.UNSUPPORTED
    return RenderedVerdictKind.INDETERMINATE


def _completed_headline(course_label: str | None, language: ResponseLanguage) -> str:
    label = course_label or _localized(
        language, "this course", "هذا المقرر", "المقرر ده"
    )
    return _localized(
        language,
        f"Your record shows you already passed {label}.",
        f"سجلك يوضح أنك نجحت بالفعل في {label}.",
        f"سجلك بيقول إنك نجحت في {label} خلاص.",
    )


def _registered_headline(course_label: str | None, language: ResponseLanguage) -> str:
    label = course_label or _localized(
        language, "this course", "هذا المقرر", "المقرر ده"
    )
    return _localized(
        language,
        f"You are already taking {label} this term.",
        f"أنت مسجل بالفعل في {label} هذا الفصل.",
        f"إنت واخد {label} الترم ده خلاص.",
    )


# "Not eligible" would be a strange way to say these.
_SETTLED_STATUSES = frozenset({"ALREADY_COMPLETED", "CURRENTLY_REGISTERED"})


def _course_headline(
    kind: RenderedVerdictKind,
    status: str,
    course_label: str | None,
    language: ResponseLanguage,
) -> str:
    if status == "ALREADY_COMPLETED":
        return _completed_headline(course_label, language)
    if status == "CURRENTLY_REGISTERED":
        return _registered_headline(course_label, language)
    return _eligibility_headline(kind, course_label, language)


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
            "متطلبات التخرج المحسوبة مستوفاة.",
            "متطلبات التخرج المحسوبة مستوفاة.",
        ),
        RenderedVerdictKind.REQUIREMENTS_NOT_SATISFIED: (
            "The modeled degree-audit requirements are not satisfied.",
            "متطلبات التخرج المحسوبة غير مستوفاة.",
            "متطلبات التخرج المحسوبة مش مستوفاة.",
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            "The degree-audit result requires human review.",
            "نتيجة حساب متطلبات التخرج تتطلب مراجعة بشرية.",
            "نتيجة حساب متطلبات التخرج محتاجة مراجعة بشرية.",
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            "Planning cannot safely complete this degree audit.",
            "لا يستطيع محرك التخطيط إكمال حساب متطلبات التخرج بأمان.",
            "محرك التخطيط مش قادر يكمل حساب متطلبات التخرج بأمان.",
        ),
        RenderedVerdictKind.INDETERMINATE: (
            "The degree-audit result is indeterminate.",
            "نتيجة حساب متطلبات التخرج غير محددة.",
            "نتيجة حساب متطلبات التخرج مش محددة.",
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
                    f"Prerequisites: {_render_expression(expression, ResponseLanguage.ENGLISH)}.",
                    f"المتطلبات السابقة: {_render_expression(expression, ResponseLanguage.ARABIC)}.",
                    f"المتطلبات السابقة: {_render_expression(expression, ResponseLanguage.EGYPTIAN_ARABIC)}.",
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
        status_en, status_ar, status_eg = _labels(status or "UNKNOWN")
        details.append(
            _localized(
                language,
                f"Prerequisite information is {status_en.lower()}; absence is not established.",
                f"معلومات المتطلبات السابقة {status_ar}؛ ولا يثبت ذلك غيابها.",
                f"معلومات المتطلبات السابقة {status_eg}؛ وده مش معناه إنها مش موجودة.",
            )
        )
    return details, uncertainty


_COVERAGE_GAP_STATUSES = frozenset({"UNKNOWN", "INCOMPLETE", "UNSUPPORTED"})


def _eligibility_coverage_details(
    coverage: dict[str, str],
    language: ResponseLanguage,
) -> tuple[list[str], list[str]]:
    """Confirm recorded no-rule coverage; coverage gaps go to the governance lines."""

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
        elif status in _COVERAGE_GAP_STATUSES:
            # Disclosed once in the consolidated governance "not checked" line.
            uncertainty.append(f"{kind.upper()}_COVERAGE_{status}")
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
    status_en, status_ar, status_eg = _labels(status or "UNKNOWN")
    return [
        _localized(
            language,
            f"Corequisite information is {status_en.lower()}; absence is not established.",
            f"معلومات المتطلبات المتزامنة {status_ar}؛ ولا يثبت ذلك غيابها.",
            f"معلومات المتطلبات المتزامنة {status_eg}؛ وده مش معناه إنها مش موجودة.",
        )
    ], [status or "COREQUISITES_UNKNOWN"]


def _render_expression(
    expression: Any,
    language: ResponseLanguage = ResponseLanguage.ENGLISH,
    *,
    top: bool = True,
) -> str:
    """A rule expression in words; course codes stay as they are."""

    def say(english: str, arabic: str, egyptian: str) -> str:
        if language is ResponseLanguage.EGYPTIAN_ARABIC:
            return egyptian
        if language is ResponseLanguage.ARABIC:
            return arabic
        return english

    unclear = say(
        "a requirement this page cannot show; check the bylaw",
        "متطلب لا يمكن عرضه هنا؛ راجع اللائحة",
        "متطلب مش ممكن يتعرض هنا؛ راجع اللايحة",
    )
    if not isinstance(expression, dict):
        return unclear
    kind = _string_value(expression.get("type")) or "UNSUPPORTED"
    if kind in {"AND", "OR"}:
        children = expression.get("children")
        if not isinstance(children, list) or not children:
            return unclear
        glue = say(" and ", " و", " و") if kind == "AND" else say(" or ", " أو ", " أو ")
        text = glue.join(_render_expression(child, language, top=False) for child in children)
        return text if top or len(children) == 1 else f"({text})"
    if kind == "NOT":
        return say("not ", "عدم ", "عدم ") + _render_expression(
            expression.get("operand"), language, top=False
        )
    code = _string_value(expression.get("course_code"))
    if code:
        words = {
            "COURSE_PASSED": (f"passing {code}", f"اجتياز {code}", f"النجاح في {code}"),
            "COURSE_COMPLETED": (f"completing {code}", f"إكمال {code}", f"تخليص {code}"),
            "COURSE_CURRENTLY_REGISTERED": (
                f"being registered in {code}",
                f"التسجيل الحالي في {code}",
                f"التسجيل الحالي في {code}",
            ),
            "COURSE_CONCURRENT": (
                f"taking {code} at the same time",
                f"دراسة {code} في الوقت نفسه",
                f"دراسة {code} في نفس الوقت",
            ),
        }.get(kind)
        return say(*words) if words else unclear
    value = expression.get("minimum", expression.get("maximum"))
    if _is_plain_number(value):
        n = _plain_number(value)
        words = {
            "MIN_EARNED_CREDITS": (
                f"at least {n} earned credit hours",
                f"ما لا يقل عن {n} ساعة معتمدة مكتسبة",
                f"على الأقل {n} ساعة معتمدة مكتسبة",
            ),
            "MAX_EARNED_CREDITS": (
                f"at most {n} earned credit hours",
                f"ما لا يزيد على {n} ساعة معتمدة مكتسبة",
                f"على الأكتر {n} ساعة معتمدة مكتسبة",
            ),
            "MIN_GPA": (
                f"a GPA of at least {n}",
                f"معدل تراكمي لا يقل عن {n}",
                f"معدل تراكمي على الأقل {n}",
            ),
            "MAX_GPA": (
                f"a GPA of at most {n}",
                f"معدل تراكمي لا يزيد على {n}",
                f"معدل تراكمي على الأكتر {n}",
            ),
        }.get(kind)
        if words:
            return say(*words)
    return unclear


def _requirement_code_variants(
    subject: str | None,
    code: str,
    item_type: str,
    *,
    conditional: bool,
) -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    """(primary, alternate) sentences per EN / MSA / Egyptian for a course-bound item.

    Shared by the template renderer and the composed atoms.  Course codes are
    always the exact values Planning returned.
    """

    type_en, type_ar, type_eg = _labels(item_type or "REQUIREMENT")
    type_en = type_en.lower()
    lead = f"{subject}: " if subject else ""
    if conditional:
        return (
            (
                f"For {subject}, there is a condition involving {code}: {type_en}."
                if subject
                else f"There is a condition involving {code}: {type_en}.",
                f"{lead}Planning lists a condition ({type_en}) involving {code}.",
            ),
            (
                f"بالنسبة لـ {subject} يوجد شرط يتعلق بـ {code}: {type_ar}."
                if subject
                else f"يوجد شرط يتعلق بـ {code}: {type_ar}.",
                f"{lead}يوضح محرك التخطيط شرطًا ({type_ar}) يتعلق بـ {code}.",
            ),
            (
                f"عشان تسجل {subject} في شرط مرتبط بـ {code}: {type_eg}."
                if subject
                else f"في شرط مرتبط بـ {code}: {type_eg}.",
                f"{lead}محرك التخطيط بيوضح شرط ({type_eg}) مرتبط بـ {code}.",
            ),
        )
    if (item_type or "").upper() == "COURSE_PASSED":
        return (
            (
                f"To take {subject}, you need to have passed {code} first."
                if subject
                else f"You need to have passed {code} first.",
                f"{lead}you still need to pass {code} first.",
            ),
            (
                f"لتسجيل {subject} يجب أن تكون قد نجحت في {code} أولًا."
                if subject
                else f"يجب أن تكون قد نجحت في {code} أولًا.",
                f"{lead}ما زال النجاح في {code} مطلوبًا أولًا.",
            ),
            (
                f"عشان تسجل {subject} لازم تكون نجحت في {code} الأول."
                if subject
                else f"لازم تكون نجحت في {code} الأول.",
                f"{lead}لسه مطلوب منك تنجح في {code} الأول.",
            ),
        )
    if (item_type or "").upper() == "COURSE_CONCURRENT":
        return (
            (
                f"{code} can also be taken in the same term as {subject}."
                if subject
                else f"{code} can also be taken in the same term.",
                f"{lead}taking {code} in the same term is also accepted.",
            ),
            (
                f"يمكن أيضًا تسجيل {code} في نفس الفصل مع {subject}."
                if subject
                else f"يمكن أيضًا تسجيل {code} في نفس الفصل.",
                f"{lead}يُقبل أيضًا تسجيل {code} في نفس الفصل.",
            ),
            (
                f"ينفع كمان تاخد {code} في نفس الترم مع {subject}."
                if subject
                else f"ينفع كمان تاخد {code} في نفس الترم.",
                f"{lead}ينفع كمان تاخد {code} في نفس الترم.",
            ),
        )
    return (
        (
            f"{subject} has a requirement involving {code} ({type_en})."
            if subject
            else f"There is a requirement involving {code} ({type_en}).",
            f"{lead}Planning lists a missing requirement ({type_en}) involving {code}.",
        ),
        (
            f"{subject} عليه متطلب يتعلق بـ {code} ({type_ar})."
            if subject
            else f"يوجد متطلب يتعلق بـ {code} ({type_ar}).",
            f"{lead}يوضح محرك التخطيط متطلبًا ناقصًا ({type_ar}) يتعلق بـ {code}.",
        ),
        (
            f"{subject} عليه متطلب مرتبط بـ {code} ({type_eg})."
            if subject
            else f"في متطلب مرتبط بـ {code} ({type_eg}).",
            f"{lead}محرك التخطيط بيوضح متطلب ناقص ({type_eg}) مرتبط بـ {code}.",
        ),
    )


def hour_requirement_variants(
    subject: str | None, item: dict[str, str]
) -> tuple[str, str, str] | None:
    """EN / MSA / Egyptian sentences for an earned-hours item; None for any other item."""

    need = _string_value(item.get("minimum_hours"))
    if not need:
        return None
    have = _string_value(item.get("earned_hours"))
    now = _string_value(item.get("registered_hours"))
    ar_need = ar_credit_hours(float(need))
    eg_need = ar_credit_hours(float(need), egyptian=True)
    course_en, course_ar, course_eg = (
        (subject, subject, subject) if subject else ("This course", "هذا المقرر", "المقرر ده")
    )
    en = f"{course_en} opens after at least {need} passed credit hours."
    ar = f"يُفتح {course_ar} بعد اجتياز {ar_need} على الأقل."
    eg = f"{course_eg} بيفتح بعد ما تنجح في {eg_need} على الأقل."
    if have is None:
        en += " Your record does not show your passed hours."
        ar += " سجلك لا يوضح عدد ساعاتك المجتازة."
        eg += " سجلك مش موضح عدد الساعات اللي نجحت فيها."
    else:
        en += f" Your record shows {have}."
        ar += f" سجلك يوضح {have}."
        eg += f" سجلك فيه {have}."
    if now is not None:
        en += f" Passing your courses this term ({now} {"hour" if float(now) == 1 else "hours"}) gets you there."
        ar += f" النجاح في مقررات هذا الفصل ({ar_credit_hours(float(now))}) يكمل العدد المطلوب."
        eg += f" لو نجحت في مواد الترم ده ({ar_credit_hours(float(now), egyptian=True)}) هتكمل العدد المطلوب."
    return en, ar, eg


def _requirement_detail(
    item: dict[str, str],
    language: ResponseLanguage,
    *,
    conditional: bool,
    subject: str | None = None,
) -> str:
    hours = hour_requirement_variants(subject, item)
    if hours is not None:
        return _localized(language, *hours)
    course_code = _string_value(item.get("course_code"))
    type_en, type_ar, type_eg = _labels(_string_value(item.get("type")) or "REQUIREMENT")
    item_type = type_en.lower()
    if course_code:
        en, ar, eg = _requirement_code_variants(
            subject,
            course_code,
            _string_value(item.get("type")) or "REQUIREMENT",
            conditional=conditional,
        )
        return _localized(language, en[0], ar[0], eg[0])
    return _localized(
        language,
        f"Planning reported a {item_type}; its course identity was not returned.",
        f"محرك التخطيط أرجع {type_ar}، لكن لم تُرجع هوية المقرر.",
        f"محرك التخطيط راجع {type_eg}، بس هوية المقرر مش موجودة.",
    )


def _missing_course_detail(course_code: str, language: ResponseLanguage) -> str:
    return _localized(
        language,
        f"Modeled missing course requirement: {course_code}.",
        f"متطلب مقرر محسوب غير مستوفى: {course_code}.",
        f"متطلب مقرر محسوب ناقص: {course_code}.",
    )


def _provisional_rule_variants() -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    """Caution (primary, alternate) for a positive result built on a rule still under review."""

    return (
        (
            "Note: the rule behind this result is still under formal review, so treat it as provisional.",
            "Heads-up: the rule this result relies on is still under formal review, so consider it provisional.",
        ),
        (
            "تنبيه: القاعدة التي بُنيت عليها هذه النتيجة ما زالت قيد المراجعة الرسمية، لذا اعتبرها مبدئية.",
            "تنبيه: القاعدة التي تعتمد عليها هذه النتيجة ما زالت قيد المراجعة الرسمية، لذلك فهي مبدئية.",
        ),
        (
            "تنبيه: القاعدة اللي النتيجة دي مبنية عليها لسه تحت المراجعة الرسمية، فاعتبرها مبدئية.",
            "خد بالك: القاعدة اللي النتيجة دي بتعتمد عليها لسه تحت المراجعة الرسمية، فهي مبدئية.",
        ),
    )


def _reason_is_provisional_caution(reason: str) -> bool:
    """UNAPPROVED_RULE is a caution on every result, never the reason for a refusal."""

    return reason == "UNAPPROVED_RULE"


def _reason_or_caution_detail(reason: str, language: ResponseLanguage) -> str:
    if _reason_is_provisional_caution(reason):
        en, ar, eg = _provisional_rule_variants()
        return _localized(language, en[0], ar[0], eg[0])
    return _reason_detail(reason, language)


def _reason_detail(reason: str, language: ResponseLanguage) -> str:
    english, arabic, egyptian = _labels(reason)
    return _localized(
        language,
        f"Planning reason: {english}.",
        f"سبب نتيجة التخطيط: {arabic}.",
        f"سبب نتيجة التخطيط: {egyptian}.",
    )


def _warning_detail(warning: str, language: ResponseLanguage) -> str:
    english, arabic, egyptian = _labels(warning)
    return _localized(
        language,
        f"Planning warning: {english}.",
        f"تحذير من محرك التخطيط: {arabic}.",
        f"تحذير من محرك التخطيط: {egyptian}.",
    )


def _source_verified_not_approved_detail(language: ResponseLanguage) -> str:
    return _localized(
        language,
        "The source is verified, but source verification is not the same as institutional approval.",
        "المصدر متحقق منه، لكن التحقق من المصدر لا يساوي الموافقة المؤسسية.",
        "المصدر متحقق منه، بس التحقق من المصدر مش هو نفس الموافقة المؤسسية.",
    )


def _approval_detail(status: str, language: ResponseLanguage) -> str:
    if status == "BLOCKED":
        return _localized(
            language,
            "This course record is on hold pending academic review.",
            "بيانات هذا المقرر معلّقة لحين المراجعة الأكاديمية.",
            "بيانات المادة دي لسه معلّقة لحد ما تتراجع أكاديميًا.",
        )
    english, arabic, egyptian = _labels(status)
    return _localized(
        language,
        f"The structured record reports approval state: {english}.",
        f"السجل المنظم يذكر حالة الموافقة: {arabic}.",
        f"السجل المنظم بيذكر حالة الموافقة: {egyptian}.",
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
            language, "degree audit", "حساب متطلبات التخرج", "حساب متطلبات التخرج"
        ),
        "search_official_documents": _localized(
            language,
            "official-document search",
            "البحث في الوثائق الرسمية",
            "البحث في الوثائق الرسمية",
        ),
        "check_semester_basket": _localized(
            language,
            "semester course-set check",
            "فحص مجموعة مقررات الفصل",
            "فحص مجموعة مقررات الترم",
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
    if error.code == "COURSE_NOT_FOUND" and error.tool_name == "check_semester_basket":
        return _localized(
            language,
            f"I couldn't check the plan because {course} is not in your program's data. Check the code, or ask again without it.",
            f"لم أتمكن من مراجعة الخطة لأن {course} غير موجود في بيانات برنامجك. تأكد من الكود، أو أعد السؤال بدونه.",
            f"مقدرتش أراجع الخطة عشان {course} مش موجود في بيانات برنامجك. اتأكد من الكود، أو اسأل تاني من غيره.",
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
    if error.code == "INVALID_TOOL_ARGUMENTS" and error.tool_name == "check_semester_basket":
        return _localized(
            language,
            "Please list between 1 and 8 different, valid course codes to check together; no academic decision was inferred.",
            "يرجى إدخال من 1 إلى 8 أكواد مقررات مختلفة وصحيحة لفحصها معًا؛ ولم يتم استنتاج قرار أكاديمي.",
            "اكتب من 1 لـ 8 أكواد مقررات مختلفة وصحيحة عشان نفحصها مع بعض؛ ومفيش قرار أكاديمي اتستنتج.",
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


# --------------------------------------------------------------------------
# Consolidated governance lines (max 3) shared by the template renderer and the
# composed footer so both stay on one source of truth.
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class GovernanceFlags:
    """Merged disclosure flags for every tool result in one turn."""

    non_authoritative: bool = False
    authoritative: bool = False
    registration_not_approval: bool = False
    source_verified: bool = False
    approval_states: tuple[str, ...] = ()
    human_review: bool = False
    # An eligibility or basket result is present, so "before registering" applies.
    registration_context: bool = False
    gap_offering: bool = False
    gap_load: bool = False
    gap_rules: bool = False
    gap_prerequisites: bool = False
    gap_corequisites: bool = False
    gap_requirement_set: bool = False
    gap_truncated: bool = False


def governance_flags_from_facts(facts: AdvisorAcademicFacts) -> GovernanceFlags:
    """Merge disclosure flags across all trusted facts of a turn (fail closed)."""

    non_auth = auth = registration = verified = review = False
    gaps = {
        "offering": False, "load": False, "rules": False, "prerequisites": False,
        "corequisites": False, "requirement_set": False, "truncated": False,
    }
    states: list[str] = []

    def provenance(authoritative: bool | None, citations: list[Any]) -> None:
        nonlocal non_auth, auth
        non_auth |= authoritative is False
        auth |= authoritative is True
        approval(_single_citation_state(_planning_citations(citations), "approval_status"))

    def approval(state: str | None) -> None:
        nonlocal verified
        if state == "SOURCE_VERIFIED":
            verified = True
        elif state and state not in states:
            states.append(state)

    for fact in facts.eligibility:
        gaps["rules"] |= fact.rule_set_status != "COMPLETE"
        gaps["prerequisites"] |= fact.rule_coverage.get("prerequisites") in _COVERAGE_GAP_STATUSES
        gaps["corequisites"] |= fact.rule_coverage.get("corequisites") in _COVERAGE_GAP_STATUSES
        review |= bool(fact.requires_human_review)
        provenance(fact.authoritative, fact.citations)
    for fact in facts.course_information:
        non_auth |= fact.authoritative is False
        auth |= fact.authoritative is True
        approval(_string_value(fact.course.get("approval_status")))
    for fact in facts.degree_audit:
        gaps["requirement_set"] |= fact.requirement_set_status != "COMPLETE"
        gaps["truncated"] |= bool(fact.requirements.details_truncated)
        review |= bool(fact.requires_human_review)
        provenance(fact.authoritative, fact.citations)
    for fact in facts.semester_basket:
        gaps["rules"] |= fact.coverage.get("eligibility_rules", "UNKNOWN") != "COMPLETE"
        gaps["offering"] = True
        gaps["load"] |= fact.load.policy_status != "AVAILABLE"
        gaps["truncated"] |= bool(fact.truncated)
        # An unvalidated credit load always requires human review.
        review |= bool(fact.requires_human_review) or fact.load.policy_status != "AVAILABLE"
        registration |= fact.authoritative is False
        provenance(fact.authoritative, fact.citations)
    return GovernanceFlags(
        non_authoritative=non_auth,
        authoritative=auth and not non_auth,
        registration_not_approval=registration,
        source_verified=verified,
        approval_states=tuple(states),
        human_review=review,
        registration_context=bool(facts.eligibility or facts.semester_basket),
        gap_offering=gaps["offering"],
        gap_load=gaps["load"],
        gap_rules=gaps["rules"],
        gap_prerequisites=gaps["prerequisites"],
        gap_corequisites=gaps["corequisites"],
        gap_requirement_set=gaps["requirement_set"],
        gap_truncated=gaps["truncated"],
    )


# (flag name, English, MSA Arabic, Egyptian Arabic) gap items, in fixed order.
# The offering item comes first so its wording always follows the negated
# "Not checked" header; no item states that anything was confirmed.
_GOVERNANCE_GAP_ITEMS: tuple[tuple[str, str, str, str], ...] = (
    (
        "gap_offering",
        "whether these courses are offered this semester or fit the timetable (offering and timetable data are unavailable)",
        "هل المقررات مطروحة في هذا الفصل وتناسب الجدول الدراسي (بيانات الطرح والجدول غير متاحة)",
        "إن المقررات مطروحة الترم ده ومناسبة للجدول (بيانات الطرح والجدول مش متاحة)",
    ),
    (
        "gap_load",
        "the semester credit-load limits (unavailable or not approved, so the load was not validated)",
        "حدود العبء الدراسي للفصل (غير متاحة أو غير معتمدة، لذلك لم يتم التحقق من العبء)",
        "حدود العبء الدراسي للترم (مش متاحة أو مش معتمدة، فماتحققناش من العبء)",
    ),
    (
        "gap_rules",
        "eligibility rule coverage (incomplete or unavailable; no missing rule is inferred)",
        "تغطية قواعد الأهلية (غير مكتملة أو غير متاحة؛ ولا يتم افتراض أي قاعدة مفقودة)",
        "تغطية قواعد الأهلية (ناقصة أو مش متاحة؛ ومش هنفترض قاعدة مش موجودة)",
    ),
    (
        "gap_prerequisites",
        "prerequisite rule coverage (the absence of a prerequisite rule is not established)",
        "تغطية قواعد المتطلبات السابقة (ولا يثبت ذلك عدم وجود قاعدة)",
        "تغطية قواعد المتطلبات السابقة (وده مش معناه إنه مفيش قاعدة)",
    ),
    (
        "gap_corequisites",
        "corequisite rule coverage (the absence of a corequisite rule is not established)",
        "تغطية قواعد المتطلبات المتزامنة (ولا يثبت ذلك عدم وجود قاعدة)",
        "تغطية قواعد المتطلبات المتزامنة (وده مش معناه إنه مفيش قاعدة)",
    ),
    (
        "gap_requirement_set",
        "the full requirement set (incomplete or unavailable; this is not a final graduation determination)",
        "مجموعة المتطلبات كاملة (غير مكتملة أو غير متاحة؛ وهذه ليست نتيجة تخرج نهائية)",
        "مجموعة المتطلبات كاملة (ناقصة أو مش متاحة؛ ودي مش نتيجة تخرج نهائية)",
    ),
    (
        "gap_truncated",
        "details that were shortened to fit the response limit",
        "تفاصيل تم اختصارها لتناسب حد الاستجابة",
        "تفاصيل اتختصرت عشان تناسب حد الرد",
    ),
)


def build_governance_lines(
    flags: GovernanceFlags, language: ResponseLanguage
) -> list[str]:
    """Return at most three governance lines: status, not-checked, advisor action.

    Every set flag keeps its disclosure; none is dropped for length.
    """

    lines: list[str] = []
    status: list[str] = []
    if flags.non_authoritative:
        if flags.registration_not_approval:
            status.append(
                _localized(
                    language,
                    "This is a non-authoritative modeled check, not a registration approval or final institutional approval.",
                    "هذه نتيجة محسوبة غير سلطوية، وليست موافقة على التسجيل ولا موافقة مؤسسية نهائية.",
                    "دي نتيجة محسوبة من البيانات، مش موافقة على التسجيل ومش موافقة مؤسسية نهائية.",
                )
            )
        else:
            status.append(
                _localized(
                    language,
                    "This Planning result uses non-authoritative modeled data and is not final institutional approval.",
                    "نتيجة التخطيط مبنية على بيانات محسوبة غير سلطوية وليست موافقة مؤسسية نهائية.",
                    "نتيجة التخطيط مبنية على بيانات محسوبة مش نهائية ومش موافقة مؤسسية.",
                )
            )
    elif flags.authoritative:
        status.append(
            _localized(
                language,
                "Planning marked this result authoritative.",
                "محرك التخطيط علّم هذه النتيجة باعتبارها سلطوية.",
                "محرك التخطيط معلّم النتيجة دي إنها سلطوية.",
            )
        )
    if flags.source_verified:
        status.append(_source_verified_not_approved_detail(language))
    status.extend(_approval_detail(state, language) for state in flags.approval_states)
    if status:
        lines.append(" ".join(status))

    gaps = [
        _localized(language, en, ar, eg)
        for name, en, ar, eg in _GOVERNANCE_GAP_ITEMS
        if getattr(flags, name)
    ]
    if gaps:
        lines.append(
            _localized(
                language,
                "Not checked or incomplete: " + ", ".join(gaps) + ".",
                "غير متحقق منه أو غير مكتمل: " + "، ".join(gaps) + ".",
                "اللي ماتشيكش أو ناقص: " + "، ".join(gaps) + ".",
            )
        )

    if flags.human_review:
        lines.append(
            _localized(
                language,
                "At least one part of this result requires human or advisor review; please confirm with your academic advisor"
                + (" before registering." if flags.registration_context else "."),
                "جزء واحد على الأقل من هذه النتيجة يتطلب مراجعة بشرية أو مراجعة من المرشد؛ يُرجى التأكد من المرشد الأكاديمي"
                + (" قبل التسجيل." if flags.registration_context else "."),
                "في جزء على الأقل من النتيجة دي محتاج مراجعة بشرية أو من المرشد؛ ياريت تأكد مع مرشدك الأكاديمي"
                + (" قبل التسجيل." if flags.registration_context else "."),
            )
        )
    return lines


def _deduplicate(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value.strip()))


__all__ = [
    "detect_official_approval_pressure",
    "GovernanceFlags",
    "build_governance_lines",
    "governance_flags_from_facts",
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
