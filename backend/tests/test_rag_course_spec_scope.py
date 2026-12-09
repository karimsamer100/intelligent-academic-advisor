"""QA-008: course-spec sheets in multi-program bylaw PDFs are scoped, not shared."""

from __future__ import annotations

import dataclasses
import hashlib

import pytest

from app.rag.ingestion.backfill_metadata import (
    ChunkScopeRow,
    apply_changes,
    plan_changes,
    summarize,
)
from app.rag.metadata.enricher import MetadataEnricher, detect_course_spec
from app.rag.metadata.taxonomy import COURSE_SPEC_DOCUMENT_TYPE, SUPPORTED_DOCUMENT_TYPES
from app.rag.models.domain import (
    ChunkDraft,
    DocumentMetadata,
    RetrievalFilters,
    StoredChunk,
)
from app.rag.repositories.memory_repository import MemoryChunkRepository

HEAD = "ng Institutions\n☐ GOAL 17: Partnerships to achieve the Goal\nTaught in Program(s)\n"


def _spec(major: str, minor: str = "") -> str:
    return (
        HEAD + f"As major in Program(s) Code(s)\n{major}\nAs minor in Program(s) Code(s)\n"
        + (minor + "\n" if minor else "")
        + "Assessment Weights\nStudent Activities (SA)\nMidterm (MT)\n"
    )


REGULATION_TEXT = (
    "Article 12. A student may register for at most 18 credit hours per semester "
    "under the academic regulation unless the program council approves otherwise."
)
PAGES = {546: ("ELCE", ["ELCE"]), 345: ("MDPE; AUTO; MCTR", ["MDPE", "AUTO", "MCTR"]),
         668: ("CISE", ["CISE"]), 580: ("CAIE", ["CAIE"]), 342: ("AUTO", ["AUTO"])}

SOURCE = DocumentMetadata(
    source_id="SRC-BYLAW_2023_PDF", file_name="b.pdf", document_title="Bylaw 2023",
    document_types=["Regulation"], regulations=[2023], programs=[], languages=["en"],
    official_status="OFFICIAL", file_hash="a" * 64, page_count=700,
)


def _draft(text: str, idx: int = 0) -> ChunkDraft:
    return ChunkDraft(
        chunk_id=f"c{idx}", source_id="SRC-BYLAW_2023_PDF", text=text, page_start=1,
        page_end=1, chunk_index=idx, text_hash=hashlib.sha256(text.encode()).hexdigest(),
    )


@pytest.mark.parametrize(("page", "case"), PAGES.items())
def test_course_spec_pages_are_reclassified_with_programs(page, case) -> None:
    raw, expected = case
    chunk = MetadataEnricher().enrich(_draft(_spec(raw), page), SOURCE)
    assert COURSE_SPEC_DOCUMENT_TYPE == "MODULE_SPEC" in SUPPORTED_DOCUMENT_TYPES
    assert chunk.document_type == "MODULE_SPEC"
    assert chunk.applicable_document_types == ["MODULE_SPEC"]
    assert chunk.applicable_programs == expected
    assert chunk.program == (expected[0] if len(expected) == 1 else None)


def test_minor_programs_are_included_and_empty_minor_is_ignored() -> None:
    assert detect_course_spec(_spec("MCTA", "MESE")).programs == ("MCTA", "MESE")
    assert detect_course_spec(_spec("CAIE")).programs == ("CAIE",)  # "Assessment Weights" not a code


def test_general_regulation_clause_stays_shared_regulation() -> None:
    assert detect_course_spec(REGULATION_TEXT) is None
    chunk = MetadataEnricher().enrich(_draft(REGULATION_TEXT), SOURCE)
    assert chunk.document_type == "REGULATION"
    assert chunk.applicable_document_types == ["REGULATION"]
    assert chunk.applicable_programs == [] and chunk.program is None


