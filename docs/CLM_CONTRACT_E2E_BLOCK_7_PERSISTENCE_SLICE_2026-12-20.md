# CLM Contract E2E — Block 7 continuation: CI persistence slice

Date: 2026-12-20  
Branch: `mcp/contract-e2e`  
Status: persistence reference implemented; application/MCP vertical integration remains open.

## Scope completed in this continuation

A separate SQLite CI-only schema extension and persistence adapter now exercise the repayment state lifecycle without modifying the canonical SQLite schema or the MySQL physical specification.

Files:
- `tests/fixtures/contract_economics_ci_extension.sql`
- `tools/command_layer/sqlite_contract_economics.py`
- `tests/contract_economics_persistence_test.py`

The extension uses explicitly CI-scoped `ci_*` tables for:
- immutable ProjectIncomeEvent facts;
- CompensationObligation principal and paid amount;
- immutable RepaymentAllocation reservations;
- Settlement records with PENDING/PAID states;
- append-only bilateral confirmation facts.

The adapter uses the existing persistence-neutral domain rules from `contract_economics.py` and writes through the caller's active Unit of Work. Amounts are parsed and aggregated as Decimal values; no Python float arithmetic is used.

## Persistence acceptance coverage

The new test suite covers:
1. Four independent income events, each with 600 TST income and 100 TST eligible expenses.
2. 500 TST positive net operating income per event.
3. 50% allocation producing 250 TST per event.
4. One settlement per allocation.
5. Founder confirmation alone does not reduce principal.
6. Executor confirmation completes the bilateral settlement and reduces principal.
7. Repeated confirmation after PAID is idempotent.
8. Four completed settlements reduce principal from 1,000 to zero.
9. Eight distinct confirmation records are persisted for four settlements.
10. Income and allocation immutability guards.
11. A pending allocation reserves principal; a fifth 250 TST allocation is rejected when the full 1,000 TST is already reserved.
12. Duplicate settlement against the same allocation is rejected.

The CI workflow now runs the persistence suite in addition to the existing domain invariant tests.

## Explicit boundary

This is not yet the full Founder/Executor agreement E2E and must not be described as such.

Not implemented by this continuation:
- no typed Core command/query handlers for these persistence methods;
- no integration into the shared Core application composition or MCP server;
- no AgreementParty-to-ActorContext role resolution in this adapter (the adapter's internal confirmation role is expected to be derived by a future Core handler, never accepted from transport);
- no persistence linkage from accepted WorkItem/Contribution records to the obligation;
- no agreement version consent/publication lifecycle;
- no end-to-end ACL and cross-project isolation test for these new operations;
- no production persistence, MySQL DDL/migrations, bank integration or production MCP allowlist changes.

The extension is intentionally isolated from `db/sqlite/schema.sql`. It is a CI fixture, not a new canonical schema. Production allowlists remain closed.

## Next implementation boundary

The next large block must move these persistence operations behind typed Core commands and queries, derive Founder/Executor party role from trusted ActorContext plus AgreementParty membership, enforce authorization and project locking, append standard audit events, and compose them with the existing Agreement and Contribution application surfaces. Only after that should the MCP tools be registered in a CI-only MCP server and tested via Streamable HTTP as one contract lifecycle.
