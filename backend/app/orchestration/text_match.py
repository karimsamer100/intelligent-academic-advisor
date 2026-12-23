"""Matching what students type: one spelling per letter, whole words only."""

from __future__ import annotations

import re
import unicodedata

from app.orchestration.verdicts import ResponseLanguage

_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")


def normalize(text: str) -> str:
    text = _DIACRITICS.sub("", unicodedata.normalize("NFKC", text)).casefold()
    text = re.sub("[أإآ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    text = re.sub(r"[’‘`']", "", text)  # don't, dont and don’t read the same
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def any_phrase(*patterns: str) -> re.Pattern[str]:
    # Arabic writes "and" and "so" onto the next word: "وعايز" is "و عايز".
    return re.compile("|".join(rf"(?<!\w)[وف]?(?:{p})(?!\w)" for p in patterns))


def pick(language: ResponseLanguage, en: str, ar: str, eg: str) -> str:
    if language is ResponseLanguage.EGYPTIAN_ARABIC:
        return eg
    if language is ResponseLanguage.ARABIC:
        return ar
    if language is ResponseLanguage.MIXED:
        return f"{en}\n{eg}"
    return en


__all__ = ["any_phrase", "normalize", "pick"]
