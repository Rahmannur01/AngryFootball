"""add footballer fixture statistics

Revision ID: 537b6e1d2520
Revises: f5a6b7c8d9e0
Create Date: 2026-12-22

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "537b6e1d2520"
down_revision: Union[str, Sequence[str], None] = "f5a6b7c8d9e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create import periods and per-fixture footballer statistics."""

    op.create_table(
        "football_statistics_periods",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "loading",
                "active",
                "failed",
                name="football_statistics_period_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "activated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "end_date >= start_date",
            name="ck_football_statistics_periods_date_order",
        ),
        sa.CheckConstraint(
            "season >= 2000 AND season <= 2100",
            name="ck_football_statistics_periods_season_range",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "season",
            "start_date",
            "end_date",
            name="uq_football_statistics_periods_window",
        ),
    )
    op.create_index(
        "ix_football_statistics_periods_status",
        "football_statistics_periods",
        ["status"],
        unique=False,
    )

    op.create_table(
        "footballer_fixture_statistics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("footballer_id", sa.Integer(), nullable=False),
        sa.Column("api_fixture_id", sa.Integer(), nullable=False),
        sa.Column("api_team_id", sa.Integer(), nullable=False),
        sa.Column("api_league_id", sa.Integer(), nullable=False),
        sa.Column(
            "fixture_date",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("shirt_number", sa.Integer(), nullable=True),
        sa.Column("position", sa.String(length=10), nullable=True),
        sa.Column(
            "rating",
            sa.Numeric(precision=8, scale=6),
            nullable=True,
        ),
        sa.Column("captain", sa.Boolean(), nullable=True),
        sa.Column("substitute", sa.Boolean(), nullable=True),
        sa.Column("offsides", sa.Integer(), nullable=True),
        sa.Column("shots_total", sa.Integer(), nullable=True),
        sa.Column("shots_on_target", sa.Integer(), nullable=True),
        sa.Column("goals", sa.Integer(), nullable=True),
        sa.Column("goals_conceded", sa.Integer(), nullable=True),
        sa.Column("assists", sa.Integer(), nullable=True),
        sa.Column("saves", sa.Integer(), nullable=True),
        sa.Column("passes_total", sa.Integer(), nullable=True),
        sa.Column("key_passes", sa.Integer(), nullable=True),
        sa.Column("pass_accuracy", sa.Integer(), nullable=True),
        sa.Column("tackles", sa.Integer(), nullable=True),
        sa.Column("blocks", sa.Integer(), nullable=True),
        sa.Column("interceptions", sa.Integer(), nullable=True),
        sa.Column("duels", sa.Integer(), nullable=True),
        sa.Column("duels_won", sa.Integer(), nullable=True),
        sa.Column("dribbles_attempted", sa.Integer(), nullable=True),
        sa.Column("dribbles_successful", sa.Integer(), nullable=True),
        sa.Column("dribbled_past", sa.Integer(), nullable=True),
        sa.Column("fouls_drawn", sa.Integer(), nullable=True),
        sa.Column("fouls_committed", sa.Integer(), nullable=True),
        sa.Column("yellow_cards", sa.Integer(), nullable=True),
        sa.Column("red_cards", sa.Integer(), nullable=True),
        sa.Column("penalties_won", sa.Integer(), nullable=True),
        sa.Column("penalties_committed", sa.Integer(), nullable=True),
        sa.Column("penalties_scored", sa.Integer(), nullable=True),
        sa.Column("penalties_missed", sa.Integer(), nullable=True),
        sa.Column("penalties_saved", sa.Integer(), nullable=True),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "minutes IS NULL OR minutes >= 0",
            name="ck_footballer_fixture_statistics_minutes_nonnegative",
        ),
        sa.CheckConstraint(
            "pass_accuracy IS NULL OR pass_accuracy BETWEEN 0 AND 100",
            name="ck_footballer_fixture_statistics_pass_accuracy_range",
        ),
        sa.CheckConstraint(
            "rating IS NULL OR rating BETWEEN 0 AND 10",
            name="ck_footballer_fixture_statistics_rating_range",
        ),
        sa.CheckConstraint(
            "shirt_number IS NULL OR shirt_number BETWEEN 0 AND 99",
            name="ck_footballer_fixture_statistics_shirt_number_range",
        ),
        sa.ForeignKeyConstraint(
            ["footballer_id"],
            ["footballers.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["football_statistics_periods.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "api_fixture_id",
            "footballer_id",
            name="uq_footballer_fixture_statistics_fixture_footballer",
        ),
    )
    op.create_index(
        "ix_footballer_fixture_statistics_footballer_date",
        "footballer_fixture_statistics",
        ["footballer_id", "fixture_date"],
        unique=False,
    )
    op.create_index(
        "ix_footballer_fixture_statistics_league_date",
        "footballer_fixture_statistics",
        ["api_league_id", "fixture_date"],
        unique=False,
    )
    op.create_index(
        "ix_footballer_fixture_statistics_period_footballer",
        "footballer_fixture_statistics",
        ["period_id", "footballer_id"],
        unique=False,
    )


def downgrade() -> None:
    """Remove per-fixture footballer statistics and import periods."""

    op.drop_index(
        "ix_footballer_fixture_statistics_period_footballer",
        table_name="footballer_fixture_statistics",
    )
    op.drop_index(
        "ix_footballer_fixture_statistics_league_date",
        table_name="footballer_fixture_statistics",
    )
    op.drop_index(
        "ix_footballer_fixture_statistics_footballer_date",
        table_name="footballer_fixture_statistics",
    )
    op.drop_table("footballer_fixture_statistics")
    op.drop_index(
        "ix_football_statistics_periods_status",
        table_name="football_statistics_periods",
    )
    op.drop_table("football_statistics_periods")
