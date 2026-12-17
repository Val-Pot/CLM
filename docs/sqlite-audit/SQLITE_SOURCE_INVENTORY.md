# CLM schema inventory — repository sources

**Status:** repository-derived inventory; no external database is in scope.  
**Authority:** this document inventories project artifacts, not a deployed database.

## 1. Scope

The CLM project currently has no external/live MySQL database to inspect for this task. No server version, live table count, live grants, TLS state or live schema facts are claimed. All findings below are derived from the Git repository branch `physical/mysql-design`.

## 2. MySQL physical design catalogue

The MySQL Physical ER catalogue contains 54 catalogue table rows:
- 53 subject tables, including `governance_decision_rounds` added by GD-05;
- 1 supporting reference table: `balance_types`.

The catalogue describes Review Lock Registry as technical and not an additional subject table. It describes `balances` as a derived SQL VIEW or optional cache, not a primary table. These classifications must be preserved in future counts.

The subject table groups are:
- Identity, Workspace and Project — 14;
- Decisions and process-profile versions — 4;
- Agreements and contribution rules — 6;
- Facts, work and evidence — 15;
- Verification, acceptance, recognition and valuation — 5;
- Ledger — 2 subject tables plus supporting `balance_types`;
- Governance and voting — 7.

Total: 53 subject tables + 1 supporting reference table = 54 catalogue table rows.

All entries are MODEL_ONLY until executable DDL is created and tested.

## 3. Historical SQLite migrations

The repository contains:
- `db/migrations/0001_bootstrap.sql`: 8 tables;
- `db/migrations/0002_agreements.sql`: 6 tables;
- `db/migrations/0003_contribution_workflow.sql`: 7 tables;
- `db/migrations/0004_json_parameters.sql`: no new tables; adds JSON parameter columns.

The first three migrations define 21 tables in total. They also contain 12 SQLite triggers and 13 explicit indexes. These files are historical SQLite prototype migrations, not MySQL DDL and not a complete representation of the current MySQL catalogue.

The seed `db/seeds/0001_self_pilot_bootstrap.sql` is bootstrap data, not a schema source.

## 4. MySQL test fixture

The repository contains a MySQL 8.4 reviewer smoke fixture and seed. The fixture defines six narrowly scoped test tables, including reviewer workflow structures. It is TEST_ONLY and does not establish the complete production schema.

## 5. Physical design documents

Relevant artifacts include:
- `docs/CLM_PHYSICAL_MODEL_MYSQL.md`;
- `docs/CLM_PHYSICAL_ER_CATALOG_MYSQL.md`;
- `docs/CLM_PHYSICAL_ER_AUDIT_MYSQL.md`;
- `docs/CLM_PHYSICAL_INTEGRITY_MATRIX_MYSQL.md`;
- `docs/CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md`;
- the six `docs/CLM_PHYSICAL_TABLES_*_MYSQL.md` subject-area specifications.

The Physical Model explicitly says it is a design specification, not ready-to-run DDL. The catalogue and table specifications therefore need reconciliation before DDL generation.

## 6. Inventory status

| Source | Observed scope | Status |
|---|---:|---|
| MySQL Physical ER catalogue | 54 table rows | MODEL_ONLY |
| Subject tables | 53 | MODEL_ONLY |
| Supporting reference table | 1 (`balance_types`) | MODEL_ONLY |
| `balances` | derived VIEW / optional cache | MODEL_ONLY |
| Historical SQLite migrations | 21 tables | REPO_SQLITE |
| MySQL reviewer smoke fixture | 6 test tables | TEST_ONLY |
| Full executable MySQL production DDL | not found in inspected branch tree | NOT CREATED |

No row in this inventory should be labelled MYSQL_LIVE.

## GD-05 repository reconciliation — 2026-12-17

`governance_decision_rounds` is now included in the physical ER catalogue and the subject-table count. The catalogue/specification inventory is 53 subject tables plus `balance_types` (54 catalogue tables). The executable SQLite derivative contains 55 tables because it additionally implements the technical `review_lock_registry`. `balances` remains a derived VIEW / optional cache, not a base table.
