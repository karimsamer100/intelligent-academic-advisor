"""Direct questions, the attached plan and the answer receipt on review cases."""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "review_cases",
        sa.Column("kind", sa.String(20), nullable=False, server_default="ANSWER"),
    )
    op.add_column("review_cases", sa.Column("receipt", _JSON, nullable=True))
    op.add_column("review_cases", sa.Column("plan", _JSON, nullable=True))


def downgrade() -> None:
    # Direct questions have no chat answer, which the older version cannot show.
    op.execute("DELETE FROM review_cases WHERE kind = 'QUESTION'")
    op.drop_column("review_cases", "plan")
    op.drop_column("review_cases", "receipt")
    op.drop_column("review_cases", "kind")
