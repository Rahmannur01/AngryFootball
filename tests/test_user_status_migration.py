from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from migrations.versions import (
    a1f6c8d2e409_replace_user_disabled_with_status as status_migration,
)


def test_user_status_migration_preserves_account_state(monkeypatch) -> None:
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE users ("
                "id INTEGER PRIMARY KEY, "
                "disabled BOOLEAN NOT NULL"
                ")"
            )
        )
        connection.execute(
            text(
                "INSERT INTO users (id, disabled) "
                "VALUES (1, false), (2, true)"
            )
        )

        operations = Operations(MigrationContext.configure(connection))
        monkeypatch.setattr(
            status_migration,
            "op",
            operations,
        )

        status_migration.upgrade()

        assert connection.execute(
            text("SELECT id, status FROM users ORDER BY id")
        ).all() == [(1, "active"), (2, "blocked")]
        migrated_columns = inspect(connection).get_columns("users")
        assert {column["name"] for column in migrated_columns} == {
            "id",
            "status",
        }

        status_migration.downgrade()

        assert connection.execute(
            text("SELECT id, disabled FROM users ORDER BY id")
        ).all() == [(1, False), (2, True)]
        downgraded_columns = inspect(connection).get_columns("users")
        assert {column["name"] for column in downgraded_columns} == {
            "disabled",
            "id",
        }
