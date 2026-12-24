# Canonical SQLite contract economics

**Date:** 2026-12-21  
**Branch:** `sqlite/canonical-contract-economics`  
**Scope:** SQLite canonical schema and CI/E2E persistence migration.

## Decision

The contract repayment records are part of the canonical CLM SQLite model, not a test-only schema extension. The persistence adapter now targets the canonical tables directly. The E2E and persistence fixtures execute only `db/sqlite/schema.sql`; the separate `tests/fixtures/contract_economics_ci_extension.sql` is removed.

## Canonical records

- `project_income_events`: immutable project income facts and eligible expenses.
- `compensation_obligations`: version-bound principal, executor and paid balance.
- `repayment_policies`: immutable currency and total principal bound to an AgreementVersion; no project allocation rate is stored here.
- `project_repayment_policy_versions`: append-only project-wide allocation-rate history, independently versioned per currency.
- `income_event_repayment_policy_snapshots`: immutable snapshot of the project rate version applied to each income event.
- `repayment_allocations`: immutable reservation of an income event against an obligation.
- `settlements`: one settlement per allocation, pending until both parties confirm.
- `settlement_confirmations`: append-only Founder/Executor confirmations.
- `agreement_version_confirmations`: append-only consent to an exact AgreementVersion.
- `work_item_agreements`: WorkItem-to-AgreementVersion binding.
- `obligation_sources`: recognized input sources for an obligation.

## Integrity controls

- Project, user, participant, AgreementVersion, WorkItem, ContributionInput and parent-record foreign keys.
- Composite project/currency foreign keys prevent cross-project or cross-currency allocations.
- Unique income-event/obligation allocation and unique settlement/allocation prevent duplicate reservations and settlements.
- Insert trigger caps allocations at unreserved outstanding principal.
- Settlement confirmation trigger verifies that the authenticated user is the matching Agreement party.
- A settlement cannot transition to PAID until both Founder and Executor confirmations exist.
- Income events, allocations, confirmations, AgreementVersion principal terms, project repayment policy versions and income-event policy snapshots are immutable/append-only.

## Decimal and transaction boundary

Amounts remain canonical decimal TEXT. Domain/application code continues exact Decimal arithmetic; SQLite checks basic bounds and relational invariants. All command mutations remain inside the existing Core Unit of Work. SQLite is the only target in this block. No MySQL DDL, migration or test is changed.

## Agreement-wide principal and repayment order

The principal recorded on the latest published AgreementVersion is the **current total ceiling for the Agreement**, not an additional allowance. Obligations already created under predecessor versions remain intact and continue to count against that ceiling. New obligations under any eligible version are accepted only when the sum of all obligations across the Agreement, including superseded versions, remains within the latest published total. An amendment therefore replaces the total ceiling; it does not stack a second principal on top of the previous total.

Repayment uses strict project-wide FIFO within each currency. Each CompensationObligation stores its creation timestamp; income allocations must cover the oldest obligation first, including obligations belonging to other Agreements and superseded AgreementVersions. A later Agreement cannot receive an allocation while an older obligation has unreserved outstanding principal. The stable tie-breaker for equal timestamps is the obligation identifier.


## Verification target

- Canonical schema applies with foreign keys enabled.
- Persistence tests use canonical parent rows and no extension DDL.
- Contract lifecycle E2E and MCP E2E reconcile all four settlements and eight confirmations from canonical tables.
- CI runs the existing Python Command Layer and SQLite schema validation workflows.
