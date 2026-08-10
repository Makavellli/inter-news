"""Create provenance_edges table.

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-10
"""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provenance_edges",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("news_item_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("relation", sa.String(length=16), nullable=False),
        sa.Column("reporter_id", sa.String(length=64), nullable=True),
        sa.Column("reporter_name", sa.String(length=255), nullable=True),
        sa.Column("organization_id", sa.String(length=64), nullable=True),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence_snippet", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["news_item_id"], ["news_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_provenance_edges_news_item_id"),
        "provenance_edges",
        ["news_item_id"],
    )
    op.create_index(op.f("ix_provenance_edges_club_id"), "provenance_edges", ["club_id"])
    op.create_index(
        op.f("ix_provenance_edges_reporter_id"),
        "provenance_edges",
        ["reporter_id"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_provenance_edges_reporter_id"), table_name="provenance_edges")
    op.drop_index(op.f("ix_provenance_edges_club_id"), table_name="provenance_edges")
    op.drop_index(op.f("ix_provenance_edges_news_item_id"), table_name="provenance_edges")
    op.drop_table("provenance_edges")