def test_spec_without_program_lines_is_not_regulation_but_stays_unscoped() -> None:
    text = "Assessment Weights\nRequired SWL\nEquivalent ECTS 6"
    chunk = MetadataEnricher().enrich(_draft(text), SOURCE)
    assert chunk.document_type == "MODULE_SPEC" and chunk.applicable_programs == []


def test_non_regulation_sources_are_not_reclassified() -> None:
    source = SOURCE.model_copy(update={"document_types": ["Course Handbook"]})
    chunk = MetadataEnricher().enrich(_draft(_spec("AUTO")), source)
    assert chunk.document_type == "COURSE_HANDBOOK"


# ------------------------------------------------------------ retrieval filter
def _repo() -> MemoryChunkRepository:
    repo = MemoryChunkRepository()
    stored: list[StoredChunk] = []
    texts = {f"spec{p}": _spec(raw) for p, (raw, _) in PAGES.items()}
    texts["reg"] = REGULATION_TEXT
    for i, (cid, text) in enumerate(texts.items()):
        d = MetadataEnricher().enrich(_draft(text, i).model_copy(update={"chunk_id": cid}), SOURCE)
        stored.append(StoredChunk(**d.model_dump(), embedding=[1.0, 0.0],
                                  embedding_model="m", pipeline_version="p", official_status="OFFICIAL"))
    repo.replace_source(SOURCE, stored)
    return repo


def _ids(repo, **kw) -> set[str]:
    filters = RetrievalFilters(regulation=2023, program="CAIE", **kw)
    return {e.chunk_id for e in repo.search([1.0, 0.0], filters, 20)}


def test_regulation_query_excludes_other_program_specs() -> None:
    assert _ids(_repo(), document_types=["REGULATION"]) == {"reg"}


def test_module_spec_query_is_program_scoped() -> None:
    assert _ids(_repo(), document_types=["MODULE_SPEC"]) == {"spec580"}  # CAIE only
    # without a type filter: shared regulation + CAIE spec, never ELCE/AUTO/CISE
    assert _ids(_repo()) == {"reg", "spec580"}


# ---------------------------------------------------------------- backfill
def _row(cid: str, text: str, *, old_type="REGULATION", programs=()) -> ChunkScopeRow:
    return ChunkScopeRow(
        chunk_id=cid, text=text, document_type=old_type,
        applicable_document_types=[old_type], program=None,
        applicable_programs=list(programs), source_document_types=["Regulation"],
        source_programs=[],
    )


def test_backfill_plan_dry_run_and_idempotency() -> None:
    rows = [_row("a", _spec("ELCE")), _row("b", _spec("MDPE; AUTO; MCTR")), _row("c", REGULATION_TEXT)]
    changes = plan_changes(rows)
    assert {c.chunk_id for c in changes} == {"a", "b"}
    report = summarize(changes)
    assert report["chunks_to_reclassify"] == 2
    assert report["new_document_types"] == {"MODULE_SPEC": 2}
    assert dict(report["top_programs"])["AUTO"] == 1

    # apply to the in-memory rows, then re-plan: nothing left to change
    by_id = {c.chunk_id: c.new for c in changes}
    applied = [
        dataclasses.replace(r, **by_id.get(r.chunk_id, {})) for r in rows
    ]
    assert plan_changes(applied) == []


def test_backfill_apply_updates_only_scope_columns() -> None:
    class FakeSession:
        def __init__(self) -> None:
            self.statements = []

        def execute(self, stmt) -> None:
            self.statements.append(stmt)

    session = FakeSession()
    changes = plan_changes([_row("a", _spec("CISE"))])
    assert apply_changes(session, changes) == 1
    compiled = session.statements[0].compile()
    assert set(compiled.params) - {"chunk_id_1"} == {
        "document_type", "applicable_document_types", "program", "applicable_programs"
    }
    assert "embedding" not in str(compiled) and "text" not in str(compiled).split("WHERE")[0].replace("document_types", "")
