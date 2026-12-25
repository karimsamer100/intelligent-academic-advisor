"""Vetted, deterministic ``Atom`` pools for structured response composition.

An :class:`Atom` is one self-contained sentence about one trusted fact.  Every
character of student-visible composed text comes from an atom phrasing, a
vetted move phrasing (``composer.py``) or the fixed footer.  Atoms are built
only from :class:`AdvisorAcademicFacts` (never from model output) and carry the
set of course codes / numbers their source fact legitimately produced, so the
assembled text can be provenance-checked independently of how it was rendered.

Every phrasing pool below is project-reviewable data: 2-4 phrasings per
register would be ideal; structural sentences carry two.  Arabic phrasings
avoid gendered adjectives and use correct number-noun agreement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from app.orchestration.facts import (
    AdvisorAcademicFacts,
    AdvisorBasketCourseFacts,
    AdvisorCourseInformationFacts,
    AdvisorDegreeAuditFacts,
    AdvisorEligibilityFacts,
    AdvisorSemesterBasketFacts,
)
from app.orchestration.verdicts import (
    _COURSE_CODE_RE,
    _SETTLED_STATUSES,
    RenderedVerdictKind,
    ResponseLanguage,
    _basket_headline,
    _eligibility_headline,
    _eligibility_kind_values,
    _basket_load_reason_variants,
    basket_load_blocks_confirmation,
    hour_requirement_variants,
    _provisional_rule_variants,
    ar_courses,
    ar_credit_hours,
    _reason_is_provisional_caution,
    remaining_hours_variants,
    requirement_summary_variants,
    _labels,
    _requirement_code_variants,
    _mapping_list,
    _string_value,
)

Register = Literal["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC"]
REGISTERS: tuple[str, ...] = ("ENGLISH", "ARABIC", "EGYPTIAN_ARABIC")
REGISTER_PREFIX: dict[str, str] = {"ENGLISH": "en", "ARABIC": "ar", "EGYPTIAN_ARABIC": "eg"}

# Outcome polarity used by move predicates (composer.py).
POSITIVE = "positive"
NEGATIVE = "negative"
UNCERTAIN = "uncertain"
INFORMATIONAL = "informational"

_DIGIT_TABLE = {
    **{0x0660 + i: ord("0") + i for i in range(10)},
    **{0x06F0 + i: ord("0") + i for i in range(10)},
    0x066B: ord("."),
}
_NUMBER_RE = re.compile(
    r"[0-9٠-٩۰-۹]+(?:[.٫][0-9٠-٩۰-۹]+)?"
)


class AtomBuildError(ValueError):
    """Raised when facts cannot be turned into safe atoms (fail closed)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class Atom:
    atom_id: str
    fact_path: str
    required: bool
    kind: str
    variants: dict[str, str]
    literals: frozenset[str] = field(default_factory=frozenset)
    # Exact fact-bound Latin identifiers (requirement ids, catalog course
    # names) that may appear verbatim inside THIS atom's span in Arabic output.
    identifiers: frozenset[str] = field(default_factory=frozenset)
    # Answer-first atom: the composer places it before the other atoms.
    lead: bool = False
    # Caution atom: the composer places it after the other body atoms.
    trail: bool = False


@dataclass(frozen=True, slots=True)
class Literal_:
    start: int
    end: int
    kind: Literal["code", "number"]
    value: str


# --------------------------------------------------------------------------
# Literal scanning (shared by atom self-checks and post-assembly verification)
# --------------------------------------------------------------------------
def normalize_code(value: str) -> str:
    return re.sub(r"\s+", "", value).upper()


def normalize_number(value: str) -> str:
    text = value.translate(_DIGIT_TABLE)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    text = text.lstrip("0") or "0"
    if text.startswith("."):
        text = "0" + text
    return text


def scan_literals(text: str, known_codes: frozenset[str] = frozenset()) -> list[Literal_]:
    """Return every course code and number token in ``text``.

    A "word + 3 digits" match whose letters are lowercase and separated by a
    space (``"of 210"``) is an ordinary number, not a code, unless that exact
    code is known.  Everything else matching ``_COURSE_CODE_RE`` is a code.
    """

    found: list[Literal_] = []
    masked = list(text)
    for match in _COURSE_CODE_RE.finditer(text):
        raw = match.group(0)
        code = normalize_code(raw)
        letters = re.sub(r"[^A-Za-z]", "", raw)
        if (
            code not in known_codes
            and " " in raw
            and letters == letters.lower()
        ):
            continue
        found.append(Literal_(match.start(), match.end(), "code", code))
        for index in range(match.start(), match.end()):
            masked[index] = " "
    remainder = "".join(masked)
    for match in _NUMBER_RE.finditer(remainder):
        found.append(
            Literal_(
                match.start(), match.end(), "number", normalize_number(match.group(0))
            )
        )
    return sorted(found, key=lambda item: item.start)


def collect_literals(*sources: Any) -> frozenset[str]:
    """Course codes and numbers carried by fact data (not by rendered text)."""

    values: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, bool) or node is None:
            return
        if isinstance(node, (int, float)):
            values.add("n:" + normalize_number(_plain_number(node)))
        elif isinstance(node, str):
            for item in scan_literals(node, frozenset({normalize_code(node)})):
                values.add(("c:" if item.kind == "code" else "n:") + item.value)
        elif isinstance(node, dict):
            for key, child in node.items():
                walk(key)
                walk(child)
        elif isinstance(node, (list, tuple, set, frozenset)):
            for child in node:
                walk(child)
        elif hasattr(node, "model_dump"):
            walk(node.model_dump())

    for source in sources:
        walk(source)
    return frozenset(values)


def literal_key(item: Literal_) -> str:
    return ("c:" if item.kind == "code" else "n:") + item.value


def _plain_number(value: int | float) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def fmt_num(value: int | float) -> str:
    return _plain_number(value)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# --------------------------------------------------------------------------
# Arabic number-noun agreement
# --------------------------------------------------------------------------
def en_credit_hours(value: int | float) -> str:
    return f"{fmt_num(value)} credit hour" + ("" if value == 1 else "s")


def en_courses(value: int) -> str:
    return f"{value} course" + ("" if value == 1 else "s")


def _hours(reg: str, value: int | float) -> str:
    if reg == "ENGLISH":
        return en_credit_hours(value)
    return ar_credit_hours(value, egyptian=reg == "EGYPTIAN_ARABIC")


def _courses(reg: str, value: int) -> str:
    if reg == "ENGLISH":
        return en_courses(value)
    return ar_courses(value, egyptian=reg == "EGYPTIAN_ARABIC")


def _lang(reg: str) -> ResponseLanguage:
    return ResponseLanguage(reg)


def _join(reg: str, codes: list[str]) -> str:
    return ", ".join(codes) if reg == "ENGLISH" else "، ".join(codes)


def _v(
    reg: str,
    en: tuple[str, ...],
    ar: tuple[str, ...],
    eg: tuple[str, ...],
) -> dict[str, str]:
    pool = {"ENGLISH": en, "ARABIC": ar, "EGYPTIAN_ARABIC": eg}[reg]
    prefix = REGISTER_PREFIX[reg]
    return {f"{prefix}.v{index}": text for index, text in enumerate(pool, 1)}


