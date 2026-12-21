# CLM — Contract lifecycle on the unified Core dispatcher

**Date:** 2026-12-21  
**Branch:** `sqlite/contract-lifecycle-unified-core`  
**Scope:** CI/reference integration only; SQLite only.

## Purpose

Extend the unified-dispatcher work from PR #34 to the complete Founder/Executor contract lifecycle. The existing business scenario already covered Agreement consent/publication, two WorkItems, acceptance, recognition, a 1,000 TST obligation, four income-backed Settlements and final closure. This block changes the transport composition so that the MCP scenario no longer calls the component application's original endpoints directly.

## Runtime path

The test now composes the contract lifecycle CI application with `compose_unified_core_application`. The authenticated Streamable HTTP MCP server receives only the resulting unified CommandEndpoint and QueryEndpoint.

The end-to-end path is therefore:

`Founder/Executor identity -> authenticated MCP Streamable HTTP -> fixed contract tool -> unified Core dispatcher -> Command/Query handler -> shared Unit of Work/read-only session -> file-backed SQLite`.

The test asserts that the unified endpoints are distinct from the original component endpoints, while the unit-of-work factory is the exact same instance. It also asserts the expected fixed contract command and query inventory.

## Agreed deterministic scenario retained

- Two participants with separate authenticated identities and different permissions.
- Founder creates and publishes the Agreement, verifies and accepts work, recognizes contributions, records project income, allocates repayment, and confirms each Settlement.
- Executor confirms the exact AgreementVersion, records one WorkLog per WorkItem, and independently confirms every Settlement.
- Two distinct WorkItems; both must be accepted and completed.
- Principal: **1,000 TST**; interest: **0%**.
- Repayment: **50% of positive net operating income after eligible expenses**.
- Four income events, each **600 TST gross less 100 TST eligible expenses = 500 TST net**.
- Each event creates a **250 TST** Settlement.
- A Settlement reduces principal only after both Founder and Executor confirmations.
- Agreement closure is denied while principal remains outstanding and succeeds only after both WorkItems are complete and the full principal is paid.
- TST is a deterministic test unit, not a production currency.

## Additional assertions

After each bilateral confirmation, the MCP query path independently verifies the cumulative paid and outstanding amounts:

| Settlement | Paid | Outstanding |
|---|---:|---:|
| 1 | 250 TST | 750 TST |
| 2 | 500 TST | 500 TST |
| 3 | 750 TST | 250 TST |
| 4 | 1,000 TST | 0 TST |

The one-sided Founder confirmation remains insufficient to reduce the obligation. Existing persisted-record reconciliation still verifies four income events, four allocations, four PAID Settlements and eight confirmation records.

## Boundaries

- This is a CI-only reference runtime, not production MCP publication.
- Production allow-list remains deny-by-default.
- No MySQL work, DDL, migrations or engine tests.
- No change to `main`.
- PR #34 remains separate and is not merged by this block.
