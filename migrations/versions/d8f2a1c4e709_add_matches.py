"""add matches

Revision ID: d8f2a1c4e709
Revises: b7e1c4a9f203
Create Date: 2026-11-14

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d8f2a1c4e709"
down_revision: Union[str, Sequence[str], None] = "b7e1c4a9f203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _snapshot_type() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    match_status = sa.Enum(
        "created",
        "completed",
        "expired",
        "cancelled",
        name="match_status",
        native_enum=False,
        create_constraint=True,
    )
    op.create_table(
        "matches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("match_key", sa.Uuid(), nullable=False),
        sa.Column("attacker_id", sa.Integer(), nullable=False),
        sa.Column("defender_id", sa.Integer(), nullable=False),
        sa.Column("defense_snapshot", _snapshot_type(), nullable=False),
        sa.Column("status", match_status, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "attacker_id <> defender_id",
            name="ck_matches_different_players",
        ),
        sa.ForeignKeyConstraint(
            ["attacker_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["defender_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "match_key",
            name="uq_matches_match_key",
        ),
    )
    op.create_index(
        "ix_matches_attacker_id_created_at",
        "matches",
        ["attacker_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_matches_defender_id_created_at",
        "matches",
        ["defender_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_matches_status_expires_at",
        "matches",
        ["status", "expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_matches_status_expires_at",
        table_name="matches",
    )
    op.drop_index(
        "ix_matches_defender_id_created_at",
        table_name="matches",
    )
    op.drop_index(
        "ix_matches_attacker_id_created_at",
        table_name="matches",
    )
    op.drop_table("matches")