# --------------------------------------------------------------------------
# Atom factory with a build-time provenance self-check
# --------------------------------------------------------------------------
def _atom(
    atom_id: str,
    fact_path: str,
    kind: str,
    variants: dict[str, str],
    *sources: Any,
    required: bool = True,
    identifiers: tuple[str, ...] = (),
    lead: bool = False,
    trail: bool = False,
) -> Atom:
    literals = collect_literals(*sources)
    known = frozenset(item[2:] for item in literals if item.startswith("c:"))
    for variant_id, text in variants.items():
        for item in scan_literals(text, known):
            if literal_key(item) not in literals:
                raise AtomBuildError(f"ATOM_LITERAL_UNGROUNDED:{atom_id}:{variant_id}")
    return Atom(
        atom_id=atom_id,
        fact_path=fact_path,
        required=required,
        kind=kind,
        variants=variants,
        literals=literals,
        identifiers=frozenset(i for i in identifiers if i),
        lead=lead,
        trail=trail,
    )


# --------------------------------------------------------------------------
# Outcome classification (shared with composer move predicates)
# --------------------------------------------------------------------------
def eligibility_polarity(kind: RenderedVerdictKind) -> str:
    if kind is RenderedVerdictKind.ELIGIBLE:
        return POSITIVE
    if kind is RenderedVerdictKind.INELIGIBLE:
        return NEGATIVE
    return UNCERTAIN


def _completed_variants(reg: str, code: str) -> dict[str, str]:
    """Decision sentence for a course the record already shows as passed."""

    return _v(
        reg,
        (
            f"Your record shows you already passed {code}.",
            f"According to your record, you have already passed {code}.",
        ),
        (
            f"سجلك يوضح أنك نجحت بالفعل في {code}.",
            f"وفقًا لسجلك، نجحت بالفعل في {code}.",
        ),
        (
            f"سجلك بيقول إنك نجحت في {code} خلاص.",
            f"حسب سجلك، إنت نجحت في {code} خلاص.",
        ),
    )


def _registered_variants(reg: str, code: str) -> dict[str, str]:
    """Decision sentence for a course the student is taking now."""

    return _v(
        reg,
        (
            f"You are already taking {code} this term.",
            f"According to your record, you are taking {code} this term.",
        ),
        (
            f"أنت مسجل بالفعل في {code} هذا الفصل.",
            f"وفقًا لسجلك، أنت مسجل في {code} هذا الفصل.",
        ),
        (
            f"إنت واخد {code} الترم ده خلاص.",
            f"حسب سجلك، إنت واخد {code} الترم ده.",
        ),
    )


def _course_variants(
    reg: str, kind: RenderedVerdictKind, status: str, code: str
) -> dict[str, str]:
    if status == "ALREADY_COMPLETED":
        return _completed_variants(reg, code)
    if status == "CURRENTLY_REGISTERED":
        return _registered_variants(reg, code)
    return _decision_variants(reg, kind, code)


def _decision_variants(
    reg: str, kind: RenderedVerdictKind, code: str
) -> dict[str, str]:
    """Course-decision sentences.  ``v1`` is gender-neutral wording."""

    en = {
        RenderedVerdictKind.ELIGIBLE: (
            f"Planning says you are eligible to register for {code}.",
            f"Based on the Planning result, you can register for {code}.",
        ),
        RenderedVerdictKind.INELIGIBLE: (
            f"Planning says you are not eligible to register for {code}.",
            f"Based on the Planning result, you cannot register for {code} as things stand.",
        ),
        RenderedVerdictKind.CONDITIONAL: (
            f"The registration result for {code} is conditional.",
            f"Registering for {code} depends on the conditions listed here.",
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            f"The registration result for {code} requires human or advisor review.",
            f"Registration for {code} needs a human or advisor review before anything is confirmed.",
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            f"Planning cannot safely determine registration eligibility for {code}.",
            f"Planning is not able to safely decide eligibility for {code}.",
        ),
        RenderedVerdictKind.INDETERMINATE: (
            f"Planning could not determine registration eligibility for {code}.",
            f"Planning did not reach a decision on eligibility for {code}.",
        ),
    }
    ar = {
        RenderedVerdictKind.ELIGIBLE: (
            f"وفقًا لنتيجة التخطيط، تستوفي شروط تسجيل {code}.",
            f"نتيجة التخطيط تُظهر أن تسجيل {code} متاح لك.",
        ),
        RenderedVerdictKind.INELIGIBLE: (
            f"وفقًا لنتيجة التخطيط، لا تستوفي شروط تسجيل {code}.",
            f"نتيجة التخطيط تُظهر أن تسجيل {code} غير متاح لك في الوقت الحالي.",
        ),
        RenderedVerdictKind.CONDITIONAL: (
            f"نتيجة التسجيل للمقرر {code} مشروطة.",
            f"تسجيل {code} مرتبط بالشروط الموضحة هنا.",
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            f"نتيجة التسجيل للمقرر {code} تتطلب مراجعة بشرية أو مراجعة من المرشد.",
            f"تسجيل {code} يحتاج إلى مراجعة من المرشد قبل تأكيد أي شيء.",
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            f"لا يستطيع محرك التخطيط تحديد أهلية تسجيل {code} بأمان.",
            f"تعذر على محرك التخطيط البت في تسجيل {code} بأمان.",
        ),
        RenderedVerdictKind.INDETERMINATE: (
            f"تعذر على محرك التخطيط تحديد أهلية تسجيل {code}.",
            f"لم يصل محرك التخطيط إلى قرار بشأن تسجيل {code}.",
        ),
    }
    eg = {
        RenderedVerdictKind.ELIGIBLE: (
            f"نتيجة التخطيط بتقول إنك تقدر تسجل {code}.",
            f"حسب نتيجة التخطيط، تسجيل {code} متاح ليك.",
        ),
        RenderedVerdictKind.INELIGIBLE: (
            f"نتيجة التخطيط بتقول إنك مش هتقدر تسجل {code} دلوقتي.",
            f"حسب نتيجة التخطيط، تسجيل {code} مش متاح ليك دلوقتي.",
        ),
        RenderedVerdictKind.CONDITIONAL: (
            f"نتيجة التسجيل للمقرر {code} مشروطة.",
            f"تسجيل {code} مرتبط بالشروط اللي هنا.",
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            f"نتيجة التسجيل للمقرر {code} محتاجة مراجعة بشرية أو من المرشد.",
            f"تسجيل {code} محتاج مراجعة من المرشد قبل ما أي حاجة تتأكد.",
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            f"محرك التخطيط مش قادر يحدد أهلية تسجيل {code} بأمان.",
            f"محرك التخطيط مقدرش يبت في تسجيل {code} بأمان.",
        ),
        RenderedVerdictKind.INDETERMINATE: (
            f"محرك التخطيط ماقدرش يحدد أهلية تسجيل {code}.",
            f"محرك التخطيط مجاش لقرار بخصوص تسجيل {code}.",
        ),
    }
    pools = {"ENGLISH": en, "ARABIC": ar, "EGYPTIAN_ARABIC": eg}[reg]
    chosen = pools.get(kind) or pools[RenderedVerdictKind.INDETERMINATE]
    return {
        f"{REGISTER_PREFIX[reg]}.v{i}": text for i, text in enumerate(chosen, 1)
    }


