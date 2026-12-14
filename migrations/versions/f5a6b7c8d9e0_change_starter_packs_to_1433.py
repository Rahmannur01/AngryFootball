"""change starter packs to 1-4-3-3

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-12-14

"""

from collections import Counter, defaultdict
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, Sequence[str], None] = "e4f5a6b7c8d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


BACKUP_TABLE_NAME = "starter_pack_1433_migration_backup"
OLD_POSITION_COUNTS = Counter(
    {
        "Goalkeeper": 1,
        "Defender": 4,
        "Midfielder": 4,
        "Attacker": 2,
    }
)
NEW_POSITION_COUNTS = Counter(
    {
        "Goalkeeper": 1,
        "Defender": 4,
        "Midfielder": 3,
        "Attacker": 3,
    }
)
ATTACKER_CHARACTER_TYPE_IDS = (1, 3, 4, 7)


def _tables() -> tuple[
    sa.TableClause,
    sa.TableClause,
    sa.TableClause,
    sa.TableClause,
]:
    footballers = sa.table(
        "footballers",
        sa.column("id", sa.Integer()),
        sa.column("position", sa.String()),
    )
    user_chests = sa.table(
        "user_chests",
        sa.column("id", sa.Integer()),
        sa.column("user_id", sa.Integer()),
        sa.column("chest_type", sa.String()),
    )
    chest_rewards = sa.table(
        "chest_rewards",
        sa.column("id", sa.Integer()),
        sa.column("chest_id", sa.Integer()),
        sa.column("footballer_id", sa.Integer()),
        sa.column("character_type_id", sa.Integer()),
    )
    user_footballers = sa.table(
        "user_footballers",
        sa.column("id", sa.Integer()),
        sa.column("user_id", sa.Integer()),
        sa.column("footballer_id", sa.Integer()),
        sa.column("source_chest_id", sa.Integer()),
        sa.column("character_type_id", sa.Integer()),
    )
    return footballers, user_chests, chest_rewards, user_footballers


def _backup_table() -> sa.TableClause:
    return sa.table(
        BACKUP_TABLE_NAME,
        sa.column("chest_id", sa.Integer()),
        sa.column("user_id", sa.Integer()),
        sa.column("old_footballer_id", sa.Integer()),
        sa.column("old_character_type_id", sa.Integer()),
        sa.column("new_footballer_id", sa.Integer()),
        sa.column("new_character_type_id", sa.Integer()),
    )


def _choose_character_type(
    user_id: int,
    chest_id: int,
    footballer_id: int,
    current_type_id: int | None,
) -> int:
    if current_type_id in ATTACKER_CHARACTER_TYPE_IDS:
        return current_type_id

    choice_index = (
        user_id + chest_id + footballer_id
    ) % len(ATTACKER_CHARACTER_TYPE_IDS)
    return ATTACKER_CHARACTER_TYPE_IDS[choice_index]


