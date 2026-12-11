"""Display selection of official-document evidence (deterministic, server-side).

Cleans each retrieved chunk, drops unreadable ones (table dumps, garbled
Arabic), collapses near-duplicate passages while keeping every citation, and
returns at most ``max_items`` excerpts in retrieval order.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.orchestration.evidence_text import (
    clean_evidence_text,
    is_near_duplicate,
    trim_excerpt,
)
from app.orchestration.facts import AdvisorOfficialDocumentEvidence

MAX_DOCUMENT_EXCERPTS = 3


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
) -> list[SelectedExcerpt]:
    selected: list[SelectedExcerpt] = []
    for evidence in results:
        cleaned = clean_evidence_text(evidence.text)
        if cleaned is None:
            continue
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
