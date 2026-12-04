"""add match shot types

Revision ID: e7a9c3d5f401
Revises: c4e8f2a6b309
Create Date: 2026-12-04

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7a9c3d5f401"
down_revision: Union[str, Sequence[str], None] = "c4e8f2a6b309"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    shot_type = sa.Enum(
        "normal",
        "boost",
        "bomb",
        name="match_shot_type",
        native_enum=False,
        create_constraint=False,
    )
    op.add_column(
        "match_shots",
        sa.Column("shot_type", shot_type, nullable=True),
    )
    op.add_column(
        "match_shots",
        sa.Column("ability_activation_ms", sa.Float(), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE match_shots SET shot_type = 'normal' "
            "WHERE sequence <> 0"
        )
    )

    op.create_check_constraint(
        "match_shot_type",
        "match_shots",
        "shot_type IN ('normal', 'boost', 'bomb')",
    )
    op.create_check_constraint(
        "ck_match_shots_ability_activation_ms_nonnegative",
        "match_shots",
        "ability_activation_ms >= 0",
    )
    op.create_check_constraint(
        "ck_match_shots_shot_type_by_sequence",
        "match_shots",
        "(sequence = 0 AND shot_type IS NULL) "
        "OR (sequence <> 0 AND shot_type IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_match_shots_ability_matches_type",
        "match_shots",
        "(shot_type = 'bomb' AND ability_activation_ms IS NOT NULL) "
        "OR (shot_type IN ('normal', 'boost') "
        "AND ability_activation_ms IS NULL) "
        "OR (shot_type IS NULL AND ability_activation_ms IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_match_shots_ability_matches_type",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "ck_match_shots_shot_type_by_sequence",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "ck_match_shots_ability_activation_ms_nonnegative",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "match_shot_type",
        "match_shots",
        type_="check",
    )
    op.drop_column("match_shots", "ability_activation_ms")
    op.drop_column("match_shots", "shot_type")
