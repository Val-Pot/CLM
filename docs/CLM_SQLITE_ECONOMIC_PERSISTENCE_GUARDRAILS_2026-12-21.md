# SQLite economic persistence guardrails — acceptance block

**Scope:** canonical SQLite contract economics persistence.  
**Branch:** `sqlite/economic-persistence-guardrails-v3`.  
**Parent:** `sqlite/canonical-contract-economics`.

## Why this block

The existing lifecycle E2E proves the successful four-installment repayment flow. This block adds negative persistence-boundary tests proving that invalid scope or identity cannot cross the canonical relational boundary.

## Added acceptance cases

1. **Currency isolation:** an EUR income event cannot be allocated to a TST obligation. The composite foreign key rejects the allocation and no allocation row or paid balance is created.
2. **Project isolation:** income recorded in another project cannot be allocated to this project's obligation. The repository rejects the operation before insertion.
3. **Party identity:** an Executor identity cannot submit a Founder settlement confirmation. The SQLite party-validation trigger rejects it and leaves no confirmation or paid balance.
4. **Append-only confirmation:** settlement confirmations cannot be updated or deleted after insertion.

## Existing coverage retained

The persistence suite already exercises four income events, four allocations of 250 TST, four bilateral settlements, eight confirmations, idempotent confirmation retry, pending-principal reservations, and final outstanding balance of zero.

## CI

The Python Command Layer workflow now runs the persistence suite directly, so these negative cases are part of the required CI signal rather than relying on an unrelated schema smoke test.

## Boundaries

- SQLite only; no engine or concurrency claims beyond SQLite.
- No candidate ACL mapping is approved or activated.
- No MCP publication allow-list is expanded.
- No production identity-provider validation is claimed.
- No changes to `main`.
