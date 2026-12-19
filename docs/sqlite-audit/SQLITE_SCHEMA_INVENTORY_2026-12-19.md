# SQLite schema inventory — 2026-12-19

**Repository:** `Val-Pot/CLM`  
**Branch:** `physical/mysql-design`  
**Source:** `db/sqlite/schema.sql`  
**Source blob at inspection:** `7688cd6fe82d98324a71fbb3df95ad7da072f956`  
**Classification:** derivative SQLite audit artifact; not MySQL DDL and not Physical ER approval.

## 1. Executable structure counts

| Object | Count | How counted |
|---|---:|---|
| CREATE TABLE | 58 | Unique table names parsed from schema.sql |
| Declared columns | 471 | Top-level column declarations across 58 CREATE TABLE bodies; table-level constraints excluded |
| Table-level constraints | 344 | Top-level PRIMARY KEY / FOREIGN KEY / UNIQUE / CHECK / CONSTRAINT clauses |
| Explicit CREATE INDEX | 49 | Named CREATE INDEX / CREATE UNIQUE INDEX statements |
| CREATE TRIGGER | 31 | Named CREATE TRIGGER statements |
| CREATE VIEW | 0 | No CREATE VIEW statement in this file |

These are syntactic inventory counts, not proof that all constraints are semantically correct. Inline column constraints are part of column declarations and are not included in the table-level constraint count. SQLite internal autoindexes are not included in the 49 explicit indexes.

## 2. Table classification

| Classification | Count | Names / basis |
|---|---:|---|
| Canonical subject tables in 53-row Physical ER catalogue | 53 | The 53 rows listed in coverage matrix §1, excluding separately listed supporting table `balance_types` and VIEW `balances` |
| Supporting reference tables | 3 | `balance_types`, `value_roles`, `unit_codes` |
| Technical table | 1 | `review_lock_registry` |
| New candidate logical entity present in SQLite but outside 53-row catalogue | 1 | `project_status_transitions` |
| **Total** | **58** | 53 + 3 + 1 + 1 |

The 53 subject tables are the exact set in coverage matrix §1 after excluding `balance_types` and `balances`. The three supporting reference tables are distinct from the subject-table count.

## 3. Candidate entities and schema presence

| Candidate entity | Candidate table | Present in SQLite schema? | Current disposition |
|---|---|---:|---|
| ProjectStatusTransition | `project_status_transitions` | Yes | Implemented as SQLite candidate; still requires row-level reconciliation, Physical ER inclusion decision, same-Project decision FK review and ACL/runtime boundary review |
| SelfAttestation | `self_attestations` | No | Candidate spec only; MVP/physical inclusion open |
| SharedResultAllocation | `shared_result_allocations` | No | Candidate spec only; PD-12 gates open |
| SharedResultAllocationLine | `shared_result_allocation_lines` | No | Candidate spec only; PD-12/PT-03 gates open |

Presence in SQLite is not approval. Absence is not an implicit exclusion. The four candidate entities remain subject to an explicit Physical ER/MVP disposition.

## 4. Coverage-matrix reconciliation

The current coverage matrix has:
- 53 subject-table rows in §1;
- one supporting table `balance_types` in §2;
- one VIEW entry `balances` in §2;
- four candidate entities in §3.

The schema has no `balances` VIEW. This is consistent with the catalogue's decision to implement Balance as a derived SQL VIEW later / optional cache rather than include it in the SQLite base-table fixture.

The schema contains four names outside the coverage matrix's 53 subject rows plus `balance_types`: `project_status_transitions`, `value_roles`, `unit_codes`, `review_lock_registry`. They classify respectively as candidate logical entity, two supporting catalogues and technical lock table.

## 5. Physical specification parity interpretation

The current `tests/sqlite_physical_spec_parity.py` still declares and checks **454 fields** across the five primary column-spec documents. The 471 SQLite column declarations are not a parity failure: the additional 17 columns are exactly:
- `project_status_transitions`: 10;
- `value_roles`: 3;
- `unit_codes`: 4.

Thus the parity script's 454-field count is the scope of the five mapped source specs, not a count of every column in the current SQLite schema. CI #264's passing parity check applies to that declared 454-field scope. It does not validate the 17 additional candidate/catalogue columns against a full MySQL-approved physical specification.

## 6. Index and trigger reconciliation

The previous index matrix's headline count was 41 secondary candidates + 6 conditional/generated unique indexes = 47. Current SQLite schema has 49 explicit named indexes. The difference of two is consistent with two additional ProjectStatusTransition indexes:
- `uq_project_status_transition_request`;
- `ix_project_status_transition_history`.

This is a reconciliation hypothesis based on names and count; the index matrix must still be refreshed row-by-row. Do not mark B-11 closed from count arithmetic alone.

The current schema has 31 explicit triggers. This count includes ProjectStatusTransition append-only guards and ValueRole/UnitCode dimensional compatibility triggers. Trigger count is not a completeness metric.

## 7. Audit conclusions and open work

