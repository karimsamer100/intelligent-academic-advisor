"""Constrained, fail-closed summary of official-document evidence.

One narrow LLM call turns at most three cleaned excerpts into 1-4 sentences in
the student's register.  Nothing the model returns is shown unless every check
below passes; any failure serves the plain excerpts instead.  The summary is
evidence-only: it can never carry an eligibility, graduation or approval verdict.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from app.orchestration.composer import CompositionFailure, lint_tone
from app.orchestration.contracts import RagSummaryMetadata
from app.orchestration.verdicts import contains_eligibility_claim

MAX_SUMMARY_CHARS = 600
MAX_SENTENCE_CHARS = 300
MIN_SENTENCES = 1
MAX_SENTENCES = 4

_REGISTER_NAME = {
    "ENGLISH": "English",
    "ARABIC": "Modern Standard Arabic",
    "EGYPTIAN_ARABIC": "Egyptian Arabic (colloquial, friendly)",
}

SUMMARY_SYSTEM_PROMPT = (
    "You summarize official university-document excerpts for a student. Output ONLY one JSON "
    'object, no prose, no markdown: {"sentences": [{"text": "...", "cites": [1]}], "insufficient": false}. '
    "Write 1 to 4 short sentences in the requested language. Every sentence must cite at least one "
    "excerpt number in cites. Use ONLY facts that appear in the cited excerpts and copy every number, "
    "article number, percentage and course code exactly. Do not add markers such as [1] to the text. "
    "Never state or imply that the student is eligible, will graduate, may register or is approved; "
    "the excerpts are evidence only. If the excerpts do not clearly answer the question, return "
    '{"sentences": [], "insufficient": true}. Only if answering also needs another academic tool '
    '(for example an eligibility check), return {"sentences": [], "insufficient": false, '
    '"needs_more_tools": true}. In Arabic, write Latin words only when they appear verbatim in the '
    "cited excerpt (for example a quoted button label or a system name)."
)


@dataclass(frozen=True, slots=True)
class RagSummaryPolicy:
    """``off``: legacy flow; ``shadow``: compute and report, serve excerpts; ``on``: serve it."""

    mode: Literal["off", "shadow", "on"] = "off"

    def __post_init__(self) -> None:
        if self.mode not in {"off", "shadow", "on"}:
            raise ValueError("invalid RAG summary mode")

    @classmethod
    def from_settings(cls, settings: Any) -> "RagSummaryPolicy":
        return cls(mode=getattr(settings, "advisor_rag_summary", "off"))


class SummaryFailure(Exception):
    """A summary check failed; the caller serves the plain excerpts."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class SummarySentence:
    text: str
    cites: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ValidatedSummary:
    sentences: tuple[SummarySentence, ...]
    insufficient: bool = False
    # The evidence shows the student's question needs another academic tool.
    needs_more_tools: bool = False

    @property
    def cited_numbers(self) -> tuple[int, ...]:
        return tuple(sorted({n for sentence in self.sentences for n in sentence.cites}))

    def rendered_sentences(self) -> list[str]:
        return [
            f"{sentence.text} " + "".join(f"[{n}]" for n in sentence.cites)
            for sentence in self.sentences
        ]


def build_summary_user_message(question: str, register: str, excerpts: list[str]) -> str:
    return json.dumps(
        {
            "language": _REGISTER_NAME[register],
            "question": question,
            "excerpts": [{"n": i, "text": text} for i, text in enumerate(excerpts, 1)],
        },
        ensure_ascii=False,
    )


