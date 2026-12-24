"""rename pass accuracy to passes accurate

Revision ID: 6a2f9c4d8e17
Revises: 537b6e1d2520
Create Date: 2026-12-23

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6a2f9c4d8e17"
down_revision: Union[str, Sequence[str], None] = "537b6e1d2520"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Store the number of accurate passes without a percentage limit."""

    with op.batch_alter_table(
        "footballer_fixture_statistics",
        schema=None,
    ) as batch_op:
        batch_op.drop_constraint(
            "ck_footballer_fixture_statistics_pass_accuracy_range",
            type_="check",
        )
        batch_op.alter_column(
            "pass_accuracy",
            existing_type=sa.Integer(),
            existing_nullable=True,
            new_column_name="passes_accurate",
        )


def downgrade() -> None:
    """Restore the former percentage-shaped column."""

    with op.batch_alter_table(
        "footballer_fixture_statistics",
        schema=None,
    ) as batch_op:
        batch_op.alter_column(
            "passes_accurate",
            existing_type=sa.Integer(),
            existing_nullable=True,
            new_column_name="pass_accuracy",
        )
        batch_op.create_check_constraint(
            "ck_footballer_fixture_statistics_pass_accuracy_range",
            "pass_accuracy IS NULL OR pass_accuracy BETWEEN 0 AND 100",
        )
