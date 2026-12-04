"""add match simulation state

Revision ID: b9d3e7f1a205
Revises: a6c2d9e4f107
Create Date: 2026-12-04

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b9d3e7f1a205"
down_revision: Union[str, Sequence[str], None] = "a6c2d9e4f107"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _snapshot_type() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "matches",
        sa.Column("world_snapshot", _snapshot_type(), nullable=True),
    )
    op.add_column(
        "matches",
        sa.Column("processing_shot_key", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "matches",
        sa.Column("processing_sequence", sa.Integer(), nullable=True),
    )
    op.add_column(
        "matches",
        sa.Column(
            "processing_started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.create_unique_constraint(
        "uq_matches_processing_shot_key",
        "matches",
        ["processing_shot_key"],
    )
    op.create_check_constraint(
        "ck_matches_processing_sequence_range",
        "matches",
        "processing_sequence BETWEEN 1 AND 10",
    )
    op.create_check_constraint(
        "ck_matches_processing_fields_complete",
        "matches",
        "(processing_shot_key IS NULL "
        "AND processing_sequence IS NULL "
        "AND processing_started_at IS NULL) "
        "OR (processing_shot_key IS NOT NULL "
        "AND processing_sequence IS NOT NULL "
        "AND processing_started_at IS NOT NULL)",
    )
    op.create_index(
        "ix_matches_processing_started_at",
        "matches",
        ["processing_started_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_matches_processing_started_at",
        table_name="matches",
    )
    op.drop_constraint(
        "ck_matches_processing_fields_complete",
        "matches",
        type_="check",
    )
    op.drop_constraint(
        "ck_matches_processing_sequence_range",
        "matches",
        type_="check",
    )
    op.drop_constraint(
        "uq_matches_processing_shot_key",
        "matches",
        type_="unique",
    )
    op.drop_column("matches", "processing_started_at")
    op.drop_column("matches", "processing_sequence")
    op.drop_column("matches", "processing_shot_key")
    op.drop_column("matches", "world_snapshot")
