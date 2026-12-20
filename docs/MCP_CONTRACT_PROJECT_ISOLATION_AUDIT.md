# MCP Contract & Project Isolation Audit

Status: CI contract hardening passed; operation inventory added; exhaustive per-operation isolation matrix remains open.

## Scope

This audit covers the in-process MCP delivery contract fixture in `tools/command_layer/adapters.py` and the explicitly composed SQLite CI application surfaces. It does not claim that a production MCP protocol server, HTTP transport, OAuth/Bearer validation, network limits, or deployment controls have been implemented.

## Trust boundary

`MCPAdapterFixture` accepts only a transport envelope and an out-of-band credential. The credential resolver must return a `ResolvedPrincipal` containing a trusted `ActorContext` and service identity. Actor identity, role, permission, scope, and authorization facts are not accepted as transport authority.

Commands are passed to `CommandEndpoint`; queries are passed to `QueryEndpoint`. The named registries own operation definitions and command permission codes. Query access is evaluated from server-resolved facts before a read-only repository is opened.

## Machine-readable operation inventory

The authoritative inventory for the current SQLite CI composition is `docs/mcp_operation_inventory.json`.

| CI application surface | Commands | Queries |
|---|---:|---:|
| Contribution lifecycle | 9 | 9 |
| Agreement draft | 4 | 0 |
| ProjectDecision | 1 | 1 |
| **Total** | **14** | **10** |

The production MCP allow-list is empty. These 24 CI operations are not production MCP tools and must not be exposed as such by implication. Agreement draft is a separate CI composition builder; it is not implicitly part of the contribution lifecycle application.

## Contract matrix

| Surface | Required contract | Negative coverage |
|---|---|---|
| Command envelope | Exactly `command_name`, `project_id`, `payload` | Missing, extra, non-object envelope/payload |
| Query envelope | Exactly `query_name`, `project_id`, `filters` | Missing, extra, non-object envelope/filters |
| Project identifier | UUIDv7 string | Malformed and non-v7 identifiers |
| Principal | Trusted resolver returns `ResolvedPrincipal` | Invalid credentials and invalid resolver result |
| Actor identity | Derived only from resolved principal | Actor fields in envelope/payload/filter cannot replace identity |
| Command dispatch | Registered command through `CommandEndpoint` | Unknown command rejected |
| Query dispatch | Registered query through `QueryEndpoint` | Unknown query rejected |
| Authorization | Server-owned permission and project facts | Access denial preserved at adapter boundary |
| Response | Stable `ok/data` or `ok/error` shape | Internal details sanitized |
| Persistence capability | No adapter-exposed DB/repository handles | Boundary introspection test |

## Added regression cases

- MCP command envelopes reject non-mappings, missing fields, extra fields, and non-mapping payloads.
- MCP query envelopes reject non-mappings, missing fields, extra identity fields, and non-mapping filters.
- Non-UUIDv7 Project identifiers are rejected before endpoint dispatch.
- Query filter identity values do not override the resolved actor.
- A principal resolver returning an untrusted object fails closed.

## Project isolation

The command/query pipeline requires Project-scoped requests and evaluates membership and permissions from server-resolved authorization facts. Domain handlers also apply Project predicates and same-Project relationship checks at relevant aggregate boundaries.

The inventory records the currently composed operations and their declared permission/visibility scopes, including the separate ProjectDecision builder. It does **not** claim exhaustive isolation for every operation. The per-operation SQLite CI matrix is documented in `docs/PROJECT_ISOLATION_TEST_MATRIX.md`. It covers all 24 registered CI operations with negative tests or an explicit authorization-gate rationale. This closes the current SQLite reference matrix, not the production transport/deployment isolation gates.

## Isolation matrix status

| Operation family | Inventory | Cross-Project negative matrix |
|---|---|---|
| ContributionInput commands/queries | Complete | Covered |
| Verification and Acceptance | Complete | Covered |
| Contribution recognition and valuation | Complete | Covered |
| Evidence registration and attachment | Complete | Covered |
| Measurement evidence attachment | Complete | Covered |
| Ledger correction and read models | Complete | Covered |
| Agreement draft and party/version operations | Complete | Covered |

## Explicit non-goals / not yet proven

- Production MCP wire protocol, JSON-RPC framing, tool discovery, and transport lifecycle.
- Real HTTP Bearer/session authentication and credential rotation.
- Request byte-size, nesting-depth, rate, and timeout limits.
- Production deployment isolation and hostile-code sandboxing.
- MySQL/InnoDB transaction and locking behavior.
- Production deployment isolation; the SQLite matrix covers all 24 registered CI operations.

## Acceptance gate

1. CI executes adapter contract tests and the complete SQLite reference suite.
2. All tests pass.
3. The machine-readable inventory remains consistent with the CI composition and explicitly keeps the production MCP allow-list empty.
4. Each registered CI operation is covered by the per-operation SQLite project-isolation matrix.
5. Production transport/authentication requirements remain separate acceptance items; the fixture must not be described as their implementation.
