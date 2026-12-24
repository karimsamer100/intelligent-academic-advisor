"""Display-only cleanup of RAG evidence excerpts (never changes stored chunks)."""

from __future__ import annotations

import re
import unicodedata

# "s^pulated", and "one ^me" at the start of a word.
_OCR_TI_RE = re.compile(r"(?<=[a-z])[5^](?=[a-z])|(?<!\S)\^(?=[a-z])")
# Lost "ft" ligature: the PDF extractor turns it into "b" ("after" -> "aber").
# Only whole words that are not English are fixed.
_OCR_FT_WORDS = {
    "aber": "after",
    "Aber": "After",
    "sobware": "software",
    "Sobware": "Software",
    "oben": "often",
    "abernoon": "afternoon",
}
_OCR_FT_RE = re.compile(r"\b(" + "|".join(_OCR_FT_WORDS) + r")\b")
# "Commi]ee" and "Ar[cle" lost a "tt" and a "ti"; "note[s]" is a real bracket.
_OCR_BRACKET_RES = (
    (re.compile(r"(?<=[A-Za-z])\](?=[a-z])(?<!\[[a-z]\])"), "tt"),
    (re.compile(r"(?<=[A-Za-z])\[(?=[a-z]+(?![a-z\]]))"), "ti"),
)
# The grade table is one cell per line, and its numbers are the answer.
_GRADE_TABLE_RE = re.compile(r"\bA-\s+3\.7\b.{0,60}?\bB\+\s+3\.3\b", re.DOTALL)
_GRADE_ROW_RE = re.compile(r"(?<=[A-F0-9+-]) (?=(?:\d{2}%|Less than \d{2}%))")
_ARTICLE_HEADING_RE = re.compile(r"\bArticle \(\d+\)\s*:|\bTable \d+ (?=[A-Z])")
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
# Table-of-contents entries: a dot/ellipsis leader followed by a page number.
_TOC_LINE_RE = re.compile(r"(?:\.{4,}|…{2,}|(?:\.\s){4,})\s*\d+\s*$")
_TOC_CHUNK_SHARE = 0.3
# Long enough for a whole short rule list (e.g. the credit-load tiers by GPA).
_EXCERPT_CHARS = 500
# A whole article, shown only when it is the one the question asks about.
_FOCUSED_CHARS = 1200
_HEADING_REACH = 200
_LOST_BULLET_RE = re.compile(r"^o (?=[A-Z])")
_FINISHED = (".", "!", "?", ":", ")", "%", "…")
# PDF bullets and list markers flattened into text: "• o o •", ":)".
_JUNK_TOKEN_RE = re.compile(r"^(?:[•●▪◦·▫■□►➢✓]+|:\)|[()\-–—:;]+)$")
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


_ARABIC_WORD_RE = re.compile(r"[\u0621-\u064a]+")
_ARABIC_DIACRITICS_RE = re.compile("[\u064b-\u065f\u0670\u0640]")
_ARABIC_LINE_RE = re.compile(r"[\u0600-\u06ff]")
_MIN_ARABIC_TOKENS = 4
_BROKEN_LAM_ALEF = ("اال", "األ", "اإل", "أال")


def is_garbled_arabic(text: str) -> bool:
    """True for Arabic that PDF extraction broke (split words, lam-alef and
    alef-maksura mis-encodings).  Clean Arabic never trips the signals:

    * a one-letter token (other than the conjunction و) - a split word;
    * a lone definite article "ال" - a word split after its prefix;
    * alef maksura "ى" inside a word - a presentation-form error;
    * a word starting "اال" / "األ" / "اإل" / "أال" - a lost or swapped lam-alef.
    """

    tokens = _ARABIC_WORD_RE.findall(_ARABIC_DIACRITICS_RE.sub("", text))
    if len(tokens) < _MIN_ARABIC_TOKENS:
        return False
    score = sum(
        1
        for token in tokens
        if (len(token) == 1 and token != "و")
        or token == "ال"
        or (len(token) > 2 and "ى" in token[:-1])
        or (len(token) > 3 and token.startswith(_BROKEN_LAM_ALEF))
    )
    return score >= 2


def _is_numeric(token: str) -> bool:
    return bool(_NUMERIC_TOKEN_RE.fullmatch(token))


def _numeric_share(tokens: list[str]) -> float:
    return sum(1 for t in tokens if _is_numeric(t)) / len(tokens) if tokens else 0.0


