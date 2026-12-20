# CLM contribution lifecycle application composition

Date: 2026-12-20  
Scope: SQLite CI reference only.

## Composed application

`tools/command_layer/clm_contribution_lifecycle_application.py` now builds one
frozen application surface from the existing ContributionInput slice and the
implemented contribution lifecycle handlers.

Registered command names:

- `contribution_input.create_own`
- `contribution_input.verify`
- `acceptance.decide`
- `contribution.recognize` (recognition and withdrawal operation)
- `valuation.create` (valuation creation and withdrawal operation)
- `evidence.upload.register` (trusted sealed UploadReceipt registration)
- `evidence.attach_own`
- `measurement.evidence.attach`
- `ledger.adjust`

Registered queries:

- `contribution_input.list_own`
- `contribution_input.list_project`
- `review.list_project` — Verification and Acceptance history
- `measurement.list_project`
- `contribution.list_project` — Contribution sources and valuation history
- `ledger.list_own`
- `ledger.list_project`
- `ledger.balance_own`
- `ledger.balance_project` — exact balance aggregation using server-owned EntryType direction

Each command has a fixed permission code and a server-owned lock-plan
resolver. The shared dispatcher applies the same project anchor, authorization,
lock acquisition, Unit of Work, audit and commit pipeline. Review and Evidence
parent visibility callbacks are explicit dependencies. Ledger posting uses a
required immutable server-owned `LedgerPostingService` configuration.

The audit writer dispatches by trusted handler result type and writes the
existing domain audit event inside the same Unit of Work. An unknown result
type fails closed; no command is silently accepted without its audit writer.

## Important boundary

The ACL permission codes are the existing manifest codes. This composition
does not infer role grants or activate candidate ACL manifest entries.
The injected command authorization resolver must resolve current approved
server-side grants and membership facts. Query access remains separately
resolved for own/project visibility.

The contribution lifecycle application does not absorb ProjectDecision commands.
ProjectDecision has its own reusable SQLite CI application builder in
`tools/command_layer/project_decision_application.py`, with independent create
and list contracts. It is registered as a separate surface in
`docs/mcp_operation_inventory.json`; it is not a production handler or MCP tool.
The overall CI inventory still does not claim complete coverage of the MVP
catalogue. Agreement/Party lifecycle,
WorkItem/WorkLog, profile lifecycle, Delegation lifecycle, review-stage reads,
Ledger/Balance reads, and audit read/export remain outside this composition.

## Tests

`tests/lifecycle_queries_contract_test.py` executes the review, measurement,
contribution/source/valuation and own/project ledger read models against SQLite.
The ledger-entry queries return immutable entry history. The balance queries
aggregate by participant, BalanceType, value kind and unit/currency using the
server-owned EntryType direction from the same immutable posting configuration.
They use Decimal arithmetic, include reversal entries, and fail closed if an
EntryType is missing or its direction is invalid.

`tests/clm_contribution_lifecycle_application_contract_test.py` verifies
that all nine implemented commands and both existing queries are registered
in frozen registries, and that unimplemented Agreement, WorkItem and
Delegation commands remain unavailable.

Existing domain contract tests continue to own the detailed successful and
negative behavior of each handler, including self-review denial, parent
visibility, immutable supersession, exact decimal allocation, ledger reversal,
and atomic audit rollback.

## Non-goals

SQLite remains a CI reference only. This change does not create MySQL DDL,
migrations, production adapters, public API routes, production MCP tools,
role grants, or a PR.
