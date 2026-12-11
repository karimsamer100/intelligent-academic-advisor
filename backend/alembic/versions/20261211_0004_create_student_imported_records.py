"""Create student_imported_records (confirmed SIS imports, parsed whitelist only)."""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "student_imported_records",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), autoincrement=True, nullable=False),
        sa.Column("student_id", sa.String(120), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("parsed", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("parser_version", sa.String(40), nullable=False),
        sa.Column("superseded", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_student_imported_records"),
    )
    op.create_index(
        "ix_student_imported_records_student_id", "student_imported_records", ["student_id"]
    )
    op.create_index(
        "uq_student_imported_records_active",
        "student_imported_records",
        ["student_id"],
        unique=True,
        postgresql_where=sa.text("NOT superseded"),
        sqlite_where=sa.text("NOT superseded"),
    )


def downgrade() -> None:
    op.drop_index("uq_student_imported_records_active", table_name="student_imported_records")
    op.drop_index("ix_student_imported_records_student_id", table_name="student_imported_records")
    op.drop_table("student_imported_records")
