# PD-12 Allocation command invariants and PT-03 lock closure

**Date:** 2026-12-19  
**Status:** ENGINEERING CONTRACT PROPOSAL — not runtime implementation, not MySQL DDL approval  
**Scope:** SharedResultAllocation, SharedResultAllocationLine, ContributionSource recognition caps and WorkLogCorrection interaction.

## 1. Decisions treated as fixed

This contract relies on already confirmed MVP decisions; it does not reopen them:

- One scalar allocation pool per WorkItem and per Allocation version.
- AllocationLine binds one exact ContributionInputValue belonging to its ContributionInput.
- The existing AgreementContributionRule owns the allocation settings; no AllocationRule entity.
- The value role is reused from ContributionInputValue.value_role.
- No stored allocation_ratio and no stored/carry-forward remainder.
- Exact unit/currency equality; no conversion.
- AllocationLine values and total are exact decimal values; SQLite uses canonical TEXT and Python Decimal, never SQLite REAL.
- Partial allocation is allowed only when full_allocation_required=FALSE. If TRUE, the line sum must equal total_value.
- Confirmed Allocation and its lines are immutable. A changed allocation is a new version; no automatic redistribution.
- WorkLogCorrection never edits or recalculates InputValue or Allocation. Its impact is explicitly audited; remediation is correction-linked supersede/withdraw.
- Allocation and AllocationLine do not become persistent PT-03 typed lock resources.

## 2. Three independent aggregate predicates

All aggregate calculations use exact decimal arithmetic and current/locking reads after serialization locks have been acquired.

Let A be one Allocation version, L(A) its lines, I(l) the exact ContributionInputValue referenced by line l, and S(i) the active ContributionSource rows that recognize InputValue i through active Contributions.

### P1 — allocation pool cap

`sum(l.allocated_value for l in L(A)) <= A.total_value`

Additionally:
- every line amount is strictly positive;
- all lines use the exact A.unit_or_currency;
- every InputValue has the exact AgreementContributionRule.allocation_value_role and allocation_unit_or_currency;
- if full_allocation_required=TRUE, equality is mandatory;
- if FALSE, remainder is derived as total_value minus the line sum and is not persisted or carried forward.

### P2 — recognition cap per AllocationLine

For each AllocationLine l:

`sum(active ContributionSource.allocated_value recognizing l) <= l.allocated_value`

Only sources whose parent Contribution is currently ACTIVE count. Non-active Contribution sources do not consume the active recognition cap. Contribution status changes must use the same Project anchor as source creation/replacement.

### P3 — recognition cap per source InputValue

For each exact ContributionInputValue i:

`sum(active ContributionSource.allocated_value recognizing i) <= i.value`

This is independent of P2. It prevents several AllocationLines or Contributions from collectively recognizing more than the registered source value. A source row that references an AllocationLine must reference the exact same InputValue as that line. Existing source-shape rules still apply to qualitative rows (no numeric value/AllocationLine fields).

P2 and P3 are checked in the same recognition transaction. Passing one does not imply passing the other.

## 3. Command-to-invariant matrix

| Command | Required checks | Serialization and locking |
|---|---|---|
| Create Allocation DRAFT | Rule enabled; WorkItem and AgreementVersion belong to Project; exact rule/version; positive total; valid dimension; version lineage | Lock Project anchor first. Read current WorkItem/rule/version. |
| Add/update/remove DRAFT line | Parent Allocation is DRAFT; exact InputValue belongs to Input; Input/Participant/Project/rule/type/role/unit agree; amount > 0; P1 | Project anchor first; then lock affected ContributionInput and ContributionInputValue rows in PT-03 type order and BINARY(16) ascending. |
| Confirm Allocation | Revalidate all DRAFT and line predicates; P1; full-allocation equality when required; no active WorkLogCorrection review lock affecting its Inputs; effective-version uniqueness | Project anchor first; lock all distinct Input rows, then all exact InputValue rows in ascending binary UUID order; current reads after locks. Confirm atomically. |
| Supersede/withdraw Allocation | Existing effective CONFIRMED version; valid same-Project/WorkItem successor lineage; no ordinary mutation during active correction review; correction-linked exception only when explicitly authorized by the recorded impact decision | Project anchor first; acquire relevant Input/InputValue locks in PT-03 order; current reads; old version status change and successor confirmation in one transaction. |
| Create/replace ContributionSource or activate Contribution | Source identity and same-Project/Participant/Type checks; exact InputValue and AllocationLine lineage; P2 and P3; all sources of Contribution internally consistent | Project anchor first; lock distinct ContributionInput and InputValue rows in PT-03 order; then lock Contribution and later typed resources in the existing order. Read active Contributions and source totals after locks. |
| Change Contribution ACTIVE status | Recompute active recognition membership; P2/P3 after status change; source set and status change atomic | Same Project anchor as source writes; exact InputValue locks before Contribution lock; current reads. |
| Open WorkLogCorrection review | Compute full transitive dependency closure; discover only lines in effective CONFIRMED Allocations; deduplicate by AllocationLine; append immutable discovery AuditEvents | Project anchor first; acquire existing PT-03 closure locks in canonical order. Do not add Allocation lock types. |
| Record allocation impact decision | Exactly one immutable decision per discovered line; same-decision retry idempotent; opposite decision rejected | Project anchor first, then existing correction/reviewer locks; AuditEvent append-only. |
| Correction-linked remediation | Require prior impact_detected for same Correction and discovered line; supersede/withdraw affected effective Allocation; no automatic InputValue rewrite or line redistribution | Project anchor first; same Input/InputValue typed locks; exception only for the dedicated remediation command. |
| Close WorkLogCorrection | One decision per discovered line; every impact_detected line remediated; six normal ReviewItem stages complete; atomic close, audit and lock release | Project anchor first; current reads; close and lock release in one transaction. |

