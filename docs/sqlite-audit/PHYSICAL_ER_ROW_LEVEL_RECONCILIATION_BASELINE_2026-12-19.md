# Physical ER row-level reconciliation — baseline 2026-12-19

**Branch:** `physical/mysql-design`  
**Status:** BASELINE / PARTIAL — not Physical ER approval  
**Scope:** five primary column-specification documents compared with `db/sqlite/schema.sql`.

## 1. Inventory

A direct parse of the current branch files found:

- 58 SQLite `CREATE TABLE` statements;
- 471 declared SQLite columns;
- 460 column rows in the five primary physical specification documents;
- 454 of those specification rows have matching SQLite column declarations and are included in the existing parity test inventory;
- 6 specification rows are not represented as ordinary SQLite column declarations and need explicit disposition;
- 17 SQLite columns are outside the five primary specification-row inventory: 10 ProjectStatusTransition candidate columns, 3 ValueRole catalogue columns and 4 UnitCode catalogue columns.

The six unmatched specification rows are not six confirmed schema defects. They comprise five newer PD-12 Allocation-related fields and one generated MySQL column represented by a different SQLite mechanism. Their status must be decided explicitly.

## 2. Six specification rows not represented as ordinary SQLite columns

| Table | Specification column | Current SQLite disposition | Required action |
|---|---|---|---|
| `agreement_contribution_rules` | `shared_result_allocation_required` | Absent | Decide whether to admit into SQLite now or defer with explicit scope rationale |
| `agreement_contribution_rules` | `allocation_unit_or_currency` | Absent | Same; verify PD-12 canonical dimension and rule contract |
| `agreement_contribution_rules` | `allocation_value_role` | Absent | Same; verify against ValueRole catalogue |
| `agreement_contribution_rules` | `full_allocation_required` | Absent | Same; verify partial/full allocation semantics |
| `contribution_sources` | `shared_result_allocation_line_id` | Absent | Decide candidate AllocationLine linkage and downstream recognition scope |
| `work_log_correction_reviewer_assignments` | `active_correction_id` | No generated column; active uniqueness is represented by a partial UNIQUE index on `work_log_correction_id WHERE revoked_at IS NULL` | Record as an intentional SQLite equivalent, and verify equivalent semantics against target MySQL generated-column design |

The first five fields are described in current physical specifications but are not present in the current SQLite schema. Do not silently treat them as covered by the 454-field parity test. Any SQLite schema change must follow the relevant PD-12 decision and fixture/data review.

The sixth row is a representation difference rather than an absent invariant: the SQLite partial unique index enforces at most one active reviewer assignment per correction. The MySQL candidate uses a stored generated column plus UNIQUE. Keep the two implementations explicitly distinguished.

## 3. Seventeen SQLite columns outside the primary-spec parity inventory

- `project_status_transitions`: 10 candidate columns. This table is outside the 53-row subject-table catalogue and its lifecycle candidate specification; presence in SQLite does not approve MVP inclusion.
- `value_roles`: 3 supporting catalogue columns.
- `unit_codes`: 4 supporting catalogue columns.

These 17 columns explain the difference between 454 parity-scope fields and 471 total SQLite columns, but do not explain or close the six specification-row dispositions in §2.

## 4. What the current parity test proves

The existing `tests/sqlite_physical_spec_parity.py` checks a defined set of 454 fields and selected mappings: nullability, character limits, ASCII restrictions, date/time canonical forms, UUID binary lengths, boolean/integer mappings, JSON validity, decimal-as-text representation and selected currency shapes.

It does not establish complete table-level reconciliation. In particular, it does not by itself prove all PK/FK/candidate-key/UNIQUE/CHECK/index definitions, all cross-table invariants, transaction behavior, MySQL 8.4 compatibility or concurrency correctness.

## 5. Next reconciliation work

