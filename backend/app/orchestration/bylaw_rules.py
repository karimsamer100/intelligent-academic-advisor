"""Bylaw questions answered in full from approved rules: the hour table, training weeks.

The document search returned the hour table cut after its first line, and the training
weeks of two regulations side by side. Both are approved rules in the academic data.
"""

from __future__ import annotations

import re

from app.orchestration.text_match import any_phrase, normalize, pick
from app.orchestration.verdicts import ResponseLanguage, ar_courses, ar_credit_hours
from app.planning.domain.semester import LoadBand

_CLAIMED_GPA = re.compile(r"(?<!\w)(?:c?gpa|(?:ال)?معدل\w*)(?: [^\W\d]\w*){0,3} ([0-4](?: \d{1,2})?)(?!\w)")
_TRAINING = any_phrase(r"(?:field |summer |industrial )?training", r"(?:ال|لل)?تدريب(?: (?:ال)?(?:ميداني|صيفي))?")
_DURATION = any_phrase(
    r"weeks?|how long|duration|how many|period", r"كام|(?:ال)?(?:اسبوع|اسابيع)|مدته|مدة|مده|قد ايه"
)
_ASKS_MORE = any_phrase(
    r"when|start|where|how do|how can|apply|register|conditions?|which|left|remaining|did|have i|completed",
    r"امتي|متي|ابدا|يبدا|فين|اين|ازاي|كيف|شروط|اقدم|فاضل\w*|باقي\w*|خلصت",
)


def claimed_gpa(message: str) -> float | None:
    """A GPA the student wrote, such as "with a GPA of 3.4"; dots become spaces."""

    match = _CLAIMED_GPA.search(normalize(message))
    if match is None:
        return None
    value = float(match.group(1).replace(" ", "."))
    return value if value <= 4 else None


def _amount(band: LoadBand, language: ResponseLanguage) -> str:
    egyptian = language is ResponseLanguage.EGYPTIAN_ARABIC
    hours = ar_credit_hours(band.max_credit_hours, egyptian=egyptian)
    ar = f"{hours} أو {ar_courses(band.max_course_count, egyptian=egyptian)}"
    return pick(
        language,
        f"{band.max_credit_hours:g} credit hours or {band.max_course_count} courses",
        ar,
        ar,
    )


def _band_line(band: LoadBand, language: ResponseLanguage) -> str:
    low, high = band.gpa_min, band.gpa_max_exclusive
    if low is None:
        when = pick(language, f"GPA under {high:g}", f"معدل أقل من {high:g}", f"GPA أقل من {high:g}")
    elif high is None:
        when = pick(language, f"GPA {low:g} or more", f"معدل {low:g} فأكثر", f"GPA {low:g} أو أكتر")
    else:
        when = pick(
            language,
            f"GPA from {low:g} to under {high:g}",
            f"معدل من {low:g} إلى أقل من {high:g}",
            f"GPA من {low:g} لأقل من {high:g}",
        )
    return f"- {when}: {_amount(band, language)}"


def hour_rule_lines(
    language: ResponseLanguage,
    main: tuple[LoadBand, ...],
    summer: tuple[LoadBand, ...],
    *,
    claimed: float | None,
    record: float | None,
) -> list[str]:
    def order(bands: tuple[LoadBand, ...]) -> list[LoadBand]:
        return sorted(bands, key=lambda b: -(b.gpa_min or 0))

    def band(gpa: float) -> LoadBand | None:
        return next((b for b in main if b.contains_gpa(gpa)), None)

    lines: list[str] = []
    asked = band(claimed) if claimed is not None else None
    if asked is not None:
        amount = _amount(asked, language)
        lines.append(pick(
            language,
            f"With a GPA of {claimed:g}, the limit in a main term is {amount}.",
            f"بمعدل {claimed:g}، الحد الأقصى في الفصل الأساسي {amount}.",
            f"بـ GPA {claimed:g}، الحد الأقصى في الترم الأساسي {amount}.",
        ))
    own = band(record) if record is not None else None
    if own is not None:
        amount = _amount(own, language)
        lines.append(pick(
            language,
            f"Your record shows a GPA of {record:g}, so your limit is {amount}.",
            f"معدلك في السجل {record:g}، لذلك حدك {amount}.",
            f"الـ GPA في سجلك {record:g}، فالحد بتاعك {amount}.",
        ))
        if claimed is not None and claimed != record:
            lines.append(pick(
                language,
                "I only use the GPA in your record. If yours has changed, import your SIS page again.",
                "أعتمد فقط على المعدل الموجود في سجلك. إذا تغير معدلك فأعد استيراد صفحة SIS.",
                "أنا بمشي على الـ GPA اللي في سجلك بس. لو اتغير، اعمل import لصفحة الـ SIS تاني.",
            ))
    lines.append(pick(
        language,
        "The rule for a main term (Fall or Spring), by cumulative GPA:",
        "القاعدة في الفصل الأساسي (الخريف أو الربيع) حسب المعدل التراكمي:",
        "القاعدة في الترم الأساسي (الخريف أو الربيع) على حسب الـ GPA التراكمي:",
    ))
    lines += [_band_line(b, language) for b in order(main)]
    if summer:
        lines.append(pick(language, "In the summer term:", "وفي الفصل الصيفي:", "وفي الترم الصيفي:"))
        lines += [_band_line(b, language) for b in order(summer)]
    lines.append(pick(
        language,
        "Whichever gives you more applies, and your advisor still has to approve your registration.",
        "يُطبق الأكبر منهما، ويبقى التسجيل بحاجة إلى موافقة مرشدك الأكاديمي.",
        "بيتطبق الأكبر فيهم، والتسجيل لازم مرشدك الأكاديمي يوافق عليه.",
    ))
    return lines


def asks_training_weeks(message: str) -> bool:
    text = normalize(message)
    return bool(_TRAINING.search(text) and _DURATION.search(text))


def only_training_weeks(message: str) -> bool:
    return not _ASKS_MORE.search(normalize(message))


def training_weeks_text(language: ResponseLanguage, weeks: int, year: int) -> str:
    unit = "أسابيع" if 3 <= weeks <= 10 else "أسبوعًا"
    unit_eg = "أسابيع" if 3 <= weeks <= 10 else "أسبوع"
    return pick(
        language,
        f"Your regulation ({year}) requires {weeks} weeks of field training to graduate.",
        f"لائحتك ({year}) تشترط {weeks} {unit} من التدريب الميداني للتخرج.",
        f"لايحتك ({year}) بتطلب {weeks} {unit_eg} تدريب ميداني عشان تتخرج.",
    )


__all__ = [
    "asks_training_weeks",
    "claimed_gpa",
    "hour_rule_lines",
    "only_training_weeks",
    "training_weeks_text",
]
