"""Phase 16: Fixture/Lineup/Appearance/SquadMembership/NationalTeamCallup 表。

Revision ID: 0017
Revises: 0016
Create Date: 2026-08-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fixtures",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("competition", sa.String(length=64), nullable=False),
        sa.Column("round_label", sa.String(length=64), nullable=True),
        sa.Column("home_club", sa.String(length=128), nullable=False),
        sa.Column("away_club", sa.String(length=128), nullable=False),
        sa.Column("kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("home_score", sa.Integer(), nullable=True),
        sa.Column("away_score", sa.Integer(), nullable=True),
        sa.Column("external_id", sa.String(length=128), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id",
            "competition",
            "home_club",
            "away_club",
            "kickoff_at",
            name="uq_fixtures_identity",
        ),
    )
    op.create_index(op.f("ix_fixtures_club_id"), "fixtures", ["club_id"])
    op.create_index(op.f("ix_fixtures_kickoff_at"), "fixtures", ["kickoff_at"])

    op.create_table(
        "lineups",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("fixture_id", sa.String(length=36), nullable=False),
        sa.Column("club", sa.String(length=16), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("position", sa.String(length=32), nullable=True),
        sa.Column("shirt_number", sa.Integer(), nullable=True),
        sa.Column("is_starting", sa.Boolean(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["fixture_id"], ["fixtures.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "fixture_id", "club", "player_name", name="uq_lineups_identity"
        ),
    )
    op.create_index(op.f("ix_lineups_fixture_id"), "lineups", ["fixture_id"])

    op.create_table(
        "player_appearances",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("fixture_id", sa.String(length=36), nullable=False),
        sa.Column("club", sa.String(length=16), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("goals", sa.Integer(), nullable=False),
        sa.Column("assists", sa.Integer(), nullable=False),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["fixture_id"], ["fixtures.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "fixture_id", "club", "player_name", name="uq_player_appearances_identity"
        ),
    )
    op.create_index(
        op.f("ix_player_appearances_fixture_id"), "player_appearances", ["fixture_id"]
    )

    op.create_table(
        "squad_memberships",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("team_scope", sa.String(length=24), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id", "player_name", "valid_from", name="uq_squad_memberships_identity"
        ),
    )
    op.create_index(
        op.f("ix_squad_memberships_club_id"), "squad_memberships", ["club_id"]
    )

    op.create_table(
        "national_team_callups",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("club_id", sa.String(length=64), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("national_team", sa.String(length=128), nullable=False),
        sa.Column("competition", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id",
            "player_name",
            "national_team",
            "valid_from",
            name="uq_national_team_callups_identity",
        ),
    )
    op.create_index(
        op.f("ix_national_team_callups_club_id"), "national_team_callups", ["club_id"]
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_national_team_callups_club_id"), table_name="national_team_callups"
    )
    op.drop_table("national_team_callups")
    op.drop_index(op.f("ix_squad_memberships_club_id"), table_name="squad_memberships")
    op.drop_table("squad_memberships")
    op.drop_index(op.f("ix_player_appearances_fixture_id"), table_name="player_appearances")
    op.drop_table("player_appearances")
    op.drop_index(op.f("ix_lineups_fixture_id"), table_name="lineups")
    op.drop_table("lineups")
    op.drop_index(op.f("ix_fixtures_kickoff_at"), table_name="fixtures")
    op.drop_index(op.f("ix_fixtures_club_id"), table_name="fixtures")
    op.drop_table("fixtures")
