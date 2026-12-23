# CLM — CI candidate DTO contracts for the fixed MCP operation catalogue

**Date:** 2026-12-21  
**Branch:** `sqlite/mcp-24-business-tool-contracts`  
**Status:** CI-only candidate contracts; not a public API approval and not a production MCP allow-list.

## 1. Scope

The catalogue contains 24 fixed operations: 14 commands and 10 queries. This tranche adds a strict Pydantic DTO contract pair to the catalogue for every operation.

- 23 operations have an externally describable project-scoped input DTO.
- `evidence.upload.register` deliberately has no client input DTO. Its current handler accepts a server-created `UploadReceipt` capability object. An MCP client must not be allowed to fabricate this receipt as JSON. A future adapter must resolve a trusted staged-upload capability on the server side before invoking the command.
- All 24 operations have bounded candidate output DTOs.
- Every input and output model rejects unknown fields (`extra=forbid`).
- Every envelope carries an explicit `project_id`; command payloads and query filters are separate and operation-specific.
- Query filters are currently empty objects because the corresponding CI Query handlers reject arbitrary filters.

## 2. Operation families

### Contribution lifecycle — 18 operations

Commands:
- `contribution_input.create_own`
- `contribution_input.verify`
- `acceptance.decide`
- `contribution.recognize`
- `valuation.create`
- `evidence.attach_own`
- `evidence.upload.register` (server-created upload capability only)
- `measurement.evidence.attach`
- `ledger.adjust`

Queries:
- `contribution_input.list_own`
- `contribution_input.list_project`
- `review.list_project`
- `measurement.list_project`
- `contribution.list_project`
- `ledger.list_own`
- `ledger.list_project`
- `ledger.balance_own`
- `ledger.balance_project`

### Agreement draft — 4 commands

- `agreement.create`
- `agreement.party.add`
- `agreement.party.remove`
- `agreement.version.create_draft`

### ProjectDecision — 2 operations

- `project.decision.create`
- `project.decision.list`

## 3. DTO safety rules

- UUID identifiers are accepted as UUIDv7 strings at the external boundary; internal byte identifiers require explicit adapter conversion.
- Decimal values are strings, never binary floating-point values.
- Query results omit raw internal authorization facts, actor identity fields, repository/session objects and private audit metadata.
- Review query candidate DTOs omit free-form reviewer comments and raw `parameters_json`; those fields require a separate field-visibility decision.
- ProjectDecision candidate DTOs omit `recorded_by_user_id`; participant acknowledgement snapshots remain explicitly represented.
- Evidence metadata DTOs omit storage provider and storage key.
- Ledger candidate DTOs expose only Project/own-scope ledger fields and bounded source/reason text.
- No DTO accepts actor, role, permission, grant or delegation selectors.

## 4. CI-only adapter now implemented; production work still required

A fixed CI-only MCP adapter now registers the 23 externally describable tools against the three existing CI application surfaces. It uses only fixed operation names, selects the endpoint from the server-owned catalogue, validates the Pydantic input model, converts UUIDv7 fields to Core byte identifiers, dispatches through the existing CommandEndpoint/QueryEndpoint, minimizes the ReadModel through the output field allow-list, and validates the result DTO.

The adapter deliberately does not register `evidence.upload.register`; the trusted UploadReceipt cannot be supplied by a client. The official SDK test now dispatches all 23 registered operations through their fixed endpoint surfaces and validates each candidate output DTO using deterministic endpoint fixtures. It also verifies trusted actor propagation, byte/UUID conversion, output minimization, and rejection of nested/top-level actor overrides and arbitrary query filters.

This is still a CI-only reference. Before any operation can be approved for production, its adapter must:
1. map the exact fixed operation to the correct CommandEndpoint or QueryEndpoint;
2. convert UUID bytes to canonical UUIDv7 strings and reject malformed internal results;
3. validate the result against the operation's output model;
4. enforce field-level visibility and own/Project scoping before serialization;
5. map Core errors to the stable public error vocabulary without leaking SQL, storage or identity-provider diagnostics;
6. prove denial-before-handler, cross-Project isolation, inactive membership, candidate ACL denial and bounded output behavior;
7. prove the command still uses the shared authorization, lock, transaction and audit pipeline, and the query uses the read-only path.

