"""add match shot simulation result

Revision ID: c4e8f2a6b309
Revises: b9d3e7f1a205
Create Date: 2026-12-04

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4e8f2a6b309"
down_revision: Union[str, Sequence[str], None] = "b9d3e7f1a205"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    simulation_status = sa.Enum(
        "settled",
        "max_ticks",
        name="match_shot_simulation_status",
        native_enum=False,
        create_constraint=False,
    )
    op.add_column(
        "match_shots",
        sa.Column("shot_key", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "match_shots",
        sa.Column("angle", sa.Float(), nullable=True),
    )
    op.add_column(
        "match_shots",
        sa.Column("power", sa.Float(), nullable=True),
    )
    op.add_column(
        "match_shots",
        sa.Column("simulation_status", simulation_status, nullable=True),
    )
    op.add_column(
        "match_shots",
        sa.Column("ticks", sa.Integer(), nullable=True),
    )
    op.add_column(
        "match_shots",
        sa.Column("simulated_ms", sa.Float(), nullable=True),
    )

    op.create_unique_constraint(
        "uq_match_shots_shot_key",
        "match_shots",
        ["shot_key"],
    )
    op.create_check_constraint(
        "match_shot_simulation_status",
        "match_shots",
        "simulation_status IN ('settled', 'max_ticks')",
    )
    op.create_check_constraint(
        "ck_match_shots_power_range",
        "match_shots",
        "power BETWEEN 0 AND 1",
    )
    op.create_check_constraint(
        "ck_match_shots_ticks_positive",
        "match_shots",
        "ticks > 0",
    )
    op.create_check_constraint(
        "ck_match_shots_simulated_ms_positive",
        "match_shots",
        "simulated_ms > 0",
    )
    op.create_check_constraint(
        "ck_match_shots_simulation_fields_complete",
        "match_shots",
        "(shot_key IS NULL "
        "AND angle IS NULL "
        "AND power IS NULL "
        "AND simulation_status IS NULL "
        "AND ticks IS NULL "
        "AND simulated_ms IS NULL) "
        "OR (shot_key IS NOT NULL "
        "AND angle IS NOT NULL "
        "AND power IS NOT NULL "
        "AND simulation_status IS NOT NULL "
        "AND ticks IS NOT NULL "
        "AND simulated_ms IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_match_shots_initial_state_not_simulated",
        "match_shots",
        "sequence <> 0 OR shot_key IS NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_match_shots_initial_state_not_simulated",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "ck_match_shots_simulation_fields_complete",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "ck_match_shots_simulated_ms_positive",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "ck_match_shots_ticks_positive",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "ck_match_shots_power_range",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "match_shot_simulation_status",
        "match_shots",
        type_="check",
    )
    op.drop_constraint(
        "uq_match_shots_shot_key",
        "match_shots",
        type_="unique",
    )
    op.drop_column("match_shots", "simulated_ms")
    op.drop_column("match_shots", "ticks")
    op.drop_column("match_shots", "simulation_status")
    op.drop_column("match_shots", "power")
    op.drop_column("match_shots", "angle")
    op.drop_column("match_shots", "shot_key")
