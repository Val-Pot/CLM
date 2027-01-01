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
MIGRATION_VERSION = 2027010101
TRIGGERS = (
    "trg_compensation_obligation_agreement_principal_cap",
    "trg_repayment_allocation_principal_cap",
)


def _schema_triggers(schema: str) -> list[str]:
    """Extract trigger statements using SQLite's own completeness parser.

    A trigger may be formatted on one line or across many lines, and its body
    may contain CASE expressions with their own END tokens. Regex-based END;
    matching can therefore consume adjacent trigger definitions.
    """
    statements: list[str] = []
    pending: list[str] = []
    for line in schema.splitlines(keepends=True):
        pending.append(line)
        candidate = "".join(pending)
        if not sqlite3.complete_statement(candidate):
            continue
        statement = candidate.strip()
        pending.clear()
        if re.search(r"CREATE\s+TRIGGER\b", statement, re.IGNORECASE):
            statements.append(statement)
    if "".join(pending).strip():
        raise RuntimeError("Incomplete SQL statement while extracting schema triggers")
    return statements


def migration_statements(schema: str) -> dict[str, str]:
    by_name: dict[str, str] = {}
    for statement in _schema_triggers(schema):
        match = re.search(
            r"CREATE\s+TRIGGER\s+IF\s+NOT\s+EXISTS\s+([A-Za-z0-9_]+)\b",
            statement,
            re.IGNORECASE,
        )
        if match:
            by_name[match.group(1)] = statement
    found: dict[str, str] = {}
    for name in TRIGGERS:
        if name not in by_name:
            raise RuntimeError(f"Current schema does not define required trigger {name}")
        found[name] = by_name[name]
    return found


def _schema_statement(schema: str, kind: str, name: str) -> str:
    match = re.search(
        rf"CREATE\s+{kind}\s+(?:IF\s+NOT\s+EXISTS\s+)?{re.escape(name)}\b.*?;",
        schema, re.IGNORECASE | re.DOTALL,
    )
    if match is None:
        raise RuntimeError(f"Current schema does not define required {kind.lower()} {name}")
    return match.group(0)


def _unique_index_columns(connection: sqlite3.Connection, table: str) -> set[tuple[str, ...]]:
    result: set[tuple[str, ...]] = set()
    for row in connection.execute(f"PRAGMA index_list({table})"):
        if int(row[2]) != 1:
            continue
        result.add(tuple(
            item[2] for item in connection.execute(f"PRAGMA index_info({row[1]})")
        ))
    return result


def _execute_complete_statement(connection: sqlite3.Connection, statement: str) -> None:
    """Execute a complete trigger statement, including sqlite_master SQL.

    SQLite stores CREATE TRIGGER text in sqlite_master without the final
    delimiter. Canonical schema statements already include it; normalize both
    forms before asking SQLite's parser to validate the statement.
    """
    statement = statement.strip()
    if not statement.endswith(";"):
        statement += ";"
    # sqlite_master stores trigger definitions without a guaranteed final
    # delimiter. sqlite3.complete_statement() can report these stored forms
    # as incomplete even after normalization, while Connection.execute()
    # delegates the complete SQL grammar (including trigger-body semicolons)
    # to SQLite and rejects genuinely malformed statements itself.
    connection.execute(statement)


def _rebuild_shared_result_allocations(connection: sqlite3.Connection, schema: str) -> None:
    expected = ("project_id", "work_item_id", "agreement_contribution_rule_id", "allocation_version_no")
    if expected in _unique_index_columns(connection, "shared_result_allocations"):
        return

    create_table = _schema_statement(schema, "TABLE", "shared_result_allocations")
    create_table = re.sub(
        r"^CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS",
        "CREATE TABLE", create_table, count=1, flags=re.IGNORECASE,
    )
    new_index = _schema_statement(
        schema, "UNIQUE\s+INDEX", "uq_shared_result_allocation_one_confirmed_per_rule",
    )
    columns = [
        row[1] for row in connection.execute("PRAGMA table_info(shared_result_allocations)")
    ]
    if not columns:
        raise RuntimeError("shared_result_allocations table is missing or has no columns")
    saved_objects = list(connection.execute(
        """SELECT type,name,sql FROM sqlite_master
             WHERE tbl_name='shared_result_allocations'
               AND type IN ('index','trigger') AND sql IS NOT NULL
             ORDER BY CASE type WHEN 'index' THEN 0 ELSE 1 END,name"""
    ))
    dependent_triggers = list(connection.execute(
        """SELECT name,sql FROM sqlite_master
             WHERE type='trigger' AND sql IS NOT NULL
               AND lower(sql) LIKE '%shared_result_allocations%'"""
    ))
    for trigger_name, _ in dependent_triggers:
        safe_name = trigger_name.replace('"', '""')
        connection.execute(f'DROP TRIGGER IF EXISTS "{safe_name}"')
    connection.execute("DROP TABLE IF EXISTS shared_result_allocations_review7_new")
    connection.execute(create_table.replace(
        "CREATE TABLE shared_result_allocations",
        "CREATE TABLE shared_result_allocations_review7_new", 1,
    ))
    names = ",".join('"' + name.replace('"', '""') + '"' for name in columns)
    connection.execute(
        f"INSERT INTO shared_result_allocations_review7_new ({names}) "
        f"SELECT {names} FROM shared_result_allocations"
    )
    connection.execute("DROP TABLE shared_result_allocations")
    connection.execute(
        "ALTER TABLE shared_result_allocations_review7_new RENAME TO shared_result_allocations"
    )
    for kind, name, statement in saved_objects:
        if name in {"uq_shared_result_allocation_one_confirmed", "uq_shared_result_allocation_one_confirmed_per_rule"}:
            continue
        connection.execute(statement)
    connection.execute(new_index)
    canonical_triggers = [
        statement for statement in _schema_triggers(schema)
        if re.search(r"\bON\s+shared_result_allocations\b", statement, re.IGNORECASE)
    ]
    canonical_trigger_names = {
        re.search(
            r"CREATE\s+TRIGGER\s+IF\s+NOT\s+EXISTS\s+([A-Za-z0-9_]+)\b",
            statement,
            re.IGNORECASE,
        ).group(1)
        for statement in canonical_triggers
    }
    for statement in canonical_triggers:
        _execute_complete_statement(connection, statement)
    for trigger_name, statement in dependent_triggers:
        if trigger_name not in canonical_trigger_names:
            _execute_complete_statement(connection, statement)


def migrate(database: Path) -> Path | None:
    database = database.resolve()
    if not database.is_file():
        raise FileNotFoundError(database)
    schema = SCHEMA.read_text(encoding="utf-8")
    statements = migration_statements(schema)
    connection = sqlite3.connect(database, timeout=15)
    backup = database.with_name(database.name + ".pre-20270101-review7-upgrade")
    try:
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute("PRAGMA busy_timeout=15000")
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version >= MIGRATION_VERSION:
            return None
        required = {"repayment_policies", "compensation_obligations", "repayment_allocations", "project_participants", "agreement_version_confirmations", "shared_result_allocations"}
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
            _rebuild_shared_result_allocations(connection, schema)
            for name, statement in statements.items():
                connection.execute(f"DROP TRIGGER IF EXISTS {name}")
                connection.execute(statement)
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
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise RuntimeError(
                    "shared_result_allocations rebuild produced foreign-key violations: "
                    + repr(violations[:10])
                )
            connection.execute(f"PRAGMA user_version={MIGRATION_VERSION}")
            connection.commit()
            connection.execute("PRAGMA foreign_keys=ON")
        except Exception:
            connection.rollback()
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
