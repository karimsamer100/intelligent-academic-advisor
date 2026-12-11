"""Display-only cleanup of RAG evidence excerpts (never changes stored chunks)."""

from __future__ import annotations

import re
import unicodedata

_OCR_TI_RE = re.compile(r"(?<=[a-z])[5^](?=[a-z])")
_NUMERIC_TOKEN_RE = re.compile(r"[\d.,%*/\-\u2013\u2014]+")
_SENTENCE_END_RE = re.compile(r"[.!?\u061f\u061b\u06d4](?=\s|$)")
# Repeated PDF running headers carry no clause content.
_RUNNING_HEADER_RES = (
    re.compile(
        r"جامعة\s*عي\s*ن\s*شمس\s*[\u2013\u2014-]\s*كلية\s*الهندسة.{0,200}?Page\s+\d+\s+of\s+\d+",
        re.DOTALL,
    ),
    re.compile(r"Education\s*&\s*Student\s*Affairs\s*Sector\s*\d*", re.IGNORECASE),
)
_MIN_MEANINGFUL_CHARS = 40
_MIN_PROSE_LINE_TOKENS = 8


def document_label(file_name: str | None, source_id: str) -> str:
    """Readable citation label: file name without extension/underscores, else the source id."""

    if isinstance(file_name, str) and file_name.strip():
        stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", file_name.strip())
        label = re.sub(r"\s+", " ", stem.replace("_", " ")).strip(" _.,;:-")
        if label:
            return label
    return source_id


def _is_numeric(token: str) -> bool:
    return bool(_NUMERIC_TOKEN_RE.fullmatch(token))


def _numeric_share(tokens: list[str]) -> float:
    return sum(1 for t in tokens if _is_numeric(t)) / len(tokens) if tokens else 0.0


def clean_evidence_excerpt(text: str, max_chars: int = 350) -> str | None:
    """Return a readable excerpt, or ``None`` when nothing meaningful remains."""

    if not isinstance(text, str):
        return None
    value = unicodedata.normalize("NFKC", text)  # ligatures such as "ﬀ", "ﬁ"
    value = _OCR_TI_RE.sub("ti", value)  # "Educa5on" -> "Education"
    for header in _RUNNING_HEADER_RES:
        value = header.sub(" ", value)
    # In a table dump only real prose lines (>= 8 words) are worth showing;
    # short lines are headers, course titles or cells.
    table_dump = _numeric_share(value.split()) >= 0.5
    kept: list[str] = []
    for line in value.splitlines():
        tokens = line.split()
        if not tokens or (table_dump and len(tokens) < _MIN_PROSE_LINE_TOKENS):
            continue
        if len(tokens) >= 4 and _numeric_share(tokens) >= 0.6:
            continue  # table row such as "0 0 0 0 0"
        if len(tokens) == 1 and _is_numeric(tokens[0]):
            continue  # single table cell
        kept.append(" ".join(tokens))
    cleaned = re.sub(r"\s+", " ", " ".join(kept)).strip()
    if len(cleaned) < _MIN_MEANINGFUL_CHARS or sum(c.isalpha() for c in cleaned) < _MIN_MEANINGFUL_CHARS // 2:
        return None
    if len(cleaned) <= max_chars:
        return cleaned
    window = cleaned[:max_chars]
    ends = [m.end() for m in _SENTENCE_END_RE.finditer(window)]
    if ends and ends[-1] >= max_chars * 0.4:
        return window[: ends[-1]].rstrip() + "…"
    space = window.rfind(" ")
    return (window[:space] if space > 0 else window).rstrip(" ,;:-") + "…"
