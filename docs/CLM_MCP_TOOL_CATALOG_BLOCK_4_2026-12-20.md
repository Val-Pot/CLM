# CLM MCP Tool Catalog — Block 4

**Status:** Catalog inventory and deny-by-default exposure gate implemented.
**Scope:** SQLite CI reference operation inventory. No production MCP tool is enabled.

## 1. Catalog contents

`docs/mcp_tool_catalog.v1.json` maps all 24 registered CI operations to stable
MCP tool names and their existing Core endpoint:

- 14 command operations → `CommandEndpoint`;
- 10 query operations → `QueryEndpoint`;
- 3 independent application surfaces: contribution lifecycle, agreement draft,
  and project decision.

Every entry records the operation name, application surface, exact Core permission,
subject/visibility scope, input contract class, output contract class, schema
translation status, exposure state and blockers.

The tool names are deterministic: `clm.<core-operation-name>`. They are catalog
identifiers only; they are not currently registered with the MCP SDK.

## 2. Exposure decision

The catalog is deliberately deny-by-default. Current state:

| Item | Count |
|---|---:|
| Catalogued operations | 24 |
| Commands | 14 |
| Queries | 10 |
| Approved public MCP tools | 0 |
| Blocked pending DTO/runtime gates | 24 |

This is intentional, not an implementation omission hidden behind a generic tool.
The existing CI operation inventory proves Core operation contracts; it does not
prove that their internal payloads and ReadModels are suitable public MCP DTOs.

The current CI bridge has generic command/query probes and two fixed test probes.
Those remain CI-only. The generic probes are explicitly prohibited as production
tools because they permit client-selected operation names and arbitrary JSON.

## 3. Security rules recorded in the catalog

- The authenticated request supplies the trusted, request-scoped ActorContext.
  No actor, user, role, grant, permission or delegation selector is accepted from
  tool arguments.
- Core CommandEndpoint and QueryEndpoint remain the only ACL enforcement points.
  MCP does not reimplement or precompute project permissions.
- Project ID is an explicit operation scope input. Core still verifies membership,
  project scope and operation permission.
- Query authorization must complete before the read-only repository is accessed.
- Command authorization, locking, transaction and audit remain in the command
  pipeline. MCP opens no transaction.
- Generic serialization of arbitrary command results or ReadModels is not an
  approved public output contract. Each tool requires a bounded allowlisted DTO.
- Only the established public error codes may cross the adapter boundary;
  unexpected application failures are collapsed to INTERNAL_ERROR.

## 4. Why all 24 remain blocked

The current Core code defines operation payload validation in handlers and
returns internal result dataclasses or ReadModels. There is no complete, reviewed
MCP-facing DTO layer for all 24 operations. Several query ReadModels include
nested histories, participant/user identifiers, evidence metadata, ledger data
or other fields whose public exposure and minimization must be explicitly decided.

In addition, the composed application factory in block 3 is a SQLite CI reference
composition. It is not a production application composition with a selected
persistence adapter and provider-backed identity resolver. The provider-neutral
authentication boundary still requires a real approved verifier and identity
mapping implementation.

For these reasons the catalog does not invent permissive schemas, expose raw
payload dictionaries, or publish tools whose output shape has not been reviewed.

## 5. Approval gate for an individual tool

An operation can be moved from blocked to approved only when all of the following
are complete:

1. Strict MCP input DTO with exact required/optional fields, bounds, enums,
   timestamp and UUID formats, and rejection of unknown fields.
2. Explicit bounded output DTO, including nested arrays and nullable fields.
3. Verified mapping to exactly one existing Core operation and correct endpoint.
4. Tests for valid input, malformed input, reserved identity fields, ACL denial,
   cross-project isolation, safe error mapping and output minimization.
5. Real MCP SDK invocation reaches the actual Core endpoint using request-scoped
   ActorContext; no direct repository or handler bypass.
6. The production application composition and identity/persistence adapters are
   available and approved for the target deployment.
7. Explicit allow-list update and catalog guard tests.

The order of work is per operation, not a blanket approval of all 24.

## 6. Verification

`tests/mcp/test_mcp_tool_catalog.py` checks:
- exact parity with the existing 14-command / 10-query inventory;
- unique deterministic tool names;
- exact endpoint, permission and scope mapping;
- deny-by-default state and empty production allow-list;
- no generic command/query tools or client-supplied identity fields.

The test is included in `.github/workflows/sqlite-schema-check.yml`.

## 7. Explicitly not completed

This block does not claim that the 24 tools are callable by a production MCP
client. No business MCP tool has been registered, no public DTO has been approved,
and no OAuth provider or production persistence adapter has been selected.
MySQL, DDL and migrations remain out of scope.