## 4. PT-03 lock protocol — explicit PD-12 interpretation

The Project row is the mandatory serialization anchor for every Allocation, ContributionSource recognition and Contribution active-status command. It is acquired before any child/resource lock.

The persistent typed lock order remains unchanged:

Project → ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry.

Within each resource type, acquire distinct UUIDs in ascending canonical BINARY(16) byte order. A command needing multiple InputValues must first collect and deduplicate the complete set, then acquire all ContributionInput locks in sorted order, then all ContributionInputValue locks in sorted order. Never lock one InputValue and later return to acquire a lower-sorting InputValue of the same type.

Allocation/AllocationLine are not persistent typed lock resources. The Project anchor serializes their mutation and aggregate predicates. Locking the exact InputValue rows protects the source basis and follows the existing whitelist.

For recognition commands that also lock Contribution/Valuation/Ledger resources, follow the full existing type order; do not acquire Contribution before any required InputValue lock. Use current/locking reads after acquiring the anchor and relevant typed locks. A consistent snapshot created before anchor acquisition must not be used to decide aggregate caps.

Deadlock or lock timeout: roll back the entire command and perform only a bounded retry from the beginning, reacquiring Project anchor and every required lock, then recomputing every predicate. Never retry only the failed statement.

## 5. WorkLogCorrection exclusion and remediation

An active correction review locks the existing typed dependency closure. Ordinary Allocation create/edit/confirm/revise and recognition commands touching a held ContributionInput/InputValue are rejected after taking Project anchor and the existing typed locks.

The only exception is a dedicated correction-linked remediation command, and only after the assigned Reviewer has recorded impact_detected for the exact discovered AllocationLine under the same Correction. It may supersede or withdraw the affected effective Allocation. It must not rewrite the InputValue, edit a confirmed line, auto-carry values or bypass unrelated review locks.

The discovery set is immutable for the review. At close, verify each discovered line has exactly one decision; every impact_detected decision has completed remediation; no ordinary mutation has changed the effective allocation membership. A mismatch is an integrity failure and blocks close.

## 6. Exact-decimal handling

No aggregate may be computed by SQLite SUM over TEXT, by casting to REAL, or through binary floating point. Application command code must parse validated decimal strings into Python Decimal (or an equivalent exact decimal implementation), sum exactly, and compare without intermediate rounding. Currency-specific rounding is outside Allocation aggregation and may occur only at an explicitly approved business boundary.

Exact DECIMAL precision, scale, lexical canonical form and magnitude limits remain PT-02 decisions. This contract does not invent them.

## 7. Evidence required before closing B-03 / PT-03

1. A command implementation map showing each production write path uses the shared transaction boundary and Project anchor.
2. Negative tests for P1/P2/P3, exact role/unit/value binding, full/partial allocation and active Contribution membership.
3. Tests proving sorted multi-resource acquisition and no typed whitelist expansion.
4. Tests for active WorkLogCorrection exclusion and correction-only remediation.
5. MySQL 8.4 two-session tests for allocation-confirm/recognition races, two recognitions against one InputValue, Contribution activation/deactivation races, and correction-open/remediation/close races.
6. Deadlock/timeout whole-command rollback and bounded retry tests.

SQLite can verify deterministic predicates and exact-decimal reference calculations. It cannot close InnoDB locking, current-read, deadlock or race requirements.

**Current status:** contract consolidated; production command paths and MySQL concurrency evidence are not implemented. No DDL or migration is authorized by this document.
