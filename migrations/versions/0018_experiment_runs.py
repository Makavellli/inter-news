"""实验模式: 同一输入快照的 A/B 权重 Edition 对比与裁决。

Revision ID: 0018
Revises: 0017
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "experiment_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("business_date", sa.String(length=10), nullable=False),
        sa.Column("input_snapshot_id", sa.String(length=36), nullable=False),
        sa.Column("base_edition_id", sa.String(length=36), nullable=False),
        sa.Column("variant_edition_id", sa.String(length=36), nullable=False),
        sa.Column("base_rules_version", sa.String(length=16), nullable=False),
        sa.Column("variant_rules_version", sa.String(length=16), nullable=False),
        sa.Column("override_spec", sa.JSON(), nullable=False),
        sa.Column("base_weights", sa.JSON(), nullable=False),
        sa.Column("variant_weights", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("winner", sa.String(length=8), nullable=True),
        sa.Column("decided_by", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_experiment_runs_club_id"), "experiment_runs", ["club_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_experiment_runs_club_id"), table_name="experiment_runs")
    op.drop_table("experiment_runs")
