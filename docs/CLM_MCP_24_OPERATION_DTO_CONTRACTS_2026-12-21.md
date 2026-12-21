# CLM — CI candidate DTO contracts for 24 catalogued MCP operations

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

## 4. Known adapter work still required

Defining a DTO does not mean the current Core result can be serialized into it without transformation. Before any operation can be approved, its adapter must:
1. map the exact fixed operation to the correct CommandEndpoint or QueryEndpoint;
2. convert UUID bytes to canonical UUIDv7 strings and reject malformed internal results;
3. validate the result against the operation's output model;
4. enforce field-level visibility and own/Project scoping before serialization;
5. map Core errors to the stable public error vocabulary without leaking SQL, storage or identity-provider diagnostics;
6. prove denial-before-handler, cross-Project isolation, inactive membership, candidate ACL denial and bounded output behavior;
7. prove the command still uses the shared authorization, lock, transaction and audit pipeline, and the query uses the read-only path.

Specific unresolved points:
- `evidence.upload.register` needs a server-side staged-upload capability resolver; the raw receipt is not a public input.
- `project.decision.list` currently has binary UUID values in its CI ReadModel; an explicit byte-to-UUID adapter is required.
- The contribution lifecycle output DTOs intentionally minimize existing ReadModel fields; tests must prove no required ACL-visible field was accidentally removed and no unapproved field was added.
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
