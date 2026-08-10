"""Create quality_evaluations table.

Revision ID: 0010
Revises: 0009
Create Date: 2026-08-10
"""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quality_evaluations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("report_date", sa.String(length=10), nullable=False),
        sa.Column("gold_count", sa.Integer(), nullable=False),
        sa.Column("captured_count", sa.Integer(), nullable=False),
        sa.Column("overlaps", sa.Integer(), nullable=False),
        sa.Column("duplicate_story_count", sa.Integer(), nullable=False),
        sa.Column("fact_errors", sa.Integer(), nullable=False),
        sa.Column("serious_errors", sa.Integer(), nullable=False),
        sa.Column("recall", sa.Float(), nullable=False),
        sa.Column("precision", sa.Float(), nullable=False),
        sa.Column("duplicate_rate", sa.Float(), nullable=False),
        sa.Column("fact_error_rate", sa.Float(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("club_id", "report_date", name="uq_quality_eval_club_date"),
    )
    op.create_index(op.f("ix_quality_evaluations_club_id"), "quality_evaluations", ["club_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_quality_evaluations_club_id"), table_name="quality_evaluations")
    op.drop_table("quality_evaluations")