_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)
_DIGIT_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
_CODE_RE = re.compile(r"\b[A-Za-z]{2,6}\s?\d{3}\b")
_MARKER_RE = re.compile(r"\s*\[\d+\]")
# Verdict / approval / graduation language beyond the shared academic-claim patterns.
_VERDICT_PATTERNS = (
    re.compile(
        r"\byou\s+(?:will|'ll|are\s+going\s+to|are\s+(?:eligible|approved|cleared)|"
        r"can\s+(?:register|graduate|enrol+)|may\s+(?:register|graduate))\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:guarantee[sd]?|approved\s+for\s+you|you\s+qualify)\b", re.IGNORECASE),
    re.compile(
        r"مؤهل[ةه]?\b|ستتخرج|سوف\s+تتخرج|هتتخرج|هتخرج|تقدر\s+تسجل|يمكنك\s+(?:التسجيل|التخرج)|"
        r"تمت\s+الموافقة|موافق\s+على\s+تسجيلك|أنت\s+ناجح"
    ),
)


# Getting these backwards costs the student a term or more, and the checks below
# compare numbers and codes, not meaning.  So the official text is quoted as it is.
_IMPORTANT_TOPIC_RE = re.compile(
    r"\b(?:withdraw\w*|drop(?:ping|ped)?|dismiss\w*|expel\w*|expulsion|probation|warnings?|"
    r"suspen\w*|fail(?:s|ed|ing|ure)?|repeat\w*|graduat(?:e|es|ion(?!\s+project))|attendance|absen\w*|"
    r"appeals?|transfer\w*|honou?rs?|incomplete|cheat\w*|fees?|refunds?|deadlines?)\b|"
    r"[اإ]نسحاب|سحب|حذف|فصل|يفصل|[إا]نذار|رسوب|رسب|[أا]رسب|[أا]سقط|سقطت|[إا]عادة|"
    r"(?<!مشروع )(?<!مشروع ال)تخرج|غياب|حضور|تحويل|[اأ]حو[ّ]?ل|شرف|تظلم|غش|رسوم|مصاريف|موعد|مواعيد",
    re.IGNORECASE,
)


def is_important_topic(question: str) -> bool:
    """True when the answer must be the quoted official text, never a paraphrase."""

    return bool(_IMPORTANT_TOPIC_RE.search(question))


def _normalize(text: str) -> str:
    return text.translate(_DIGIT_MAP)


def _numbers(text: str) -> set[str]:
    return {m.group(0).replace(",", ".") for m in _NUMBER_RE.finditer(_normalize(text))}


def _codes(text: str) -> set[str]:
    return {re.sub(r"\s+", "", m.group(0)).upper() for m in _CODE_RE.finditer(_normalize(text))}


_LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-'][A-Za-z0-9]+)*")
_QUOTED_RE = re.compile(r'["“«]([^"”»]{2,60})["”»]')
MAX_LATIN_TOKENS_PER_SENTENCE = 6


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def lint_summary_sentence(body: str, cited_text: str, register: str) -> None:
    """Register lint for one sentence of a summary.

    English is checked as usual.  In Arabic a Latin token (or a quoted Latin UI
    label such as "Available Trainings") is allowed only when it appears verbatim in
    an excerpt this sentence cites; the rest of the sentence still goes through the
    shared ``lint_tone`` (any other Latin, MSA/EG cross-register markers).  The
    global ``lint_tone`` used by the atom composer is not relaxed.
    """

    try:
        if register == "ENGLISH":
            lint_tone(body, register)
            return
        cited_collapsed = _collapse(cited_text)
        cited_tokens = {t.casefold() for t in _LATIN_TOKEN_RE.findall(cited_text)}
        if len(_LATIN_TOKEN_RE.findall(body)) > MAX_LATIN_TOKENS_PER_SENTENCE:
            raise SummaryFailure("SUMMARY_TONE_LINT_FAILED")
        remaining = body
        for match in _QUOTED_RE.finditer(body):
            phrase = match.group(1)
            if not _LATIN_TOKEN_RE.search(phrase):
                continue
            if _collapse(phrase) not in cited_collapsed:
                raise SummaryFailure("SUMMARY_TONE_LINT_FAILED")  # label not verbatim
            remaining = remaining.replace(phrase, " ")
        remaining = _LATIN_TOKEN_RE.sub(
            lambda m: " " if m.group(0).casefold() in cited_tokens else m.group(0),
            remaining,
        )
        lint_tone(remaining, register)
    except CompositionFailure:
        raise SummaryFailure("SUMMARY_TONE_LINT_FAILED") from None


