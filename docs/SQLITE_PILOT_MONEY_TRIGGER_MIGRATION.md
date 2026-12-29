# SQLite pilot database upgrade: contract lifecycle compatibility

SQLite does not retrofit table-level UNIQUE constraints or replace existing triggers when the schema uses `CREATE ... IF NOT EXISTS`. Existing pilot files therefore need this versioned migration before the upgraded application is used. It also adds append-only structured re-consent records for legacy agreement confirmations; old consent rows are never rewritten.

## Procedure

1. Stop the pilot process and make sure no writer has the database open.
2. Preserve the database file using the normal operational backup procedure.
3. From the CLM repository root, run:

   ```sh
   python3.12 -m tools.mcp_server.migrate_sqlite_pilot /absolute/path/to/pilot.sqlite
   ```

4. The migration writes a consistent SQLite backup beside the database with suffix `.pre-20261229-contract-lifecycle-upgrade`. It refuses to overwrite an existing backup.
5. The migration replaces the two money-limit triggers, adds the missing composite participant key required by `candidate_profiles`, creates the append-only `agreement_version_reconfirmations` table and its immutability triggers, and sets `PRAGMA user_version=2026122901`. It does not rewrite obligations, allocations, payments, original agreement confirmations, or other business rows.
6. Run the SQLite integrity and pilot regression checks before restarting the service.

A second invocation is a no-op when migration version `2026122901` is already present. A database previously migrated to `2026122801` is eligible for this upgrade and receives a new consistent backup. If the migration fails, it rolls back the trigger changes and retains the pre-migration backup for investigation.

## Scope

This migration is for existing SQLite pilot databases only. New databases continue to be created from `db/sqlite/schema.sql`. Legacy agreement confirmations remain immutable and do not count as acceptance of the structured snapshot until each party explicitly confirms again. It does not migrate MySQL databases and does not run automatically against an existing file.
