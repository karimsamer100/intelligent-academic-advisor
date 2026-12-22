"""Contract for ``GET /sources/text``."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class SourceText(BaseModel):
    source_id: str | None
    title: str | None
    page: int | str | None
    # RULE: the text stored with the rule. DOCUMENT: the indexed document text.
    kind: Literal["RULE", "DOCUMENT"] | None
    # None when the original text is not stored; the document and page still help.
    text: str | None
