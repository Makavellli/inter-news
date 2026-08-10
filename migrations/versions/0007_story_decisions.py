"""Create story_decisions table.

Revision ID: 0007
Revises: 0006
Create Date: 2026-08-10
"""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "story_decisions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("importance", sa.Float(), nullable=False),
        sa.Column("publish_level", sa.String(length=16), nullable=False),
        sa.Column("rules_version", sa.String(length=16), nullable=False),
        sa.Column("qualifier", sa.Boolean(), nullable=False),
        sa.Column("explanation", sa.JSON(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("story_id", "rules_version", name="uq_story_decisions_story_rules"),
    )
    op.create_index(op.f("ix_story_decisions_story_id"), "story_decisions", ["story_id"])
    op.create_index(op.f("ix_story_decisions_club_id"), "story_decisions", ["club_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_story_decisions_club_id"), table_name="story_decisions")
    op.drop_index(op.f("ix_story_decisions_story_id"), table_name="story_decisions")
    op.drop_table("story_decisions")