Specific unresolved points:
- `evidence.upload.register` needs a server-side staged-upload capability resolver; the raw receipt is not a public input.
- `project.decision.list` binary UUID values are now converted by the CI adapter; production serializer parity still needs provider/runtime acceptance.
- All 23 adapter routes and output mappings are exercised with deterministic fake endpoints. This is not yet a real SQLite Core MCP E2E for all 23 operations. Each operation still needs combined MCP-to-real-Core success and denial-before-handler, cross-Project, inactive membership, candidate ACL and output-field visibility tests. Existing per-operation Core contract tests remain separate evidence for the business handlers.
- Provider-backed token verification and external identity mapping remain injected adapters; the deterministic test verifier is not a production identity provider.

## 5. Exposure decision

The catalogue remains unchanged in its security decision:

- `default_exposure = deny`
- `production_mcp_allowlist = []`
- `approved = 0`
- `blocked = 24`

The DTO registry is CI candidate metadata only. No new MCP server tools are registered, no production registry is changed, no permission grants are activated, and no production transport is exposed.

## 6. Validation

`tests/mcp/test_mcp_operation_dto_contracts.py` checks exact catalogue coverage, endpoint split, strict project-scoped input envelopes, closed output schemas, bounded arrays, identity-field exclusion, upload receipt non-exposure, required nullable payload keys, query filter rejection and selected domain constraints.

The Python Command Layer CI harness now compiles the MCP server modules and executes both the DTO contract tests and the deny-by-default catalogue tests.

SQLite remains the only persistence/test target in this tranche. No MySQL DDL, migration, adapter, test or engine claim is part of this work.


## 7. CI-only fixed adapter tranche — 2026-12-21

Implementation:
- `tools/mcp_server/catalog_business_server.py` composes the three named CI application surfaces and registers exactly 23 tools from the fixed catalogue.
- Closed argument enforcement is pinned to the installed MCP SDK tool-manager/argument-model behavior and covered by an SDK-level regression test; an SDK upgrade must rerun this contract.
- The tool names are server-owned `clm.<operation>` constants; no generic command/query tool or client-selectable operation name exists.
- `evidence.upload.register` is not registered.
- All commands dispatch only through their surface's shared CommandEndpoint. All queries dispatch only through their surface's QueryEndpoint.
- The MCP SDK's generated argument model defaults to ignoring unknown top-level fields. The CI adapter explicitly changes each generated model to `extra=forbid`, rebuilds it and republishes a closed top-level schema; tests cover both nested and top-level actor spoof attempts.
- ActorContext is read from the authenticated request scope; request payloads cannot set actor identity, roles, permissions, grants or delegation.
- UUIDv7 input identifiers are converted to Core bytes. Query result identifiers are normalized to canonical UUIDv7 strings.
- Output mapping applies operation-specific allow-lists before strict DTO validation. Internal actor IDs, review comments, raw parameters JSON and storage keys are not returned.

Tests:
- `tests/mcp/test_mcp_catalog_business_server.py` uses the official MCP SDK over Streamable HTTP.
- It verifies exact 23-tool discovery, upload-tool exclusion, dispatch of all 23 operations to the fixed CommandEndpoint/QueryEndpoint surface, candidate output DTO validation for every route, trusted actor propagation, UUID conversion, minimized ProjectDecision output, and rejection of nested/top-level actor overrides and arbitrary query filters.
- `docs/mcp_operation_inventory.json` records the distinction between adapter-level fixture coverage and real SQLite Core integration; it does not claim production exposure or exhaustive MCP-to-Core security coverage.

The adapter is not a production runtime. The catalogue remains `approved=0`, `blocked=24`, with an empty production allow-list.


## 7. Labor Compensation Lifecycle DTO and MCP integration

The catalogue now includes 17 additional CI-only operation contracts for the complete Labor Compensation Lifecycle: 16 commands and one summary query. Each command has a strict, operation-specific input DTO and a bounded mutation result DTO. The summary query has explicit optional participant/currency filters and a bounded summary result.

- UUIDv7 identifiers are converted to binary Core identifiers by the same fixed catalog adapter.
- Monetary and coefficient values are decimal strings; binary floating-point inputs are not accepted.
- Effective timestamps use canonical UTC with six fractional digits and are calendar-validated.
- Refund allocations are bounded nested DTOs and cannot select arbitrary fields.
- The three own-participant commands remain subject to Core own-subject-only guards; the summary query enforces own-participant visibility unless the actor is a Project Founder.
- The official MCP SDK E2E traverses authenticated identity mapping, the fixed catalog, Command/Query endpoints and SQLite repositories for the complete labor compensation cycle.

The 17 operations remain blocked from production exposure. The economic ACL extension is still candidate-only, and the production MCP allow-list remains empty.
