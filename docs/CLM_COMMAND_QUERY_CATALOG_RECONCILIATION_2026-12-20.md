# CLM Command / Query Catalogue Reconciliation — 2026-12-20

**Branch:** `physical/mysql-design`  
**Status:** PARTIAL RECONCILIATION — CI reference only  
**Inventory:** `config/command_query_implementation_inventory.v1.json`

## 1. Result

The repository contains multiple executable CI domain handlers and policies, but the audit did **not** find a single application composition module that registers the full MVP Command/Query catalogue with its handlers, access resolvers, lock plans and audit writers.

Therefore the Command/Query layer is not yet a complete application surface. Passing unit/contract tests for individual modules does not prove that every catalogue operation is reachable through a consistent endpoint registry.

The machine-readable inventory records the evidence path and symbol for implemented components, and explicitly marks unresolved catalogue areas. It is intentionally conservative: a policy class or domain service is not counted as a complete public command/query endpoint.

## 2. Confirmed CI reference implementations

The following implementations were found in the current branch:

| Area | Evidence | Audit interpretation |
|---|---|---|
| ContributionInput create-own / create-for-other | `contribution_input.py` | Named domain handlers exist; own and delegated paths remain distinct. |
| ContributionInput own/project reads | `contribution_input_query.py` | Read handlers exist with separate visibility paths. |
| Verification / Acceptance | `contribution_review.py` | Separate versioned handlers; acceptance is not verification. |
| Recognition / withdrawal / valuation | `contribution_recognition.py` | Domain handlers and audit writers exist. |
| Evidence attach / registration / upload | `evidence.py`, `evidence_registration.py`, `evidence_upload.py` | CI attachment, trusted receipt registration and upload service boundaries exist. |
| Measurement Evidence | `measurement_evidence.py` | Attachment and protected content-access support exist. |
| Ledger posting / correction | `ledger_posting.py` | Posting service and correction protocol exist; not raw client LedgerEntry CRUD. |
| Delegation | `delegation_policy.py` | Policy and use validation exist; this is not a complete lifecycle endpoint set. |
| Role permission resolution | `role_permissions.py` | Resolver exists; this does not establish production seed grants. |
| ProjectDecision | `project_decision_*_test.py` | CI reference contracts and mutation tests exist. |

These are SQLite/Python CI references. They are not claims of production persistence, MySQL concurrency safety, or production transport readiness.

## 3. Confirmed gaps

The current inventory marks these areas as not established by a complete named endpoint implementation:

- Workspace and Project lifecycle operations;
- Workspace membership and Project participant/role management;
- Project process-profile read, publish and explicit reassignment;
- Agreement, AgreementParty and AgreementContributionRule lifecycle;
- WorkItem and WorkLog command/query operations;
- Delegation create/revoke/view/list endpoint lifecycle;
- stage read queries for Measurement, Verification, Acceptance, Contribution and Valuation;
- Ledger and derived Balance read queries;
- Audit read/export operations.

Some operations may have schema, domain documentation, policy fragments or tests. That is not equivalent to a complete endpoint contract.

## 4. MCP boundary finding

`create_ci_mcp_server()` returns an intentionally empty MCP server. The explicit CI endpoint test server registers generic `ci_test.*` probes. The generic probes are test fixtures and are not a production tool allow-list.

No production MCP tools were added or authorized by this reconciliation.

## 5. Automated inventory contract

Added `tests/command_query_inventory_contract_test.py`. It verifies:

1. the inventory is valid JSON with unique operation IDs;
2. every evidence source path exists;
3. every entry marked `implemented_ci_reference` names a symbol present in its source file;
4. policy-only and read-policy gaps remain explicitly represented;
5. the inventory cannot silently present itself as production API/MCP readiness.

The test is a consistency check for the inventory, not a substitute for endpoint integration tests or a full catalogue conformance suite.

## 6. Next implementation sequence

1. Define the application composition/bootstrap boundary for the CI reference: explicit registries, dependency wiring and one source of truth for command/query names.
2. Register only operations whose permission, scope, handler, lock plan, UOW and audit contracts are already complete.
3. Add endpoint-level integration tests for each registered operation, including deny-by-default unknown names and independent query authorization.
4. Resolve remaining ACL/read-policy gaps before implementing their endpoints.
5. Only after CI application surface is coherent, proceed to production adapter and MCP exposure decisions under the separately approved transport contract.

## 7. Scope safeguards

This change does not modify MySQL DDL/migrations/seeds, production runtime, production MCP allow-list, role grants or canonical database design. It does not claim that SQLite proves InnoDB race safety.
