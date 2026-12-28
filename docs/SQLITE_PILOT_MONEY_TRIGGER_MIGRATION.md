# SQLite pilot database upgrade: exact minor-unit money triggers

The money-trigger correction in `db/sqlite/schema.sql` is not retroactive for an existing SQLite file: SQLite keeps an existing trigger when the schema uses `CREATE TRIGGER IF NOT EXISTS`. A database created before this correction therefore needs the versioned migration below.

## Procedure

1. Stop the pilot process and make sure no writer has the database open.
2. Preserve the database file using the normal operational backup procedure.
3. From the CLM repository root, run:

   ```sh
   python3.12 -m tools.mcp_server.migrate_sqlite_pilot /absolute/path/to/pilot.sqlite
   ```

4. The migration writes a consistent SQLite backup beside the database with suffix `.pre-20261228-money-trigger-migration`. It refuses to overwrite an existing backup.
5. The migration replaces only the two money-limit triggers and sets `PRAGMA user_version=2026122801`. It does not rewrite obligations, allocations, payments, or other business rows.
6. Run the SQLite integrity and pilot regression checks before restarting the service.

A second invocation is a no-op when the migration version is already present. If the migration fails, it rolls back the trigger changes and retains the pre-migration backup for investigation.

## Scope

This migration is for existing SQLite pilot databases only. New databases continue to be created from `db/sqlite/schema.sql`. It does not migrate MySQL databases and does not run automatically against an existing file.