def _basket_headline_variants(
    reg: str, kind: RenderedVerdictKind, codes: list[str], *, load_reason: bool = False
) -> dict[str, str]:
    if load_reason and kind is RenderedVerdictKind.REQUIRES_HUMAN_REVIEW:
        en_v, ar_v, eg_v = _basket_load_reason_variants(codes)
        return _v(reg, en_v, ar_v, eg_v)
    joined = _join(reg, codes)
    template = _basket_headline(kind, codes, _lang(reg))
    alt_en = {
        RenderedVerdictKind.BASKET_VALID: f"Taking {joined} together in one main semester fits the modeled eligibility and credit-load limits.",
        RenderedVerdictKind.BASKET_INVALID: f"{joined} cannot be combined as proposed in one main semester, according to Planning.",
        RenderedVerdictKind.CONDITIONAL: f"Whether {joined} can be combined in one main semester depends on the conditions listed here.",
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: f"Planning could not confirm {joined} together in one main semester; an advisor needs to review this combination.",
        RenderedVerdictKind.UNSUPPORTED: f"Planning is not able to safely validate {joined} together in one main semester.",
        RenderedVerdictKind.INDETERMINATE: f"Planning did not reach a decision on combining {joined} in one main semester.",
    }
    alt_ar = {
        RenderedVerdictKind.BASKET_VALID: f"دراسة {joined} معًا في فصل رئيسي واحد تتوافق مع الأهلية وحدود العبء الدراسي المحسوبة.",
        RenderedVerdictKind.BASKET_INVALID: f"وفق نتيجة التخطيط، لا تتوافق مجموعة {joined} بالشكل المقترح في فصل رئيسي واحد.",
        RenderedVerdictKind.CONDITIONAL: f"إمكانية جمع {joined} في فصل رئيسي واحد تعتمد على الشروط الموضحة هنا.",
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: f"لم يتمكن محرك التخطيط من تأكيد {joined} معًا في فصل رئيسي واحد؛ وتحتاج هذه المجموعة إلى مراجعة المرشد.",
        RenderedVerdictKind.UNSUPPORTED: f"تعذر على محرك التخطيط التحقق بأمان من {joined} معًا في فصل رئيسي واحد.",
        RenderedVerdictKind.INDETERMINATE: f"لم يصل محرك التخطيط إلى قرار بشأن جمع {joined} في فصل رئيسي واحد.",
    }
    alt_eg = {
        RenderedVerdictKind.BASKET_VALID: f"أخد {joined} مع بعض في ترم رئيسي واحد متوافق مع الأهلية وحدود العبء الدراسي المحسوبة.",
        RenderedVerdictKind.BASKET_INVALID: f"حسب نتيجة التخطيط، {joined} مينفعش يتجمعوا بالشكل المقترح في ترم رئيسي واحد.",
        RenderedVerdictKind.CONDITIONAL: f"إمكانية جمع {joined} في ترم رئيسي واحد بتعتمد على الشروط اللي هنا.",
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: f"محرك التخطيط ماقدرش يأكد {joined} مع بعض في ترم رئيسي واحد؛ والمجموعة دي لازم المرشد يراجعها.",
        RenderedVerdictKind.UNSUPPORTED: f"محرك التخطيط مقدرش يتحقق بأمان من {joined} مع بعض في ترم رئيسي واحد.",
        RenderedVerdictKind.INDETERMINATE: f"محرك التخطيط مجاش لقرار بخصوص جمع {joined} في ترم رئيسي واحد.",
    }
    alt = {"ENGLISH": alt_en, "ARABIC": alt_ar, "EGYPTIAN_ARABIC": alt_eg}[reg]
    second = alt.get(kind, alt[RenderedVerdictKind.INDETERMINATE])
    prefix = REGISTER_PREFIX[reg]
    return {f"{prefix}.v1": template, f"{prefix}.v2": second}


# --------------------------------------------------------------------------
# Requirement / reason / warning sentences
# --------------------------------------------------------------------------
def _requirement_variants(
    reg: str, subject: str, item: dict[str, str], *, conditional: bool
) -> dict[str, str]:
    hours = hour_requirement_variants(subject, item)
    if hours is not None:
        return _v(reg, *((text,) for text in hours))
    code = _string_value(item.get("course_code"))
    type_en, type_ar, type_eg = _labels(_string_value(item.get("type")) or "REQUIREMENT")
    type_en = type_en.lower()
    if code:
        en, ar, eg = _requirement_code_variants(
            subject,
            code,
            _string_value(item.get("type")) or "REQUIREMENT",
            conditional=conditional,
        )
    else:
        en = (
            f"{subject}: Planning reported a {type_en}; its course identity was not returned.",
            f"{subject}: Planning listed a {type_en} without returning its course identity.",
        )
        ar = (
            f"{subject}: محرك التخطيط أرجع {type_ar}، لكن لم تُرجع هوية المقرر.",
            f"{subject}: ذكر محرك التخطيط {type_ar} دون إرجاع هوية المقرر.",
        )
        eg = (
            f"{subject}: محرك التخطيط راجع {type_eg}، بس هوية المقرر مش موجودة.",
            f"{subject}: محرك التخطيط ذكر {type_eg} من غير هوية المقرر.",
        )
    return _v(reg, en, ar, eg)


def _reason_variants(reg: str, reason: str, *, caution: bool = False) -> dict[str, str]:
    if caution:
        return _v(reg, *_provisional_rule_variants())
    en, ar, eg = _labels(reason)
    return _v(
        reg,
        (f"Planning reason: {en}.", f"Reason reported by Planning: {en}."),
        (f"سبب نتيجة التخطيط: {ar}.", f"السبب الذي ذكره محرك التخطيط: {ar}."),
        (f"سبب نتيجة التخطيط: {eg}.", f"السبب اللي ذكره محرك التخطيط: {eg}."),
    )


def _warning_variants(reg: str, warning: str) -> dict[str, str]:
    en, ar, eg = _labels(warning)
    return _v(
        reg,
        (f"Planning warning: {en}.", f"Warning from Planning: {en}."),
        (f"تحذير من محرك التخطيط: {ar}.", f"نبّه محرك التخطيط إلى: {ar}."),
        (f"تحذير من محرك التخطيط: {eg}.", f"محرك التخطيط نبّه على: {eg}."),
    )


