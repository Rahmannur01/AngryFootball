from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from migrations.versions import b2e7d9f3a510_add_user_role as role_migration


def test_user_role_migration_assigns_safe_default(monkeypatch) -> None:
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        )
        connection.execute(
            text("INSERT INTO users (id) VALUES (1), (2)")
        )

        operations = Operations(MigrationContext.configure(connection))
        monkeypatch.setattr(role_migration, "op", operations)

        role_migration.upgrade()

        assert connection.execute(
            text("SELECT id, role FROM users ORDER BY id")
        ).all() == [(1, "user"), (2, "user")]
        migrated_columns = inspect(connection).get_columns("users")
        assert {column["name"] for column in migrated_columns} == {
            "id",
            "role",
        }

        role_migration.downgrade()

        downgraded_columns = inspect(connection).get_columns("users")
        assert {column["name"] for column in downgraded_columns} == {"id"}
