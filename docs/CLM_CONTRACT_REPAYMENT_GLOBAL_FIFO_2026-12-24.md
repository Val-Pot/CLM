# Contract repayment: Agreement-wide principal and global FIFO

**Date:** 2026-12-24  
**Implementation boundary:** canonical SQLite reference only.  
**Base:** `main` at `d620b369f6c72edf78db76271f287cec5bc93f2a`.

## Confirmed rules

1. `principal` is the total amount for the Agreement.
2. A published amendment sets a new total ceiling; it does not add a new independent allowance.
3. Obligations created under predecessor AgreementVersions remain intact and remain repayable.
4. All obligations across every version of one Agreement count against the latest published Agreement principal.
5. A new obligation is accepted only when the total already committed principal plus the new obligation does not exceed the latest published total.
6. Repayment is strict FIFO across all Agreements in the same Project and currency. The oldest obligation must be covered by paid settlements and active pending reservations before any newer obligation receives an allocation.
7. FIFO order is the obligation creation timestamp, then obligation ID as a deterministic tie-breaker.
8. The project-level repayment rate and immutable per-income-event policy snapshot remain unchanged. Pending allocations continue to consume the income-event ceiling.

## Implementation

- Added `compensation_obligations.created_at` and the project/currency FIFO index. The creation timestamp is protected by a SQLite immutability trigger so later updates cannot reorder repayment priority.
- Changed the SQLite persistence adapter to resolve the latest published Agreement principal and sum obligations across all AgreementVersions of that Agreement.
- Added a SQLite insert trigger enforcing the same aggregate Agreement principal ceiling independently of the application adapter.
- Changed repayment allocation ordering from Agreement ID/version order to global obligation creation order.
- Added persistence tests for amendment total replacement, retained predecessor obligations, cross-Agreement FIFO and rejection of allocation to a newer obligation while an older one remains uncovered.

## Pending reservation cancellation

A reservation represented by a pending Settlement can be cancelled by the Founder party of the owning Agreement. The operation is available as `settlement.cancel` and uses the existing settlement permission, with an additional Founder-party check in the application service.

Cancellation is terminal and auditable: `settlement_cancellations` stores the actor, timestamp and mandatory reason. SQLite independently checks that the actor is the matching Founder, that the Settlement is still pending, and that the cancellation record exists before the status can become `CANCELLED`. A paid Settlement cannot be cancelled, and terminal Settlement states cannot be changed.

A cancelled reservation is excluded from reserved-principal calculations, so the amount becomes available again for subsequent allocations. It is also excluded from unresolved-settlement and unresolved-allocation counts used by Agreement closure.

## Validation boundary

SQLite only. No MySQL DDL, migrations, MySQL 8.4 workflows, production MCP publication or merge to `main` are included.
