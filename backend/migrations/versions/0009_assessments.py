"""performance tests, security scans and sign-offs

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-28 15:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "active_testing",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("app_url", sa.String(length=500), nullable=True),
        sa.Column("api_url", sa.String(length=500), nullable=True),
        sa.Column("max_users", sa.Integer(), nullable=False),
        sa.Column("metrics_url", sa.String(length=500), nullable=True),
        sa.Column("allowed_by", sa.Uuid(), nullable=True),
        sa.Column("allowed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["allowed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id"),
    )
    op.create_table(
        "quality_gates",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("gates", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id"),
    )
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("agent", sa.String(length=30), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("decision", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "agent", "number"),
    )
    op.create_index(op.f("ix_assessments_project_id"), "assessments", ["project_id"])
    op.add_column("analyses", sa.Column("assessment_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_analyses_assessment_id"), "analyses", ["assessment_id"])
    op.create_foreign_key(
        "analyses_assessment_id_fkey",
        "analyses",
        "assessments",
        ["assessment_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("one_subject", "analyses", type_="check")
    op.create_check_constraint(
        "one_subject",
        "analyses",
        "num_nonnulls(document_id, design_id, run_id, change_id, assessment_id) = 1",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("delete from analyses where assessment_id is not null")
    op.drop_constraint("one_subject", "analyses", type_="check")
    op.create_check_constraint(
        "one_subject", "analyses", "num_nonnulls(document_id, design_id, run_id, change_id) = 1"
    )
    op.drop_constraint("analyses_assessment_id_fkey", "analyses", type_="foreignkey")
    op.drop_index(op.f("ix_analyses_assessment_id"), table_name="analyses")
    op.drop_column("analyses", "assessment_id")
    op.drop_index(op.f("ix_assessments_project_id"), table_name="assessments")
    op.drop_table("assessments")
    op.drop_table("quality_gates")
    op.drop_table("active_testing")
