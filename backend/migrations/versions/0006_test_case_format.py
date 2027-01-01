"""test case format

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-26 07:20:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for name in ("description", "actual"):
        # Tests that are already there get an empty text.
        op.add_column("test_cases", sa.Column(name, sa.Text(), nullable=False, server_default=""))
        op.alter_column("test_cases", name, server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("test_cases", "actual")
    op.drop_column("test_cases", "description")