def _status_variants(reg: str, status: str) -> dict[str, str] | None:
    if status == "ALREADY_COMPLETED":
        return _v(
            reg,
            (
                "You do not need to register it again. To retake it for a better grade, ask your advisor.",
                "There is no need to register it again; to retake it for a better grade, ask your advisor.",
            ),
            (
                "لا تحتاج إلى تسجيله مرة أخرى. لإعادته لتحسين الدرجة، اسأل مرشدك.",
                "لا داعي لتسجيله مرة أخرى؛ ولإعادته لتحسين الدرجة اسأل مرشدك.",
            ),
            (
                "مش محتاج تسجله تاني. لو عايز تعيده عشان تحسّن الدرجة، اسأل مرشدك.",
                "مفيش داعي تسجله تاني، ولو عايز تعيده تحسين اسأل مرشدك.",
            ),
        )
    if status == "CURRENTLY_REGISTERED":
        return _v(
            reg,
            (
                "There is no need to add it to the plan for next term unless you drop or fail it.",
                "You only need to plan it again if you drop or fail it.",
            ),
            (
                "لا حاجة إلى إضافته لخطة الفصل القادم إلا إذا انسحبت منه أو رسبت فيه.",
                "ستحتاج إلى إضافته للخطة مرة أخرى فقط إذا انسحبت منه أو رسبت فيه.",
            ),
            (
                "مش محتاج تضيفه لخطة الترم الجاي إلا لو انسحبت منه أو سقطت فيه.",
                "هتحتاج تضيفه للخطة تاني بس لو انسحبت منه أو سقطت فيه.",
            ),
        )
    if status == "BLOCKED_BY_UNVERIFIED_RULE":
        return _v(
            reg,
            (
                "A rule is not verified, so the result is not a final registration decision.",
                "Because a rule is still unverified, this is not a final registration decision.",
            ),
            (
                "توجد قاعدة غير متحقق منها، لذلك فالنتيجة ليست قرار تسجيل نهائيًا.",
                "لأن إحدى القواعد لم يتم التحقق منها بعد، فهذه ليست قرار تسجيل نهائيًا.",
            ),
            (
                "في قاعدة لسه مش متحقق منها، فدي مش نتيجة تسجيل نهائية.",
                "عشان في قاعدة لسه ماتحققش منها، فده مش قرار تسجيل نهائي.",
            ),
        )
    return None


# --------------------------------------------------------------------------
# Expression rendering for prerequisite atoms (identifiers stay course codes)
# --------------------------------------------------------------------------
def _expr_text(expression: Any, reg: str, *, top: bool = True) -> str:
    unavailable = {
        "ENGLISH": "an expression that cannot be shown safely",
        "ARABIC": "تعبير لا يمكن عرضه بأمان",
        "EGYPTIAN_ARABIC": "تعبير مش ممكن يتعرض بأمان",
    }[reg]
    if not isinstance(expression, dict):
        return unavailable
    kind = _string_value(expression.get("type")) or "UNSUPPORTED"
    if kind in {"AND", "OR"}:
        children = expression.get("children")
        if not isinstance(children, list) or not children:
            return unavailable
        glue = {
            "ENGLISH": {"AND": " and ", "OR": " or "},
            "ARABIC": {"AND": " و", "OR": " أو "},
            "EGYPTIAN_ARABIC": {"AND": " و", "OR": " أو "},
        }[reg][kind]
        text = glue.join(_expr_text(child, reg, top=False) for child in children)
        return text if top or len(children) == 1 else f"({text})"
    if kind == "NOT":
        word = {"ENGLISH": "not ", "ARABIC": "عدم ", "EGYPTIAN_ARABIC": "عدم "}[reg]
        return word + _expr_text(expression.get("operand"), reg, top=False)
    code = _string_value(expression.get("course_code"))
    course_words = {
        "COURSE_PASSED": ("passing {c}", "اجتياز {c}", "النجاح في {c}"),
        "COURSE_COMPLETED": ("completing {c}", "إكمال {c}", "تخليص {c}"),
        "COURSE_CURRENTLY_REGISTERED": (
            "being registered in {c}",
            "التسجيل الحالي في {c}",
            "التسجيل الحالي في {c}",
        ),
        "COURSE_CONCURRENT": (
            "taking {c} at the same time",
            "دراسة {c} في الوقت نفسه",
            "دراسة {c} في نفس الوقت",
        ),
    }
    if kind in course_words and code:
        template = course_words[kind][REGISTERS.index(reg)]
        return template.format(c=code)
    credit_words = {
        "MIN_EARNED_CREDITS": (
            "at least {n} earned credit hours",
            "ما لا يقل عن {n} ساعة معتمدة مكتسبة",
            "على الأقل {n} ساعة معتمدة مكتسبة",
        ),
        "MAX_EARNED_CREDITS": (
            "at most {n} earned credit hours",
            "ما لا يزيد على {n} ساعة معتمدة مكتسبة",
            "على الأكتر {n} ساعة معتمدة مكتسبة",
        ),
        "MIN_GPA": (
            "a GPA of at least {n}",
            "معدل تراكمي لا يقل عن {n}",
            "معدل تراكمي على الأقل {n}",
        ),
        "MAX_GPA": (
            "a GPA of at most {n}",
            "معدل تراكمي لا يزيد على {n}",
            "معدل تراكمي على الأكتر {n}",
        ),
    }
    if kind in credit_words:
        value = expression.get("minimum", expression.get("maximum"))
        if _is_number(value):
            return credit_words[kind][REGISTERS.index(reg)].format(n=fmt_num(value))
    return unavailable


# --------------------------------------------------------------------------
# Per-fact atom builders
# --------------------------------------------------------------------------
def _course_code(course: dict[str, Any], where: str) -> str:
    code = _string_value(course.get("code"))
    if not code:
        raise AtomBuildError(f"COURSE_IDENTITY_MISSING:{where}")
    return code


def _eligibility_atoms(
    fact: AdvisorEligibilityFacts, index: int, reg: str
) -> list[Atom]:
    path = f"eligibility[{index}]"
    base = f"elig.{fact.call_id}"
    code = _course_code(fact.course, path)
    kind = _eligibility_kind_values(fact.decision, fact.status, fact.eligible)
    atoms = [
        _atom(
            f"{base}.decision",
            f"{path}.decision",
            f"decision:{eligibility_polarity(kind)}",
            _course_variants(reg, kind, fact.status, code),
            {"code": code},
        )
    ]
    status_variants = _status_variants(reg, fact.status)
    if status_variants:
        atoms.append(
            _atom(f"{base}.status", f"{path}.status", "status", status_variants, {})
        )
    for i, item in enumerate(fact.missing_requirements):
        atoms.append(
            _atom(
                f"{base}.missing.{i}",
                f"{path}.missing_requirements[{i}]",
                "missing_requirement",
                _requirement_variants(reg, code, item, conditional=False),
                item,
                {"code": code},
            )
        )
    for i, item in enumerate(fact.conditions):
        atoms.append(
            _atom(
                f"{base}.condition.{i}",
                f"{path}.conditions[{i}]",
                "condition",
                _requirement_variants(reg, code, item, conditional=True),
                item,
                {"code": code},
            )
        )
    for i, reason in enumerate(fact.reasons):
        if reason == fact.status and reason in _SETTLED_STATUSES:
            continue  # the decision sentence already says it
        atoms.append(
            _atom(
                f"{base}.reason.{i}",
                f"{path}.reasons[{i}]",
                "reason",
                _reason_variants(
                    reg,
                    reason,
                    caution=_reason_is_provisional_caution(reason),
                ),
                {},
                trail=_reason_is_provisional_caution(reason),
            )
        )
    for i, warning in enumerate(fact.warnings):
        atoms.append(
            _atom(
                f"{base}.warning.{i}",
                f"{path}.warnings[{i}]",
                "warning",
                _warning_variants(reg, warning),
                {},
            )
        )
    return atoms


