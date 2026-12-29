"""Apply versioned SQLite pilot compatibility migrations to an existing database.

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
MIGRATION_VERSION = 2026122901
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
    backup = database.with_name(database.name + ".pre-20261229-contract-lifecycle-upgrade")
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=15000")
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version >= MIGRATION_VERSION:
            return None
        required = {"repayment_policies", "compensation_obligations", "repayment_allocations", "project_participants", "agreement_version_confirmations"}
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
            # SQLite CREATE TABLE IF NOT EXISTS does not add a newly required
            # composite UNIQUE parent key to an older project_participants table.
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_project_participants_project_participant_user "
                "ON project_participants(project_id,project_participant_id,user_id)"
            )
            connection.execute("""CREATE TABLE IF NOT EXISTS agreement_version_reconfirmations (
                agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
                agreement_party_id BLOB NOT NULL CHECK(typeof(agreement_party_id)='blob' AND length(agreement_party_id)=16),
                party_role TEXT NOT NULL CHECK(party_role IN ('FOUNDER','EXECUTOR')),
                raw_text_hash BLOB NOT NULL CHECK(typeof(raw_text_hash)='blob' AND length(raw_text_hash)=32),
                parameterized_text_hash BLOB NOT NULL CHECK(typeof(parameterized_text_hash)='blob' AND length(parameterized_text_hash)=32),
                confirmed_by_user_id BLOB NOT NULL CHECK(typeof(confirmed_by_user_id)='blob' AND length(confirmed_by_user_id)=16),
                confirmed_at TEXT NOT NULL,
                PRIMARY KEY(agreement_version_id,agreement_party_id),
                FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
                FOREIGN KEY(agreement_party_id) REFERENCES agreement_parties(agreement_party_id),
                FOREIGN KEY(confirmed_by_user_id) REFERENCES users(user_id)
            )""")
            connection.execute("""CREATE TRIGGER IF NOT EXISTS trg_agreement_version_reconfirmations_no_update
                BEFORE UPDATE ON agreement_version_reconfirmations BEGIN
                  SELECT RAISE(ABORT,'agreement version re-confirmations are append-only');
                END""")
            connection.execute("""CREATE TRIGGER IF NOT EXISTS trg_agreement_version_reconfirmations_no_delete
                BEFORE DELETE ON agreement_version_reconfirmations BEGIN
                  SELECT RAISE(ABORT,'agreement version re-confirmations are append-only');
                END""")
            connection.execute("""CREATE TRIGGER IF NOT EXISTS trg_agreement_version_reconfirmation_party
                BEFORE INSERT ON agreement_version_reconfirmations BEGIN
                  SELECT CASE WHEN NOT EXISTS (
                    SELECT 1 FROM agreement_versions av
                      JOIN agreement_parties ap ON ap.agreement_id=av.agreement_id
                      JOIN project_participants pp ON pp.project_participant_id=ap.project_participant_id
                     WHERE av.agreement_version_id=NEW.agreement_version_id
                       AND ap.agreement_party_id=NEW.agreement_party_id
                       AND ap.party_role=NEW.party_role
                       AND pp.user_id=NEW.confirmed_by_user_id
                  ) THEN RAISE(ABORT,'agreement re-consent actor is not the matching agreement party') END;
                END""")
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