1. Resolve the five absent PD-12 fields against the current approved decision status and SQLite-stage scope.
2. Record the generated-column/partial-index equivalence as an intentional platform-specific mapping.
3. For each of the 53 catalogue subject tables, reconcile all columns and types, then PK/candidate keys, FKs, UNIQUE/CHECK constraints and indexes against the logical ER and Integrity Matrix.
4. Reconcile the four candidate logical entities separately; do not merge them into the 53-table count without explicit approval.
5. Preserve the distinction between SQLite static-audit evidence and MySQL 8.4 DDL/transaction/concurrency evidence.

**No production MySQL DDL or migration is authorized by this baseline.**

## 6. SQLite FK structural inventory — static result

A second static pass parsed every table-level FK declaration in the current SQLite schema and checked that each referenced parent tuple is declared as a parent PRIMARY KEY or UNIQUE tuple (including explicit unique indexes).

- 160 FK constraints found across the 58 tables.
- 0 missing parent tables.
- 0 FK targets whose referenced column tuple lacks a declared PK/UNIQUE key.

This is a useful structural consistency result, but it is not a semantic proof that every FK matches the intended Logical ER relationship. It also does not prove that all required FKs are present, that composite Project scope is complete, that command-level PD-11 invariants are enforced, or that MySQL 8.4 accepts the eventual DDL.

### Known scope difference

`contribution_sources.shared_result_allocation_line_id` is specified as a nullable FK to `shared_result_allocation_lines`, but neither that column nor the candidate parent table is present in the current SQLite schema. This is consistent with the four Allocation-related candidate entities remaining outside the admitted SQLite schema. Record it as a deliberate candidate-scope omission pending explicit inclusion, not as an unexplained broken FK.

The apparent difference between the number of FK-marked column rows and actual FK constraints in tables such as `delegations` and `measurement_records` is not automatically a defect: one composite FK spans multiple column rows, while a single column can participate in both a standalone and composite FK. Compare actual tuples and referenced candidate keys, not raw counts.

### Required next checks

1. Compare each declared SQLite FK tuple with the exact relation and scope rule in Logical ER and Integrity Matrix.
2. Identify required-but-absent FK constraints, including those intentionally deferred with candidate entities.
3. Separately review non-FK invariants: UNIQUE, CHECK, conditional uniqueness, append-only triggers and command-level transactional invariants.
4. Keep candidate entities and supporting/technical tables separate from the 53 subject-table scope.


## 7. Subsequent family-level reconciliation passes

The detailed follow-up passes are recorded in `PHYSICAL_ER_FK_RELATION_RECONCILIATION_2026-12-19.md`:
- §14–16: Identity / Agreement / Measurement / Recognition / Ledger / WorkLog structures and Identity/ACL;
- §17: ProjectDecision, ProfileAssignment, Evidence and Governance;
- §18: WorkLog / Review, Recognition and Ledger row-level review.

The §18 pass explicitly retains the WorkLogMeasurement full-inclusion uniqueness gap, WorkLog/Correction/ReviewItem/ReviewerAssignment/LedgerCorrection lifecycle protection gaps, BalanceType status-domain question, PT-02 numeric domains, and the deferred AllocationLine field in ContributionSource. It also distinguishes command-level predicates from row-local schema enforcement and MySQL-only concurrency requirements.

These passes do not close B-02: a consolidated 53-row disposition and all unresolved decisions are still required. The baseline counts (460 spec rows, 454 parity inventory, 471 SQLite columns) remain historical inventory facts and are not changed by the later family-level analysis.


## 7. Updated disposition of the six baseline field rows — 2026-12-19

Following the owner's explicit admission of Allocation into MVP and confirmation of PD-12 semantics, the six prior dispositions are now:

