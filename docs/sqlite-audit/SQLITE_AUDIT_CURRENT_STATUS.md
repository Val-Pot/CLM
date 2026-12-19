# CLM SQLite audit — current status

> **Superseding status note — 2026-12-19:** The historical body below has not yet been reconciled with the latest branch state. In particular, its inventory counts (55 tables / 454 columns), workflow evidence (#211), and residual list predate later ValueRole/UnitCode and Project lifecycle work. Do not use those figures as current. The current schema at this branch contains **58 CREATE TABLE statements** (verified directly from `db/sqlite/schema.sql`). The latest recorded Project lifecycle CI run #264 (run ID `50493134546`, commit `6574c60e04d0bc4b9b29bd502ed5c55b5a96d285`) passed its `validate` job, including eight Project lifecycle tests. This does not by itself establish full SQLite audit completion.

> The authoritative prioritized residual work and evidence classification are now tracked in [`docs/CLM_PHYSICAL_ER_EXIT_BLOCKERS_MYSQL.md`](../CLM_PHYSICAL_ER_EXIT_BLOCKERS_MYSQL.md). Reconcile this historical report against that register before using any older count or PASS claim.

**Date:** 2026-12-17  
**Repository:** `Val-Pot/CLM`  
**Branch:** `physical/mysql-design`  
**Status:** broad structural and semantic suite passing; final audit is **not complete**.

This document is the current status authority. Earlier per-pass notes below retain historical run counts and should not be read as current inventory after GD-05.

## 1. Current SQLite derivative inventory

Verified against `db/sqlite/schema.sql` at the current branch state:

| Metric | Current count |
|---|---:|
| SQLite tables | 55 |
| Physical specification tables | 54 |
| Subject tables in catalogue | 53 |
| Supporting reference tables | 1 (`balance_types`) |
| Additional SQLite technical table | 1 (`review_lock_registry`) |
| Foreign-key declarations | 153 |
| CHECK expressions / column checks | 552 |
| Explicit indexes | 47 |
| Triggers | 27 |
| Source physical columns checked by parity script | 454 |
| NULL / NOT NULL declarations checked | 454 |
| BINARY(16) UUID columns | 212 |
| DECIMAL source columns mapped to TEXT | 13 |

The 54 physical specification tables comprise 53 subject tables plus `balance_types`. The 55th SQLite table is the technical `review_lock_registry`. `balances` remains a derived VIEW / optional cache, not a base table. The 27 triggers include 10 strict append-only guards, 8 result-immutability guards, 8 GovernancePolicy/Decision lifecycle guards and 1 GovernanceDecision options guard.

GD-05 adds `governance_decision_rounds`; the physical ER catalogue and coverage checkpoint have been reconciled to include it.

## 2. Existing executable checks

The SQLite GitHub Actions workflow runs:
- in-memory execution of `db/sqlite/schema.sql`;
- `tests/sqlite_review_closure_smoke.py`: typed graph fixed-point closure, exact lock-set completeness, overlapping active lock rejection, release/reacquire and partial-lock detection;
- `tests/sqlite_review_closure_relational_smoke.py`: fixed-point closure extracted from the actual SQLite domain tables, ContributionSource sibling expansion, WorkLogMeasurement links, LedgerCorrection legs, ContributionInputValue transient anchors, typed lock registry checks, and conditional result immutability guards;
- expected table-count assertion, `PRAGMA integrity_check`, and `PRAGMA foreign_key_check`;
- `tests/sqlite_physical_spec_parity.py` (454 source columns and nullability/domain mappings);
- UUIDv7 binary codec reference vectors;
- `tests/sqlite_semantic_smoke.py` (row-local checks, FK metadata, indexes, append-only guards and command-predicate probes);
- GovernancePolicy command lifecycle probes;
- GovernanceDecision command lifecycle probes, including GD-05 round history/deadline logic;
- ACL manifest/role-matrix static validation and ACL design unit tests.

Latest SQLite code-stage evidence: GitHub Actions run **#198**, run ID **49920812565**, commit **2a14d053** — **SUCCESS**. After reconciling the GD-05 catalogue/count documentation and adding audit-document changes to the workflow path filter, a fresh complete run **#200**, run ID **50003370711**, commit **dfa8f91b8463e45062df305252aa4917d9bd3992** — **SUCCESS**. The abstract review-closure graph probe passed in run **#203**, run ID **50003608864**, commit **4ee817098f85a84e4dc130bd4c718ca71c507758**. The relational probe against actual schema tables passed in run **#205**, run ID **50005466401**, commit **09e214d7086522244435f4429706f6fb74e6d7f4**; the follow-up including explicit ContributionInputValue anchor coverage passed in run **#206**, run ID **50005532426**, commit **34f13ef4b5e765d18f28fed06eb9dfadce333382**. Conditional immutability guards for VerificationRecord, Acceptance, Contribution and ContributionValuation then passed in complete run **#211**, run ID **50006018998**, commit **0cede04aacb2aed9d59cc77b603e2c414a879269**. All workflow steps passed: DDL (55 tables), physical parity (454 columns), UUID vectors, semantic smoke, GovernancePolicy, GovernanceDecision/GD-05, ACL static validator and ACL design unit tests. The workflow's current expected table count is 55 and the current parity script expects 454 source columns.

## 3. Covered semantic areas

The current semantic smoke case inventory includes:
- UUID/BLOB lengths, JSON root validity, temporal formats, unsigned ranges and binary/ASCII code domains;
- PK/candidate-key/FK target-key and referential-action metadata;
- WorkLogCorrection row shape, ReviewItem stage/source/replacement mapping, rationale and ReviewerAssignment lifecycle;
- role interval, delegation scope/time and audit-project linkage shape;
- active lock uniqueness and typed lock-resource matching;
- Agreement/MethodVersion intervals, MeasurementRecord lineage and supersession-cycle predicates;
- ContributionSource identity/unit/allocation ceiling and recognition/Acceptance gates;
- WorkLogMeasurement identity, full-vs-partial inclusion and exact Decimal aggregation;
- ContributionValuation FULL-profile/rule agreement/Project scope;
- MeasurementRecord profile/rule/MethodVersion eligibility;
- Verification/Acceptance actor identity and self-acceptance exclusion;
- LedgerCorrection project/participant/balance/unit/currency compatibility, current-source eligibility and full-reversal magnitude;
- GovernanceVote snapshot/weight/option predicates;
- five strict append-only record classes (10 UPDATE/DELETE triggers);
- GovernancePolicy and GovernanceDecision lifecycle/command probes, including GD-05.

These are SQLite derivative and command-predicate tests. They are not production command services and do not prove MySQL locking/concurrency.

## 4. Remaining SQLite-audit work

1. **Review dependency closure:** both the abstract graph contract (run #203) and the relational extraction over actual schema tables (run #206) pass. The relational fixture covers ContributionSource sibling recursion, WorkLogMeasurement links, LedgerCorrection source/reversal/replacement legs, transient ContributionInputValue anchors, exact typed lock-set equality and overlap rejection. Still open: confirm every relationship against the canonical ER/domain source, add missing edge cases if any, and prove Project-anchor serialization/current reads under MySQL 8.4. SQLite does not prove InnoDB serialization.
2. **Review lock lifecycle:** test complete lock acquisition/release behavior, no partial lock set on failed review creation, and preservation of locks while review is pending. Production atomicity and concurrency remain MySQL/application gates.
3. **Conditional immutability:** PASS for VerificationRecord, Acceptance, Contribution and ContributionValuation: only documented status-only transitions are permitted and deletes/payload changes are rejected (run #211). OPEN for MeasurementRecord: source spec §15 item 9 explicitly leaves the database-protected field set unresolved; no trigger has been added pending that decision. WITHDRAWN reason/AuditEvent atomicity remains a command-service invariant.
4. **JSON contracts:** resolve and document the remaining source ambiguity for GovernanceDecision.options root shape and MethodVersion.definition JSON-vs-DSL discrimination. Do not broaden or narrow DDL until the source contract is decided.
5. **Decimal domain:** retain exact-text storage and Python Decimal command arithmetic; finalize symbolic precision/scale and sign/entry-type rules only after the corresponding physical decisions are approved.
6. **ACL boundary:** static manifest/role matrix checks pass, but runtime allow/deny, delegation invalidation, Reviewer authority, Evidence binary access and protected Ledger operations are not implemented by this SQLite schema audit. Candidate grants must remain candidate; do not enable seed generation.
7. **Index workload review:** 41 secondary candidates are structurally present; query-plan and workload validation is not complete. SQLite EXPLAIN QUERY PLAN is optional for derivative checks; MySQL EXPLAIN remains separate.
8. **Final source reconciliation:** verify the catalogue, five table specifications, Domain/ER model, integrity matrix and decision register after GD-05; the index matrix now reconciles 41 secondary candidates + 6 conditional/generated unique indexes = 47. Remaining source ambiguities and conditional rules remain OPEN.

## 5. Explicit non-goals / separate engine stage

- No external/live MySQL database is in scope.
- SQLite does not prove MySQL 8.4 generated-column behavior, DECIMAL semantics, InnoDB locks, transaction isolation, deadlock recovery, or concurrency.
- The isolated MySQL 8.4 GD-05 patch probe is separate evidence and does not close this SQLite audit.
- No full production MySQL DDL exists yet.

## 6. Exit criteria for declaring SQLite audit complete

The SQLite audit may be called complete only after:
- the dependency-closure and lock lifecycle probes above pass or are explicitly classified as non-SQLite/application-only;
- conditional immutability cases are tested or explicitly excluded with source rationale;
- all current source ambiguities and unresolved numeric/catalogue decisions are listed without invented values;
- current counts and all historical audit documents are reconciled;
- the complete SQLite workflow passes on the final SQLite audit commit;
- a final report separates PASS, OPEN, NOT TESTABLE IN SQLITE, and DEFERRED TO MYSQL 8.4.

Until then the status remains **IN PROGRESS**.


## 7. PD-12 SQLite workstream status

PD-12 is being advanced in the current SQLite audit stage, but the current 55-table SQLite schema does not yet contain `shared_result_allocations` or `shared_result_allocation_lines`, and `agreement_contribution_rules` does not yet contain the normalized PD-12 rule fields. The existing schema does contain the exact scoped ContributionInputValue key/FK used by ContributionSource and the existing append-only AuditEvent structure; these are relevant foundations, not proof that Allocation is implemented.

The SQLite-only validation scope and admission gates are recorded in `docs/sqlite-audit/PD12_SQLITE_VALIDATION_PLAN.md`. Do not add substitute temporary Allocation tables or report end-to-end PD-12 tests as passed while the subject tables are absent. Do not begin MySQL DDL or MySQL tests as part of this workstream. The separately documented MySQL 8.4 transaction plan is deferred until the user explicitly moves the project to that stage.

PD-12 schema inclusion remains gated by reconciliation of the scalar semantic domain, unit/currency representation, numeric precision/scale and sign/range rules, remainder representation, effective Allocation version identity, lifecycle/lineage and the final AuditEvent action/actor contract. Once these are resolved, add the Allocation entities to the SQLite derivative schema and implement §3 tests in the PD-12 SQLite validation plan.


## 8. PD-12 domain inventory finding

The current SQLite schema has no authoritative finite catalogue for `ContributionInputValue.value_role` or `unit` codes. Both are currently free-form TEXT; `currency_code` has only a three-character uppercase shape check. `ContributionInputValue.unit` is NOT NULL even when currency_code is populated, so the canonical dimension for monetary roles remains ambiguous. The detailed repository audit is `docs/sqlite-audit/PD12_VALUE_ROLE_UNIT_CATALOG_AUDIT.md`.

The PD-12 structural decisions (WorkItem series identity, derived ratio, derived remainder, exact code matching/no conversion, Decimal TEXT + Python Decimal) are USER CONFIRMED. The next blocker is the allowed value_role list, role-to-dimension mapping, unit-code inventory and monetary InputValue representation. Allocation tables remain excluded from db/sqlite/schema.sql until those domains are decided.
