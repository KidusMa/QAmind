"""sample test cases

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-28 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("test_cases", sa.Column("sample", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("test_cases", "sample", server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("test_cases", "sample")
