"""Web 控制台持久化操作队列、事件与审计。

Revision ID: 0019
Revises: 0018
Create Date: 2026-08-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operation_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("operation_id", sa.String(length=96), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=True),
        sa.Column("business_date", sa.String(length=10), nullable=True),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("config_hash", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index(
        op.f("ix_operation_requests_operation_id"), "operation_requests", ["operation_id"]
    )
    op.create_index(op.f("ix_operation_requests_club_id"), "operation_requests", ["club_id"])
    op.create_index(
        op.f("ix_operation_requests_business_date"), "operation_requests", ["business_date"]
    )
    op.create_index(op.f("ix_operation_requests_status"), "operation_requests", ["status"])

    op.create_table(
        "operation_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("operation_request_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("stage_id", sa.String(length=64), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["operation_request_id"], ["operation_requests.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("operation_request_id", "sequence", name="uq_operation_event_seq"),
    )
    op.create_index(
        op.f("ix_operation_events_operation_request_id"),
        "operation_events",
        ["operation_request_id"],
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=96), nullable=False),
        sa.Column("target_type", sa.String(length=48), nullable=False),
        sa.Column("target_id", sa.String(length=128), nullable=True),
        sa.Column("operation_request_id", sa.String(length=36), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("before", sa.JSON(), nullable=False),
        sa.Column("after", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=True),
        sa.Column("result", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["operation_request_id"], ["operation_requests.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_events_action"), "audit_events", ["action"])
    op.create_index(
        op.f("ix_audit_events_operation_request_id"),
        "audit_events",
        ["operation_request_id"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_audit_events_operation_request_id"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_action"), table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index(op.f("ix_operation_events_operation_request_id"), table_name="operation_events")
    op.drop_table("operation_events")
    op.drop_index(op.f("ix_operation_requests_status"), table_name="operation_requests")
    op.drop_index(op.f("ix_operation_requests_business_date"), table_name="operation_requests")
    op.drop_index(op.f("ix_operation_requests_club_id"), table_name="operation_requests")
    op.drop_index(op.f("ix_operation_requests_operation_id"), table_name="operation_requests")
    op.drop_table("operation_requests")
