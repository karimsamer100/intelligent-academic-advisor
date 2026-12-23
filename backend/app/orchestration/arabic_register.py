"""Shared Arabic register lexicon: detection (MSA vs Egyptian) and tone lint.

Matching is token based, never substring based.  Tokens are normalized
(diacritics/tatweel removed, alef variants folded to ا, ى folded to ي) and a
single leading و or ف may be stripped before lookup.
"""

from __future__ import annotations

import re

_DIACRITICS_RE = re.compile("[\u064b-\u065f\u0670\u0640]")
_ARABIC_WORD_RE = re.compile(r"[\u0621-\u064a\u066e-\u06d3\u06fa-\u06ff]+")
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي"})


def normalize_arabic_token(word: str) -> str:
    return _DIACRITICS_RE.sub("", word).translate(_FOLD)


def arabic_tokens(text: str) -> list[str]:
    # Strip diacritics/tatweel first so a harakah never splits a word.
    cleaned = _DIACRITICS_RE.sub("", text)
    return [normalize_arabic_token(m.group(0)) for m in _ARABIC_WORD_RE.finditer(cleaned)]


def _norm_set(words: str) -> frozenset[str]:
    return frozenset(normalize_arabic_token(w) for w in words.split())


# Strong Egyptian-dialect tokens.  "ممكن" and "سجل" are deliberately absent:
# both are ambiguous (MSA "من الممكن", "سجلي" / "التسجيل").
EGYPTIAN_MARKERS: frozenset[str] = _norm_set(
    "عايز عاوز عايزة عايزه عاوزة عاوزه إيه ايه ازاي إزاي ليه فين امتى إمتى إمتا امتا "
    "كام مين قولي قوللي قولّي اللي ده دي دا دول كده كدا عشان علشان مش مفيش لسه "
    "بتاع بتاعي بتاعتي دلوقتي هتخرج هاخد هسجل أخد اخد آخد ينفع ينفعني حاجة حاجه "
    "حاجات تاني تانية تانيه برضه بقى يعني خلاص اقدر أقدر محتاج محتاجة محتاجه "
    "اعمل اعملي وضحلي كمان ياريت"
)
# Clearly formal (MSA) tokens.  "هل" and "لا" are shared with the dialect.
MSA_MARKERS: frozenset[str] = _norm_set(
    "هذه هذا هؤلاء ذلك تلك التي الذي الذين سوف حيث لدى يمكنني يمكنك يجب أريد "
    "أرغب أستطيع لماذا ماذا أين متى كم إذا لكن وفقا وفقًا أخبرني أيضا أيضًا"
)

# Extra tokens the tone lint has always rejected for the other register.
_EGYPTIAN_LINT_EXTRA = _norm_set(
    "ليك ليكي جوه الترم بيأكد بتقول بيقول ماقدرش ماتحققناش كمان بتستوفي ياريت أوضحلك"
)
_MSA_LINT_EXTRA = _norm_set("إليك لا")

EGYPTIAN_ONLY_TOKENS: frozenset[str] = EGYPTIAN_MARKERS | _EGYPTIAN_LINT_EXTRA
MSA_ONLY_TOKENS: frozenset[str] = MSA_MARKERS | _MSA_LINT_EXTRA


def _lookup_forms(token: str) -> tuple[str, ...]:
    if len(token) > 2 and token[0] in "وف":
        return token, token[1:]
    return (token,)


def count_markers(tokens: list[str], markers: frozenset[str]) -> int:
    return sum(1 for t in tokens if any(form in markers for form in _lookup_forms(t)))


def marker_tokens(text: str, markers: frozenset[str]) -> set[str]:
    found: set[str] = set()
    for token in arabic_tokens(text):
        found.update(f for f in _lookup_forms(token) if f in markers)
    return found


def classify_arabic_register(text: str) -> str:
    """``EGYPTIAN_ARABIC`` when Egyptian markers are present and not outweighed
    by strong MSA markers (eg >= 1 and eg >= msa); otherwise ``ARABIC``."""

    tokens = arabic_tokens(text)
    egyptian = count_markers(tokens, EGYPTIAN_MARKERS)
    msa = count_markers(tokens, MSA_MARKERS)
    if egyptian >= 1 and egyptian >= msa:
        return "EGYPTIAN_ARABIC"
    return "ARABIC"
