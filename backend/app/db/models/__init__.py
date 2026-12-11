"""Import ORM models so Alembic can register them on ``Base.metadata``."""

from app.db.models.chat import ChatSessionRow, ChatTurnRow  # noqa: F401
from app.db.models.review_case import ReviewCaseRow  # noqa: F401
from app.db.models.student_record import StudentImportedRecordRow  # noqa: F401
from app.rag.models.orm import RagChunk, RagSource  # noqa: F401

__all__ = ["ChatSessionRow", "ChatTurnRow", "RagChunk", "RagSource", "ReviewCaseRow", "StudentImportedRecordRow"]
