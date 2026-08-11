"""Phase 11: 固定输入快照表, 支持历史重放与 as-of 语义。

Revision ID: 0013
Revises: 0012
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "input_snapshots",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("business_date", sa.String(length=10), nullable=False),
        sa.Column("snapshot_type", sa.String(length=24), nullable=False),
        sa.Column("scope_key", sa.String(length=255), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_run_id", sa.String(length=36), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scope_key",
            "content_hash",
            name="uq_input_snapshots_scope_hash",
        ),
    )
    op.create_index(op.f("ix_input_snapshots_club_id"), "input_snapshots", ["club_id"])
    op.create_index(op.f("ix_input_snapshots_scope_key"), "input_snapshots", ["scope_key"])


def downgrade() -> None:
    op.drop_index(op.f("ix_input_snapshots_scope_key"), table_name="input_snapshots")
    op.drop_index(op.f("ix_input_snapshots_club_id"), table_name="input_snapshots")
    op.drop_table("input_snapshots")
