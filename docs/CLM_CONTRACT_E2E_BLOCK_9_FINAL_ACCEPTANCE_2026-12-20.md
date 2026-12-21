# CLM Contract E2E — Block 9 Final Acceptance

Date: 2026-12-21  
Current verification branch: `sqlite/command-layer-runtime-port-composition`  
Current stacked PR: https://github.com/Val-Pot/CLM/pull/24  
Historical implementation PR #3: merged.  
Status: PASS in the current SQLite CI reference branch.

## 1. Accepted deterministic agreement

The test fixture creates a contract between two Project participants:
- Founder — creates and publishes the Agreement, verifies and accepts work, recognizes contributions, records project income, allocates repayment and confirms Settlements.
- Executor — confirms the exact AgreementVersion, records WorkLogs and independently confirms each Settlement.

Contract economics:
- Two accepted and recognized work products.
- Compensation principal: 1,000 TST.
- Repayment rate: 50% of positive net operating income after eligible expenses.
- No interest.
- Four income events, each 600 TST income less 100 TST eligible expenses.
- Net operating income: 500 TST per event.
- Repayment allocation: 250 TST per event.
- Four Settlements, each requiring separate Founder and Executor confirmation.
- No calendar due dates or automatic time-based default.

TST is a deterministic test unit, not a production currency or bank settlement.

## 2. End-to-end flow

The complete scenario is driven through the official MCP Python SDK over Streamable HTTP. Business lifecycle operations are not performed through direct SQL in the scenario.

1. Founder creates the Agreement and assigns Founder/Executor parties.
2. Founder creates an AgreementVersion, a typed AgreementContributionRule and immutable version-bound repayment policy.
3. Founder and Executor confirm the same AgreementVersion; Founder publishes it.
4. Founder creates two distinct WorkItems, one for each agreed deliverable.
5. Executor records one WorkLog against each WorkItem and the Executor's existing ContributionInputs.
6. Founder verifies and accepts each ContributionInput, then recognizes both sources.
7. Founder explicitly completes both WorkItems. Completion is not inferred from an individual Acceptance; all logged work must be accepted.
8. Founder creates a 1,000 TST CompensationObligation from the recognized work.
9. Four income events are recorded. Each produces a 250 TST allocation and a pending Settlement.
10. Founder confirms each Settlement. Readback verifies that principal has not decreased after the first party's confirmation.
11. Executor confirms each Settlement. Only then does the Settlement become PAID and reduce outstanding principal.
12. Bounded MCP read tools verify Agreement, WorkItem, obligation and Settlement state.
13. Premature Agreement closure is rejected while principal remains outstanding.
14. After all four Settlements are paid and the WorkItem is complete, Founder closes the Agreement.
15. Final readback reports Agreement status CLOSED, 1,000 TST paid and zero outstanding principal.

## 3. Final state assertions

| Measure | Expected | Verified |
|---|---:|---:|
| Accepted work products | 2 | 2 |
| Completed WorkItems | 2 | 2 |
| Compensation principal | 1,000 TST | 1,000 TST |
| Positive net income per event | 500 TST | 500 TST |
| Repayment per Settlement | 250 TST | 250 TST |
| Paid Settlements | 4 | 4 |
| Bilateral confirmation records | 8 | 8 |
| Total paid | 1,000 TST | 1,000 TST |
| Outstanding principal | 0 TST | 0 TST |
| Final Agreement status | CLOSED | CLOSED |

Total net operating income in the deterministic scenario is 2,000 TST. The agreed 50% allocation is 1,000 TST; the remaining 1,000 TST is not allocated to the Executor. This is scenario arithmetic, not a claim of a bank-account balance.

## 4. Core and MCP coverage

### Core application
`tests/contract_lifecycle_application_e2e_test.py` verifies:
- Agreement consent and publication;
- version-bound repayment and contribution rules;
- WorkItem/WorkLog, Verification, Acceptance and Recognition;
- obligation, income, allocation and bilateral Settlement persistence;
- one-sided confirmation does not apply repayment;
- authorized read models and outsider denial;
- explicit WorkItem completion;
- closure guard and final audit events.

### MCP adapter
`tests/mcp/test_contract_business_server.py` verifies:
- fixed operation-specific tool registry;
- strict input DTOs and rejection of unknown/identity-smuggling fields;
- no client-supplied command name, actor ID or permission selector;
- bounded output DTOs.

`tests/mcp/test_contract_lifecycle_mcp_e2e.py` executes the complete scenario through MCP mutation tools and independently reads it through MCP query tools.

## 5. CI evidence

Both workflows passed on the branch head used for final acceptance:

- SQLite CI Reference: PASS — https://github.com/Val-Pot/CLM/actions/runs/50651284394
- SQLite schema validation: PASS — https://github.com/Val-Pot/CLM/actions/runs/50651284423

The workflow includes the existing SQLite CI/reference suite, the Core contract lifecycle E2E, MCP protocol and authentication tests, strict business-tool tests and the complete MCP-driven contract E2E.

## 6. Explicit production boundary

This acceptance is for the CI/reference implementation only:
- Contract economics tables are in a CI-only SQLite extension fixture. Canonical `db/sqlite/schema.sql` and MySQL physical design were not changed.
- The CI MCP server uses deterministic token-verifier and identity-resolver test doubles.
- Production OAuth/JWT verification and persistent external identity mapping are not implemented.
- Production MCP allow-list remains empty; the existing 24 catalog operations remain blocked.
- No production MySQL persistence adapter, DDL/migrations, bank integration, deployment hardening, revocation, rate limiting or operational security review is claimed.

PR #3 remains open and unmerged. This report records a passing end-to-end CI/reference contract scenario, not production launch approval.


## 7. Current SQLite-branch regression evidence — 2026-12-21

The current SQLite branch keeps the agreed two-WorkItem scenario explicit: two distinct WorkItems are created, one Executor WorkLog is recorded for each, both work items are completed independently, and the obligation is derived from the two accepted/recognized ContributionInputs.

The current MCP E2E asserts two returned WorkItems, a work-log count of one for each, and COMPLETED status for both. The Core E2E separately reconciles two accepted work products, two WorkLogs, four paid Settlements, eight bilateral confirmation records, 1,000 TST paid against 1,000 TST principal, and the resulting audit count.

This regression evidence belongs to the SQLite CI/reference stack. It does not authorize production MCP exposure, change the canonical SQLite schema, or imply any MySQL work.
