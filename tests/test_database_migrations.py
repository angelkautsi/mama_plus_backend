import sqlite3
import unittest

from database.migrate import migrate, migration_plan
from database.models import Base


class DatabaseMigrationTests(unittest.TestCase):
    def test_migration_creates_schema_and_is_idempotent(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)

        created_tables, added_columns = migrate(connection, Base.metadata)
        self.assertEqual(set(created_tables), set(Base.metadata.tables))
        self.assertEqual(added_columns, [])

        created_tables, added_columns = migrate(connection, Base.metadata)
        self.assertEqual(created_tables, [])
        self.assertEqual(added_columns, [])

    def test_migration_adds_approved_column_and_preserves_unmanaged_tables(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.execute(
            "CREATE TABLE users ("
            "user_id INTEGER PRIMARY KEY, "
            "username VARCHAR(50) NOT NULL, "
            "email VARCHAR(100) NOT NULL, "
            "password_hash VARCHAR(255) NOT NULL, "
            "role VARCHAR(20) NOT NULL, "
            "is_active BOOLEAN NOT NULL, "
            "created_at DATETIME)"
        )
        connection.execute("CREATE TABLE unmanaged_data (id INTEGER PRIMARY KEY)")

        _, added_columns = migrate(connection, Base.metadata)

        self.assertIn(("users", "profile_picture"), added_columns)
        self.assertIn("profile_picture", {
            row[1] for row in connection.execute("PRAGMA table_info(users)")
        })
        self.assertIn(
            "unmanaged_data",
            {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            },
        )

    def test_migration_refuses_unrecognized_missing_columns_before_changes(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.execute("CREATE TABLE users (user_id INTEGER PRIMARY KEY)")

        with self.assertRaisesRegex(RuntimeError, "unplanned missing columns"):
            migration_plan(connection, Base.metadata)

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertEqual(tables, {"users"})
