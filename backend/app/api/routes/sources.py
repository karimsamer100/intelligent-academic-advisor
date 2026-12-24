"""Original text behind a citation (no LLM, nothing generated)."""

from typing import Any

from fastapi import APIRouter, Query

from app.api.deps import SignedInDependency, SourceLibraryDependency, SourceChunksDependency
from app.schemas.sources import SourceText

router = APIRouter(tags=["sources"])


@router.get(
    "/sources/text",
    response_model=SourceText,
    summary="The stored original text of one citation",
)
def source_text(
    _: SignedInDependency,
    library: SourceLibraryDependency,
    chunks: SourceChunksDependency,
    source_id: str | None = Query(default=None, max_length=200),
    page: str | None = Query(default=None, max_length=20),
    rule_id: str | None = Query(default=None, max_length=200),
    chunk_id: str | None = Query(default=None, max_length=200),
) -> Any:
    if chunk_id:
        found = chunks(chunk_id)
        if found is not None:
            return {
                "source_id": found["source_id"],
                "title": library.title(found["source_id"]) or found["title"],
                "page": found["page"],
                "kind": "DOCUMENT",
                "text": found["text"],
            }
    rule = library.rule(rule_id) if rule_id else None
    if rule is not None:
        return {
            "source_id": rule["source_id"],
            "title": library.title(rule["source_id"]),
            "page": rule["page"],
            "kind": "RULE",
            "text": rule["text"],
            "is_summary": rule["is_summary"],
            "course_code": rule["course_code"],
        }
    return {"source_id": source_id, "title": library.title(source_id), "page": page, "kind": None, "text": None}
