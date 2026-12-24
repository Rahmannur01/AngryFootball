"""add fixture import tracking

Revision ID: 9c4e7a1b2d36
Revises: 6a2f9c4d8e17
Create Date: 2026-12-23

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c4e7a1b2d36"
down_revision: Union[str, Sequence[str], None] = "6a2f9c4d8e17"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create per-fixture import checkpoints."""

    op.create_table(
        "football_statistics_fixture_imports",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("api_fixture_id", sa.Integer(), nullable=False),
        sa.Column("api_league_id", sa.Integer(), nullable=False),
        sa.Column(
            "fixture_date",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "processing",
                "completed",
                "failed",
                name="football_statistics_fixture_import_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="ck_football_statistics_fixture_imports_attempts_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["football_statistics_periods.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "period_id",
            "api_fixture_id",
            name="uq_football_statistics_fixture_imports_period_fixture",
        ),
    )
    op.create_index(
        "ix_football_statistics_fixture_imports_league_date",
        "football_statistics_fixture_imports",
        ["api_league_id", "fixture_date"],
        unique=False,
    )
    op.create_index(
        "ix_football_statistics_fixture_imports_period_status",
        "football_statistics_fixture_imports",
        ["period_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    """Remove per-fixture import checkpoints."""

    op.drop_index(
        "ix_football_statistics_fixture_imports_period_status",
        table_name="football_statistics_fixture_imports",
    )
    op.drop_index(
        "ix_football_statistics_fixture_imports_league_date",
        table_name="football_statistics_fixture_imports",
    )
    op.drop_table("football_statistics_fixture_imports")
