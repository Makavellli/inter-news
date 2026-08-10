"""Create daily_reports table.

Revision ID: 0008
Revises: 0007
Create Date: 2026-08-10
"""

from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("report_date", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("render_paths", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("club_id", "report_date", name="uq_daily_reports_club_date"),
    )
    op.create_index(op.f("ix_daily_reports_club_id"), "daily_reports", ["club_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_daily_reports_club_id"), table_name="daily_reports")
    op.drop_table("daily_reports")
