"""Create review_cases (advisor review cases: a copy of one flagged answer)."""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "review_cases",
        sa.Column("case_id", sa.String(36), nullable=False),
        sa.Column("student_id", sa.String(120), nullable=False),
        sa.Column("advisor_id", sa.String(120), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snapshot", _JSON, nullable=False),
        sa.Column("issue", sa.Text(), nullable=False),
        sa.Column("assistant_answer", sa.Text(), nullable=False),
        sa.Column("answer_language", sa.String(20), nullable=True),
        sa.Column("review_reasons", _JSON, nullable=False),
        sa.Column("results", _JSON, nullable=False),
        sa.Column("citations", _JSON, nullable=False),
        sa.Column("student_note", sa.Text(), nullable=True),
        sa.Column("advisor_reply", _JSON, nullable=True),
        sa.Column("private_note", sa.Text(), server_default="", nullable=False),
        sa.Column("source_session_id", sa.String(36), nullable=False),
        sa.Column("source_turn_index", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("case_id", name="pk_review_cases"),
        sa.UniqueConstraint(
            "student_id", "source_session_id", "source_turn_index",
            name="uq_review_cases_student_turn",
        ),
    )
    op.create_index("ix_review_cases_student_id", "review_cases", ["student_id"])
    op.create_index("ix_review_cases_advisor_id", "review_cases", ["advisor_id"])


def downgrade() -> None:
    op.drop_index("ix_review_cases_advisor_id", table_name="review_cases")
    op.drop_index("ix_review_cases_student_id", table_name="review_cases")
    op.drop_table("review_cases")
