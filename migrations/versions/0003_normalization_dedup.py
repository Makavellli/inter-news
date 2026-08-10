"""Add normalization fields and dedup_candidates table.

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-10
"""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("news_items", sa.Column("normalized_title", sa.Text(), nullable=True))
    op.add_column("news_items", sa.Column("normalized_body", sa.Text(), nullable=True))
    op.add_column("news_items", sa.Column("body_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "news_items",
        sa.Column("url_normalization_version", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "news_items",
        sa.Column("time_normalization_version", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "news_items",
        sa.Column("text_normalization_version", sa.String(length=16), nullable=True),
    )
    op.create_index(op.f("ix_news_items_body_hash"), "news_items", ["body_hash"])

    op.create_table(
        "dedup_candidates",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("left_news_item_id", sa.String(length=36), nullable=False),
        sa.Column("right_news_item_id", sa.String(length=36), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("rules_version", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["left_news_item_id"], ["news_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["right_news_item_id"], ["news_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "left_news_item_id",
            "right_news_item_id",
            "reason",
            "rules_version",
            name="uq_dedup_candidates_pair",
        ),
    )
    op.create_index(
        op.f("ix_dedup_candidates_left_news_item_id"),
        "dedup_candidates",
        ["left_news_item_id"],
    )
    op.create_index(
        op.f("ix_dedup_candidates_right_news_item_id"),
        "dedup_candidates",
        ["right_news_item_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_dedup_candidates_right_news_item_id"),
        table_name="dedup_candidates",
    )
    op.drop_index(
        op.f("ix_dedup_candidates_left_news_item_id"),
        table_name="dedup_candidates",
    )
    op.drop_table("dedup_candidates")
    op.drop_index(op.f("ix_news_items_body_hash"), table_name="news_items")
    op.drop_column("news_items", "text_normalization_version")
    op.drop_column("news_items", "time_normalization_version")
    op.drop_column("news_items", "url_normalization_version")
    op.drop_column("news_items", "body_hash")
    op.drop_column("news_items", "normalized_body")
    op.drop_column("news_items", "normalized_title")
