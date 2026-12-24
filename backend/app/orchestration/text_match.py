"""Matching what students type: one spelling per letter, whole words only."""

from __future__ import annotations

from app.core.text import any_phrase, normalize
from app.orchestration.verdicts import ResponseLanguage


def pick(language: ResponseLanguage, en: str, ar: str, eg: str) -> str:
    if language is ResponseLanguage.EGYPTIAN_ARABIC:
        return eg
    if language is ResponseLanguage.ARABIC:
        return ar
    if language is ResponseLanguage.MIXED:
        return f"{en}\n{eg}"
    return en


__all__ = ["any_phrase", "normalize", "pick"]
