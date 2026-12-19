"""Course names in the student's question -> catalog codes (deterministic, no LLM).

Students often say "graduation project" or "مشروع التخرج" instead of a code, and
the tools only take codes.  This finds catalog courses whose names the question
mentions, scoped to the student's own regulation and program, and returns a
short note for the model.  It never decides anything: it only names codes.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

# Arabic phrases students use -> the English words in the catalog course name.
_ARABIC_ALIASES: dict[str, str] = {
    "مشروع التخرج": "graduation project",
    "مشروع تخرج": "graduation project",
    "التصميم المنطقي": "logic design",
    "تصميم منطقي": "logic design",
    "هياكل البيانات": "data structures",
    "هياكل بيانات": "data structures",
    "الخوارزميات": "algorithms",
    "نظم التشغيل": "operating systems",
    "أنظمة التشغيل": "operating systems",
    "شبكات الحاسب": "computer networks",
    "شبكات الكمبيوتر": "computer networks",
    "قواعد البيانات": "database",
    "قواعد بيانات": "database",
    "تعلم الآلة": "machine learning",
    "تعلم الالة": "machine learning",
    "الذكاء الاصطناعي": "artificial intelligence",
    "رؤية الحاسب": "computer vision",
    "معالجة اللغات الطبيعية": "natural language processing",
}

_MIN_NAME_CHARS = 6
_MAX_MATCHES = 6
_DROP = re.compile(r"\((\d+|[ivx]+)\)|\bcaie\b|\bcess\b", re.IGNORECASE)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _DROP.sub(" ", text)
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def _arabic_norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي")):
        text = text.replace(a, b)
    return text


def find_course_mentions(question: str, catalog: dict[str, str]) -> list[tuple[str, str]]:
    """``[(code, name)]`` of catalog courses whose base name the question mentions."""

    q = _norm(question)
    q_ar = _arabic_norm(question)
    wanted = {
        english
        for arabic, english in _ARABIC_ALIASES.items()
        if _arabic_norm(arabic) in q_ar
    }
    found: list[tuple[str, str]] = []
    for code, name in sorted(catalog.items()):
        base = _norm(name)
        if len(base) < _MIN_NAME_CHARS:
            continue
        hit = f" {base} " in f" {q} " or any(w in base for w in wanted)
        if hit and code.casefold() not in q:
            found.append((code, name))
    return found[:_MAX_MATCHES]


def course_hint(question: str, catalog: dict[str, str]) -> str | None:
    matches = find_course_mentions(question, catalog)
    if not matches:
        return None
    listed = "; ".join(f"{code} = {name}" for code, name in matches)
    return (
        "Backend course lookup (catalog names only, not an eligibility or "
        f"policy result): the student's question names {listed}. Use these "
        "codes when you call tools. If several codes match, check every one of "
        "them (one tool call per code) unless the student named a single one."
    )


def build_course_hint_provider(
    *, student_repository: Any, academic_data: Any
) -> Callable[[str, str], str | None]:
    """``(student_id, question) -> hint``, scoped to the student's regulation and program."""

    def provide(student_id: str, question: str) -> str | None:
        try:
            state = student_repository.get_student_state(student_id)
            if state is None:
                return None
            courses = academic_data.list_courses(
                regulation=state.regulation, program=state.program
            )
            catalog = {
                c.identity.course_code: c.course_name
                for c in courses
                if c.identity.course_code != "-"
            }
        except Exception:
            logger.warning("course name lookup unavailable", exc_info=True)
            return None
        return course_hint(question, catalog)

    return provide


__all__ = ["build_course_hint_provider", "course_hint", "find_course_mentions"]
