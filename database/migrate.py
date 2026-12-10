import argparse
import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.dialects import sqlite


BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR / ".env"
ADDITIVE_COLUMNS = {
    "users": {"profile_picture": "TEXT"},
    "patients": {"full_name": "VARCHAR(150)"},
    "appointment_clinical_details": {
        "follow_up_instructions": "VARCHAR(1000)",
    },
    "medications": {"dose_log_date": "DATE"},
    "notifications": {
        "target_type": "VARCHAR(50)",
        "target_id": "INTEGER",
    },
    "patient_profiles": {"gestation_recorded_on": "DATE"},
    "admin_report_records": {"created_at": "DATETIME"},
}


def _tables(connection) -> set[str]:
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }


def _columns(connection, table_name: str) -> set[str]:
    escaped_table_name = table_name.replace('"', '""')
    return {
        row[1]
        for row in connection.execute(
            f'PRAGMA table_info("{escaped_table_name}")'
        ).fetchall()
    }


def _indexes(connection) -> set[str]:
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        ).fetchall()
    }


def migration_plan(connection, metadata) -> tuple[list, list, list]:
    existing_tables = _tables(connection)
    tables_to_create = [
        table for table in metadata.sorted_tables
        if table.name not in existing_tables
    ]
    columns_to_add = []
    unsupported_columns = []
    for table in metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_columns = _columns(connection, table.name)
        allowed_columns = ADDITIVE_COLUMNS.get(table.name, {})
        for column in table.columns:
            if column.name in existing_columns:
                continue
            column_type = allowed_columns.get(column.name)
            if column_type:
                columns_to_add.append((table.name, column.name, column_type))
            else:
                unsupported_columns.append((table.name, column.name))

    if unsupported_columns:
        details = ", ".join(
            f"{table}.{column}" for table, column in unsupported_columns
        )
        raise RuntimeError(
            "Schema contains unplanned missing columns; refusing partial migration: "
            + details
        )

    existing_indexes = _indexes(connection)
    indexes_to_create = [
        index
        for table in metadata.sorted_tables
        if table.name in existing_tables
        or any(created.name == table.name for created in tables_to_create)
        for index in table.indexes
        if index.name not in existing_indexes
    ]
    return tables_to_create, columns_to_add, indexes_to_create


def migrate(connection, metadata) -> tuple[list[str], list[tuple[str, str]]]:
    tables, columns, indexes = migration_plan(connection, metadata)
    dialect = sqlite.dialect()
    for table in tables:
        connection.execute(
            str(CreateTable(table, if_not_exists=True).compile(dialect=dialect))
        )
    for table_name, column_name, column_type in columns:
        escaped_table_name = table_name.replace('"', '""')
        escaped_column_name = column_name.replace('"', '""')
        connection.execute(
            f'ALTER TABLE "{escaped_table_name}" '
            f'ADD COLUMN "{escaped_column_name}" {column_type}'
        )
    for index in indexes:
        connection.execute(
            str(CreateIndex(index, if_not_exists=True).compile(dialect=dialect))
        )

    if "patient_profiles" in _tables(connection):
        profile_columns = _columns(connection, "patient_profiles")
        if "gestation_recorded_on" in profile_columns:
            connection.execute(
                "UPDATE patient_profiles "
                "SET gestation_recorded_on = ("
                "SELECT date(users.created_at) "
                "FROM patients JOIN users ON users.user_id = patients.user_id "
                "WHERE patients.patient_id = patient_profiles.patient_id"
                ") "
                "WHERE gestation_recorded_on IS NULL"
            )
    if "admin_report_records" in _tables(connection):
        report_columns = _columns(connection, "admin_report_records")
        if "created_at" in report_columns:
            connection.execute(
                "UPDATE admin_report_records "
                "SET created_at = CURRENT_TIMESTAMP "
                "WHERE created_at IS NULL"
            )
    connection.commit()
    return [table.name for table in tables], [
        (table, column) for table, column, _ in columns
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Apply additive Turso schema migrations."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the migration plan. Without this flag, only inspect the schema.",
    )
    args = parser.parse_args()

    load_dotenv(ENV_FILE)
    config = dotenv_values(ENV_FILE)
    database_url = os.getenv("DB_URL") or config.get("DB_URL")
    auth_token = os.getenv("TURSO_TOKEN") or config.get("TURSO_TOKEN")
    if not database_url or not auth_token:
        raise RuntimeError("DB_URL and TURSO_TOKEN must be configured.")

    os.environ["DATABASE_SCHEMA_ONLY"] = "1"
    from database.models import Base

    import libsql

    connection = libsql.connect(database_url, auth_token=auth_token)
    try:
        tables, columns, indexes = migration_plan(connection, Base.metadata)
        print(f"Tables to create: {', '.join(table.name for table in tables) or 'none'}")
        print(
            "Columns to add: "
            + (
                ", ".join(f"{table}.{column}" for table, column, _ in columns)
                or "none"
            )
        )
        print(f"Indexes to create: {len(indexes)}")
        if args.apply:
            created_tables, added_columns = migrate(connection, Base.metadata)
            print(f"Created {len(created_tables)} tables and added {len(added_columns)} columns.")
            print("Turso schema migration completed.")
        else:
            print("No changes applied. Re-run with --apply to migrate.")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
