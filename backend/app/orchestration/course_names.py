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

from app.orchestration.text_match import normalize

logger = logging.getLogger(__name__)

# Phrases students use -> words in the catalog course name. A tuple lists the
# catalog names of the different regulations, the intended course first.
_ALIASES: dict[str, tuple[str, ...]] = {
    "graduation project": ("graduation project",),
    "مشروع التخرج": ("graduation project",),
    "مشروع تخرج": ("graduation project",),
    "التصميم المنطقي": ("logic design",),
    "تصميم منطقي": ("logic design",),
    "data structures": ("data structures",),
    "data structure": ("data structures",),
    "هياكل البيانات": ("data structures",),
    "هياكل بيانات": ("data structures",),
    "algorithms": ("advanced algorithms and complexity", "design and analysis of algorithms", "algorithms"),
    "الخوارزميات": ("advanced algorithms and complexity", "design and analysis of algorithms", "algorithms"),
    "operating systems": ("operating systems",),
    "operating system": ("operating systems",),
    "نظم التشغيل": ("operating systems",),
    "أنظمة التشغيل": ("operating systems",),
    "computer networks": ("computer networks", "computer networking"),
    "computer network": ("computer networks", "computer networking"),
    "شبكات الحاسب": ("computer networks", "computer networking"),
    "شبكات الكمبيوتر": ("computer networks", "computer networking"),
    "database": ("database systems", "database systems design"),
    "databases": ("database systems", "database systems design"),
    "قواعد البيانات": ("database systems", "database systems design"),
    "قواعد بيانات": ("database systems", "database systems design"),
    "probability": ("probability and statistics",),
    "الاحتمالات": ("probability and statistics",),
    "machine learning": ("machine learning",),
    "تعلم الآلة": ("machine learning",),
    "artificial intelligence": ("artificial intelligence",),
    "الذكاء الاصطناعي": ("artificial intelligence",),
    "compilers": ("compilers",),
    "رؤية الحاسب": ("computer vision",),
    "معالجة اللغات الطبيعية": ("natural language processing",),
    # English names as students say them in Arabic.
    "داتا بيز": ("database systems", "database systems design"),
    "داتابيز": ("database systems", "database systems design"),
    "داتا ستراكتشر": ("data structures",),
    "داتا ستراكشر": ("data structures",),
    "الجوريزم": ("advanced algorithms and complexity", "design and analysis of algorithms", "algorithms"),
    "الجورزم": ("advanced algorithms and complexity", "design and analysis of algorithms", "algorithms"),
    "اوبريتنج سيستم": ("operating systems",),
    "اوبيراتنج سيستم": ("operating systems",),
    "ماشين ليرنينج": ("machine learning",),
    "ماشين ليرننج": ("machine learning",),
    "ديب ليرنينج": ("deep learning",),
    "لوجيك ديزاين": ("logic design",),
    "كومبايلر": ("compilers",),
    "كومبيوتر فيجن": ("computer vision",),
    "نتورك": ("computer networks", "computer networking"),
    "نتوورك": ("computer networks", "computer networking"),
    "الشبكات": ("computer networks", "computer networking"),
    "شبكات": ("computer networks", "computer networking"),
}
# "neural networks" and "network security" are not the networks course.
_NOT_A_COURSE_AR = re.compile(r"(?:ال)?شبكات (?:ال)?(?:عصبيه|اجتماعيه|موبايل|محمول)|(?:امن|تامين|سيكيورتي) (?:ال)?(?:شبكات|نتوورك|نتورك)")
# Everyday words that are also course names: not a course in these phrases.
_NOT_A_COURSE = re.compile(r"\bprobability (that|of)\b")

# "Design of Operating Systems" and "Introduction to Machine Learning" are what a
# student means by the plain name, before "Embedded Operating Systems".
_LEAD_IN = re.compile(r"^(introduction to|design of|principles of|fundamentals of) ")

