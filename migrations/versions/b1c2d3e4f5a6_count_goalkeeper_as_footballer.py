"""count goalkeeper as footballer

Revision ID: b1c2d3e4f5a6
Revises: a7b2c3d4e5f6
Create Date: 2026-12-09

"""

from typing import Sequence, Union

from alembic import op


revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "a7b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_match_shots_footballers_remaining_range",
        "match_shots",
        type_="check",
    )
    op.create_check_constraint(
        "ck_match_shots_footballers_remaining_range",
        "match_shots",
        "footballers_remaining BETWEEN 0 AND 11",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_match_shots_footballers_remaining_range",
        "match_shots",
        type_="check",
    )
    op.create_check_constraint(
        "ck_match_shots_footballers_remaining_range",
        "match_shots",
        "footballers_remaining BETWEEN 0 AND 10",
    )
