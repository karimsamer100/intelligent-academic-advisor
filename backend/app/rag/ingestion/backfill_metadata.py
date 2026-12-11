"""Idempotent metadata-only backfill for ``rag_chunks`` (never re-embeds).

Recomputes ``document_type``, ``applicable_document_types``, ``program`` and
``applicable_programs`` from each chunk's stored ``text`` and its source's
registry metadata (course-spec sheets -> MODULE_SPEC; curriculum tables naming
one program -> PROGRAM_STRUCTURE) using the same ``MetadataEnricher.scope_for_text`` that
ingestion uses.  ``text`` and ``embedding`` are never read for update or
written.  Only rows whose scope actually changes are updated, so a second
run changes nothing.

    python -m app.rag.ingestion.backfill_metadata --dry-run [--source-id SRC-...]
    python -m app.rag.ingestion.backfill_metadata --apply   [--source-id SRC-...]
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.rag.metadata.enricher import MetadataEnricher
from app.rag.metadata.taxonomy import COURSE_SPEC_DOCUMENT_TYPE, canonical_document_type

SCOPE_FIELDS = ("document_type", "applicable_document_types", "program", "applicable_programs")


@dataclass(frozen=True, slots=True)
class ChunkScopeRow:
    chunk_id: str
    text: str
    document_type: str | None
    applicable_document_types: list[str]
    program: str | None
    applicable_programs: list[str]
    source_document_types: list[str]
    source_programs: list[str]


@dataclass(frozen=True, slots=True)
class ScopeChange:
    chunk_id: str
    old: dict[str, object]
    new: dict[str, object]


def plan_changes(
    rows: Iterable[ChunkScopeRow], enricher: MetadataEnricher | None = None
) -> list[ScopeChange]:
    """Pure planning step: which rows change, and to what."""

    enricher = enricher or MetadataEnricher()
    changes: list[ScopeChange] = []
    for row in rows:
        source_types = list(
            dict.fromkeys(
                t for t in map(canonical_document_type, row.source_document_types) if t
            )
        )
        scope = enricher.scope_for_text(row.text, source_types, row.source_programs)
        new = {
            "document_type": scope.document_type,
            "applicable_document_types": scope.applicable_document_types,
            "program": scope.program,
            "applicable_programs": scope.applicable_programs,
        }
        old = {
            "document_type": row.document_type,
            "applicable_document_types": list(row.applicable_document_types),
            "program": row.program,
            "applicable_programs": list(row.applicable_programs),
        }
        if (
            row.document_type == COURSE_SPEC_DOCUMENT_TYPE
            and new["document_type"] != COURSE_SPEC_DOCUMENT_TYPE
        ):
            # QA-008 course-spec chunks are never reclassified by this backfill.
            continue
        if new != old:
            changes.append(ScopeChange(row.chunk_id, old, new))
    return changes


def summarize(changes: list[ScopeChange], top: int = 10) -> dict[str, object]:
    programs: Counter[str] = Counter()
    for change in changes:
        programs.update(change.new["applicable_programs"])  # type: ignore[arg-type]
    return {
        "chunks_to_reclassify": len(changes),
        "new_document_types": dict(Counter(str(c.new["document_type"]) for c in changes)),
        "top_programs": programs.most_common(top),
    }


def load_rows(session: Session, source_id: str | None) -> list[ChunkScopeRow]:
    from app.rag.models.orm import RagChunk, RagSource

    stmt = select(
        RagChunk.chunk_id,
        RagChunk.text,
        RagChunk.document_type,
        RagChunk.applicable_document_types,
        RagChunk.program,
        RagChunk.applicable_programs,
        RagSource.document_types,
        RagSource.programs,
    ).join(RagSource, RagSource.source_id == RagChunk.source_id)
    if source_id:
        stmt = stmt.where(RagChunk.source_id == source_id)
    return [
        ChunkScopeRow(
            chunk_id=r[0], text=r[1], document_type=r[2],
            applicable_document_types=list(r[3] or []), program=r[4],
            applicable_programs=list(r[5] or []),
            source_document_types=list(r[6] or []), source_programs=list(r[7] or []),
        )
        for r in session.execute(stmt).all()
    ]


def apply_changes(session: Session, changes: list[ScopeChange]) -> int:
    """UPDATE only the four scope columns (never ``text`` or ``embedding``)."""

    from sqlalchemy import update

    from app.rag.models.orm import RagChunk

    for change in changes:
        session.execute(
            update(RagChunk).where(RagChunk.chunk_id == change.chunk_id).values(**change.new)
        )
    return len(changes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="report only; change nothing")
    mode.add_argument("--apply", action="store_true", help="commit the metadata updates")
    parser.add_argument("--source-id", help="limit to one source, e.g. SRC-BYLAW_2023_PDF")
    args = parser.parse_args(argv)

    from app.db.session import get_session_factory

    with get_session_factory()() as session:
        rows = load_rows(session, args.source_id)
        changes = plan_changes(rows)
        report = summarize(changes)
        print(f"scanned chunks: {len(rows)}")
        for key, value in report.items():
            print(f"{key}: {value}")
        if args.dry_run:
            print("dry-run: no changes written")
            return 0
        applied = apply_changes(session, changes)
        session.commit()
        print(f"applied updates: {applied} (embedding and text untouched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