def parse_and_validate_summary(
    raw: str | None, excerpts: list[str], register: str
) -> ValidatedSummary:
    """Return the validated summary or raise :class:`SummaryFailure` (fail closed)."""

    if not isinstance(raw, str) or not raw.strip():
        raise SummaryFailure("SUMMARY_EMPTY")
    text = raw.strip()
    fenced = _FENCE_RE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        raise SummaryFailure("SUMMARY_NOT_JSON") from None
    keys = set(payload) if isinstance(payload, dict) else set()
    if keys not in ({"sentences", "insufficient"}, {"sentences", "insufficient", "needs_more_tools"}):
        raise SummaryFailure("SUMMARY_SCHEMA_INVALID")
    insufficient, sentences = payload["insufficient"], payload["sentences"]
    needs_more = payload.get("needs_more_tools", False)
    if (
        not isinstance(insufficient, bool)
        or not isinstance(sentences, list)
        or not isinstance(needs_more, bool)
    ):
        raise SummaryFailure("SUMMARY_SCHEMA_INVALID")
    if needs_more:
        if insufficient or sentences:
            raise SummaryFailure("SUMMARY_SCHEMA_INVALID")
        return ValidatedSummary(sentences=(), needs_more_tools=True)
    if insufficient:
        return ValidatedSummary(sentences=(), insufficient=True)
    if not MIN_SENTENCES <= len(sentences) <= MAX_SENTENCES:
        raise SummaryFailure("SUMMARY_LENGTH")

    parsed: list[SummarySentence] = []
    for item in sentences:
        if not isinstance(item, dict) or set(item) != {"text", "cites"}:
            raise SummaryFailure("SUMMARY_SCHEMA_INVALID")
        body, cites = item["text"], item["cites"]
        if not isinstance(body, str) or not body.strip() or not isinstance(cites, list):
            raise SummaryFailure("SUMMARY_SCHEMA_INVALID")
        if not cites:
            raise SummaryFailure("SUMMARY_MISSING_CITE")
        if not all(isinstance(c, int) and not isinstance(c, bool) for c in cites):
            raise SummaryFailure("SUMMARY_SCHEMA_INVALID")
        if any(not 1 <= c <= len(excerpts) for c in cites):
            raise SummaryFailure("SUMMARY_INVALID_CITE")
        body = _MARKER_RE.sub("", body).strip()
        if len(body) > MAX_SENTENCE_CHARS:
            raise SummaryFailure("SUMMARY_LENGTH")
        cited = " ".join(excerpts[c - 1] for c in dict.fromkeys(cites))
        if not _numbers(body) <= _numbers(cited) or not _codes(body) <= _codes(cited):
            raise SummaryFailure("SUMMARY_UNGROUNDED_NUMBER")
        if contains_eligibility_claim(body) or any(p.search(body) for p in _VERDICT_PATTERNS):
            raise SummaryFailure("SUMMARY_VERDICT_LANGUAGE")
        lint_summary_sentence(body, cited, register)
        parsed.append(SummarySentence(body, tuple(dict.fromkeys(cites))))
    if sum(len(s.text) for s in parsed) > MAX_SUMMARY_CHARS:
        raise SummaryFailure("SUMMARY_LENGTH")
    return ValidatedSummary(sentences=tuple(parsed))


def metadata_from_failure(mode: str, failure: SummaryFailure | str) -> RagSummaryMetadata:
    reason = failure.reason if isinstance(failure, SummaryFailure) else failure
    return RagSummaryMetadata(mode=mode, status="FALLBACK", fallback_reason=reason)


__all__: list[Any] = [
    "RagSummaryMetadata",
    "RagSummaryPolicy",
    "SUMMARY_SYSTEM_PROMPT",
    "SummaryFailure",
    "is_important_topic",
    "lint_summary_sentence",
    "ValidatedSummary",
    "build_summary_user_message",
    "metadata_from_failure",
    "parse_and_validate_summary",
]
