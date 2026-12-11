from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.metadata.taxonomy import (
    COURSE_SPEC_DOCUMENT_TYPE,
    COURSE_SPEC_STRONG_MARKERS,
    COURSE_SPEC_WEAK_MARKERS,
    PROGRAM_STRUCTURE_DOCUMENT_TYPE,
    TOPIC_KEYWORDS,
    canonical_document_type,
)
from app.rag.models.domain import ChunkDraft, DocumentMetadata

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_PROGRAM_CODE_RE = re.compile(r"^[A-Z]{3,6}$")
_MAJOR_RE = re.compile(
    r"As major in Program\(s\) Code\(s\)[ \t]*\n(?P<codes>[^\n]*)", re.IGNORECASE
)
_MINOR_RE = re.compile(
    r"As minor in Program\(s\) Code\(s\)[ \t]*\n(?P<codes>[^\n]*)", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class CourseSpecScope:
    """A detected course-specification sheet and the programs it lists."""

    programs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProgramStructureScope:
    """A curriculum table that names exactly one program."""

    program: str


# Program codes appear in curriculum tables as "CSYE Elective (4)", "ARCH
# Graduation Project (3)" or "Pool of CSYE Computer Design Courses".  ASU is the
# university-requirements block and ECE a department, not programs.
_STRUCTURE_CODE_PATTERNS = (
    re.compile(r"\b([A-Z]{3,6})\s+(?:Elective|Graduation\s+Project|Concentration)\b"),
    re.compile(r"\bPool\s+of\s+([A-Z]{3,6})\b"),
)
_NON_PROGRAM_TOKENS = frozenset({"ASU", "ECE", "UEL"})
_TABLE_HEADER_RE = re.compile(r"contact\s+hours|\bECTS\b|\bSWL\b", re.IGNORECASE)
_NUMERIC_LINE_RE = re.compile(r"[\d\s\-.%*]+")


# Exact FoE-ASU 2023 program titles ("List of <title> Program Requirements") and the
# program code of that program's own curriculum tables in SRC-BYLAW_2023_PDF.
_PROGRAM_TITLES: dict[str, str] = {
    "Architectural Engineering": "ARCH",
    "Automotive Engineering": "AUTO",
    "Building Engineering": "BLDG",
    "Civil Infrastructure Engineering": "CISE",
    "Communication Systems Engineering": "COMM",
    "Computer and Artificial Intelligence Engineering": "CAIE",
    "Computer and Systems Engineering": "CSYE",
    "Design and Production Engineering": "MDPE",
    "Electrical Power and Machines Engineering": "EPME",
    "Electronics and Communication": "ELCE",
    "Energy and Renewable Energy Engineering": "ERGY",
    "Environmental Architecture and Urbanism": "ENVR",
    "Housing Architecture and Urban Development": "HAUD",
    "Landscape Architecture": "LAAR",
    "Manufacturing Engineering": "MANF",
    "Materials Engineering": "MTRL",
    "Mechanical Power Engineering": "MEPE",
    "Mechatronics Engineering and Automation": "MCTA",
    "Mechatronics and Robotics Engineering": "MCTR",
    "Structural Engineering": "STRE",
    "Utilities and Infrastructure": "UINE",
    "Water Engineering and Hydraulic Structures": "WENG",
}
_TITLE_RES = tuple(
    (re.compile(rf"\b{re.escape(title)}\s+Program\b", re.IGNORECASE), code)
    for title, code in _PROGRAM_TITLES.items()
)
_TITLE_CONTEXT_RE = re.compile(
    r"Program\s+Requirements|Admission\s+Policy|Required\s+Courses", re.IGNORECASE
)


def _program_from_title(text: str) -> str | None:
    """Program named by an explicit title in a requirements/admission header."""

    if not _TITLE_CONTEXT_RE.search(text):
        return None
    codes = {code for pattern, code in _TITLE_RES if pattern.search(text)}
    return next(iter(codes)) if len(codes) == 1 else None


def _is_table_like(text: str) -> bool:
    if _TABLE_HEADER_RE.search(text):
        return True
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 8:
        return False
    numeric = sum(1 for line in lines if _NUMERIC_LINE_RE.fullmatch(line.strip()))
    return numeric / len(lines) >= 0.5


def detect_program_structure(text: str) -> ProgramStructureScope | None:
    """Detect a curriculum table or program-header chunk naming exactly one program.

    Evidence is a single program code in a table, or an explicit program title next to
    "Program Requirements" / "Admission Policy" / "Required Courses".  Two or more
    programs, none, or conflicting evidence leave the chunk unscoped (fail closed).
    """

    by_title = _program_from_title(text)
    by_code: str | None = None
    if _is_table_like(text):
        codes = {
            code
            for pattern in _STRUCTURE_CODE_PATTERNS
            for code in pattern.findall(text)
            if code not in _NON_PROGRAM_TOKENS
        }
        if len(codes) == 1:
            by_code = next(iter(codes))
        elif len(codes) > 1:
            return None
    if by_title and by_code and by_title != by_code:
        return None  # conflicting evidence: fail closed
    program = by_title or by_code
    return ProgramStructureScope(program=program) if program else None


@dataclass(frozen=True, slots=True)
class ChunkScope:
    document_type: str | None
    applicable_document_types: list[str]
    program: str | None
    applicable_programs: list[str]


def _program_codes(line: str) -> list[str]:
    """Codes from one header-value line; empty unless every token is a code."""

    tokens = [t for t in re.split(r"[;,\s]+", line.strip()) if t]
    if not tokens or not all(_PROGRAM_CODE_RE.fullmatch(t) for t in tokens):
        return []
    return tokens


def detect_course_spec(text: str) -> CourseSpecScope | None:
    """Deterministically detect a course-spec sheet and its listed programs."""

    lower = text.casefold()
    strong = any(marker in lower for marker in COURSE_SPEC_STRONG_MARKERS)
    weak = sum(1 for marker in COURSE_SPEC_WEAK_MARKERS if marker in lower)
    if not strong and weak < 2:
        return None
    codes: list[str] = []
    for pattern in (_MAJOR_RE, _MINOR_RE):
        match = pattern.search(text)
        if match:
            codes.extend(_program_codes(match.group("codes")))
    return CourseSpecScope(programs=tuple(dict.fromkeys(codes)))


class MetadataEnricher:
    """Narrows chunk metadata without inventing unsupported academic facts."""

    def enrich(self, chunk: ChunkDraft, source: DocumentMetadata) -> ChunkDraft:
        canonical_types = list(dict.fromkeys(canonical_document_type(x) for x in source.document_types if canonical_document_type(x)))
        scope = self.scope_for_text(chunk.text, canonical_types, source.programs)
        chunk.document_type = scope.document_type
        chunk.applicable_document_types = scope.applicable_document_types
        chunk.language = self.detect_language(chunk.text)
        chunk.regulation = self.infer_regulation(chunk.text, source.regulations)
        chunk.program = scope.program
        chunk.applicable_regulations = [chunk.regulation] if chunk.regulation is not None else list(dict.fromkeys(source.regulations))
        chunk.applicable_programs = scope.applicable_programs
        chunk.topic = self.infer_topic(chunk.text)
        chunk.metadata = {
            **chunk.metadata,
            "source_document_types": source.document_types,
            "source_regulations": source.regulations,
            "source_programs": source.programs,
            "metadata_scope_note": self._scope_note(chunk, source),
        }
        return chunk


    def scope_for_text(
        self, text: str, canonical_source_types: list[str], source_programs: list[str]
    ) -> ChunkScope:
        """Document-type/program scope of one chunk (shared by ingestion and backfill)."""

        spec = (
            detect_course_spec(text) if "REGULATION" in canonical_source_types else None
        )
        if spec is not None:
            programs = list(spec.programs) or list(dict.fromkeys(source_programs))
            return ChunkScope(
                document_type=COURSE_SPEC_DOCUMENT_TYPE,
                applicable_document_types=[COURSE_SPEC_DOCUMENT_TYPE],
                program=programs[0] if len(spec.programs) == 1 else None,
                applicable_programs=programs,
            )
        structure = (
            detect_program_structure(text) if "REGULATION" in canonical_source_types else None
        )
        if structure is not None:
            return ChunkScope(
                document_type=PROGRAM_STRUCTURE_DOCUMENT_TYPE,
                applicable_document_types=[PROGRAM_STRUCTURE_DOCUMENT_TYPE],
                program=structure.program,
                applicable_programs=[structure.program],
            )
        document_type = self.infer_document_type(text, canonical_source_types)
        program = self.infer_program(text, source_programs)
        return ChunkScope(
            document_type=document_type,
            applicable_document_types=[document_type]
            if document_type is not None
            else list(canonical_source_types),
            program=program,
            applicable_programs=[program]
            if program is not None
            else list(dict.fromkeys(source_programs)),
        )

    @staticmethod
    def infer_document_type(text: str, source_types: list[str]) -> str | None:
        if len(source_types) == 1:
            return source_types[0]
        if not source_types:
            return None
        lower = text.casefold()
        hints = {
            "REGULATION": ("bylaw", "regulation", "academic rule", "registration rules"),
            "PROCEDURE": ("procedure", "steps", "guideline", "upload", "submission"),
            "COURSE_HANDBOOK": ("course handbook", "course title", "course code", "credit hours"),
            "MODULE_SPEC": ("module specification", "module learning outcomes", "module title"),
            "TRAINING_HANDBOOK": ("training", "industrial training", "field training"),
        }
        matched = [t for t in source_types if any(k in lower for k in hints.get(t, ())) ]
        return matched[0] if len(set(matched)) == 1 else None

    @staticmethod
    def detect_language(text: str) -> str:
        arabic = len(_ARABIC_RE.findall(text))
        latin = len(_LATIN_RE.findall(text))
        total = arabic + latin
        if total == 0:
            return "und"
        ar_ratio = arabic / total
        en_ratio = latin / total
        if ar_ratio >= 0.2 and en_ratio >= 0.2:
            return "mixed"
        return "ar" if ar_ratio > en_ratio else "en"

    @staticmethod
    def infer_regulation(text: str, source_regulations: list[int]) -> int | None:
        if len(source_regulations) == 1:
            return source_regulations[0]
        lowered = text.casefold()
        mentions: list[int] = []
        for reg in source_regulations:
            year = str(reg)
            short = year[-2:]
            patterns = (
                rf"\bbylaw\s*[-:]?\s*{year}\b",
                rf"\bregulation(?:s)?\s*[-:]?\s*{year}\b",
                rf"\b{year}\s+bylaw\b",
                rf"\bug\s*{year}\b",
                rf"\b{short}p\b",
            )
            if any(re.search(pattern, lowered) for pattern in patterns):
                mentions.append(reg)
        return mentions[0] if len(set(mentions)) == 1 else None

    @staticmethod
    def infer_program(text: str, source_programs: list[str]) -> str | None:
        if len(source_programs) == 1:
            return source_programs[0]
        upper = text.upper()
        found = [p for p in source_programs if re.search(rf"\b{re.escape(p.upper())}\b", upper)]
        return found[0] if len(set(found)) == 1 else None

    @staticmethod
    def infer_topic(text: str) -> str:
        lower = text.casefold()
        scored: list[tuple[int, str]] = []
        for topic, keywords in TOPIC_KEYWORDS.items():
            score = sum(lower.count(keyword) for keyword in keywords)
            if score:
                scored.append((score, topic))
        if not scored:
            return "general"
        scored.sort(key=lambda item: (-item[0], item[1]))
        return scored[0][1]

    @staticmethod
    def _scope_note(chunk: ChunkDraft, source: DocumentMetadata) -> str:
        notes = []
        if len(source.regulations) > 1 and chunk.regulation is None:
            notes.append("regulation_not_narrowed; applicability inherited explicitly from source registry")
        if len(source.programs) > 1 and chunk.program is None:
            notes.append("program_not_narrowed; applicability inherited explicitly from source registry")
        if not source.programs:
            notes.append("program_applicability_unscoped_in_source_registry")
        return "; ".join(notes) or "chunk_scope_is_source_supported"
