"""Contract for ``GET /sources/text``."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class SourceText(BaseModel):
    source_id: str | None
    title: str | None
    page: int | str | None
    # RULE: the rule as recorded from the page (a prerequisite table cell is kept
    # as a short expression). DOCUMENT: the document's own words.
    kind: Literal["RULE", "DOCUMENT"] | None
    # None when the original text is not stored; the document and page still help.
    text: str | None
    # True when ``text`` is our short form of the rule, not the document's own words.
    is_summary: bool = False
    # The course a prerequisite rule belongs to.
    course_code: str | None = None
