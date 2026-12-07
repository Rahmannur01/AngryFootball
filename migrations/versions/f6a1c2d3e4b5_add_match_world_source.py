"""add match world source

Revision ID: f6a1c2d3e4b5
Revises: e7a9c3d5f401
Create Date: 2026-12-06

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f6a1c2d3e4b5"
down_revision: Union[str, Sequence[str], None] = "e7a9c3d5f401"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _snapshot_type() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "matches",
        sa.Column("world_source", sa.String(length=6), nullable=True),
    )

    matches = sa.table(
        "matches",
        sa.column("id", sa.Integer()),
        sa.column("world_snapshot", _snapshot_type()),
        sa.column("world_source", sa.String(length=6)),
    )
    connection = op.get_bind()
    active_snapshots = connection.execute(
        sa.select(matches.c.id, matches.c.world_snapshot).where(
            matches.c.world_snapshot.is_not(None)
        )
    ).all()
    for match_id, snapshot in active_snapshots:
        if not isinstance(snapshot, dict):
            continue
        source = snapshot.get("world_source")
        if source not in {"client", "server"}:
            source = "server"
        connection.execute(
            matches.update()
            .where(matches.c.id == match_id)
            .values(world_source=source)
        )

    op.create_check_constraint(
        "match_world_source",
        "matches",
        "world_source IN ('client', 'server')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "match_world_source",
        "matches",
        type_="check",
    )
    op.drop_column("matches", "world_source")
