# SQLite Core Integrity Audit — CLM-75

**Status:** executable schema audit added; behavioral suites remain authoritative for command semantics.  
**Database boundary:** SQLite CI only. No MySQL DDL, migrations, engine tests or concurrency claims.

## Audit scope

This block adds a repeatable structural audit of the 98-table SQLite reference schema. It validates:

1. DDL execution with foreign-key enforcement and recursive triggers enabled.
2. Exact table inventory, including the CLM-74 compensation share snapshot.
3. SQLite `integrity_check` and `foreign_key_check`.
4. Every declared foreign key's parent table and referenced primary/unique key.
5. The declared non-cascading foreign-key action policy.
6. Update/delete immutability guards for append-only compensation, membership and accrual-source records.

The audit is deliberately structural. It does not claim that an empty-database check proves runtime transaction correctness, object-level authorization, or production project isolation. Current SQLite CI object-isolation coverage is recorded separately in the authoritative per-operation matrix.

## Correction Register

| ID | Finding | Disposition in this block | Evidence / remaining boundary |
|---|---|---|---|
| SQLITE-01 | Schema DDL must remain executable as one SQLite fixture | Automated regression gate | `tests/sqlite_core_integrity_audit.py` |
| SQLITE-02 | Table inventory can drift after schema changes | Enforced exact count of 98 and required domain tables | Same audit; count changes require intentional review |
| SQLITE-03 | FK declarations can reference missing or non-unique parent keys | Every FK is checked against parent PK/UNIQUE metadata | Same audit plus `PRAGMA foreign_key_check` |
| SQLITE-04 | Referential actions can silently introduce cascaded deletion/update | All declared FK actions are required to remain `NO ACTION` | Same audit; a future action change requires an explicit domain decision |
| SQLITE-05 | Append-only financial and provenance records can lose immutability guards | Update and delete trigger pairs are required for the listed append-only tables | Same audit; behavioral mutation tests remain in existing suites |
| COVERAGE-01 | The operation inventory records 44 CI operations; per-operation negative object-isolation coverage must be reconciled against the authoritative matrix | CLOSED for the current SQLite CI inventory | `docs/PROJECT_ISOLATION_TEST_MATRIX.md` records all 44 CI operations (including explicit not-applicable cases and supplemental query paths); the all-operation MCP project-anchor isolation test covers all 43 client-callable tools. Full regression run 52754929298 passed on merge commit d9a603a. This does not establish production transport or MySQL isolation. |
| PROD-01 | Production MCP runtime, identity and allow-list are not approved | No change; allow-list remains empty | CI adapter evidence is not production approval |
| DB-01 | MySQL/InnoDB locking and concurrency are not established by SQLite | Not in scope | Requires a separately authorized MySQL stage |

## Existing evidence retained

- Physical specification parity: `tests/sqlite_physical_spec_parity.py`.
- Semantic schema constraints: `tests/sqlite_semantic_smoke.py`.
- Allocation and scoped-FK checks: `tests/sqlite_allocation_schema_smoke.py`.
- Command transaction rollback: `tests/command_layer_core_test.py` and the operation-specific command suites.
- Project isolation: `docs/PROJECT_ISOLATION_TEST_MATRIX.md`.
- MCP inventory and contract mapping: `tests/mcp/test_mcp_operation_inventory.py`.

## Acceptance boundary

This audit closes the repeatable structural integrity gate for the current SQLite schema when the new CI job passes. It does not close the remaining per-operation object-isolation gaps, the full MVP command catalogue, production runtime readiness, or MySQL/InnoDB acceptance.
