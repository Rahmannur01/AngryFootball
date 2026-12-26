"""add user role

Revision ID: b2e7d9f3a510
Revises: a1f6c8d2e409
Create Date: 2026-12-25

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2e7d9f3a510"
down_revision: Union[str, Sequence[str], None] = "a1f6c8d2e409"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("role", sa.String(length=5), nullable=True),
    )
    op.execute(sa.text("UPDATE users SET role = 'user'"))

    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "role",
            existing_type=sa.String(length=5),
            nullable=False,
        )
        batch_op.create_check_constraint(
            "user_role",
            "role IN ('user', 'admin')",
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("user_role", type_="check")
        batch_op.drop_column("role")