1. The old 55-table / 454-column status snapshot is stale. Current schema is 58 tables / 471 declarations.
2. The 454-field parity expectation is still valid for the five source specs; it is not the total SQLite column count.
3. Coverage matrix §6's old claim that ProjectStatusTransition is absent is stale.
4. Coverage matrix §3 still lists all four new logical entities as outside the 53-row subject catalogue; only ProjectStatusTransition currently exists in SQLite.
5. The 49-index count requires reconciliation with the index matrix; do not infer full index review.
6. The 31-trigger count does not close conditional immutability or command-invariant gaps.
7. No `balances` view exists in SQLite; this is not treated as an error because the current physical plan specifies Balance as a derived view / optional cache.
8. No MySQL DDL, MySQL migrations or InnoDB tests are included.

**B-01 status:** PARTIALLY CLOSED — direct schema inventory and table classification completed. Cross-document reconciliation and refresh of all dependent inventories remain OPEN.


## 9. Normative count interpretation

The **53** count refers only to the canonical subject-table rows in the Physical ER coverage matrix. The **58** count refers to all executable `CREATE TABLE` definitions in this SQLite file. The five-table difference is fully classified in §2: three supporting reference tables, one technical lock registry and one candidate logical entity (`project_status_transitions`).

Use the [Physical Table Register and SQLite Inventory](../PHYSICAL_TABLE_REGISTER_AND_SQLITE_INVENTORY.md) as the normative explanation of the two counts. This inventory remains the authority for the actual SQLite table count; the 53-row coverage matrix remains the authority for the current subject catalogue. All 58 tables remain in scope for physical SQLite audits.


## 10. Candidate scope decision — owner-confirmed 2026-12-19

The owner confirmed: INCLUDE `project_status_transitions`, `shared_result_allocations`, `shared_result_allocation_lines`; DEFER `self_attestations`.

Consequences:
- admitted Physical ER subject scope: 56 entities (53 baseline + three admitted candidates);
- current SQLite schema count remains 58 until the two Allocation tables are added;
- target SQLite inventory after successful implementation of the two Allocation tables and five PD-12 column additions will be recalculated from the actual schema, not assumed;
- `self_attestations` remains deferred and is not to be implemented for MVP.

The current counts and candidate statuses in §§2–7 above are historical pre-decision snapshots. This decision changes catalogue scope only; it does not close row-level reconciliation, PD-11, command invariants, or MySQL compatibility.


## 11. Updated SQLite executable inventory — 2026-12-19

The current schema has **60 CREATE TABLE definitions** after adding shared_result_allocations and shared_result_allocation_lines to the existing 58-table derivative. The admitted subject scope is **56 entities** (53 baseline + ProjectStatusTransition + both Allocation entities). Three supporting reference tables and one technical table remain outside subject count; SelfAttestation is deferred.

The inventory was refreshed by schema execution in CI workflow after the latest schema changes. Do not use the historical 58-table count as the current SQLite count.


## 12. Current executable inventory after Allocation implementation — 2026-12-19

Reproducible parse of current db/sqlite/schema.sql at commit c4881819d805b9aa7ebfc5ab9f104d842bb52bf4:

| Object | Current count |
|---|---:|
| CREATE TABLE | 60 |
| Declared columns | 499 |
| Table-level constraints | 367 |
| Explicit CREATE INDEX | 50 |
| CREATE TRIGGER | 39 |
| CREATE VIEW | 0 |
| Declared FK constraints | 169 |

Classification: 56 admitted subject entities (53 baseline + ProjectStatusTransition + SharedResultAllocation + SharedResultAllocationLine), 3 supporting reference tables and 1 technical table. SelfAttestation is deferred. The prior 58/471/344/49/31 figures in §§1–7 are historical pre-Allocation inventory and must not be used as current counts.

CI evidence: workflow run #298, ID 50501231286, completed SUCCESS on the schema/parity/test branch head. It executed DDL, checked 60 tables and FK integrity, ran physical parity and the Allocation schema probe, and completed the remaining configured SQLite/ACL tests. This is SQLite evidence only; it is not MySQL 8.4 or InnoDB concurrency evidence.


## 13. Allocation lifecycle guard and latest CI — 2026-12-19

The Allocation derivative gained an explicit status-transition guard: DRAFT may remain DRAFT or move to CONFIRMED/WITHDRAWN; CONFIRMED may move to SUPERSEDED/WITHDRAWN; SUPERSEDED and WITHDRAWN are terminal. Payload immutability remains enforced separately.

Current syntactic counts remain 60 tables, 499 columns, 367 table-level constraints, 50 explicit indexes and 169 FK constraints. Trigger count is now **40** (previous §12 snapshot of 39 predates the lifecycle status guard).

Latest validation: GitHub Actions run #301, ID 50501368175, commit 6b2ef7e4337f20d3e7cd4ce20e4c8b1b7b243c6f — SUCCESS. All configured workflow steps passed, including expanded parity and scoped Allocation / ProjectStatusTransition FK probes.