def _course_information_atoms(
    fact: AdvisorCourseInformationFacts, index: int, reg: str
) -> list[Atom]:
    path = f"course_information[{index}]"
    base = f"info.{fact.call_id}"
    code = _course_code(fact.course, path)
    name = _string_value(fact.course.get("name"))
    if name and reg == "ENGLISH":
        identity = _v(
            reg,
            (f"Course: {code} — {name}.", f"{code} is the course {name}."),
            (),
            (),
        )
    elif name:
        identity = _v(
            reg,
            (),
            (f"المقرر: {code} — {name}.", f"المعلومات التالية عن المقرر {code} — {name}."),
            (f"المقرر: {code} — {name}.", f"المعلومات دي عن المقرر {code} — {name}."),
        )
    else:
        identity = _v(
            reg,
            (f"Course: {code}.", f"This is about the course {code}."),
            (f"المقرر: {code}.", f"المعلومات التالية عن المقرر {code}."),
            (f"المقرر: {code}.", f"المعلومات دي عن المقرر {code}."),
        )
    atoms = [
        _atom(
            f"{base}.identity",
            f"{path}.course",
            "course_identity",
            identity,
            fact.course,
            identifiers=(name,) if name else (),
        )
    ]
    credit_hours = fact.course.get("credit_hours")
    if _is_number(credit_hours):
        n = fmt_num(credit_hours)
        atoms.append(
            _atom(
                f"{base}.credits",
                f"{path}.course.credit_hours",
                "credits",
                _v(
                    reg,
                    (
                        f"Credit hours: {n}.",
                        f"It carries {en_credit_hours(credit_hours)}.",
                    ),
                    (
                        f"عدد الساعات: {n}.",
                        f"يبلغ وزن المقرر {ar_credit_hours(credit_hours)}.",
                    ),
                    (
                        f"عدد الساعات: {n}.",
                        f"المقرر ده وزنه {ar_credit_hours(credit_hours, egyptian=True)}.",
                    ),
                ),
                {"credit_hours": credit_hours},
            )
        )
    atoms.extend(_prerequisite_atoms(fact, path, base, reg))
    atoms.extend(_corequisite_atoms(fact, path, base, reg))
    return atoms


def _prerequisite_atoms(
    fact: AdvisorCourseInformationFacts, path: str, base: str, reg: str
) -> list[Atom]:
    payload = fact.prerequisites
    status = fact.coverage.get("prerequisites") or "UNKNOWN"
    expressions: list[Any] = []
    if payload.get("expression") is not None:
        expressions.append(payload["expression"])
    for rule in _mapping_list(payload.get("rules")):
        if rule.get("expression") is not None and rule["expression"] not in expressions:
            expressions.append(rule["expression"])
    src = f"{path}.prerequisites"
    if status == "COMPLETE_NO_RULES" and not expressions:
        return [
            _atom(
                f"{base}.prereq.none",
                src,
                "prerequisites",
                _v(
                    reg,
                    (
                        "Prerequisites: none. A recorded academic source review confirms that no prerequisite rule exists.",
                        "There are no prerequisites; a recorded academic source review confirms no prerequisite rule exists.",
                    ),
                    (
                        "المتطلبات السابقة: لا يوجد. مراجعة أكاديمية مسجلة للمصدر تؤكد عدم وجود قاعدة متطلبات سابقة.",
                        "لا توجد متطلبات سابقة؛ وتؤكد ذلك مراجعة أكاديمية مسجلة للمصدر.",
                    ),
                    (
                        "المتطلبات السابقة: مفيش. مراجعة أكاديمية مسجلة للمصدر بتأكد إنه مفيش قاعدة متطلبات سابقة.",
                        "مفيش متطلبات سابقة؛ ومراجعة أكاديمية مسجلة للمصدر بتأكد ده.",
                    ),
                ),
                payload,
            )
        ]
    if status == "COMPLETE" and expressions:
        atoms = []
        for i, expression in enumerate(expressions):
            e = _expr_text(expression, reg)
            atoms.append(
                _atom(
                    f"{base}.prereq.expr.{i}",
                    f"{src}.expression[{i}]",
                    "prerequisites",
                    _v(
                        reg,
                        (f"Prerequisite requirement: {e}.", f"To register you need: {e}."),
                        (f"المتطلب السابق: {e}.", f"للتسجيل يلزم: {e}."),
                        (f"المتطلب السابق: {e}.", f"عشان تسجل لازم: {e}."),
                    ),
                    expression,
                )
            )
        return atoms
    if status == "COMPLETE":
        return [
            _atom(
                f"{base}.prereq.noexpr",
                src,
                "prerequisites",
                _v(
                    reg,
                    (
                        "Prerequisite coverage is marked complete, but no expression was returned; no absence is inferred.",
                        "Prerequisites are marked complete without a returned expression, so nothing is assumed about them.",
                    ),
                    (
                        "تغطية المتطلبات السابقة معلّمة كمكتملة، لكن لم يُرجع تعبير؛ ولا يتم افتراض غيابها.",
                        "المتطلبات السابقة معلّمة كمكتملة دون تعبير مُرجع، لذلك لا يُفترض شيء بشأنها.",
                    ),
                    (
                        "تغطية المتطلبات السابقة مكتوب إنها كاملة، لكن مفيش تعبير راجع؛ ومش هنفترض إنها مش موجودة.",
                        "المتطلبات السابقة مكتوب إنها كاملة من غير تعبير راجع، فمش هنفترض حاجة عنها.",
                    ),
                ),
                payload,
            )
        ]
    en, ar, eg = _labels(status)
    return [
        _atom(
            f"{base}.prereq.coverage",
            src,
            "prerequisites",
            _v(
                reg,
                (
                    f"Prerequisite information is {en.lower()}; absence is not established.",
                    f"Prerequisite information is {en.lower()}, so it cannot be assumed there are none.",
                ),
                (
                    f"معلومات المتطلبات السابقة {ar}؛ ولا يثبت ذلك غيابها.",
                    f"معلومات المتطلبات السابقة {ar}، فلا يمكن افتراض عدم وجودها.",
                ),
                (
                    f"معلومات المتطلبات السابقة {eg}؛ وده مش معناه إنها مش موجودة.",
                    f"معلومات المتطلبات السابقة {eg}، فمش هنفترض إنها مش موجودة.",
                ),
            ),
            {},
        )
    ]


