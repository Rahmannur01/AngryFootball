"""add lineup ready status

Revision ID: a6c2d9e4f107
Revises: f4b8d1e6a203
Create Date: 2026-11-29

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a6c2d9e4f107"
down_revision: Union[str, Sequence[str], None] = "f4b8d1e6a203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user_buses",
        sa.Column(
            "is_lineup_ready",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    # Keep complete constructions which existed before this status was added.
    op.execute(
        sa.text(
            """
            UPDATE user_buses
            SET is_lineup_ready = true
            WHERE (
                SELECT COUNT(*)
                FROM user_footballers
                JOIN footballers
                    ON footballers.id = user_footballers.footballer_id
                WHERE user_footballers.user_id = user_buses.user_id
                  AND user_footballers.slot_id IS NOT NULL
                  AND user_footballers.character_type_id IS NOT NULL
                  AND user_footballers.character_type_id > 0
                  AND (
                      footballers.position IS NULL
                      OR footballers.position <> 'Goalkeeper'
                  )
            ) = 10
            """
        )
    )
    op.create_index(
        "ix_user_buses_is_lineup_ready",
        "user_buses",
        ["is_lineup_ready"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_buses_is_lineup_ready",
        table_name="user_buses",
    )
    op.drop_column("user_buses", "is_lineup_ready")
