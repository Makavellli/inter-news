"""为 stories 增加中文编辑字段(title_zh/body_zh/edit_status/edited_at)。

Revision ID: 0011
Revises: 0010
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stories", sa.Column("title_zh", sa.Text(), nullable=True))
    op.add_column("stories", sa.Column("body_zh", sa.Text(), nullable=True))
    op.add_column(
        "stories",
        sa.Column("edit_status", sa.String(length=16), nullable=True, server_default="raw"),
    )
    op.add_column("stories", sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("stories", "edited_at")
    op.drop_column("stories", "edit_status")
    op.drop_column("stories", "body_zh")
    op.drop_column("stories", "title_zh")
