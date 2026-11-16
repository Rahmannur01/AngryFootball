"""add match shots

Revision ID: e2a7c9d4b610
Revises: d8f2a1c4e709
Create Date: 2026-11-15

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2a7c9d4b610"
down_revision: Union[str, Sequence[str], None] = "d8f2a1c4e709"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "match_shots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("match_id", sa.Integer(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("goal_scored", sa.Boolean(), nullable=False),
        sa.Column("objects_remaining", sa.Integer(), nullable=False),
        sa.Column("footballers_remaining", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sequence BETWEEN 1 AND 10",
            name="ck_match_shots_sequence_range",
        ),
        sa.CheckConstraint(
            "objects_remaining >= 0",
            name="ck_match_shots_objects_remaining_nonnegative",
        ),
        sa.CheckConstraint(
            "footballers_remaining BETWEEN 0 AND 10",
            name="ck_match_shots_footballers_remaining_range",
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "match_id",
            "sequence",
            name="uq_match_shots_match_id_sequence",
        ),
    )


def downgrade() -> None:
    op.drop_table("match_shots")
