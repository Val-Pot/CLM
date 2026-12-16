# CLM schema audit — open questions

**Scope:** repository-only. An external/live MySQL database is not part of this project stage.

## Closed scope corrections

- No external MySQL database is being inventoried.
- No connection to sql.z1q.ru, no credentials, TLS, grants or live metadata checks are required.
- The previous external-database questions and network blocker are obsolete and must not guide further work.

## Questions to resolve from repository artifacts

1. Reconcile the 52 subject tables in the current MySQL Physical ER catalogue with all table-level specifications and the integrity matrix. Confirm whether every catalogue entry has a complete column/key/constraint definition.
2. Reconcile the 53 catalogue table rows: 52 subject tables plus supporting reference table balance_types. Confirm that technical lock structures are represented consistently and that balances remains a VIEW/derived object rather than a base table.
3. Identify all remaining conflicts between Domain Model, ER Model, Physical Model, table specifications, decision register and SQL fixtures.
4. Confirm exact DECIMAL precision/scale and ranges for each semantic group before DDL.
5. Confirm the complete JSON schema inventory and per-document schema versions before DDL.
6. Verify the full typed lock-resource whitelist and dependency-closure coverage against all write commands.
7. Complete the code/catalogue inventory and distinguish fixed technical codes from extensible business reference data.
8. Determine whether the MySQL reviewer smoke fixture accurately reflects the latest approved physical decisions; do not treat its six tables as production schema.
9. Define which historical SQLite migration artifacts remain useful for prototype testing and which should be marked legacy; do not silently repurpose them.
10. Decide when Physical ER is sufficiently complete for user checkpoint A and explicit approval.

## Current blockers

- Full executable MySQL production DDL has not been created.
- Physical ER must be fully reconciled and approved before DDL.
- SQLite generation remains NOT STARTED until checkpoint A is explicitly approved.

Every answer must cite a repository artifact or remain PROPOSED / NOT VERIFIED.