def clean_evidence_text(text: str) -> str | None:
    """Full cleaned evidence text (no length limit), or ``None`` if nothing is left."""

    if not isinstance(text, str):
        return None
    value = unicodedata.normalize("NFKC", text)  # ligatures such as "ﬀ", "ﬁ"
    value = _OCR_TI_RE.sub("ti", value)  # "Educa5on" -> "Education"
    value = _OCR_FT_RE.sub(lambda m: _OCR_FT_WORDS[m.group(1)], value)
    for pattern, letters in _OCR_BRACKET_RES:
        value = pattern.sub(letters, value)
    for header in _RUNNING_HEADER_RES:
        value = header.sub(" ", value)
    lines = value.splitlines()
    non_empty = [line for line in lines if line.strip()]
    toc = [line for line in non_empty if _TOC_LINE_RE.search(line.strip())]
    if non_empty and len(toc) / len(non_empty) >= _TOC_CHUNK_SHARE:
        return None  # a table of contents, not content
    lines = [line for line in lines if not _TOC_LINE_RE.search(line.strip())]
    value = "\n".join(lines)
    arabic_lines = [line for line in lines if _ARABIC_LINE_RE.search(line)]
    if arabic_lines and is_garbled_arabic("\n".join(arabic_lines)):
        # Drop the broken Arabic, keep any clean text (e.g. the English clause).
        lines = [line for line in lines if not _ARABIC_LINE_RE.search(line)]
        value = "\n".join(lines)
    # In a table dump only real prose lines (>= 8 words) are worth showing;
    # short lines are headers, course titles or cells.
    table_dump = _numeric_share(value.split()) >= 0.5
    grade_table = bool(_GRADE_TABLE_RE.search(value))
    kept: list[str] = []
    for line in lines:
        tokens = line.split()
        if not tokens or (table_dump and len(tokens) < _MIN_PROSE_LINE_TOKENS):
            continue
        if len(tokens) >= 4 and _numeric_share(tokens) >= 0.6:
            continue  # table row such as "0 0 0 0 0"
        if len(tokens) == 1 and _is_numeric(tokens[0]) and not grade_table:
            continue  # single table cell
        kept.append(" ".join(tokens))
    cleaned = _drop_junk_tokens(re.sub(r"\s+", " ", " ".join(kept)).strip())
    if len(cleaned) < _MIN_MEANINGFUL_CHARS or sum(c.isalpha() for c in cleaned) < _MIN_MEANINGFUL_CHARS // 2:
        return None
    return _GRADE_ROW_RE.sub("; ", cleaned) if grade_table else cleaned


def _drop_junk_tokens(text: str) -> str:
    """Remove bullet glyphs and runs of list-marker noise ("• o o •", ":)")."""

    tokens = text.split(" ")
    junk = [bool(_JUNK_TOKEN_RE.match(t)) or t in {"•", "●"} for t in tokens]
    # A lone "o" is a hollow bullet when it sits next to other marker noise.
    for i, token in enumerate(tokens):
        if token == "o" and (
            (i > 0 and junk[i - 1]) or (i + 1 < len(tokens) and (junk[i + 1] or tokens[i + 1] == "o"))
        ):
            junk[i] = True
    keep: list[str] = []
    i = 0
    while i < len(tokens):
        if not junk[i]:
            keep.append(tokens[i])
            i += 1
            continue
        j = i
        while j < len(tokens) and junk[j]:
            j += 1
        bullet = any(any(c in tokens[k] for c in "•●▪◦▫■□►➢✓") or tokens[k] in {"o", ":)"} for k in range(i, j))
        if j - i == 1 and not bullet:
            keep.append(tokens[i])  # a single dash or colon in prose stays
        i = j
    return " ".join(keep).strip()


def trim_excerpt(cleaned: str, max_chars: int = _EXCERPT_CHARS) -> str:
    """Trim at the last sentence end before ``max_chars`` (else a word) with "…"."""

    if len(cleaned) <= max_chars:
        return cleaned
    window = cleaned[:max_chars]
    ends = [m.end() for m in _SENTENCE_END_RE.finditer(window)]
    if ends and ends[-1] >= max_chars * 0.4:
        return window[: ends[-1]].rstrip() + "…"
    space = window.rfind(" ")
    return (window[:space] if space > 0 else window).rstrip(" ,;:-") + "…"


def focused_excerpt(cleaned: str, answer: re.Pattern[str], max_chars: int = _FOCUSED_CHARS) -> str | None:
    """The part of a passage that ``answer`` points at, or ``None`` without a match.

    Starts at the article heading when it is close, else at the sentence, and stops
    before the next article.
    """

    match = answer.search(cleaned)
    if match is None:
        return None
    headings = [m.start() for m in _ARTICLE_HEADING_RE.finditer(cleaned)]
    before = [start for start in headings if start <= match.start()]
    if before and match.start() - before[-1] <= _HEADING_REACH:
        start = before[-1]
    else:
        ends = [m.end() for m in _SENTENCE_END_RE.finditer(cleaned, 0, match.start())]
        start = ends[-1] if ends else (0 if match.start() < _HEADING_REACH else match.start())
    stop = next((heading for heading in headings if heading > match.start()), None)
    excerpt = _LOST_BULLET_RE.sub("", cleaned[start:stop].strip())
    if stop is None and len(excerpt) <= max_chars and not excerpt.endswith(_FINISHED):
        # The page ended in the middle of a sentence.
        ends = [m.end() for m in _SENTENCE_END_RE.finditer(excerpt)]
        if ends and ends[-1] >= len(excerpt) * 0.4:
            excerpt = excerpt[: ends[-1]] + "…"
    return trim_excerpt(excerpt, max_chars)


def clean_evidence_excerpt(text: str, max_chars: int = _EXCERPT_CHARS) -> str | None:
    """Return a readable excerpt, or ``None`` when nothing meaningful remains."""

    cleaned = clean_evidence_text(text)
    return None if cleaned is None else trim_excerpt(cleaned, max_chars)


_SHINGLE_SIZE = 8


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.casefold())
    if len(words) < _SHINGLE_SIZE:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + _SHINGLE_SIZE]) for i in range(len(words) - _SHINGLE_SIZE + 1)}


def contains_passage(whole: str, part: str, threshold: float = 0.8) -> bool:
    """``part`` is (almost) all inside ``whole``, such as an article cut by a page end."""

    a, b = _shingles(whole), _shingles(part)
    return bool(a and b) and len(a & b) / len(b) >= threshold


def is_near_duplicate(first: str, second: str, threshold: float = 0.5) -> bool:
    """Word 8-gram Jaccard similarity of two cleaned passages is >= ``threshold``."""

    a, b = _shingles(first), _shingles(second)
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= threshold
