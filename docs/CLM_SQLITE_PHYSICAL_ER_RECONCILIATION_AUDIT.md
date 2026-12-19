# CLM — SQLite ↔ Physical ER reconciliation audit

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Scope:** static comparison of the committed SQLite schema against the current logical ER, physical catalog, physical column specifications and integrity matrix. This is not a MySQL DDL audit.

## 1. Baseline and verified test evidence

The current catalog contains 53 subject tables. The SQLite schema `db/sqlite/schema.sql` contains 55 base tables:
- 53 catalog subject tables;
- supporting `balance_types`;
- technical `review_lock_registry`.

The repository CI run `50486068943` on commit `39288643650d210dfa43a16f585e1f74c7876694` passed:
- SQLite DDL execution and 55-table count;
- SQLite integrity and FK checks;
- physical column parity for 454 declarations across the five existing physical specification documents;
- UUIDv7 codec vectors;
- semantic constraint smoke;
- WorkLogCorrection review closure contract and relational probes;
- GovernancePolicy and GovernanceDecision command smoke;
- ACL manifest validation and 26 ACL unit tests.

The run validates the schema and test scope that existed at that commit. It does not cover the four newer logical entities or MySQL DDL/concurrency.

## 2. Structural reconciliation

| Area | Logical/physical source | SQLite schema | Result |
|---|---|---|---|
| 53 catalog subject tables | Physical ER catalog | All 53 names present | MATCH |
| `balance_types` | Supporting reference table | Present | MATCH |
| `review_lock_registry` | Technical lock registry | Present | MATCH |
| `project_status_transitions` | ER §3.1.4; candidate physical spec §2 | Absent | OPEN GAP |
| `self_attestations` | ER §7.3; candidate physical spec §3 | Absent | OPEN GAP |
| `shared_result_allocations` | ER §6.1.1; candidate physical spec §4 | Absent | OPEN GAP |
| `shared_result_allocation_lines` | ER §6.1.2; candidate physical spec §5 | Absent | OPEN GAP |
| `balances` SQL VIEW | Integrity Matrix §2 says MVP Balance is SQL VIEW; Ledger physical spec §10 says no base table/cache | No table and no view in schema | DOCUMENT/SCHEMA GAP |

The four absent entities have candidate physical mappings, but the candidate specification explicitly remains unapproved. Their absence is therefore recorded as an intentional implementation hold, not an instruction to add them immediately.

## 3. Column-level parity boundary

`tests/sqlite_physical_spec_parity.py` reads five physical specification files:
- Identity / ACL;
- Agreements / ContributionInput / Measurement;
- WorkLog / Review;
- Decisions / Evidence / Governance;
- Recognition / Ledger.

CI confirmed 454 field declarations and their tested SQLite mappings. The test does not read `CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md`; therefore it provides no column parity evidence for the four candidate entities.

The test is a targeted source-to-SQLite type/nullability parity check. It is not a complete ER-to-DDL proof: cross-row business rules, command authorization, all aggregate constraints and MySQL-specific enforcement require separate checks.

## 4. Concrete documentation inconsistency found and corrected

The Integrity Matrix §2 still said 52 subject tables and omitted `governance_decision_rounds` from its Governance group, despite a separate §12 review and the current catalog's 53-row count.

Corrected in commit `eec16a1109e8632ba5990bef6b376c074aec6d6b`:
- count changed to 53;
- `governance_decision_rounds` added to the Governance group;
- independent audit instruction updated to 53.

The coverage matrix's wording about the absence of a SQLite fixture was also clarified: the existing schema is present and its CI evidence is recorded in §§6–7.

## 5. Open discrepancy: Balance view

The Integrity Matrix §2 says that Balance is represented in the MVP as an SQL VIEW. The logical ER §9.2 describes Balance as a derived representation that may be implemented as a query, materialized view or cache. The Recognition/Ledger physical specification §10 says not to create a `balances` base table or cache in the MVP. The current SQLite schema has neither a `balances` table nor a `balances` view.

No view was added during this audit because the documents do not provide a single unambiguous normative definition of whether the SQLite fixture must contain a named SQL VIEW, or whether the balance query is intentionally external to the schema. This should be resolved as a documentation decision before treating the absence as a defect.

## 6. Remaining reconciliation gates

1. **Four candidate entities:** approve/defer MVP inclusion and close their candidate constraints before adding them to SQLite.
2. **SelfAttestation:** decide immutable audit history lineage and WorkLogCorrection impact.
3. **Shared Result Allocation:** resolve PD-12 allocation components, precision/scale, unit/currency semantics, partial allocation and downstream ContributionSource constraints.
4. **PT-03 closure:** decide correction effects on SelfAttestation, AllocationLine and ContributionSource; do not silently expand the approved lock whitelist.
5. **Project lifecycle:** close PD-13 transition/ACL guards before adding ProjectStatusTransition.
6. **Balance representation:** reconcile the SQL VIEW wording with the current physical specification and schema.
7. **GovernanceDecisionRound:** candidate column spec and SQLite table exist, but MySQL-specific generated-key/UNIQUE and transactional command tests remain pending.

## 7. Disposition

- Preserve the existing 55-table SQLite schema as the current model-derived audit artifact.
- Do not add the four candidate entities or invent unresolved business rules.
- Do not create MySQL production DDL yet.
- Use the successful CI result as evidence only for its enumerated SQLite checks.
- Continue with focused reconciliation of the remaining documented gaps, then update the schema and tests only after the relevant decisions are approved.
