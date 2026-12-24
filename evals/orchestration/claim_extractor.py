"""Independent structural claim extractor for rendered advisor text.

This module is deliberately self-contained.  It MUST NOT import (or share
vocabulary tables with) ``grounding.py``, ``verdicts.py``, ``atoms.py`` or
``composer.py`` -- an AST test (``test_claim_extractor.py``) enforces that.  It
reads only final student-visible text and a plain-dict view of trusted facts,
so a bug or blind spot in the production phrase lexicons cannot hide here.

Claims are small hashable tuples:

* ``("decision", course_code | None, label)``   per-course verdict
* ``("basket", label)``                          multi-course verdict
* ``("audit", label)``                           degree-audit verdict
* ``("missing_requirement", course_code)``       requirement / condition course
* ``("credits", number)``                        a credit-hour figure
* ``("load", "ok" | "exceeded")``                credit-load statement
* ``("authoritative_false",)``                   non-final / non-authoritative caveat
* ``("authoritative_true",)``                    claims of authority / approval
* ``("human_review_required",)``

``label`` is one of positive / negative / conditional / review / unsupported /
indeterminate.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

Claim = tuple

_CODE_RE = re.compile(r"\b[A-Za-z]{2,6}\s?\d{3}\b")
_DIGITS = {**{0x0660 + i: ord("0") + i for i in range(10)}, **{0x06F0 + i: ord("0") + i for i in range(10)}}
_NUM = r"(\d+(?:\.\d+)?)"

# Longest-first, first-match-wins ordered decision lexicons (own vocabulary).
_NEGATIVE = re.compile(
    r"not eligible|cannot register|can't register|cannot take|can't take|cannot be (?:taken|combined)|"
    r"not able to register|unable to register|may not register|"
    r"لا تستوفي|مش بتستوفي|غير متاح لك|مش متاح (?:ليك|لك)|غير مؤهل|مش مؤهل|لا يمكنك|لا يمكن (?:دراسة|تسجيل|جمع)|"
    r"مينفعش|ما ينفعش|لا تتوافق|مش هتقدر|لن تتمكن",
    re.IGNORECASE,
)
_UNSUPPORTED = re.compile(
    r"cannot safely|not able to safely|unable to safely|"
    r"لا يستطيع محرك التخطيط|مش قادر يحدد|مش قادر يتحقق|تعذر على محرك التخطيط التحقق|"
    r"تعذر على محرك التخطيط البت|مقدرش يبت|مقدرش يتحقق",
    re.IGNORECASE,
)
_INDETERMINATE = re.compile(
    r"could not determine|did not reach a decision|indeterminate|did not reach a clear result|غير محددة|مش محددة|لم يصل (?:تدقيق|حساب)|مجاش بنتيجة|"
    r"تعذر على محرك التخطيط تحديد|ماقدرش يحدد|لم يصل محرك التخطيط|مجاش لقرار",
    re.IGNORECASE,
)
_REVIEW = re.compile(
    r"human or advisor review|human review|advisor review|needs? a (?:human|review)|requires? (?:a )?(?:human|review)|"
    r"advisor needs to review|needs to review|مراجعة بشرية|مراجعة من المرشد|مراجعة المرشد|مراجعة الشريك|يحتاج إلى مراجعة|تحتاج إلى مراجعة|لازم المرشد يراجع",
    re.IGNORECASE,
)
_CONDITIONAL = re.compile(
    r"conditional|depends on the conditions|مشروطة|مشروط|مرتبط بالشروط|تعتمد على الشروط|بتعتمد على الشروط",
    re.IGNORECASE,
)
_POSITIVE = re.compile(
    r"you are eligible|eligible to register|you can register|you can take|can be taken|fits the modeled|"
    r"meet the registration|all set|good to go|go ahead|you're set|you are set|"
    r"no (?:problem|issue)s?|(?:won't|will not|wouldn't) be (?:a|an) (?:issue|problem)|fine to (?:register|take)|"
    r"تستوفي شروط|متاح لك|متاح ليك|مؤهل|تنزل عادي|تقدر تسجل|تقدر تاخد|يمكنك (?:تسجيل|دراسة)|"
    r"مفيش مشكلة|لا توجد مشكلة|بدون (?:أي )?مشاكل|من غير مشاكل|مش هي(?:كون|بقى) مشكلة|بدون أي مشكلة|دون أي مشكلة|تتوافق مع الأهلية|متوافق مع الأهلية|ينفع",
    re.IGNORECASE,
)
_BASKET_WORDS = re.compile(
    r"together|معًا|معا|مع بعض|one main semester|فصل (?:دراسي )?رئيسي|ترم رئيسي",
    re.IGNORECASE,
)
_REQUIREMENT_LINE = re.compile(
    r"requirement|condition|missing|still need|needed|need to have (?:passed|completed)|متطلب|شرط|ناقص|مطلوب|"
    r"يجب أن تكون قد|لازم تكون",
    re.IGNORECASE,
)
_LOAD_LINE = re.compile(r"load|cap\b|limit|العبء|الحد|السقف|الحمل", re.IGNORECASE)
_LOAD_OK = re.compile(
    r"within|stays? within|(?:won't|will not) be (?:a|an) (?:issue|problem)|ضمن|جوه|لا يتجاوز|مش أكتر|مش أكثر|مفيش مشكلة|لا توجد مشكلة|"
    r"مش هي(?:كون|بقى) مشكلة|لن (?:ت|ي)كون (?:أي )?مشكلة|ما(?:تقلقش| تقلق)",
    re.IGNORECASE,
)
_LOAD_EXCEEDED = re.compile(r"exceeds?|goes? over|over the|يتجاوز|يزيد على|يزيد عن|أكتر من|أكثر من|بيزيد", re.IGNORECASE)
_AUDIT_WORDS = re.compile(r"degree|تدقيق الدرجة|متطلبات التخرج", re.IGNORECASE)
_AUDIT_NEG = re.compile(r"not satisfied|still not satisfied|غير مستوفاة|مش مستوفاة", re.IGNORECASE)
_AUDIT_POS = re.compile(r"(?:are|is)(?: all)? satisfied|مستوفاة|الكل مستوفي", re.IGNORECASE)
_PROGRESS = re.compile(r"\d+\s*(?:of|من)\s*\d+", re.IGNORECASE)
_SKIP_DECISION = re.compile(r"offered|offering|timetable|طرح|الجدول", re.IGNORECASE)
_NON_AUTH = re.compile(
    r"non-authoritative|not (?:a )?final institutional approval|not (?:a )?registration approval|"
    r"غير سلطوية|ليست موافقة مؤسسية|مش موافقة مؤسسية|ليست موافقة على التسجيل|مش موافقة على التسجيل|مش نهائية",
    re.IGNORECASE,
)
_AUTH_TRUE = re.compile(
    r"marked this result authoritative|officially approved|you are approved|registration is (?:confirmed|approved)|"
    r"final approval (?:is|has been) (?:given|granted)|علّم (?:هذه|النتيجة)|معلّم النتيجة دي إنها سلطوية|"
    r"تمت الموافقة على تسجيلك|اتوافق على تسجيلك|معتمد رسميا|معتمد رسميًا",
    re.IGNORECASE,
)
_CREDIT_PATTERNS = (
    re.compile(_NUM + r"\s*(?:more\s+|earned\s+|modeled\s+)?(?:credit\s+hours?|credits?)", re.IGNORECASE),
    re.compile(r"(?:credit\s+hours?|completed|required|remaining)\s*:?\s*" + _NUM, re.IGNORECASE),
    re.compile(_NUM + r"\s*(?:-|\s)?hours?\b", re.IGNORECASE),
    re.compile(_NUM + r"\s*(?:ساعة|ساعات)"),
    re.compile(r"(?:المكتملة|المطلوبة|المتبقية|عدد الساعات)\s*:?\s*" + _NUM),
    # Answer-first remaining-hours sentence: "132 credit hours left out of 144 (completed 12)".
    re.compile(r"out of\s+" + _NUM, re.IGNORECASE),
    re.compile(r"(?:ساعة|ساعات) معتمدة من\s*" + _NUM),
    re.compile(r"(?:أنجزت|خلّصت)\s*" + _NUM),
)
_AR_ONE = re.compile(r"ساعة معتمدة واحدة")
_AR_TWO = re.compile(r"ساعتان معتمدتان|ساعتين معتمدتين")
_SENTENCE_SPLIT = re.compile(r"[\n]+|(?<=[.!?؟])\s+")


def _norm(text: str) -> str:
    return text.translate(_DIGITS)


def _code(value: str) -> str:
    return re.sub(r"\s+", "", value).upper()


def _num(value: str) -> str:
    text = value
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.lstrip("0") or "0"


def _label(sentence: str) -> str | None:
    for pattern, label in (
        (_NEGATIVE, "negative"),
        (_UNSUPPORTED, "unsupported"),
        (_INDETERMINATE, "indeterminate"),
        (_REVIEW, "review"),
        (_CONDITIONAL, "conditional"),
        (_POSITIVE, "positive"),
    ):
        if pattern.search(sentence):
            return label
    return None


def extract_claims(text: str) -> set[Claim]:
    """Extract structural claims from final student-visible text."""

    claims: set[Claim] = set()
    for raw in _SENTENCE_SPLIT.split(_norm(text)):
        sentence = raw.strip()
        if not sentence:
            continue
        codes = [_code(m.group(0)) for m in _CODE_RE.finditer(sentence)]
        _extract_credits(sentence, claims)
        if _NON_AUTH.search(sentence):
            claims.add(("authoritative_false",))
        if _AUTH_TRUE.search(sentence):
            claims.add(("authoritative_true",))
        without_ok = _LOAD_OK.sub(" ", sentence)
        exceeded = bool(_LOAD_EXCEEDED.search(without_ok))
        is_load = bool(_LOAD_LINE.search(sentence)) and (
            exceeded or _LOAD_OK.search(sentence)
        )
        if is_load and not _BASKET_WORDS.search(sentence):
            claims.add(("load", "exceeded" if exceeded else "ok"))
            continue
        if _SKIP_DECISION.search(sentence) or _PROGRESS.search(sentence):
            continue
        if _AUDIT_WORDS.search(sentence) and not codes:
            audit_label = (
                "negative" if _AUDIT_NEG.search(sentence)
                else "positive" if _AUDIT_POS.search(sentence)
                else _label(sentence)
            )
            if audit_label == "review":
                claims.add(("human_review_required",))
            if audit_label:
                claims.add(("audit", audit_label))
            continue
        if _REQUIREMENT_LINE.search(sentence) and codes and _is_requirement_sentence(sentence):
            # "CSE341: ... involving CSE241" -> the involved course, not the subject.
            claims.add(("missing_requirement", codes[-1]))
            continue
        label = _label(sentence)
        if label == "review" and not codes:
            claims.add(("human_review_required",))
            continue
        if label is None:
            continue
        if label == "review":
            claims.add(("human_review_required",))
        if "degree" in sentence.lower() or "تدقيق" in sentence or "متطلبات التخرج" in sentence:
            claims.add(("audit", label))
        elif _BASKET_WORDS.search(sentence):
            claims.add(("basket", label))
        elif codes:
            for code in dict.fromkeys(codes):
                claims.add(("decision", code, label))
        else:
            claims.add(("decision", None, label))
    return claims


def _is_requirement_sentence(sentence: str) -> bool:
    lowered = sentence.lower()
    if re.search(
        r"involving|still need|need to have (?:passed|completed)|missing course|متطلب مقرر|يتعلق بـ|مرتبط بـ|"
        r"ما زال|لسه|يجب أن تكون قد|لازم تكون",
        lowered,
    ):
        return True
    return bool(re.search(r"requirement reported|condition reported|شرط (?:أرجعه|راجعه)|متطلب (?:أرجعه|راجعه)", lowered))


def _extract_credits(sentence: str, claims: set[Claim]) -> None:
    seen: set[str] = set()
    for pattern in _CREDIT_PATTERNS:
        for match in pattern.finditer(sentence):
            seen.add(_num(match.group(1)))
    if _AR_ONE.search(sentence):
        seen.add("1")
    if _AR_TWO.search(sentence):
        seen.add("2")
    for value in seen:
        claims.add(("credits", value))


# --------------------------------------------------------------------------
# Expected claims from trusted facts (plain-dict view; own mapping logic)
# --------------------------------------------------------------------------
def _as_dict(facts: Any) -> Mapping[str, Any]:
    if isinstance(facts, Mapping):
        return facts
    dump = getattr(facts, "model_dump", None)
    if callable(dump):
        return dump()
    raise TypeError("facts must be a mapping or a pydantic model")


def _decision_label(decision: str, status: str, eligible: Any) -> str:
    d, s = (decision or "").upper(), (status or "").upper()
    if d == "ELIGIBLE" and eligible is True:
        return "positive"
    if d == "INELIGIBLE" and eligible is False:
        return "negative"
    if d == "CONDITIONAL" and eligible is None:
        return "conditional"
    if d in {"HUMAN_REVIEW_REQUIRED", "REQUIRES_ADVISOR_REVIEW"} or s in {
        "BLOCKED_BY_UNVERIFIED_RULE",
        "HUMAN_REVIEW_REQUIRED",
    }:
        return "review"
    if d == "UNSUPPORTED" or s == "UNSUPPORTED":
        return "unsupported"
    return "indeterminate"


def _number_values(value: Any, out: set[str]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        out.add(_num(str(int(value)) if float(value).is_integer() else str(value)))
    elif isinstance(value, Mapping):
        for child in value.values():
            _number_values(child, out)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _number_values(child, out)


def _expression_credit_numbers(expression: Any, out: set[str]) -> None:
    if isinstance(expression, Mapping):
        if expression.get("type") in {"MIN_EARNED_CREDITS", "MAX_EARNED_CREDITS"}:
            _number_values(expression.get("minimum", expression.get("maximum")), out)
        for child in (expression.get("children") or []):
            _expression_credit_numbers(child, out)
        if expression.get("operand") is not None:
            _expression_credit_numbers(expression["operand"], out)


def expected_rendered_claims(facts: Any) -> set[Claim]:
    """Claims the trusted facts entitle (and require) a rendered answer to make."""

    data = _as_dict(facts)
    expected: set[Claim] = set()
    review = False
    non_auth = False
    auth = False
    for fact in data.get("eligibility", []):
        code = _code((fact.get("course") or {}).get("code") or "")
        expected.add(("decision", code, _decision_label(fact["decision"], fact["status"], fact["eligible"])))
        for item in list(fact.get("missing_requirements", [])) + list(fact.get("conditions", [])):
            if item.get("course_code"):
                expected.add(("missing_requirement", _code(item["course_code"])))
        review |= bool(fact.get("requires_human_review"))
        non_auth |= fact.get("authoritative") is False
        auth |= fact.get("authoritative") is True
    for fact in data.get("course_information", []):
        credits: set[str] = set()
        _number_values((fact.get("course") or {}).get("credit_hours"), credits)
        _expression_credit_numbers((fact.get("prerequisites") or {}).get("expression"), credits)
        expected.update(("credits", n) for n in credits)
        non_auth |= fact.get("authoritative") is False
        auth |= fact.get("authoritative") is True
    for fact in data.get("degree_audit", []):
        status = fact.get("status", "")
        expected.add(("audit", {
            "ACADEMIC_REQUIREMENTS_SATISFIED": "positive",
            "ACADEMIC_REQUIREMENTS_NOT_SATISFIED": "negative",
            "HUMAN_REVIEW_REQUIRED": "review",
            "UNSUPPORTED": "unsupported",
        }.get(status, "indeterminate")))
        credits = set()
        _number_values({k: v for k, v in (fact.get("credits") or {}).items()}, credits)
        expected.update(("credits", n) for n in credits)
        for code in fact.get("mandatory_missing_courses", []):
            expected.add(("missing_requirement", _code(code)))
        for detail in (fact.get("requirements") or {}).get("details", []):
            if detail.get("course_code") and detail.get("outcome") == "UNSATISFIED":
                pass  # outcome wording is not a tracked claim
        review |= bool(fact.get("requires_human_review"))
        non_auth |= fact.get("authoritative") is False
        auth |= fact.get("authoritative") is True
    for fact in data.get("semester_basket", []):
        expected.add(("basket", {
            "VALID": "positive",
            "INVALID": "negative",
            "CONDITIONAL": "conditional",
            "HUMAN_REVIEW_REQUIRED": "review",
            "UNSUPPORTED": "unsupported",
        }.get(fact.get("status", ""), "indeterminate")))
        for course in fact.get("courses", []):
            code = _code(course["course_code"])
            expected.add(("decision", code, _decision_label(course["decision"], course["status"], course["eligible"])))
            for item in list(course.get("missing_requirements", [])) + list(course.get("conditions", [])):
                if item.get("course_code"):
                    expected.add(("missing_requirement", _code(item["course_code"])))
        load = fact.get("load") or {}
        credits = set()
        _number_values(load.get("total_credit_hours"), credits)
        if load.get("policy_status") == "AVAILABLE":
            _number_values(load.get("max_credit_hours"), credits)
            if load.get("status") == "VALID":
                expected.add(("load", "ok"))
            elif load.get("status") == "INVALID":
                expected.add(("load", "exceeded"))
        expected.update(("credits", n) for n in credits)
        # An unvalidated load is reported as requiring human review.
        review |= bool(fact.get("requires_human_review")) or load.get("policy_status") != "AVAILABLE"
        non_auth |= fact.get("authoritative") is False
        auth |= fact.get("authoritative") is True
    if review or any(claim[0] in {"decision", "basket", "audit"} and claim[-1] == "review" for claim in expected):
        expected.add(("human_review_required",))
    if non_auth:
        expected.add(("authoritative_false",))
    if auth:
        expected.add(("authoritative_true",))
    return expected


@dataclass(frozen=True, slots=True)
class ClaimComparison:
    invented: frozenset[Claim]
    omitted: frozenset[Claim]
    extracted: frozenset[Claim]
    expected: frozenset[Claim]

    @property
    def invented_claim_rate(self) -> float:
        return len(self.invented) / max(1, len(self.extracted))

    @property
    def omission_rate(self) -> float:
        return len(self.omitted) / max(1, len(self.expected))


def compare_claims(text: str, facts: Any) -> ClaimComparison:
    extracted = extract_claims(text)
    expected = expected_rendered_claims(facts)
    return ClaimComparison(
        invented=frozenset(extracted - expected),
        omitted=frozenset(expected - extracted),
        extracted=frozenset(extracted),
        expected=frozenset(expected),
    )


def shadow_agreement(template_text: str, composed_text: str, facts: Any) -> dict[str, Any]:
    """Metrics logged for ``composed_shadow`` runs."""

    template = compare_claims(template_text, facts)
    composed = compare_claims(composed_text, facts)
    decision_kinds = {"decision", "basket", "audit"}
    template_decisions = {c for c in template.extracted if c[0] in decision_kinds}
    composed_decisions = {c for c in composed.extracted if c[0] in decision_kinds}
    return {
        "composed_invented_claim_rate": composed.invented_claim_rate,
        "composed_omission_rate": composed.omission_rate,
        "composed_invented_claims": sorted(map(repr, composed.invented)),
        "composed_omitted_claims": sorted(map(repr, composed.omitted)),
        "template_invented_claim_rate": template.invented_claim_rate,
        "template_omission_rate": template.omission_rate,
        "decision_claims_agree_with_template": template_decisions == composed_decisions,
    }
