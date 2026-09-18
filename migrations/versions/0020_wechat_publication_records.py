"""微信公众号草稿箱发布记录。

Revision ID: 0020
Revises: 0019
Create Date: 2026-08-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publication_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("business_date", sa.String(length=10), nullable=False),
        sa.Column("edition_id", sa.String(length=36), nullable=False),
        sa.Column("channel_id", sa.String(length=32), nullable=False),
        sa.Column("render_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=True),
        sa.Column("external_url", sa.String(length=255), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("edition_id", "channel_id", name="uq_publication_records_edition_channel"),
    )
    op.create_index(
        op.f("ix_publication_records_club_id"), "publication_records", ["club_id"]
    )
    op.create_index(
        op.f("ix_publication_records_edition_id"), "publication_records", ["edition_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_publication_records_edition_id"), table_name="publication_records")
    op.drop_index(op.f("ix_publication_records_club_id"), table_name="publication_records")
    op.drop_table("publication_records")
