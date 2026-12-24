"""Display selection of official-document evidence (deterministic, server-side).

Cleans each retrieved chunk, drops unreadable ones (table dumps, garbled
Arabic), collapses near-duplicate passages while keeping every citation, and
returns at most ``max_items`` excerpts in retrieval order.  When the question names
a known bylaw topic, only the article that answers it is shown, and in full.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from app.orchestration.evidence_text import (
    clean_evidence_text,
    contains_passage,
    focused_excerpt,
    is_near_duplicate,
    trim_excerpt,
)
from app.orchestration.facts import AdvisorOfficialDocumentEvidence
from app.rag.topics import topics_in

MAX_DOCUMENT_EXCERPTS = 3
_PER_TOPIC = 2


@dataclass(frozen=True, slots=True)
class SelectedExcerpt:
    evidence: AdvisorOfficialDocumentEvidence
    cleaned_text: str
    excerpt: str
    # Same passage found elsewhere (lower rank): cited, never shown twice.
    also: tuple[AdvisorOfficialDocumentEvidence, ...] = ()

    @property
    def all_evidence(self) -> tuple[AdvisorOfficialDocumentEvidence, ...]:
        return (self.evidence, *self.also)


def select_document_excerpts(
    results: list[AdvisorOfficialDocumentEvidence],
    max_items: int = MAX_DOCUMENT_EXCERPTS,
    question: str | None = None,
) -> list[SelectedExcerpt]:
    """Up to ``max_items`` excerpts: the article asked about, else the closest passages."""

    focused: list[SelectedExcerpt] = []
    topics = topics_in(question)
    for topic in topics:
        on_topic = [
            SelectedExcerpt(evidence, excerpt, excerpt)
            for evidence, cleaned in _readable(results)
            if (excerpt := focused_excerpt(cleaned, topic.answer))
        ]
        # The student's own bylaw comes before a handbook written for two of them.
        bylaw = [item for item in on_topic if item.evidence.document_type == "REGULATION"]
        # Two topics share the space, and each keeps an excerpt.
        focused += _collapse_copies(bylaw or on_topic)[: _PER_TOPIC // len(topics)]
    if focused:
        return _collapse_copies(focused)[:max_items]

    selected: list[SelectedExcerpt] = []
    for evidence, cleaned in _readable(results):
        duplicate = next(
            (i for i, item in enumerate(selected) if is_near_duplicate(item.cleaned_text, cleaned)),
            None,
        )
        if duplicate is not None:
            kept = selected[duplicate]
            selected[duplicate] = SelectedExcerpt(
                kept.evidence, kept.cleaned_text, kept.excerpt, (*kept.also, evidence)
            )
            continue
        if len(selected) < max_items:
            selected.append(SelectedExcerpt(evidence, cleaned, trim_excerpt(cleaned)))
    return selected


def _readable(
    results: list[AdvisorOfficialDocumentEvidence],
) -> list[tuple[AdvisorOfficialDocumentEvidence, str]]:
    return [
        (evidence, cleaned)
        for evidence in results
        if (cleaned := clean_evidence_text(evidence.text)) is not None
    ]


def _collapse_copies(items: list[SelectedExcerpt]) -> list[SelectedExcerpt]:
    """One excerpt per article: the most complete copy, citing the others."""

    kept: list[SelectedExcerpt] = []
    for item in items:
        for i, other in enumerate(kept):
            if len(item.excerpt) > len(other.excerpt) and contains_passage(item.excerpt, other.excerpt):
                kept[i] = replace(item, also=(*item.also, *other.all_evidence))
                break
            if contains_passage(other.excerpt, item.excerpt) or is_near_duplicate(other.excerpt, item.excerpt):
                kept[i] = replace(other, also=(*other.also, *item.all_evidence))
                break
        else:
            kept.append(item)
    return kept
