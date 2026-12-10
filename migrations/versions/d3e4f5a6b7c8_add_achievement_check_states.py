"""add achievement check states

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-12-09

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_achievement_check_states",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("match_revision", sa.Integer(), nullable=False),
        sa.Column(
            "checked_match_revision",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "catalog_fingerprint",
            sa.String(length=64),
            nullable=True,
        ),
        sa.Column(
            "checked_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "match_revision >= 0",
            name="ck_user_achievement_check_states_match_revision",
        ),
        sa.CheckConstraint(
            "checked_match_revision IS NULL "
            "OR checked_match_revision >= 0",
            name=(
                "ck_user_achievement_check_states_checked_match_revision"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("user_achievement_check_states")
