"""Create facts and fact_evidence tables.

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-10
"""

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "facts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("contradiction_group_id", sa.String(length=36), nullable=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_facts_story_id"), "facts", ["story_id"])
    op.create_index(op.f("ix_facts_club_id"), "facts", ["club_id"])
    op.create_index(op.f("ix_facts_category"), "facts", ["category"])
    op.create_index(
        op.f("ix_facts_contradiction_group_id"),
        "facts",
        ["contradiction_group_id"],
    )

    op.create_table(
        "fact_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("fact_id", sa.String(length=36), nullable=False),
        sa.Column("news_item_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["fact_id"], ["facts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["news_item_id"], ["news_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fact_id", "news_item_id", "role", name="uq_fact_evidence_item_role"),
    )
    op.create_index(op.f("ix_fact_evidence_fact_id"), "fact_evidence", ["fact_id"])
    op.create_index(op.f("ix_fact_evidence_news_item_id"), "fact_evidence", ["news_item_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_fact_evidence_news_item_id"), table_name="fact_evidence")
    op.drop_index(op.f("ix_fact_evidence_fact_id"), table_name="fact_evidence")
    op.drop_table("fact_evidence")
    op.drop_index(op.f("ix_facts_contradiction_group_id"), table_name="facts")
    op.drop_index(op.f("ix_facts_category"), table_name="facts")
    op.drop_index(op.f("ix_facts_club_id"), table_name="facts")
    op.drop_index(op.f("ix_facts_story_id"), table_name="facts")
    op.drop_table("facts")