| Table | Field | Updated disposition |
|---|---|---|
| `agreement_contribution_rules` | `shared_result_allocation_required` | REQUIRED — add to SQLite and include in expanded parity inventory |
| `agreement_contribution_rules` | `allocation_unit_or_currency` | REQUIRED — add to SQLite and include in expanded parity inventory |
| `agreement_contribution_rules` | `allocation_value_role` | REQUIRED — add to SQLite and include in expanded parity inventory |
| `agreement_contribution_rules` | `full_allocation_required` | REQUIRED — add to SQLite and include in expanded parity inventory |
| `contribution_sources` | `shared_result_allocation_line_id` | REQUIRED nullable lineage FK to admitted AllocationLine; add to SQLite and parity inventory |
| `work_log_correction_reviewer_assignments` | `active_correction_id` | INTENTIONAL PLATFORM EQUIVALENCE — SQLite partial UNIQUE index is the implementation; MySQL generated nullable key remains a target-platform equivalent to verify |

The first five are no longer pending product-scope decisions. They are engineering implementation/reconciliation gaps. The final row is not a missing SQLite field and must not be added as a generated column merely to mirror MySQL syntax.

The baseline 454-field parity count is superseded once the five required fields are added to the executable derivative and validator. B-02 remains OPEN until the expanded parity and all table/constraint/command reconciliation passes.


## 8. Updated admitted-scope reconciliation — 2026-12-19

After owner confirmation and SQLite implementation:
- 60 SQLite CREATE TABLE definitions and 499 declared columns;
- 460 rows remain in the five primary physical-spec documents;
- 459 of those fields now match ordinary SQLite declarations and are checked by the expanded parity script;
- the one remaining non-ordinary field is work_log_correction_reviewer_assignments.active_correction_id, represented by the SQLite partial UNIQUE index rather than a generated column;
- 40 SQLite columns are outside the five primary spec field inventory: 10 ProjectStatusTransition, 3 ValueRole, 4 UnitCode, 14 SharedResultAllocation and 9 SharedResultAllocationLine columns;
- four PD-12 rule/source fields are no longer absent: they are included in the 459 parity fields.

The two Allocation tables and the four AgreementContributionRule fields plus nullable ContributionSource AllocationLine lineage are implemented in SQLite. The Allocation tables have scoped FKs, an exact AgreementVersion/rule pair FK, one-confirmed-per-WorkItem partial UNIQUE index, role/unit validation triggers and confirmed-history guards. ProjectStatusTransition now uses same-Project composite FKs for ProjectDecision and GovernanceDecision.

The schema contains 169 declared FK constraints. CI workflow run #298 (ID 50501231286) passed DDL execution, 60-table count, integrity/FK checks, expanded parity, Allocation schema probes and all other configured workflow checks.

B-02 remains OPEN: this is not full 56-entity row-level reconciliation. Cross-row Decimal aggregates, active ContributionSource caps, WorkItem/Allocation same-Project command validation, ACL/write-path bypass protection, PT-03 lock closure, numeric bounds and MySQL 8.4 concurrency remain unresolved. No MySQL DDL or migrations were created.


## 9. Latest CI and remaining row-level issues — 2026-12-19

CI run #301 / ID 50501368175 passed all configured workflow steps, including DDL execution, expanded physical parity, Allocation schema probe with exact composite-FK assertions, UUID, semantic, Project lifecycle, review closure, governance and ACL checks.

The schema now contains 60 tables, 499 columns, 367 table-level constraints, 50 explicit indexes, 40 triggers and 169 FK constraints. The 459 fields from the five primary specs are parity-checked; one MySQL generated-column field remains represented by the SQLite partial unique index. Forty SQLite columns are outside those five spec field rows (ProjectStatusTransition 10, ValueRole 3, UnitCode 4, Allocation 14 and AllocationLine 9).

Known unresolved candidate row-level issue: ProjectStatusTransition.transition_request_id is SQLite TEXT but candidate physical type is BINARY(16); its existing command/test token contract must be reconciled before any type change. Allocation exact-decimal lexical/range checks remain command-level and require Decimal-only arithmetic. B-02 remains OPEN.
