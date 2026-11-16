"""add match shot initial state

Revision ID: f4b8d1e6a203
Revises: e2a7c9d4b610
Create Date: 2026-11-15

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f4b8d1e6a203"
down_revision: Union[str, Sequence[str], None] = "e2a7c9d4b610"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    shot_status = sa.Enum(
        "start",
        "shot",
        name="match_shot_status",
        native_enum=False,
        create_constraint=False,
    )
    op.add_column(
        "match_shots",
        sa.Column(
            "status",
            shot_status,
            nullable=False,
            server_default="shot",
        ),
    )
    op.create_check_constraint(
        "match_shot_status",
        "match_shots",
        "status IN ('start', 'shot')",
    )
    op.alter_column(
        "match_shots",
        "status",
        server_default=None,
    )

    op.drop_constraint(
        "ck_match_shots_sequence_range",
        "match_shots",
        type_="check",
    )
    op.create_check_constraint(
        "ck_match_shots_sequence_range",
        "match_shots",
        "sequence BETWEEN 0 AND 10",
    )


def downgrade() -> None:
    op.execute("DELETE FROM match_shots WHERE sequence = 0")
    op.drop_constraint(
        "ck_match_shots_sequence_range",
        "match_shots",
        type_="check",
    )
    op.create_check_constraint(
        "ck_match_shots_sequence_range",
        "match_shots",
        "sequence BETWEEN 1 AND 10",
    )

    op.drop_constraint(
        "match_shot_status",
        "match_shots",
        type_="check",
    )
    op.drop_column("match_shots", "status")
