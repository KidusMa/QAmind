"""document parts

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-26 08:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("documents", sa.Column("parts", postgresql.JSONB(none_as_null=True), nullable=True))
    op.add_column("documents", sa.Column("part_count", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("documents", "part_count", server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("documents", "part_count")
    op.drop_column("documents", "parts")