def upgrade() -> None:
    """Replace one midfielder reward in each old full starter pack."""

    op.create_table(
        BACKUP_TABLE_NAME,
        sa.Column("chest_id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("old_footballer_id", sa.Integer(), nullable=False),
        sa.Column("old_character_type_id", sa.Integer(), nullable=True),
        sa.Column("new_footballer_id", sa.Integer(), nullable=False),
        sa.Column("new_character_type_id", sa.Integer(), nullable=False),
    )

    connection = op.get_bind()
    (
        footballers,
        user_chests,
        chest_rewards,
        user_footballers,
    ) = _tables()
    backup = _backup_table()

    attacker_ids = list(
        connection.scalars(
            sa.select(footballers.c.id)
            .where(footballers.c.position == "Attacker")
            .order_by(footballers.c.id)
        )
    )
    if not attacker_ids:
        raise RuntimeError(
            "Cannot migrate starter packs: catalog has no attackers"
        )

    starter_reward_rows = connection.execute(
        sa.select(
            user_chests.c.user_id,
            user_chests.c.id.label("chest_id"),
            chest_rewards.c.id.label("reward_id"),
            chest_rewards.c.footballer_id,
            chest_rewards.c.character_type_id,
            footballers.c.position,
        )
        .join(
            chest_rewards,
            chest_rewards.c.chest_id == user_chests.c.id,
        )
        .join(
            footballers,
            footballers.c.id == chest_rewards.c.footballer_id,
        )
        .where(user_chests.c.chest_type == "starter")
        .order_by(user_chests.c.user_id, user_chests.c.id)
    ).mappings()

    starter_rewards_by_user: dict[int, list[sa.RowMapping]] = defaultdict(
        list
    )
    for row in starter_reward_rows:
        starter_rewards_by_user[row["user_id"]].append(row)

    used_footballer_ids: dict[int, set[int]] = defaultdict(set)
    all_reward_rows = connection.execute(
        sa.select(
            user_chests.c.user_id,
            chest_rewards.c.footballer_id,
        ).join(
            chest_rewards,
            chest_rewards.c.chest_id == user_chests.c.id,
        )
    )
    for user_id, footballer_id in all_reward_rows:
        used_footballer_ids[user_id].add(footballer_id)

    ownership_rows = list(
        connection.execute(
            sa.select(
                user_footballers.c.user_id,
                user_footballers.c.footballer_id,
                user_footballers.c.source_chest_id,
            )
        )
    )
    ownership_by_source_chest = {
        source_chest_id: (user_id, footballer_id)
        for user_id, footballer_id, source_chest_id in ownership_rows
        if source_chest_id is not None
    }
    for user_id, footballer_id, _ in ownership_rows:
        used_footballer_ids[user_id].add(footballer_id)

    for user_id, rewards in starter_rewards_by_user.items():
        position_counts = Counter(row["position"] for row in rewards)

        if len(rewards) != 11:
            raise RuntimeError(
                "Cannot migrate partial starter pack for "
                f"user_id={user_id}: found {len(rewards)} rewards"
            )
        if position_counts == NEW_POSITION_COUNTS:
            continue
        if position_counts != OLD_POSITION_COUNTS:
            raise RuntimeError(
                "Cannot migrate unexpected starter pack for "
                f"user_id={user_id}: {dict(position_counts)}"
            )

        midfielders = [
            row for row in rewards if row["position"] == "Midfielder"
        ]
        target = midfielders[user_id % len(midfielders)]
        available_attacker_ids = [
            footballer_id
            for footballer_id in attacker_ids
            if footballer_id not in used_footballer_ids[user_id]
        ]
        if not available_attacker_ids:
            raise RuntimeError(
                "Cannot migrate starter pack for "
                f"user_id={user_id}: no unowned attacker is available"
            )

        attacker_index = (
            user_id + target["chest_id"]
        ) % len(available_attacker_ids)
        new_footballer_id = available_attacker_ids[attacker_index]
        new_character_type_id = _choose_character_type(
            user_id,
            target["chest_id"],
            new_footballer_id,
            target["character_type_id"],
        )

        ownership = ownership_by_source_chest.get(target["chest_id"])
        if ownership is not None and ownership != (
            user_id,
            target["footballer_id"],
        ):
            raise RuntimeError(
                "Cannot migrate inconsistent ownership for "
                f"chest_id={target['chest_id']}"
            )

        connection.execute(
            sa.insert(backup).values(
                chest_id=target["chest_id"],
                user_id=user_id,
                old_footballer_id=target["footballer_id"],
                old_character_type_id=target["character_type_id"],
                new_footballer_id=new_footballer_id,
                new_character_type_id=new_character_type_id,
            )
        )
        connection.execute(
            sa.update(chest_rewards)
            .where(chest_rewards.c.id == target["reward_id"])
            .values(
                footballer_id=new_footballer_id,
                character_type_id=new_character_type_id,
            )
        )
        connection.execute(
            sa.update(user_footballers)
            .where(
                user_footballers.c.user_id == user_id,
                user_footballers.c.source_chest_id == target["chest_id"],
            )
            .values(
                footballer_id=new_footballer_id,
                character_type_id=new_character_type_id,
            )
        )


def downgrade() -> None:
    """Restore the exact rewards saved before the formation migration."""

    connection = op.get_bind()
    _, _, chest_rewards, user_footballers = _tables()
    backup = _backup_table()

    backup_rows = connection.execute(
        sa.select(
            backup.c.chest_id,
            backup.c.user_id,
            backup.c.old_footballer_id,
            backup.c.old_character_type_id,
        ).order_by(backup.c.chest_id)
    ).mappings()

    for row in backup_rows:
        connection.execute(
            sa.update(chest_rewards)
            .where(chest_rewards.c.chest_id == row["chest_id"])
            .values(
                footballer_id=row["old_footballer_id"],
                character_type_id=row["old_character_type_id"],
            )
        )
        connection.execute(
            sa.update(user_footballers)
            .where(
                user_footballers.c.user_id == row["user_id"],
                user_footballers.c.source_chest_id == row["chest_id"],
            )
            .values(
                footballer_id=row["old_footballer_id"],
                character_type_id=row["old_character_type_id"],
            )
        )

    op.drop_table(BACKUP_TABLE_NAME)
