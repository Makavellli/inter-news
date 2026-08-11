"""Phase 11 MVP: 版本化 StageArtifact DAG 与 EditionSpec/Edition 表。

Revision ID: 0012
Revises: 0011
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stage_artifacts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("job_run_id", sa.String(length=36), nullable=True),
        sa.Column("stage_run_id", sa.String(length=36), nullable=True),
        sa.Column("artifact_type", sa.String(length=32), nullable=False),
        sa.Column("contract_version", sa.String(length=16), nullable=False),
        sa.Column("scope_key", sa.String(length=255), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("storage_ref", sa.Text(), nullable=True),
        sa.Column("config_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "artifact_type",
            "scope_key",
            "contract_version",
            "content_hash",
            name="uq_stage_artifacts_type_scope_hash",
        ),
    )
    op.create_index(op.f("ix_stage_artifacts_artifact_type"), "stage_artifacts", ["artifact_type"])
    op.create_index(op.f("ix_stage_artifacts_scope_key"), "stage_artifacts", ["scope_key"])

    op.create_table(
        "stage_artifact_inputs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("output_artifact_id", sa.String(length=36), nullable=False),
        sa.Column("input_artifact_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["output_artifact_id"], ["stage_artifacts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["input_artifact_id"], ["stage_artifacts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "output_artifact_id",
            "input_artifact_id",
            "role",
            name="uq_stage_artifact_inputs_triple",
        ),
    )
    op.create_index(
        op.f("ix_stage_artifact_inputs_output_artifact_id"),
        "stage_artifact_inputs",
        ["output_artifact_id"],
    )

    op.create_table(
        "edition_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("business_date", sa.String(length=10), nullable=False),
        sa.Column("profile_id", sa.String(length=64), nullable=False),
        sa.Column("profile_version", sa.String(length=16), nullable=False),
        sa.Column("input_snapshot_id", sa.String(length=36), nullable=False),
        sa.Column("context_snapshot_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id",
            "business_date",
            "profile_id",
            "profile_version",
            "input_snapshot_id",
            name="uq_edition_runs_identity",
        ),
    )
    op.create_index(op.f("ix_edition_runs_club_date"), "edition_runs", ["club_id", "business_date"])

    op.create_table(
        "edition_modules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("edition_id", sa.String(length=36), nullable=False),
        sa.Column("module_id", sa.String(length=64), nullable=False),
        sa.Column("module_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("priority_tier", sa.String(length=16), nullable=False),
        sa.Column("render_hints", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["edition_id"], ["edition_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("edition_id", "position", name="uq_edition_modules_position"),
        sa.UniqueConstraint("edition_id", "module_id", name="uq_edition_modules_id"),
    )
    op.create_index(op.f("ix_edition_modules_edition_id"), "edition_modules", ["edition_id"])

    op.create_table(
        "edition_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("edition_module_id", sa.String(length=36), nullable=False),
        sa.Column("story_id", sa.String(length=36), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("content_priority", sa.Float(), nullable=False),
        sa.Column("certainty_label", sa.String(length=32), nullable=False),
        sa.Column("fact_refs", sa.JSON(), nullable=False),
        sa.Column("source_refs", sa.JSON(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["edition_module_id"], ["edition_modules.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_edition_items_module_id"), "edition_items", ["edition_module_id"])

    op.create_table(
        "render_artifacts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("edition_id", sa.String(length=36), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("template_id", sa.String(length=64), nullable=False),
        sa.Column("template_version", sa.String(length=16), nullable=False),
        sa.Column("renderer_version", sa.String(length=16), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["edition_id"], ["edition_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "edition_id",
            "format",
            "template_id",
            "template_version",
            "renderer_version",
            name="uq_render_artifacts_identity",
        ),
    )
    op.create_index(op.f("ix_render_artifacts_edition_id"), "render_artifacts", ["edition_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_render_artifacts_edition_id"), table_name="render_artifacts")
    op.drop_table("render_artifacts")
    op.drop_index(op.f("ix_edition_items_module_id"), table_name="edition_items")
    op.drop_table("edition_items")
    op.drop_index(op.f("ix_edition_modules_edition_id"), table_name="edition_modules")
    op.drop_table("edition_modules")
    op.drop_index(op.f("ix_edition_runs_club_date"), table_name="edition_runs")
    op.drop_table("edition_runs")
    op.drop_index(
        op.f("ix_stage_artifact_inputs_output_artifact_id"),
        table_name="stage_artifact_inputs",
    )
    op.drop_table("stage_artifact_inputs")
    op.drop_index(op.f("ix_stage_artifacts_scope_key"), table_name="stage_artifacts")
    op.drop_index(op.f("ix_stage_artifacts_artifact_type"), table_name="stage_artifacts")
    op.drop_table("stage_artifacts")
