"""vendors: the last listing day (BSIL-95)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-28 17:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """One nullable column: backward-compatible for blue-green."""
    op.add_column("vendors", sa.Column("listed_until", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("vendors", "listed_until")