def _corequisite_atoms(
    fact: AdvisorCourseInformationFacts, path: str, base: str, reg: str
) -> list[Atom]:
    payload = fact.corequisites
    rules = _mapping_list(payload.get("rules"))
    status = fact.coverage.get("corequisites") or "UNKNOWN"
    src = f"{path}.corequisites"
    if status == "COMPLETE_NO_RULES" and not rules:
        variants = _v(
            reg,
            (
                "Corequisites: none. A recorded academic source review confirms that no corequisite rule exists.",
                "There are no corequisites; a recorded academic source review confirms no corequisite rule exists.",
            ),
            (
                "المتطلبات المتزامنة: لا يوجد. مراجعة أكاديمية مسجلة للمصدر تؤكد عدم وجود قاعدة متطلبات متزامنة.",
                "لا توجد متطلبات متزامنة؛ وتؤكد ذلك مراجعة أكاديمية مسجلة للمصدر.",
            ),
            (
                "المتطلبات المتزامنة: مفيش. مراجعة أكاديمية مسجلة للمصدر بتأكد إنه مفيش قاعدة متطلبات متزامنة.",
                "مفيش متطلبات متزامنة؛ ومراجعة أكاديمية مسجلة للمصدر بتأكد ده.",
            ),
        )
        return [_atom(f"{base}.coreq", src, "corequisites", variants, payload)]
    if status == "AVAILABLE" and rules:
        variants = _v(
            reg,
            (
                "Corequisite information is available in the structured result.",
                "The structured result includes corequisite information.",
            ),
            (
                "معلومات المتطلبات المتزامنة متاحة في النتيجة المنظمة.",
                "تتضمن النتيجة المنظمة معلومات عن المتطلبات المتزامنة.",
            ),
            (
                "معلومات المتطلبات المتزامنة متاحة في النتيجة المنظمة.",
                "النتيجة المنظمة فيها معلومات عن المتطلبات المتزامنة.",
            ),
        )
        return [_atom(f"{base}.coreq", src, "corequisites", variants, payload)]
    en, ar, eg = _labels(status)
    variants = _v(
        reg,
        (
            f"Corequisite information is {en.lower()}; absence is not established.",
            f"Corequisite information is {en.lower()}, so it cannot be assumed there are none.",
        ),
        (
            f"معلومات المتطلبات المتزامنة {ar}؛ ولا يثبت ذلك غيابها.",
            f"معلومات المتطلبات المتزامنة {ar}، فلا يمكن افتراض عدم وجودها.",
        ),
        (
            f"معلومات المتطلبات المتزامنة {eg}؛ وده مش معناه إنها مش موجودة.",
            f"معلومات المتطلبات المتزامنة {eg}، فمش هنفترض إنها مش موجودة.",
        ),
    )
    return [_atom(f"{base}.coreq", src, "corequisites", variants, {})]


_AUDIT_KIND = {
    "ACADEMIC_REQUIREMENTS_SATISFIED": RenderedVerdictKind.REQUIREMENTS_SATISFIED,
    "ACADEMIC_REQUIREMENTS_NOT_SATISFIED": RenderedVerdictKind.REQUIREMENTS_NOT_SATISFIED,
    "HUMAN_REVIEW_REQUIRED": RenderedVerdictKind.REQUIRES_HUMAN_REVIEW,
    "UNSUPPORTED": RenderedVerdictKind.UNSUPPORTED,
    "INDETERMINATE": RenderedVerdictKind.INDETERMINATE,
}


def audit_kind(status: str) -> RenderedVerdictKind:
    return _AUDIT_KIND.get(status, RenderedVerdictKind.INDETERMINATE)


def audit_polarity(kind: RenderedVerdictKind) -> str:
    if kind is RenderedVerdictKind.REQUIREMENTS_SATISFIED:
        return POSITIVE
    if kind is RenderedVerdictKind.REQUIREMENTS_NOT_SATISFIED:
        return NEGATIVE
    return UNCERTAIN


def _audit_headline(reg: str, kind: RenderedVerdictKind) -> dict[str, str]:
    table = {
        RenderedVerdictKind.REQUIREMENTS_SATISFIED: (
            ("The modeled degree-audit requirements are satisfied.", "According to the degree audit, the modeled requirements are all satisfied."),
            ("متطلبات التخرج المحسوبة مستوفاة.", "وفق حساب متطلبات التخرج، جميع المتطلبات المحسوبة مستوفاة."),
            ("متطلبات التخرج المحسوبة مستوفاة.", "حسب حساب متطلبات التخرج، كل المتطلبات المحسوبة مستوفاة."),
        ),
        RenderedVerdictKind.REQUIREMENTS_NOT_SATISFIED: (
            ("The modeled degree-audit requirements are not satisfied.", "According to the degree audit, some modeled requirements are still not satisfied."),
            ("متطلبات التخرج المحسوبة غير مستوفاة.", "وفق حساب متطلبات التخرج، لا تزال بعض المتطلبات المحسوبة غير مستوفاة."),
            ("متطلبات التخرج المحسوبة مش مستوفاة.", "حسب حساب متطلبات التخرج، لسه فيه متطلبات محسوبة مش مستوفاة."),
        ),
        RenderedVerdictKind.REQUIRES_HUMAN_REVIEW: (
            ("The degree-audit result requires human review.", "The degree-audit result needs a human review before it can be relied on."),
            ("نتيجة حساب متطلبات التخرج تتطلب مراجعة بشرية.", "نتيجة حساب متطلبات التخرج تحتاج إلى مراجعة بشرية قبل الاعتماد عليها."),
            ("نتيجة حساب متطلبات التخرج محتاجة مراجعة بشرية.", "نتيجة حساب متطلبات التخرج لازم تتراجع بشريًا قبل الاعتماد عليها."),
        ),
        RenderedVerdictKind.UNSUPPORTED: (
            ("Planning cannot safely complete this degree audit.", "Planning is not able to safely finish this degree audit."),
            ("لا يستطيع محرك التخطيط إكمال حساب متطلبات التخرج بأمان.", "تعذر على محرك التخطيط إنهاء حساب متطلبات التخرج بأمان."),
            ("محرك التخطيط مش قادر يكمل حساب متطلبات التخرج بأمان.", "محرك التخطيط مقدرش يخلص حساب متطلبات التخرج بأمان."),
        ),
        RenderedVerdictKind.INDETERMINATE: (
            ("The degree-audit result is indeterminate.", "The degree audit did not reach a clear result."),
            ("نتيجة حساب متطلبات التخرج غير محددة.", "لم يصل حساب متطلبات التخرج إلى نتيجة واضحة."),
            ("نتيجة حساب متطلبات التخرج مش محددة.", "حساب متطلبات التخرج مجاش بنتيجة واضحة."),
        ),
    }
    en, ar, eg = table[kind]
    return _v(reg, en, ar, eg)


