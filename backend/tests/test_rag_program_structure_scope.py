"""Program-structure (curriculum table) scoping for multi-program bylaw PDFs."""

from __future__ import annotations

import hashlib

import pytest

from app.rag.ingestion.backfill_metadata import ChunkScopeRow, plan_changes
from app.rag.metadata.enricher import MetadataEnricher, detect_program_structure
from app.rag.metadata.taxonomy import PROGRAM_STRUCTURE_DOCUMENT_TYPE, SUPPORTED_DOCUMENT_TYPES
from app.rag.models.domain import ChunkDraft, DocumentMetadata

# Fixtures reproduce the real SRC-BYLAW_2023_PDF table text (page 69 ARCH, page 90 CSYE,
# a CAIE semester table) in the one-cell-per-line shape the extractor produces.
ARCH_P69 = (
    "Pool of Architecture AD Concentration Courses\nARC411\nArchitecture and Dwelling Studio\n3\n6\n150\n1\n4\n0\n5\n"
    "ARC412\nThematic Design Studio\n3\n6\n150\n1\n4\n0\n5\n-\nARCH Elective (1) AD & BT**\n2\n3\n75\n2\n0\n0\n2\n"
    "ARC492\nARCH Graduation Project (3) AD & BT\n6\n13\n325\n0\n12\n0\n12\n"
)
CSYE_P90 = (
    "CSYE Elective (4)*\n2\n4\n100\n2\n0\n0\n2\n0\n0\n0\n0\n0\n0\n0\nCSE492\nCSYE Graduation Project (3)\n3\n5\n125\n1\n4\n0\n5\n"
    "Total\n144\n250\n6250\n108\n80\n34\n222\nPool of CSYE Computer Design Courses*\nCSE314\n"
    "Fault-Tolerant Digital Systems**\n2\n4\n100\n2\n1\n0\n2\n"
)
CAIE_TABLE = (
    "Code\nCourse Title\nWeight\nContact Hours\nPre-requisites\nCH\nECTS\nSWL\nLec\nTut\nLab\nTT\n"
    "CSE382\nIntroduction to Machine learning\n3\n5\n125\n2\n2\n0\n4\nPHM113 AND CSE141\n-\nCAIE Elective (2)\n3\n5\n125\n"
    "2\n2\n0\n4\n-\nCAIE Elective (3)\n3\n5\n125\n2\n2\n0\n4\nCSE392\nCAIE Graduation Project (1)\n"
)
REGULATION_PARAGRAPH = (
    "Article 12. A student may register for at most 18 credit hours per semester under the "
    "academic regulation unless the program council approves otherwise. The CSYE and ARCH "
    "programs follow the same rule."
)
SOURCE = DocumentMetadata(
    source_id="SRC-BYLAW_2023_PDF", file_name="b.pdf", document_title="Bylaw 2023",
    document_types=["Regulation"], regulations=[2023], programs=[], languages=["en"],
    official_status="OFFICIAL", file_hash="a" * 64, page_count=700,
)


def _draft(text: str) -> ChunkDraft:
    return ChunkDraft(
        chunk_id="c0", source_id="SRC-BYLAW_2023_PDF", text=text, page_start=1, page_end=1,
        chunk_index=0, text_hash=hashlib.sha256(text.encode()).hexdigest(),
    )


@pytest.mark.parametrize(("text", "program"), [(ARCH_P69, "ARCH"), (CSYE_P90, "CSYE"), (CAIE_TABLE, "CAIE")])
def test_curriculum_tables_are_scoped_to_their_program(text: str, program: str) -> None:
    assert PROGRAM_STRUCTURE_DOCUMENT_TYPE == "PROGRAM_STRUCTURE" in SUPPORTED_DOCUMENT_TYPES
    assert detect_program_structure(text).program == program
    chunk = MetadataEnricher().enrich(_draft(text), SOURCE)
    assert chunk.document_type == "PROGRAM_STRUCTURE"
    assert chunk.applicable_document_types == ["PROGRAM_STRUCTURE"]
    assert chunk.applicable_programs == [program] and chunk.program == program


def test_regulation_paragraph_and_multi_program_tables_are_unchanged() -> None:
    assert detect_program_structure(REGULATION_PARAGRAPH) is None
    chunk = MetadataEnricher().enrich(_draft(REGULATION_PARAGRAPH), SOURCE)
    assert chunk.document_type == "REGULATION" and chunk.applicable_programs == []
    assert detect_program_structure(ARCH_P69 + CSYE_P90) is None  # two programs: fail closed
    assert detect_program_structure("ASU Elective (1)\n" + "3\n5\n125\n2\n" * 4) is None  # ASU is not a program


