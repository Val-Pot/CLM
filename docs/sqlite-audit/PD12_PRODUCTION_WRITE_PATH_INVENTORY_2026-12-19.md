# PD-12 / PT-03 production write-path inventory

**Date:** 2026-12-19  
**Branch:** physical/mysql-design  
**HEAD at audit start:** f8a6c24d7873c16f03ec8c4f2c38630665ac2d87  
**Status:** repository evidence inventory; no production command implementation inferred from schema probes.

## 1. Executive finding

The current repository does **not** contain an implemented production domain-command service for PD-12 Allocation or Contribution recognition. The only Python module under `tools/` that implements a transactional business command is `tools/project_lifecycle.py`, and it is explicitly used by SQLite semantic tests. Allocation has schema smoke tests and a Decimal reference predicate probe, but no create/edit/confirm/supersede/withdraw command implementation. Recognition has SQL predicate probes and physical specifications, but no production ContributionSource/Contribution command implementation.

Therefore the present P1–P3 coverage is specification plus deterministic test-oracle coverage, not production write-path enforcement. No code path can yet be certified as acquiring Project anchor, applying ACL, blocking bypass writes, or executing the full PT-03 lock order.

## 2. Evidence inventory

| Repository artifact | What it actually implements | What it does not establish |
|---|---|---|
| `tools/project_lifecycle.py` | SQLite transaction helper for Project status transition; BEGIN IMMEDIATE, expected-status check, idempotency lookup, status/history atomicity | Not a general command framework; not MySQL/InnoDB; no PD-12 operations |
| `tests/project_lifecycle_smoke.py` | Tests the Project lifecycle helper and rollback/history behavior | No production service or concurrency evidence |
| `tests/sqlite_semantic_smoke.py` | SQL/Decimal command-predicate probes for ContributionSource identity, unit and active recognition sum, plus other cross-table predicates | Does not route writes through a production command service; no Project-anchor race proof |
| `tests/pd12_allocation_decimal_invariant_smoke.py` | Pure Python Decimal reference checks for P1, P2 and P3 | Not connected to database writes or transaction lifecycle |
| `tests/sqlite_allocation_schema_smoke.py` | SQLite table/column/FK/index/trigger structural checks | Does not create or confirm Allocation through a domain command |
| `db/sqlite/schema.sql` | Derived SQLite schema, declarative keys, triggers and local row constraints | Does not enforce all aggregate predicates or runtime ACL; SQLite is not canonical |
| `docs/CLM_PD12_MANUAL_ALLOCATION_SPEC.md` | Product rules and user-confirmed PD-12 decisions | Not executable code |
| `docs/CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md` | Candidate physical structure and lifecycle constraints | Not MySQL DDL; not command implementation |
| `docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md` | Contribution/ContributionSource and recognition rules | Not a running recognition service |
| `docs/CLM_MYSQL84_PD12_CORRECTION_TRANSACTION_TEST_PLAN.md` | Deferred MySQL two-session test scenarios | Explicitly not executed and not authorization to enter MySQL stage |
| `db/migrations/*.sql` | Existing repository SQL migration artifacts for previously scoped work | No PD-12 production command layer; presence of SQL migration files is not evidence of PD-12 readiness |

Repository tree inspection found no application API, MCP handler, command router, repository/transaction abstraction or service module implementing the PD-12 write paths. This is a statement about the inspected branch tree, not a claim that no such code exists outside this repository.

## 3. Write-path matrix

