"""add match shot post hit

Revision ID: a7b2c3d4e5f6
Revises: f6a1c2d3e4b5
Create Date: 2026-12-07

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "f6a1c2d3e4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "match_shots",
        sa.Column(
            "post_hit",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("match_shots", "post_hit")
