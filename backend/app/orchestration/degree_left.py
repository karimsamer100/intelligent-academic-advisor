"""What is still open in the degree, in words: the numbers of the Degree progress page."""

from __future__ import annotations

from typing import Any

from app.orchestration.text_match import pick
from app.orchestration.verdicts import ResponseLanguage, ar_courses, ar_credit_hours

_MAX_CODES = 8


def _left(group: dict[str, Any]) -> float:
    required = group.get("required")
    return 0 if required is None else max(0, float(required) - float(group["earned"]))


def what_is_left_text(progress: dict[str, Any], language: ResponseLanguage) -> str | None:
    """One line per part that is not finished; ``None`` when nothing is known to be left."""

    egyptian = language in {ResponseLanguage.EGYPTIAN_ARABIC, ResponseLanguage.MIXED}
    lines: list[str] = []
    for group in progress.get("groups", []):
        left = _left(group)
        if left <= 0:
            continue
        if group["id"] == "required":
            codes = [c["code"] for c in group["courses"] if c["status"] == "not_taken"]
            listed = ", ".join(codes[:_MAX_CODES])
            more = len(codes) - _MAX_CODES
            en = f": {listed}" + (f" and {more} more" if more > 0 else "") if listed else ""
            ar = f": {listed}" + (f" و{more} غيرها" if more > 0 else "") if listed else ""
            hours = ar_credit_hours(left, egyptian=egyptian)
            lines.append(pick(
                language,
                f"- {left:g} credit hours of required courses{en}",
                f"- {hours} من المقررات الإجبارية{ar}",
                f"- {hours} من المواد الإجبارية{ar}",
            ))
        elif group["unit"] == "courses":
            technical = group["id"] == "technical_electives"
            n = int(left)
            count = ar_courses(n, egyptian=egyptian)
            kind_en = "technical elective" if technical else "university elective"
            lines.append(pick(
                language,
                f"- {n} {kind_en}{'' if n == 1 else 's'}",
                f"- {count} من المقررات الاختيارية {'التخصصية' if technical else 'للجامعة'}",
                f"- {count} من المواد الاختيارية {'التخصصية' if technical else 'للجامعة'}",
            ))
    if not lines:
        return None
    head = pick(language, "Still open in your plan:", "المتبقي في خطتك:", "اللي فاضل في خطتك:")
    return "\n".join([head, *lines])


__all__ = ["what_is_left_text"]
