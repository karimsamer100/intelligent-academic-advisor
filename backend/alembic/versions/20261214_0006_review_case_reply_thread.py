"""Keep every advisor reply on a review case (a thread), not only the latest."""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "review_cases",
        sa.Column("advisor_replies", _JSON, nullable=False, server_default=sa.text("'[]'")),
    )
    # Existing cases: the one stored reply becomes the first entry of the thread.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "UPDATE review_cases SET advisor_replies = jsonb_build_array(advisor_reply) "
            "WHERE advisor_reply IS NOT NULL AND advisor_reply::text <> 'null'"
        )
    else:
        op.execute(
            "UPDATE review_cases SET advisor_replies = json_array(json(advisor_reply)) "
            "WHERE advisor_reply IS NOT NULL"
        )


def downgrade() -> None:
    # advisor_reply still holds the latest reply, so nothing is lost for the old schema.
    op.drop_column("review_cases", "advisor_replies")
