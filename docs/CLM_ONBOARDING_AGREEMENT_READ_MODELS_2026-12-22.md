# CLM SQLite Project Onboarding and Agreement Read Models

## Scope

This block adds read-only QueryEndpoint contracts for the Project-scoped onboarding and Agreement lifecycle. It does not add command capabilities, publish MCP tools, alter ACL grants, or change the production MCP allow-list.

## Query contracts

| Query | Purpose | Supported filters |
|---|---|---|
| `project.onboarding.candidates.list` | Candidate register, linked identity status and timestamps | `status`, `limit`, `offset` |
| `project.onboarding.cases.list` | Onboarding cases with candidate label and current Agreement/version pointers | `status`, `candidate_id`, `limit`, `offset` |
| `project.onboarding.cases.get` | One case and its immutable ordered lifecycle events | `onboarding_case_id` |
| `project.agreements.list` | Agreement register and latest version pointer | `status`, `limit`, `offset` |
| `project.agreements.get` | Agreement parties, version history, exact-version confirmations and execution handoffs | `agreement_id` |

Existing invitation and participant queries remain unchanged.

## Security and consistency

- All reads execute through the existing read-only session factory and QueryEndpoint.
- Project access is resolved through the existing approved `project.view` ACL path before a handler runs.
- Every entity lookup is constrained by `project_id`; Agreement and case identifiers are not treated as globally sufficient authorization.
- List queries use bounded pagination (1–100 rows) and deterministic ordering.
- Case history is read from immutable `onboarding_case_events`.
- Confirmations are grouped under the exact immutable AgreementVersion; no confirmation is inferred from Agreement status.
- Candidate and Agreement identifiers are validated as UUIDv7 input.
- No invitation tokens, token hashes, external identity issuer/subject values, or write operations are returned.

## Deliberate boundaries

- These are application QueryEndpoint contracts, not published production MCP tools.
- No OAuth issuer/provider decision is made here.
- No production ACL grants or allow-list entries are added.
- SQLite is the only test target in this block. No MySQL DDL, migration, or engine test is introduced.

## E2E settlement coverage

The existing positive economic lifecycle test is `test_full_founder_executor_contract_and_four_repayments` in `tests/contract_lifecycle_application_e2e_test.py`. This block reuses that coverage and adds read-model tests rather than duplicating the four-repayment scenario.
