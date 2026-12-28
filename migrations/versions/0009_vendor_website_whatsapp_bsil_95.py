"""vendors: website, the WhatsApp button setting and the listing end date (BSIL-95)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-28 16:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """New nullable / defaulted columns only: backward-compatible for blue-green."""
    op.add_column("vendors", sa.Column("website", sa.String(length=300), nullable=True))
    op.add_column(
        "vendors",
        sa.Column("whatsapp", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column("vendors", sa.Column("listed_until", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("vendors", "listed_until")
    op.drop_column("vendors", "whatsapp")
    op.drop_column("vendors", "website")