_MIN_NAME_CHARS = 6
_MAX_MATCHES = 6
_DROP = re.compile(r"\((\d+|[ivx]+)\)|\bcaie\b|\bcess\b", re.IGNORECASE)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _DROP.sub(" ", text)
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def _typo_distance(a: str, b: str) -> int:
    """Edits between two words; swapping two neighbouring letters is one edit."""

    before: list[int] = []
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        line = [i]
        for j, y in enumerate(b, 1):
            cost = min(row[j] + 1, line[j - 1] + 1, row[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, before[j - 2] + 1)
            line.append(cost)
        before, row = row, line
    return row[-1]


def _is_typo_of(words: list[str], phrase: list[str]) -> bool:
    """The same words with a letter or two wrong. One word alone must be long."""

    if words == phrase or (len(phrase) == 1 and len(phrase[0]) < 8):
        return False
    for word, meant in zip(words, phrase, strict=True):
        allowed = 0 if len(meant) < 5 else 1 if len(phrase) == 1 or len(meant) < 9 else 2
        # The first letter is rarely the wrong one, and it keeps real words apart.
        if word != meant and (word[:1] != meant[:1] or _typo_distance(word, meant) > allowed):
            return False
    return True


def _misspelled(rest: str, phrases: set[str]) -> set[str]:
    words = rest.split()
    return {
        phrase
        for phrase in phrases
        for size in (len(phrase.split()),)
        if any(
            _is_typo_of(words[i : i + size], phrase.split()) for i in range(len(words) - size + 1)
        )
    }


def _alias_codes(names: tuple[str, ...], bases: dict[str, str]) -> set[str]:
    """Courses an alias means: the plainly named ones, else any name holding it."""

    for name in names:
        exact = {
            code for code, base in bases.items() if name in (base, _LEAD_IN.sub("", base))
        }
        if exact and name != "graduation project":  # every part of the project counts
            return exact
    for name in names:
        partial = {code for code, base in bases.items() if name in base}
        if partial:
            return partial
    return set()


def find_course_mentions(question: str, catalog: dict[str, str]) -> list[tuple[str, str]]:
    """``[(code, name)]`` of catalog courses the question mentions by name."""

    q = _norm(question)
    bases = {code: _norm(name) for code, name in catalog.items()}
    codes: set[str] = set()
    rest = f" {_NOT_A_COURSE.sub(' ', q)} "
    # Full names first, longest first, so "embedded operating systems" is not also
    # read as "operating systems".
    for base in sorted(set(bases.values()), key=lambda b: (-len(b), b)):
        if len(base) >= _MIN_NAME_CHARS and f" {base} " in rest:
            codes |= {code for code, value in bases.items() if value == base}
            if base != "graduation project":
                rest = rest.replace(f" {base} ", "  ")
    arabic = _NOT_A_COURSE_AR.sub(" ", normalize(question))
    for phrase, names in _ALIASES.items():
        said = f" {phrase} " in rest if phrase.isascii() else normalize(phrase) in arabic
        if said:
            codes |= _alias_codes(names, bases)
            if phrase.isascii():
                rest = rest.replace(f" {phrase} ", "  ")
    aliases = {phrase for phrase in _ALIASES if phrase.isascii()}
    # One word alone, such as "dynamics", is too close to ordinary words.
    long_names = {base for base in bases.values() if " " in base}
    for phrase in _misspelled(rest, aliases | long_names):
        if phrase in aliases:
            codes |= _alias_codes(_ALIASES[phrase], bases)
        else:
            codes |= {code for code, value in bases.items() if value == phrase}
    found = [(code, catalog[code]) for code in sorted(codes) if code.casefold() not in q]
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
        "them (one tool call per code) unless the student named a single one. "
        "If the student asks about a plan, or taking the courses together, send "
        "all the codes in one check_semester_basket call instead."
    )


def hinted_courses(hint: str | None) -> dict[str, str]:
    """``{code: name}`` of the courses a hint names."""

    match = re.search(r"question names (.+?)\. Use these", hint or "")
    if match is None:
        return {}
    return dict(item.split(" = ", 1) for item in match.group(1).split("; "))  # type: ignore[misc]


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


__all__ = [
    "build_course_hint_provider", "course_hint", "find_course_mentions", "hinted_courses"
]
