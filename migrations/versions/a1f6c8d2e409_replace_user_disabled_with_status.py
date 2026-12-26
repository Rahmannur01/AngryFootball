"""replace user disabled flag with status

Revision ID: a1f6c8d2e409
Revises: 9c4e7a1b2d36
Create Date: 2026-12-25

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1f6c8d2e409"
down_revision: Union[str, Sequence[str], None] = "9c4e7a1b2d36"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("status", sa.String(length=7), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE users SET status = CASE "
            "WHEN disabled THEN 'blocked' ELSE 'active' END"
        )
    )

    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "status",
            existing_type=sa.String(length=7),
            nullable=False,
        )
        batch_op.create_check_constraint(
            "user_status",
            "status IN ('active', 'blocked')",
        )
        batch_op.drop_column("disabled")


def downgrade() -> None:
    op.add_column(
        "users",
        sa.Column("disabled", sa.Boolean(), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE users SET disabled = CASE "
            "WHEN status = 'blocked' THEN true ELSE false END"
        )
    )

    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "disabled",
            existing_type=sa.Boolean(),
            nullable=False,
        )
        batch_op.drop_constraint("user_status", type_="check")
        batch_op.drop_column("status")
