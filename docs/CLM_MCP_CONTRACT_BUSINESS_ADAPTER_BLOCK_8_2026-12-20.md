# CLM Contract E2E — Block 8: CI-only MCP business adapter

Date: 2026-12-20  
Branch: `mcp/contract-e2e`  
Status: complete; full Founder/Executor contract lifecycle and closure pass through the official MCP SDK over Streamable HTTP.

## Scope

A separate authenticated CI-only MCP server exposes fixed, operation-specific tools for the Founder/Executor contract lifecycle. The existing generic `ci_test.*` probe server remains separate. The production MCP catalog and production allow-list are unchanged.

The server maps each named tool to one fixed Core command identifier. No MCP tool accepts a client-selected command name or trusted actor, role, permission, grant, or delegation selector.

## Registered business tools

### Agreement setup
- `clm.agreement.create`
- `clm.agreement.add_party`
- `clm.agreement.create_draft_version`
- `clm.agreement.confirm_version`
- `clm.agreement.publish_version`

### Work and recognition
- `clm.contract.configure_repayment_policy`
- `clm.work_item.create`
- `clm.work_log.record`
- `clm.work.verify`
- `clm.work.accept`
- `clm.work.recognize`

### Compensation and repayment
- `clm.compensation.create_obligation`
- `clm.project_income.record`
- `clm.repayment.allocate_and_settle`
- `clm.settlement.confirm`

All inputs use strict Pydantic models with extra fields forbidden, bounded strings/lists, UUIDv7 identifiers and exact-decimal string formats. Output is an explicit bounded mutation DTO; arbitrary Core objects are not serialized to the MCP client.

The authenticated ActorContext is read from the request-scoped authentication boundary. Founder/Executor authority is derived inside Core from AgreementParty membership. The MCP layer does not accept a party role for confirmation, acceptance, work logging, allocation, settlement confirmation, or closure.

## Application composition

`tools/mcp_server/contract_business_application.py` composes the fixed business server with the existing provider-neutral authenticated HTTP runtime. It requires injected token verifier and identity resolver implementations and does not implement production OAuth.

## Tests

`tests/mcp/test_contract_business_server.py` verifies:
- exact business tool registry;
- absence of generic command-dispatch tools;
- strict rejection of unknown/identity-smuggling input before Core dispatch;
- no command name, actor ID or permission selector in tool schemas.

The workflow runs this test over the official MCP SDK Streamable HTTP transport.\n\n`tests/mcp/test_contract_lifecycle_mcp_e2e.py` runs the complete deterministic scenario through MCP tools: Agreement creation, party setup, contribution rule and repayment policy, bilateral version consent, publication, two WorkLogs, verification, acceptance, recognition, explicit WorkItem completion, a 1,000 TST obligation, four 250 TST settlements with bilateral confirmations, denied premature closure, successful closure, and independent readback queries.

## Boundaries and remaining work

The full contract lifecycle is now driven through the MCP business tools and read back through bounded MCP query tools. Core-level E2E remains separately covered by `tests/contract_lifecycle_application_e2e_test.py`.

Block 9 remains responsible for authorized bounded query DTOs, full MCP-driven Founder/Executor E2E, independent readback and financial reconciliation, and closure tests. Production allow-list remains empty; no MySQL schema, DDL or migrations are changed.

## Validation result

- SQLite CI Reference: PASS — https://github.com/Val-Pot/CLM/actions/runs/50649203610
- SQLite schema validation: PASS — https://github.com/Val-Pot/CLM/actions/runs/50649203559

The full existing SQLite CI reference suite, Core contract E2E, MCP transport/auth suites, and the new operation-specific contract MCP test suite passed on the same branch head.