| Write path | Required invariants | Current implementation evidence | Status |
|---|---|---|---|
| Create Allocation DRAFT | Rule enabled; same-Project WorkItem/AgreementVersion; exact rule/version; positive total; valid value role/unit; version lineage | Candidate schema and specification only | NOT IMPLEMENTED |
| Add/update/delete DRAFT AllocationLine | Parent DRAFT; exact InputValue ownership; participant/project/rule/type/role/unit match; positive amount; P1 | Candidate FKs/triggers and schema smoke; no command | NOT IMPLEMENTED |
| Confirm Allocation | Revalidate all lines; P1; full equality when required; active correction exclusion; one effective confirmed version | Schema lifecycle trigger/partial unique index; no transaction command or ACL gate | NOT IMPLEMENTED |
| Supersede/withdraw Allocation | Correct same-Project/WorkItem lineage; preserve history; correction-only exception; old/new version atomicity | Schema status trigger and immutable payload guard; no command | NOT IMPLEMENTED |
| Create/replace ContributionSource | Contribution/Input same Project, Participant and Type; exact InputValue; optional exact AllocationLine; P2 and P3; source shape | SQLite SQL predicate probe documented in COMMAND_INVARIANT_TEST_AUDIT; no production command | NOT IMPLEMENTED |
| Create/replace Contribution | Recognition rule, Acceptance gate, source consistency, supersession lineage, P2/P3 | Predicate probes and physical specification; no production command | NOT IMPLEMENTED |
| Change Contribution ACTIVE/SUPERSEDED/WITHDRAWN | Recompute active recognition membership; P2/P3; atomic status/source semantics | Schema lifecycle constraints where present; no production command | NOT IMPLEMENTED |
| WorkLogCorrection review-open | Full dependency closure; effective confirmed AllocationLine discovery; immutable audit snapshot | Review closure contract and SQLite relational probes; no production service | CONTRACT / TEST ONLY |
| Allocation impact decision | Exactly one immutable Reviewer decision per discovered line; idempotent same-decision retry | Spec and deferred MySQL plan | NOT IMPLEMENTED |
| Correction-linked remediation | Exact correction/line impact decision; supersede/withdraw only; atomic audit | Spec and deferred MySQL plan | NOT IMPLEMENTED |
| WorkLogCorrection close | All six ReviewItem stages and allocation-impact decisions/remediations complete; atomic close and lock release | Review closure tests cover a relational/typed contract, not full production command | CONTRACT / TEST ONLY |

## 4. Project-anchor and lock-order audit

The current SQLite lifecycle helper uses `BEGIN IMMEDIATE`, which serializes SQLite writes at database level. This is not equivalent to an InnoDB Project-row serialization anchor and must not be cited as PT-03 evidence.

For PD-12, the command contract requires:
1. lock Project anchor first;
2. collect and deduplicate all required ContributionInput and ContributionInputValue identifiers;
3. acquire all locks by existing PT-03 type order, with BINARY(16) ascending inside each type;
4. perform current/locking reads only after locks;
5. check P1/P2/P3 using exact decimal arithmetic;
6. apply the mutation and audit atomically.

No inspected PD-12 production command exists in which these steps can be verified. Existing SQLite schema tests and SQL predicates do not prove that direct writes are blocked or that all write paths share one transaction boundary.

## 5. P1–P3 implementation status

- **P1 — Allocation pool cap:** pure Decimal reference test exists. No Allocation command calls it; no database aggregate enforcement.
- **P2 — AllocationLine recognition cap:** documented in the physical specification and command contract. The Decimal test tests a generic independent cap, but no AllocationLine-linked ContributionSource command invokes it.
- **P3 — InputValue recognition cap:** SQL/Decimal probe exists in the historical semantic audit; no production command invokes it under an InnoDB serialization protocol.
- **Combined P2+P3 atomicity:** not implemented.
- **Active Contribution membership:** predicate semantics are documented; no production status command recomputes/guards the caps.
- **ACL/direct-write bypass protection:** not established for these paths.

## 6. Required implementation sequence (no schema expansion assumed)

1. Define one server-side transaction/command boundary and explicit command contracts for Allocation and recognition.
2. Implement Project-anchor acquisition and canonical PT-03 resource lock collection/order.
3. Implement Allocation draft/line/confirm/version commands with P1 and correction-review guards.
4. Implement ContributionSource/Contribution recognition and status commands with P2+P3, exact InputValue/AllocationLine lineage, Acceptance/rule checks and audit.
5. Route all API/MCP entry points through those commands; deny direct table writes to application principals.
6. Add command-level negative tests and ACL tests.
7. Only after the user separately authorizes the MySQL 8.4 stage, implement two-session race tests for Allocation confirmation vs recognition, competing recognition against one InputValue, Contribution activation/deactivation, and correction review/remediation/close.

Do not introduce Allocation/AllocationLine typed lock resources. Do not create MySQL DDL or migrations before explicit Physical ER approval.

## 7. Exit criteria

The write-path inventory can be marked implemented only when every row in §3 points to a concrete command entry point, implementation file/function, transaction boundary, ACL check and passing negative test. PT-03 cannot be closed without MySQL 8.4/InnoDB two-session evidence.
