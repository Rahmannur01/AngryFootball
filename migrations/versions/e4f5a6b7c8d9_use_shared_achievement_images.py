"""use shared achievement images

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
Create Date: 2026-12-10

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "d3e4f5a6b7c8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ACHIEVEMENT_IMAGES = {
    "certificate": ("Gramota_closed.webp", "Gramota_open.webp"),
    "medal": ("Medal_closed.webp", "Medal_open.webp"),
    "cup": ("Kubok_closed.webp", "Kubok_open.webp"),
}


def _achievement_table() -> sa.TableClause:
    return sa.table(
        "achievements",
        sa.column("id", sa.Integer()),
        sa.column("code", sa.String()),
        sa.column("difficulty", sa.String()),
        sa.column("locked_image", sa.String()),
        sa.column("unlocked_image", sa.String()),
    )


def upgrade() -> None:
    achievements = _achievement_table()
    connection = op.get_bind()

    for difficulty, (locked_file, unlocked_file) in (
        ACHIEVEMENT_IMAGES.items()
    ):
        connection.execute(
            sa.update(achievements)
            .where(achievements.c.difficulty == difficulty)
            .values(
                locked_image=f"/static/achievements/{locked_file}",
                unlocked_image=f"/static/achievements/{unlocked_file}",
            )
        )


def downgrade() -> None:
    achievements = _achievement_table()
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(achievements.c.id, achievements.c.code)
    )

    for achievement_id, code in rows:
        connection.execute(
            sa.update(achievements)
            .where(achievements.c.id == achievement_id)
            .values(
                locked_image=(
                    f"/static/achievements/locked/{code}.webp"
                ),
                unlocked_image=(
                    f"/static/achievements/unlocked/{code}.webp"
                ),
            )
        )
