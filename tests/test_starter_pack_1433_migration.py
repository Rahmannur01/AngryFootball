from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa


MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "migrations"
    / "versions"
    / "f5a6b7c8d9e0_change_starter_packs_to_1433.py"
)
RULES_PATH = (
    Path(__file__).parents[1]
    / "backend"
    / "modules"
    / "chests"
    / "rules.py"
)


def _load_module(name: str, path: Path):
    spec = spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_new_starter_pack_rules_use_1433_formation() -> None:
    rules = _load_module("starter_pack_rules", RULES_PATH)
    assert rules.START_PACK_POSITION_RULES == {
        "Goalkeeper": 1,
        "Defender": 4,
        "Midfielder": 3,
        "Attacker": 3,
    }
    assert rules.START_PACK_SIZE == 11


def test_starter_pack_migration_updates_and_restores_existing_pack(
    monkeypatch,
) -> None:
    metadata = sa.MetaData()
    footballers = sa.Table(
        "footballers",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("position", sa.String(), nullable=False),
    )
    user_chests = sa.Table(
        "user_chests",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("chest_type", sa.String(), nullable=False),
    )
    chest_rewards = sa.Table(
        "chest_rewards",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("chest_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("footballer_id", sa.Integer(), nullable=False),
        sa.Column("character_type_id", sa.Integer(), nullable=True),
    )
    user_footballers = sa.Table(
        "user_footballers",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("footballer_id", sa.Integer(), nullable=False),
        sa.Column("source_chest_id", sa.Integer(), nullable=True, unique=True),
        sa.Column("character_type_id", sa.Integer(), nullable=True),
        sa.Column("slot_id", sa.Integer(), nullable=True),
        sa.UniqueConstraint("user_id", "footballer_id"),
    )

    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        metadata.create_all(connection)
        connection.execute(
            sa.insert(footballers),
            [
                {"id": 1, "position": "Goalkeeper"},
                *[
                    {"id": footballer_id, "position": "Defender"}
                    for footballer_id in range(2, 6)
                ],
                *[
                    {"id": footballer_id, "position": "Midfielder"}
                    for footballer_id in range(6, 10)
                ],
                *[
                    {"id": footballer_id, "position": "Attacker"}
                    for footballer_id in range(10, 15)
                ],
            ],
        )
        connection.execute(
            sa.insert(user_chests),
            [
                {"id": chest_id, "user_id": 1, "chest_type": "starter"}
                for chest_id in range(1, 12)
            ]
            + [
                {"id": chest_id, "user_id": 2, "chest_type": "starter"}
                for chest_id in range(101, 112)
            ],
        )
        old_footballer_ids = list(range(1, 12))
        old_type_ids = [None, 1, 2, 5, 6, 2, 3, 4, 7, 1, 3]
        connection.execute(
            sa.insert(chest_rewards),
            [
                {
                    "id": chest_id,
                    "chest_id": chest_id,
                    "footballer_id": footballer_id,
                    "character_type_id": character_type_id,
                }
                for chest_id, footballer_id, character_type_id in zip(
                    range(1, 12),
                    old_footballer_ids,
                    old_type_ids,
                    strict=True,
                )
            ],
        )
        connection.execute(
            sa.insert(user_footballers),
            [
                {
                    "id": chest_id,
                    "user_id": 1,
                    "footballer_id": footballer_id,
                    "source_chest_id": chest_id,
                    "character_type_id": character_type_id,
                    "slot_id": chest_id if chest_id <= 10 else None,
                }
                for chest_id, footballer_id, character_type_id in zip(
                    range(1, 12),
                    old_footballer_ids,
                    old_type_ids,
                    strict=True,
                )
            ],
        )

        migration = _load_module(
            "starter_pack_1433_migration",
            MIGRATION_PATH,
        )
        operations = Operations(MigrationContext.configure(connection))
        monkeypatch.setattr(migration, "op", operations)

        migration.upgrade()

        migrated_rows = connection.execute(
            sa.select(
                chest_rewards.c.chest_id,
                chest_rewards.c.footballer_id,
                chest_rewards.c.character_type_id,
                footballers.c.position,
                user_footballers.c.footballer_id.label("owned_id"),
                user_footballers.c.character_type_id.label("owned_type"),
                user_footballers.c.slot_id,
            )
            .join(
                footballers,
                footballers.c.id == chest_rewards.c.footballer_id,
            )
            .join(
                user_footballers,
                user_footballers.c.source_chest_id
                == chest_rewards.c.chest_id,
            )
            .order_by(chest_rewards.c.chest_id)
        ).mappings().all()

        assert sum(
            row["position"] == "Midfielder" for row in migrated_rows
        ) == 3
        assert sum(
            row["position"] == "Attacker" for row in migrated_rows
        ) == 3
        assert all(
            row["footballer_id"] == row["owned_id"]
            and row["character_type_id"] == row["owned_type"]
            for row in migrated_rows
        )
        assert [row["slot_id"] for row in migrated_rows] == [
            *range(1, 11),
            None,
        ]
        assert connection.scalar(
            sa.select(sa.func.count(chest_rewards.c.id))
            .select_from(chest_rewards)
            .join(
                user_chests,
                user_chests.c.id == chest_rewards.c.chest_id,
            )
            .where(user_chests.c.user_id == 2)
        ) == 0

        migration.downgrade()

        restored_rewards = connection.execute(
            sa.select(
                chest_rewards.c.footballer_id,
                chest_rewards.c.character_type_id,
            ).order_by(chest_rewards.c.chest_id)
        ).all()
        assert restored_rewards == list(zip(old_footballer_ids, old_type_ids))

        restored_ownerships = connection.execute(
            sa.select(
                user_footballers.c.footballer_id,
                user_footballers.c.character_type_id,
            ).order_by(user_footballers.c.source_chest_id)
        ).all()
        assert restored_ownerships == list(
            zip(old_footballer_ids, old_type_ids)
        )
