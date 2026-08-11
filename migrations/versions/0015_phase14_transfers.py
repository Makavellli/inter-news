"""Phase 14: TransferCase/Claim/Outcome/ProbabilitySnapshot 表。

Revision ID: 0015
Revises: 0014
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "transfer_cases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("from_club", sa.String(length=128), nullable=True),
        sa.Column("to_club", sa.String(length=128), nullable=True),
        sa.Column("current_stage", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("story_ids", sa.JSON(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id",
            "player_name",
            "direction",
            name="uq_transfer_cases_identity",
        ),
    )
    op.create_index(op.f("ix_transfer_cases_club_id"), "transfer_cases", ["club_id"])

    op.create_table(
        "transfer_claims",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=True),
        sa.Column("claim_type", sa.String(length=24), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("from_club", sa.String(length=128), nullable=True),
        sa.Column("to_club", sa.String(length=128), nullable=True),
        sa.Column("amount_eur", sa.Float(), nullable=True),
        sa.Column("conditions", sa.JSON(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("raw_hash", sa.String(length=64), nullable=False),
        sa.Column("publisher", sa.String(length=128), nullable=True),
        sa.Column("origin_claim_id", sa.String(length=36), nullable=True),
        sa.Column("is_duplicate", sa.Boolean(), nullable=False),
        sa.Column("parse_confidence", sa.Float(), nullable=False),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["transfer_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["origin_claim_id"], ["transfer_claims.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "case_id",
            "story_id",
            "claim_type",
            "raw_hash",
            name="uq_transfer_claims_identity",
        ),
    )
    op.create_index(op.f("ix_transfer_claims_club_id"), "transfer_claims", ["club_id"])
    op.create_index(op.f("ix_transfer_claims_case_id"), "transfer_claims", ["case_id"])
    op.create_index(op.f("ix_transfer_claims_story_id"), "transfer_claims", ["story_id"])

    op.create_table(
        "transfer_claim_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("claim_id", sa.String(length=36), nullable=False),
        sa.Column("news_item_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_type", sa.String(length=24), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["claim_id"], ["transfer_claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["news_item_id"], ["news_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "claim_id",
            "news_item_id",
            "evidence_type",
            name="uq_transfer_claim_evidence_triple",
        ),
    )
    op.create_index(
        op.f("ix_transfer_claim_evidence_claim_id"), "transfer_claim_evidence", ["claim_id"]
    )
    op.create_index(
        op.f("ix_transfer_claim_evidence_news_item_id"), "transfer_claim_evidence", ["news_item_id"]
    )

    op.create_table(
        "transfer_claim_outcomes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("claim_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("outcome_type", sa.String(length=32), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("operator", sa.String(length=64), nullable=True),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["claim_id"], ["transfer_claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["transfer_cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "claim_id",
            "source_type",
            name="uq_transfer_outcomes_claim_source",
        ),
    )
    op.create_index(
        op.f("ix_transfer_claim_outcomes_claim_id"), "transfer_claim_outcomes", ["claim_id"]
    )
    op.create_index(
        op.f("ix_transfer_claim_outcomes_case_id"), "transfer_claim_outcomes", ["case_id"]
    )

    op.create_table(
        "transfer_probability_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("probability", sa.Float(), nullable=False),
        sa.Column("interval_low", sa.Float(), nullable=False),
        sa.Column("interval_high", sa.Float(), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("feature_breakdown", sa.JSON(), nullable=False),
        sa.Column("model_version", sa.String(length=16), nullable=False),
        sa.Column("evidence_cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["transfer_cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_transfer_probability_snapshots_case_id"),
        "transfer_probability_snapshots",
        ["case_id"],
    )
    op.create_index(
        op.f("ix_transfer_probability_snapshots_club_id"),
        "transfer_probability_snapshots",
        ["club_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_transfer_probability_snapshots_club_id"),
        table_name="transfer_probability_snapshots",
    )
    op.drop_index(
        op.f("ix_transfer_probability_snapshots_case_id"),
        table_name="transfer_probability_snapshots",
    )
    op.drop_table("transfer_probability_snapshots")
    op.drop_index(
        op.f("ix_transfer_claim_outcomes_case_id"), table_name="transfer_claim_outcomes"
    )
    op.drop_index(
        op.f("ix_transfer_claim_outcomes_claim_id"), table_name="transfer_claim_outcomes"
    )
    op.drop_table("transfer_claim_outcomes")
    op.drop_index(
        op.f("ix_transfer_claim_evidence_news_item_id"), table_name="transfer_claim_evidence"
    )
    op.drop_index(
        op.f("ix_transfer_claim_evidence_claim_id"), table_name="transfer_claim_evidence"
    )
    op.drop_table("transfer_claim_evidence")
    op.drop_index(op.f("ix_transfer_claims_story_id"), table_name="transfer_claims")
    op.drop_index(op.f("ix_transfer_claims_case_id"), table_name="transfer_claims")
    op.drop_index(op.f("ix_transfer_claims_club_id"), table_name="transfer_claims")
    op.drop_table("transfer_claims")
    op.drop_index(op.f("ix_transfer_cases_club_id"), table_name="transfer_cases")
    op.drop_table("transfer_cases")
