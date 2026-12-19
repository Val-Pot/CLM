# CLM — Physical table register and SQLite schema inventory

**Branch:** `physical/mysql-design`  
**Purpose:** establish one unambiguous counting convention for the canonical Physical ER subject catalogue and the current executable SQLite derivative schema.

## 1. Two different inventories

The repository intentionally maintains two different counts:

- **53 subject tables** — the canonical subject-table catalogue currently mapped to primary physical specifications. This is the scope of the 53-row matrix in [Physical Entity Spec Coverage Matrix](CLM_PHYSICAL_ENTITY_SPEC_COVERAGE_MATRIX_MYSQL.md).
- **58 SQLite tables** — every `CREATE TABLE` statement in the current derivative `db/sqlite/schema.sql`. This is the executable schema inventory, not the count of approved/canonical Physical ER subject entities.

These counts answer different questions. The 53-row catalogue answers “how many subject entities are currently mapped in the Physical ER coverage matrix?” The 58-table inventory answers “how many physical table definitions currently exist in the SQLite audit artifact?”

## 2. Reconciliation of the five additional SQLite tables

| SQLite table | Count group | Purpose / classification | Canonical subject-table status |
|---|---|---|---|
| `balance_types` | Supporting reference (1/3) | Supporting catalogue for Ledger balance dimensions; specified separately in Recognition/Ledger spec §7 | Not included in 53 |
| `value_roles` | Supporting reference (2/3) | Supporting catalogue for ContributionInputValue semantic roles and dimensions | Not included in 53 |
| `unit_codes` | Supporting reference (3/3) | Supporting catalogue for unit and currency codes | Not included in 53 |
| `review_lock_registry` | Technical (1/1) | Technical resource-lock registry for WorkLogCorrection review; not a business entity | Not included in 53 |
| `project_status_transitions` | Candidate logical entity (1/1) | SQLite implementation candidate for ProjectStatusTransition; requires explicit reconciliation and Physical ER/MVP disposition | Not included in 53; must not be silently ignored |

## 3. Count arithmetic

| Classification | Tables |
|---|---:|
| Subject tables in canonical 53-row coverage matrix | 53 |
| Supporting reference tables | 3 |
| Technical table | 1 |
| Candidate logical entity present in SQLite but outside subject catalogue | 1 |
| **Total SQLite CREATE TABLE definitions** | **58** |

Therefore:

`58 = 53 + 3 + 1 + 1`

There is no arithmetic discrepancy. The five additional tables are not five missing rows in the subject catalogue: four are supporting/technical structures, while `project_status_transitions` is a candidate logical entity that needs an explicit admission decision.

## 4. Related objects that are not included in the 58-table count

- `balances` is specified as a derived VIEW / optional cache, not a base table. The current SQLite schema has no `CREATE VIEW` for it.
- `self_attestations`, `shared_result_allocations`, and `shared_result_allocation_lines` are candidate tables in the lifecycle/Allocation specification but are absent from the current SQLite schema.
- The four candidate logical entities considered in the broader scope are `project_status_transitions`, `self_attestations`, `shared_result_allocations`, and `shared_result_allocation_lines`. Only the first currently has a SQLite table.

Absence from SQLite is not an implicit business exclusion or approval decision. Presence in SQLite is not Physical ER approval.

## 5. Normative use in subsequent audits

1. Use **53** when reporting coverage of the current canonical subject-table catalogue.
2. Use **58** when reporting the number of current SQLite `CREATE TABLE` definitions.
3. Always state which count is being used; never call 53 the total SQLite table count or 58 the number of canonical subject entities.
4. Include all 58 tables in physical schema inventory, FK/CHECK/index/trigger audits and executable-schema integrity checks.
5. Keep the five additional tables visible in the inventory. In particular, track `project_status_transitions` as a candidate requiring a formal disposition.
6. Do not add any of these five tables to the canonical 53-row subject catalogue solely to make the counts equal. Catalogue membership requires reconciliation with Logical ER, Physical specs, Integrity Matrix and the relevant decision record.

## 6. Source of truth

- [Physical Entity Spec Coverage Matrix](CLM_PHYSICAL_ENTITY_SPEC_COVERAGE_MATRIX_MYSQL.md) — exact 53-row subject catalogue and specification mapping.
- [SQLite Schema Inventory — 2026-12-19](sqlite-audit/SQLITE_SCHEMA_INVENTORY_2026-12-19.md) — executable 58-table count and detailed syntactic inventory.
- [SQLite schema](../db/sqlite/schema.sql) — source of current executable table definitions.
- [Physical ER Exit Blockers](CLM_PHYSICAL_ER_EXIT_BLOCKERS_MYSQL.md) — current blockers and admission gates.

**Status:** counting convention clarified. This document does not close B-01/B-02, approve candidate entities, or authorize MySQL DDL.


## 7. Owner-confirmed candidate dispositions — 2026-12-19

The owner has approved inclusion of `project_status_transitions`, `shared_result_allocations` and `shared_result_allocation_lines` in the MVP Physical ER subject scope, and deferred `self_attestations`.

Therefore the prior 53-subject / 58-SQLite-table counts remain historical baseline counts only. The post-decision admitted subject scope is **56 entities**. The SQLite executable inventory remains unchanged until the two Allocation tables and their required field additions are implemented and tested; it must not be described as already containing 60 tables.

Required reconciliation:
1. promote the ProjectStatusTransition candidate into the subject coverage matrix and verify PD-11 same-Project decision reference;
2. add and validate both Allocation tables and the five PD-12 fields in the SQLite derivative;
3. update all subject-table, FK, key, index, trigger, parity and CI inventories;
4. keep SelfAttestation deferred and absent from MVP schema.

No MySQL DDL/migration authorization is implied.


## 7. SQLite schema after Allocation admission — 2026-12-19

The current derivative schema now has **60 CREATE TABLE definitions**: the previous 58 plus shared_result_allocations and shared_result_allocation_lines. The admitted Physical ER subject scope is 56 entities: the baseline 53 plus project_status_transitions, shared_result_allocations, and shared_result_allocation_lines. self_attestations is deferred and absent.

The two counts differ because the SQLite schema also contains three supporting reference tables and one technical lock table. The current arithmetic is 60 = 56 + 3 + 1.

This is an executable SQLite structural implementation, not final Physical ER approval or MySQL compatibility evidence. Decimal aggregates, cross-row recognition caps, ACL/write-path control, PT-03 locking and MySQL InnoDB concurrency remain open.
