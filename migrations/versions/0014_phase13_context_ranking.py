"""Phase 13: StoryClassification/EditorialContext/RankDecision/ReviewAction 表。

Revision ID: 0014
Revises: 0013
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "story_classifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("team_scope", sa.String(length=24), nullable=False),
        sa.Column("competition", sa.String(length=64), nullable=True),
        sa.Column("people", sa.JSON(), nullable=False),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("rules_version", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("operator", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "story_id",
            "rules_version",
            name="uq_story_classifications_story_rules",
        ),
    )
    op.create_index(
        op.f("ix_story_classifications_story_id"), "story_classifications", ["story_id"]
    )
    op.create_index(
        op.f("ix_story_classifications_club_id"), "story_classifications", ["club_id"]
    )

    op.create_table(
        "editorial_contexts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("business_date", sa.String(length=10), nullable=False),
        sa.Column("context_id", sa.String(length=32), nullable=False),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("rules_version", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id",
            "business_date",
            "context_id",
            "rules_version",
            name="uq_editorial_contexts_identity",
        ),
    )
    op.create_index(op.f("ix_editorial_contexts_club_id"), "editorial_contexts", ["club_id"])

    op.create_table(
        "rank_decisions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("business_date", sa.String(length=10), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=False),
        sa.Column("module_id", sa.String(length=64), nullable=False),
        sa.Column("tier", sa.String(length=8), nullable=False),
        sa.Column("rank_position", sa.Integer(), nullable=True),
        sa.Column("content_priority", sa.Float(), nullable=False),
        sa.Column("breakdown", sa.JSON(), nullable=False),
        sa.Column("strong_rule_hits", sa.JSON(), nullable=False),
        sa.Column("rules_version", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "story_id",
            "business_date",
            "rules_version",
            name="uq_rank_decisions_identity",
        ),
    )
    op.create_index(op.f("ix_rank_decisions_club_id"), "rank_decisions", ["club_id"])
    op.create_index(op.f("ix_rank_decisions_story_id"), "rank_decisions", ["story_id"])

    op.create_table(
        "review_actions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("business_date", sa.String(length=10), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=24), nullable=False),
        sa.Column("module_id", sa.String(length=64), nullable=True),
        sa.Column("target_position", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("operator", sa.String(length=64), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_review_actions_club_id"), "review_actions", ["club_id"])
    op.create_index(op.f("ix_review_actions_story_id"), "review_actions", ["story_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_review_actions_story_id"), table_name="review_actions")
    op.drop_index(op.f("ix_review_actions_club_id"), table_name="review_actions")
    op.drop_table("review_actions")
    op.drop_index(op.f("ix_rank_decisions_story_id"), table_name="rank_decisions")
    op.drop_index(op.f("ix_rank_decisions_club_id"), table_name="rank_decisions")
    op.drop_table("rank_decisions")
    op.drop_index(op.f("ix_editorial_contexts_club_id"), table_name="editorial_contexts")
    op.drop_table("editorial_contexts")
    op.drop_index(op.f("ix_story_classifications_club_id"), table_name="story_classifications")
    op.drop_index(op.f("ix_story_classifications_story_id"), table_name="story_classifications")
    op.drop_table("story_classifications")