def _row(
    text: str, doc_type: str | None = "REGULATION", programs: list[str] | None = None, program: str | None = None
) -> ChunkScopeRow:
    return ChunkScopeRow(
        chunk_id=hashlib.md5(text.encode()).hexdigest(), text=text, document_type=doc_type,
        applicable_document_types=[doc_type] if doc_type else [], program=program,
        applicable_programs=programs or [], source_document_types=["Regulation"], source_programs=[],
    )


def _applied(row: ChunkScopeRow, change) -> ChunkScopeRow:
    new = change.new
    return ChunkScopeRow(
        chunk_id=row.chunk_id, text=row.text, document_type=new["document_type"],
        applicable_document_types=new["applicable_document_types"], program=new["program"],
        applicable_programs=new["applicable_programs"],
        source_document_types=row.source_document_types, source_programs=row.source_programs,
    )


def test_backfill_plan_is_idempotent_and_leaves_module_specs_alone() -> None:
    spec_text = (
        "Taught in Program(s)\nAs major in Program(s) Code(s)\nCAIE\nAs minor in Program(s) Code(s)\n"
        "Assessment Weights\nStudent Activities (SA)\nMidterm (MT)\n"
    )
    rows = [
        _row(ARCH_P69), _row(CSYE_P90), _row(REGULATION_PARAGRAPH),
        _row(spec_text, "MODULE_SPEC", ["CAIE"], "CAIE"),
        # a QA-008 MODULE_SPEC chunk that also looks like a table must stay MODULE_SPEC
        _row(CAIE_TABLE, "MODULE_SPEC", ["CAIE"], "CAIE"),
    ]
    first = plan_changes(rows)
    assert {c.new["applicable_programs"][0] for c in first} == {"ARCH", "CSYE"}
    assert all(c.new["document_type"] == "PROGRAM_STRUCTURE" for c in first)
    touched = {c.chunk_id for c in first}
    assert rows[3].chunk_id not in touched and rows[4].chunk_id not in touched

    by_id = {c.chunk_id: c for c in first}
    after = [_applied(r, by_id[r.chunk_id]) if r.chunk_id in by_id else r for r in rows]
    assert plan_changes(after) == []  # second run changes 0 rows


# ------------------------------------------------------ named program-header chunks
ARCH_P69_HEADER = (
    "جامعة عي ن شمس–\nكلية الهندسة\nالئحة الدراسة لمرحلة البكالوريوس\nPage 61 of 828\nAdmission Policy\n"
    "To maintain the quality and excellency of the “Architectural Engineering Program”, the candidate "
    "students applying to the program, either\nFreshman students who have passed Level 1, should qualify.\n"
    "Required Courses\nIn order to get a Bachelor of Science Degree in this program, the following set of "
    "courses need to be completed.\nTable 21 List of Architectural Engineering Program Requirements courses.\n"
)
CSYE_P90_HEADER = (
    "Page 82 of 828\nRequired Courses\nIn order to get a Bachelor of Science Degree in this program, the "
    "following set of courses need to be completed.\nTable 24 List of Computer and Systems Engineering "
    "Program Requirements courses.\nCode\nCourse Title\nWeight\nContact Hours\n"
)
ARTICLE_23 = (
    "Article (23): Study Plan. The student registers for courses each semester according to the program "
    "requirements and the Admission Policy of the faculty, as approved by the Faculty Council."
)


@pytest.mark.parametrize(
    ("text", "program"), [(ARCH_P69_HEADER, "ARCH"), (CSYE_P90_HEADER, "CSYE")]
)
def test_named_program_header_chunks_are_scoped(text: str, program: str) -> None:
    assert detect_program_structure(text).program == program
    chunk = MetadataEnricher().enrich(_draft(text), SOURCE)
    assert chunk.document_type == "PROGRAM_STRUCTURE" and chunk.applicable_programs == [program]


def test_general_articles_and_ambiguous_titles_are_untouched() -> None:
    assert detect_program_structure(ARTICLE_23) is None
    both = ARCH_P69_HEADER + "\nList of Computer and Systems Engineering Program Requirements\n"
    assert detect_program_structure(both) is None  # two titles: fail closed
    conflicting = ARCH_P69_HEADER + CSYE_P90.replace("Pool of CSYE", "Pool of CSYE")
    assert detect_program_structure(conflicting) is None  # title ARCH vs table code CSYE
    assert detect_program_structure("The Architectural Engineering Program admits students.") is None


def test_header_chunk_backfill_is_idempotent_and_skips_module_spec() -> None:
    rows = [_row(ARCH_P69_HEADER), _row(ARCH_P69_HEADER, "MODULE_SPEC", ["ARCH"], "ARCH")]
    first = plan_changes(rows)
    assert [c.chunk_id for c in first] == [rows[0].chunk_id]
    assert plan_changes([_applied(rows[0], first[0]), rows[1]]) == []