def _degree_audit_atoms(
    fact: AdvisorDegreeAuditFacts, index: int, reg: str
) -> list[Atom]:
    path = f"degree_audit[{index}]"
    base = f"audit.{fact.call_id}"
    kind = audit_kind(fact.status)
    atoms = [
        _atom(
            f"{base}.status",
            f"{path}.status",
            f"decision:{audit_polarity(kind)}",
            _audit_headline(reg, kind),
            {},
        )
    ]
    for key, label in (("completed", "completed"), ("required", "required"), ("remaining", "remaining")):
        value = fact.credits.get(key)
        if not _is_number(value):
            continue
        n = fmt_num(value)
        egy = reg == "EGYPTIAN_ARABIC"
        texts = {
            "completed": (
                (f"Completed credit hours: {n}.", f"You have completed {en_credit_hours(value)} in the modeled audit."),
                (f"الساعات المكتملة: {ar_credit_hours(value)}.", f"المكتمل حتى الآن في الحساب من سجلك: {ar_credit_hours(value)}."),
                (f"الساعات المكتملة: {ar_credit_hours(value, egyptian=egy)}.", f"المكتمل لحد دلوقتي في الحساب من سجلك: {ar_credit_hours(value, egyptian=egy)}."),
            ),
            "required": (
                (f"Required credit hours: {n}.", f"The modeled requirements total {en_credit_hours(value)}."),
                (f"الساعات المطلوبة: {ar_credit_hours(value)}.", f"مجموع المتطلبات المحسوبة: {ar_credit_hours(value)}."),
                (f"الساعات المطلوبة: {ar_credit_hours(value, egyptian=egy)}.", f"مجموع المتطلبات المحسوبة: {ar_credit_hours(value, egyptian=egy)}."),
            ),
            "remaining": (
                (f"Remaining credit hours: {n}.", f"{en_credit_hours(value)} remain in the modeled audit.".capitalize()),
                (f"الساعات المتبقية: {ar_credit_hours(value)}.", f"المتبقي في الحساب من سجلك: {ar_credit_hours(value)}."),
                (f"الساعات المتبقية: {ar_credit_hours(value, egyptian=egy)}.", f"المتبقي في الحساب من سجلك: {ar_credit_hours(value, egyptian=egy)}."),
            ),
        }[key]
        atoms.append(
            _atom(
                f"{base}.credits.{key}",
                f"{path}.credits.{key}",
                "credits",
                _v(reg, *texts),
                {key: value},
            )
        )
    summary = fact.requirements
    x, y = summary.satisfied_count, summary.total_count
    sum_en, sum_ar, sum_eg = requirement_summary_variants(x, y, summary.details)
    atoms.append(
        _atom(
            f"{base}.progress",
            f"{path}.requirements",
            "requirement_summary",
            _v(reg, sum_en, sum_ar, sum_eg),
            {
                "satisfied": x,
                "total": y,
                "counts": _requirement_count_values(summary.details),
            },
        )
    )
    for i, code in enumerate(fact.mandatory_missing_courses):
        atoms.append(
            _atom(
                f"{base}.missing.{i}",
                f"{path}.mandatory_missing_courses[{i}]",
                "missing_requirement",
                _v(
                    reg,
                    (
                        f"Modeled missing course requirement: {code}.",
                        f"You still need {code} according to the modeled requirements.",
                    ),
                    (
                        f"متطلب مقرر محسوب غير مستوفى: {code}.",
                        f"ما زال {code} مطلوبًا وفق المتطلبات المحسوبة.",
                    ),
                    (
                        f"متطلب مقرر محسوب ناقص: {code}.",
                        f"لسه {code} مطلوب حسب المتطلبات المحسوبة.",
                    ),
                ),
                {"code": code},
            )
        )
    for i, detail in enumerate(summary.details):
        if not detail.course_code:
            continue
        en, ar, eg = _labels(detail.outcome)
        review = detail.requires_human_review
        subject = detail.course_code
        en_text = f"Requirement {subject}: {en}" + ("; human review is required" if review else "") + "."
        en_alt = f"{subject} — {en}" + (" (human review required)" if review else "") + "."
        ar_subject = f"المتطلب {subject}"
        ar_alt = f"{subject} — {ar}" + (" (يتطلب مراجعة بشرية)" if review else "") + "."
        eg_alt = f"{subject} — {eg}" + (" (محتاج مراجعة بشرية)" if review else "") + "."
        atoms.append(
            _atom(
                f"{base}.req.{i}",
                f"{path}.requirements.details[{i}]",
                "requirement_detail",
                _v(
                    reg,
                    (en_text, en_alt),
                    (f"{ar_subject}: {ar}" + ("؛ يتطلب مراجعة بشرية" if review else "") + ".", ar_alt),
                    (f"{ar_subject}: {eg}" + ("؛ محتاج مراجعة بشرية" if review else "") + ".", eg_alt),
                ),
                {"id": detail.id, "course_code": detail.course_code},
            )
        )
    for i, warning in enumerate(fact.warnings):
        atoms.append(
            _atom(
                f"{base}.warning.{i}",
                f"{path}.warnings[{i}]",
                "warning",
                _warning_variants(reg, warning),
                {},
            )
        )
    return atoms


def _requirement_count_values(details: list[Any]) -> list[int]:
    """Counts shown in the requirement summary sentence (literal grounding)."""

    counts: dict[str, int] = {}
    for detail in details:
        if detail.outcome == "UNSATISFIED":
            key = "unsatisfied"
        elif detail.requires_human_review:
            key = "review"
        elif detail.outcome != "SATISFIED":
            key = detail.outcome
        else:
            continue
        counts[key] = counts.get(key, 0) + 1
    return list(counts.values())


def lead_remaining_atoms(
    atoms: list[Atom], facts: AdvisorAcademicFacts, register: str
) -> list[Atom]:
    """Answer-first remaining-hours atom(s) for audits, replacing the credit atoms
    that it restates.  Uses only modeled numbers; never computes one."""

    out = list(atoms)
    for index, fact in enumerate(facts.degree_audit):
        base = f"audit.{fact.call_id}"
        mode, (en, ar, eg) = remaining_hours_variants(fact.credits)  # type: ignore[misc]
        restated = {
            "full": {f"{base}.credits.{key}" for key in ("completed", "required", "remaining")},
            "partial": {f"{base}.credits.remaining"},
            "unavailable": set(),
        }[mode]
        out = [a for a in out if a.atom_id not in restated]
        sources = {
            key: fact.credits.get(key)
            for key in ("completed", "required", "remaining")
            if _is_number(fact.credits.get(key))
        }
        lead = _atom(
            f"{base}.credits.lead",
            f"degree_audit[{index}].credits",
            "credits_lead",
            _v(register, en, ar, eg),
            sources,
            lead=True,
        )
        out.append(lead)
    return out


