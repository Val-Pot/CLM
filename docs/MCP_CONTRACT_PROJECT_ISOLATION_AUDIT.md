# MCP Contract & Project Isolation Audit

Status: implementation coverage added; execution evidence pending CI run.

## Scope

This audit covers the in-process MCP delivery contract fixture in `tools/command_layer/adapters.py`. It does not claim that a production MCP protocol server, HTTP transport, OAuth/Bearer validation, network limits, or deployment controls have been implemented. The fixture receives an already-resolved credential through `PrincipalResolver`.

## Trust boundary

`MCPAdapterFixture` accepts only a transport envelope and an out-of-band credential. The credential resolver must return a `ResolvedPrincipal` containing a trusted `ActorContext` and service identity. Actor identity, role, permission, scope, and authorization facts are not accepted as transport authority.

Commands are passed to `CommandEndpoint`; queries are passed to `QueryEndpoint`. The named registries own the operation definitions and command permission codes. Query access is evaluated from server-resolved facts before a read-only repository is opened.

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

The existing command/query pipeline enforces Project membership and permission checks using server-resolved authorization facts. Existing domain contract tests cover cross-Project references in multiple aggregates, including contribution recognition, measurement evidence, and project decisions. The adapter suite additionally checks that query access denial is preserved through MCP and Web adapters.

This is not yet a claim of exhaustive isolation for every registered command and query. The remaining audit step is to enumerate the complete registered MCP surface and run a per-operation cross-Project matrix against the real composed application, rather than relying only on isolated domain fixtures.

## Explicit non-goals / not yet proven

- Production MCP wire protocol, JSON-RPC framing, tool discovery, and transport lifecycle.
- Real HTTP Bearer/session authentication and credential rotation.
- Request byte-size, nesting-depth, rate, and timeout limits.
- Production deployment isolation and hostile-code sandboxing.
- MySQL/InnoDB transaction and locking behavior.
- Exhaustive cross-Project matrix for every registered production operation.

## Acceptance gate

1. CI executes the added adapter tests and the complete SQLite reference suite.
2. All tests pass.
3. Registered command/query names are exported as a machine-readable inventory.
4. Each registered operation has an explicit Project isolation test or a documented reason why cross-Project access is valid.
5. Production transport/authentication requirements remain separate acceptance items; the fixture must not be described as their implementation.
