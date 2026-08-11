"""Phase 15: SourceCandidate/Evidence、SourceHealth、ReliabilitySnapshot 表。

Revision ID: 0016
Revises: 0015
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_candidates",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("homepage_url", sa.Text(), nullable=True),
        sa.Column("source_type", sa.String(length=24), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("discovery_method", sa.String(length=24), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id", "kind", "name", name="uq_source_candidates_identity"
        ),
    )
    op.create_index(op.f("ix_source_candidates_club_id"), "source_candidates", ["club_id"])

    op.create_table(
        "source_candidate_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_type", sa.String(length=24), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("operator", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["source_candidates.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "candidate_id",
            "evidence_type",
            "value",
            name="uq_source_candidate_evidence_triple",
        ),
    )
    op.create_index(
        op.f("ix_source_candidate_evidence_candidate_id"),
        "source_candidate_evidence",
        ["candidate_id"],
    )

    op.create_table(
        "source_health_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("success_count", sa.Integer(), nullable=False),
        sa.Column("fail_count", sa.Integer(), nullable=False),
        sa.Column("avg_latency_ms", sa.Float(), nullable=True),
        sa.Column("parse_success_rate", sa.Float(), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("freshness_hours", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_source_health_snapshots_club_id"), "source_health_snapshots", ["club_id"]
    )
    op.create_index(
        op.f("ix_source_health_snapshots_source_id"), "source_health_snapshots", ["source_id"]
    )

    op.create_table(
        "reliability_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=16), nullable=False),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column("topic", sa.String(length=32), nullable=False),
        sa.Column("claim_type", sa.String(length=24), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("prior_alpha", sa.Float(), nullable=False),
        sa.Column("prior_beta", sa.Float(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("effective_samples", sa.Integer(), nullable=False),
        sa.Column("estimate", sa.Float(), nullable=True),
        sa.Column("interval_low", sa.Float(), nullable=True),
        sa.Column("interval_high", sa.Float(), nullable=True),
        sa.Column("drift", sa.Float(), nullable=True),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("model_version", sa.String(length=16), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_reliability_snapshots_subject_id"), "reliability_snapshots", ["subject_id"]
    )
    op.create_index(
        op.f("ix_reliability_snapshots_club_id"),
        "reliability_snapshots",
        ["club_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_reliability_snapshots_club_id"), table_name="reliability_snapshots"
    )
    op.drop_index(
        op.f("ix_reliability_snapshots_subject_id"), table_name="reliability_snapshots"
    )
    op.drop_table("reliability_snapshots")
    op.drop_index(op.f("ix_source_health_snapshots_source_id"), table_name="source_health_snapshots")
    op.drop_index(op.f("ix_source_health_snapshots_club_id"), table_name="source_health_snapshots")
    op.drop_table("source_health_snapshots")
    op.drop_index(
        op.f("ix_source_candidate_evidence_candidate_id"),
        table_name="source_candidate_evidence",
    )
    op.drop_table("source_candidate_evidence")
    op.drop_index(op.f("ix_source_candidates_club_id"), table_name="source_candidates")
    op.drop_table("source_candidates")
