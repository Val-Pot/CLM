# CLM Contract E2E — CI-only MCP business adapter

Date: 2026-12-20  
Branch: `mcp/contract-e2e`  
Status: complete; full Founder/Executor contract lifecycle, readback and closure pass through the official MCP SDK over Streamable HTTP.

## Scope

A separate authenticated CI-only MCP server exposes 22 fixed, operation-specific tools. The existing generic `ci_test.*` probe server remains separate. The production MCP catalog and production allow-list are unchanged.

Each tool maps to one fixed Core command or query identifier. No MCP tool accepts a client-selected command name or trusted actor, role, permission, grant or delegation selector. All mutation inputs use strict Pydantic models with extra fields forbidden, bounded strings/lists, UUIDv7 identifiers and exact-decimal string formats. Mutation and query results use explicit bounded DTOs.

The authenticated ActorContext is read from the request-scoped authentication boundary. Founder/Executor authority is derived inside Core from AgreementParty membership. The MCP layer does not accept a party role for confirmation, acceptance, work logging, allocation, settlement confirmation or closure.

## Registered mutation tools

### Agreement setup and lifecycle
- `clm.agreement.create`
- `clm.agreement.add_party`
- `clm.agreement.create_draft_version`
- `clm.agreement.add_contribution_rule`
- `clm.contract.configure_repayment_policy`
- `clm.agreement.confirm_version`
- `clm.agreement.publish_version`
- `clm.agreement.close`

### Work and recognition
- `clm.work_item.create`
- `clm.work_item.complete`
- `clm.work_log.record`
- `clm.work.verify`
- `clm.work.accept`
- `clm.work.recognize`

### Compensation and repayment
- `clm.compensation.create_obligation`
- `clm.project_income.record`
- `clm.repayment.allocate_and_settle`
- `clm.settlement.confirm`

## Registered read tools

- `clm.agreement.get_summary`
- `clm.work.list`
- `clm.compensation.get_summary`
- `clm.settlement.list`

The Core QueryEndpoint uses read-only sessions and AgreementParty-based project access. Query handlers return minimized DTOs; no write capability is available through the query path.

## Application composition

`tools/mcp_server/contract_business_application.py` composes the fixed business server with the provider-neutral authenticated HTTP runtime. It requires injected token verifier and identity resolver implementations and does not implement or select production OAuth.

## E2E acceptance

`tests/mcp/test_contract_lifecycle_mcp_e2e.py` drives the complete deterministic scenario through MCP tools:
1. Create Agreement, assign Founder and Executor parties.
2. Create AgreementVersion, contribution rule and repayment policy.
3. Obtain both parties' consent and publish the version.
4. Create WorkItem; Executor records two WorkLogs.
5. Founder verifies and accepts both ContributionInputs, recognizes the contribution and explicitly completes the WorkItem.
6. Create the 1,000 TST CompensationObligation.
7. Record four income events, each 600 TST income less 100 TST eligible expenses.
8. Allocate 50% of each 500 TST net event, creating four 250 TST Settlements.
9. Verify that one confirmation alone does not reduce principal; require separate Founder and Executor confirmations for each Settlement.
10. Verify four paid Settlements, 1,000 TST total paid and zero outstanding principal.
11. Verify premature closure is denied; close the Agreement only after all work and compensation dependencies are resolved.
12. Read Agreement, work, compensation and Settlement state back through bounded MCP query tools.

The Core-level version of the lifecycle is also covered by `tests/contract_lifecycle_application_e2e_test.py`.

## Boundaries

- The new MCP server and deterministic token/identity adapters are CI-only.
- Production MCP allow-list remains empty; existing 24 catalog operations remain blocked.
- SQLite contract extension tables are test fixtures, not canonical production schema.
- No production OAuth provider, production persistence adapter, MySQL DDL/migrations, bank integration or deployment-readiness claim is introduced.

## Validation

- SQLite CI Reference: PASS — https://github.com/Val-Pot/CLM/actions/runs/50651284394
- SQLite schema validation: PASS — https://github.com/Val-Pot/CLM/actions/runs/50651284423

Both workflows include the complete existing suite, Core contract E2E, MCP transport/auth suites, operation-specific registry tests and full MCP-driven Founder/Executor contract E2E.