def _basket_load_variants(
    reg: str, fact: AdvisorSemesterBasketFacts
) -> dict[str, str]:
    load = fact.load
    count = load.course_count
    total = load.total_credit_hours
    egy = reg == "EGYPTIAN_ARABIC"
    if _is_number(total):
        en_p = f"{en_credit_hours(total)} across {en_courses(count)}"
        ar_p = f"{ar_credit_hours(total, egyptian=egy)} موزعة على {ar_courses(count)}"
        eg_p = f"{ar_credit_hours(total, egyptian=True)} على {ar_courses(count)}"
    else:
        en_p = f"{en_courses(count)} with unknown total credit hours"
        ar_p = f"{ar_courses(count)} بإجمالي ساعات غير معروف"
        eg_p = f"{ar_courses(count)} وإجمالي الساعات مش معروف"
    if load.policy_status != "AVAILABLE":
        return _v(
            reg,
            (f"Proposed load: {en_p}.", f"The proposed load is {en_p}."),
            (f"العبء المقترح: {ar_p}.", f"يبلغ العبء المقترح {ar_p}."),
            (f"العبء المقترح: {eg_p}.", f"العبء المقترح هو {eg_p}."),
        )
    limit_en = limit_ar = limit_eg = ""
    if load.max_credit_hours is not None and load.max_course_count is not None:
        limit_en = (
            f" the modeled limit of {en_credit_hours(load.max_credit_hours)} or "
            f"{en_courses(load.max_course_count)}, whichever is greater"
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
        return _v(
            reg,
            (
                f"Credit-load check: {en_p} is within{limit_en}.",
                f"The proposed load of {en_p} stays within{limit_en}.",
            ),
            (
                f"فحص العبء الدراسي: {ar_p} ضمن{limit_ar}.",
                f"العبء المقترح وهو {ar_p} لا يتجاوز{limit_ar}.",
            ),
            (
                f"فحص العبء الدراسي: {eg_p} جوه{limit_eg}.",
                f"العبء المقترح وهو {eg_p} مش أكتر من{limit_eg}.",
            ),
        )
    if load.status == "INVALID":
        return _v(
            reg,
            (
                f"Credit-load check: {en_p} exceeds{limit_en}.",
                f"The proposed load of {en_p} goes over{limit_en}.",
            ),
            (
                f"فحص العبء الدراسي: {ar_p} يتجاوز{limit_ar}.",
                f"العبء المقترح وهو {ar_p} يزيد على{limit_ar}.",
            ),
            (
                f"فحص العبء الدراسي: {eg_p} أكتر من{limit_eg}.",
                f"العبء المقترح وهو {eg_p} بيزيد عن{limit_eg}.",
            ),
        )
    labels = [_labels(reason) for reason in load.reasons] or [_labels("UNKNOWN")]
    en_l = ", ".join(label[0].lower() for label in labels)
    ar_l = "، ".join(label[1] for label in labels)
    eg_l = "، ".join(label[2] for label in labels)
    return _v(
        reg,
        (
            f"Credit-load check could not be completed for {en_p}: {en_l}.",
            f"The credit-load check for {en_p} could not be completed: {en_l}.",
        ),
        (
            f"تعذر إكمال فحص العبء الدراسي لـ {ar_p}: {ar_l}.",
            f"لم يكتمل فحص العبء الدراسي لـ {ar_p}: {ar_l}.",
        ),
        (
            f"فحص العبء الدراسي ماكملش لـ {eg_p}: {eg_l}.",
            f"فحص العبء الدراسي لـ {eg_p} ماتمش: {eg_l}.",
        ),
    )


_BASKET_KIND = {
    "VALID": RenderedVerdictKind.BASKET_VALID,
    "INVALID": RenderedVerdictKind.BASKET_INVALID,
    "CONDITIONAL": RenderedVerdictKind.CONDITIONAL,
    "HUMAN_REVIEW_REQUIRED": RenderedVerdictKind.REQUIRES_HUMAN_REVIEW,
    "UNSUPPORTED": RenderedVerdictKind.UNSUPPORTED,
}


def basket_kind(status: str) -> RenderedVerdictKind:
    return _BASKET_KIND.get(status, RenderedVerdictKind.INDETERMINATE)


def basket_polarity(fact: AdvisorSemesterBasketFacts) -> str:
    kind = basket_kind(fact.status)
    if kind is RenderedVerdictKind.BASKET_VALID:
        return POSITIVE
    if kind is RenderedVerdictKind.BASKET_INVALID:
        return NEGATIVE
    return UNCERTAIN


def _basket_atoms(
    fact: AdvisorSemesterBasketFacts, index: int, reg: str
) -> list[Atom]:
    path = f"semester_basket[{index}]"
    base = f"basket.{fact.call_id}"
    codes: list[str] = []
    for position, course in enumerate(fact.courses):
        codes.append(_course_code({"code": course.course_code}, f"{path}.courses[{position}]"))
    atoms = [
        _atom(
            f"{base}.status",
            f"{path}.status",
            f"decision:{basket_polarity(fact)}",
            _basket_headline_variants(
                reg,
                basket_kind(fact.status),
                codes,
                load_reason=basket_load_blocks_confirmation(fact),
            ),
            {"codes": codes},
        )
    ]
    reasons: list[str] = []
    for position, course in enumerate(fact.courses):
        atoms.extend(_basket_course_atoms(course, position, f"{path}.courses[{position}]", base, reg))
        reasons.extend(
            r for r in course.reasons if not (r == course.status and r in _SETTLED_STATUSES)
        )
    for i, reason in enumerate(dict.fromkeys(reasons)):
        atoms.append(
            _atom(
                f"{base}.reason.{i}",
                f"{path}.courses[].reasons[{i}]",
                "reason",
                _reason_variants(
                    reg, reason, caution=_reason_is_provisional_caution(reason)
                ),
                {},
                trail=_reason_is_provisional_caution(reason),
            )
        )
    atoms.append(
        _atom(
            f"{base}.load",
            f"{path}.load",
            "load",
            _basket_load_variants(reg, fact),
            fact.load,
        )
    )
    return atoms


def _basket_course_atoms(
    course: AdvisorBasketCourseFacts,
    position: int,
    path: str,
    base: str,
    reg: str,
) -> list[Atom]:
    code = course.course_code
    kind = _eligibility_kind_values(course.decision, course.status, course.eligible)
    atoms = [
        _atom(
            f"{base}.course.{position}.decision",
            f"{path}.decision",
            f"decision:{eligibility_polarity(kind)}",
            _course_variants(reg, kind, course.status, code),
            {"code": code},
        )
    ]
    for i, item in enumerate(course.missing_requirements):
        atoms.append(
            _atom(
                f"{base}.course.{position}.missing.{i}",
                f"{path}.missing_requirements[{i}]",
                "missing_requirement",
                _requirement_variants(reg, code, item, conditional=False),
                item,
                {"code": code},
            )
        )
    for i, item in enumerate(course.conditions):
        atoms.append(
            _atom(
                f"{base}.course.{position}.condition.{i}",
                f"{path}.conditions[{i}]",
                "condition",
                _requirement_variants(reg, code, item, conditional=True),
                item,
                {"code": code},
            )
        )
    return atoms


def build_atoms(facts: AdvisorAcademicFacts, register: str) -> list[Atom]:
    """Build every atom for the composed tools in ``facts`` (single register).

    Raises :class:`AtomBuildError` if any fact cannot be represented safely.
    Every atom is ``required=True``: no fact can be silently omitted.
    """

    if register not in REGISTERS:
        raise AtomBuildError("UNSUPPORTED_REGISTER")
    atoms: list[Atom] = []
    for i, fact in enumerate(facts.eligibility):
        atoms.extend(_eligibility_atoms(fact, i, register))
    for i, fact in enumerate(facts.course_information):
        atoms.extend(_course_information_atoms(fact, i, register))
    for i, fact in enumerate(facts.degree_audit):
        atoms.extend(_degree_audit_atoms(fact, i, register))
    for i, fact in enumerate(facts.semester_basket):
        atoms.extend(_basket_atoms(fact, i, register))
    seen: set[str] = set()
    for atom in atoms:
        if atom.atom_id in seen:
            raise AtomBuildError(f"DUPLICATE_ATOM_ID:{atom.atom_id}")
        seen.add(atom.atom_id)
    return atoms
