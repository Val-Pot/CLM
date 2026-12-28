"""Apply the versioned exact-minor-unit trigger migration to an existing pilot DB.

Usage: python -m tools.mcp_server.migrate_sqlite_pilot DATABASE_PATH
A consistent SQLite backup is written beside the database before mutation.
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "db" / "sqlite" / "schema.sql"
MIGRATION_VERSION = 2026122801
TRIGGERS = (
    "trg_compensation_obligation_agreement_principal_cap",
    "trg_repayment_allocation_principal_cap",
)


def migration_statements(schema: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for name in TRIGGERS:
        match = re.search(
            rf"CREATE\s+TRIGGER\s+IF\s+NOT\s+EXISTS\s+{re.escape(name)}\b.*?^\s*END\s*;",
            schema,
            re.IGNORECASE | re.DOTALL | re.MULTILINE,
        )
        if match is None:
            raise RuntimeError(f"Current schema does not define required trigger {name}")
        found[name] = match.group(0)
    return found


def migrate(database: Path) -> Path | None:
    database = database.resolve()
    if not database.is_file():
        raise FileNotFoundError(database)
    schema = SCHEMA.read_text(encoding="utf-8")
    statements = migration_statements(schema)
    connection = sqlite3.connect(database, timeout=15)
    backup = database.with_name(database.name + ".pre-20261228-money-trigger-migration")
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=15000")
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version >= MIGRATION_VERSION:
            return None
        required = {"repayment_policies", "compensation_obligations", "repayment_allocations"}
        existing = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        missing = required - existing
        if missing:
            raise RuntimeError("Database is not a supported CLM pilot schema; missing " + ", ".join(sorted(missing)))
        if backup.exists():
            raise FileExistsError(f"Refusing to overwrite existing backup: {backup}")
        backup_connection = sqlite3.connect(backup)
        try:
            connection.backup(backup_connection)
        finally:
            backup_connection.close()
        connection.execute("BEGIN IMMEDIATE")
        try:
            for name, statement in statements.items():
                connection.execute(f"DROP TRIGGER IF EXISTS {name}")
                connection.execute(statement)
            connection.execute(f"PRAGMA user_version={MIGRATION_VERSION}")
            connection.commit()
        except Exception:
            connection.rollback()
            # Keep the consistent pre-migration backup for diagnosis/recovery.
            raise
        return backup
    finally:
        connection.close()


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python -m tools.mcp_server.migrate_sqlite_pilot DATABASE_PATH", file=sys.stderr)
        return 2
    try:
        backup = migrate(Path(sys.argv[1]))
    except Exception as error:
        print(f"migration failed: {error}", file=sys.stderr)
        return 1
    print("already current" if backup is None else f"migration applied; backup: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
