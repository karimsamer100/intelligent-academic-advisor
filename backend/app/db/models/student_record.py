"""Confirmed SIS imports: parsed whitelist only, never the raw paste."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")
_BigIntPk = BigInteger().with_variant(Integer(), "sqlite")


class StudentImportedRecordRow(Base):
    __tablename__ = "student_imported_records"
    __table_args__ = (
        # At most one active (non-superseded) import per student.
        Index(
            "uq_student_imported_records_active",
            "student_id",
            unique=True,
            postgresql_where=text("NOT superseded"),
            sqlite_where=text("NOT superseded"),
        ),
    )

    id: Mapped[int] = mapped_column(_BigIntPk, primary_key=True, autoincrement=True)
    student_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    parsed: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    parser_version: Mapped[str] = mapped_column(String(40), nullable=False)
    superseded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false()
    )
