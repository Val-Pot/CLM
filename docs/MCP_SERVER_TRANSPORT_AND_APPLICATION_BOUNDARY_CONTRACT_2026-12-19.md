# CLM MCP Server — Transport and Application Boundary Contract

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** CI / design contract — not production authorization to expose tools  
**Supersedes:** none

## 1. Purpose

Define the boundary between an MCP protocol server and the existing CLM application layer. MCP is a delivery adapter only. It MUST NOT become a second application layer, implement business rules, access repositories directly, or decide CLM permissions from tool metadata.

The existing `MCPAdapterFixture` in `tools/command_layer/adapters.py` is an in-process CI fixture. It is not an MCP protocol implementation and MUST NOT be presented as a working MCP server.

## 2. Protocol baseline and transport

1. Implement the MCP protocol using the official Python MCP SDK, pinned to a tested exact version in the eventual dependency lockfile. Do not implement JSON-RPC, framing, negotiation, or transport by hand.
2. Initial remote/server deployment transport: **Streamable HTTP over HTTPS**.
3. Do not start a new deployment on the legacy HTTP+SSE transport.
4. Treat each HTTP request as independently authenticated. Do not use an MCP session ID as a user identity or authorization credential.
5. The first production deployment may use one MCP server process and a stateless request/response application boundary. Any SDK session state required by protocol compatibility remains transport state only; it cannot hold authoritative user, Project, role, permission, or Delegation state.
6. STDIO may be added later for local developer tooling. It is not the initial remote deployment transport and must use environment/OS-provided credentials, not the HTTP OAuth discovery flow.

Protocol baseline for implementation is MCP specification `2026-07-28`. The server MUST negotiate and implement the SDK-supported protocol version and MUST NOT hardcode JSON-RPC message handling.

## 3. Authentication and trusted actor context

### 3.1 HTTP authentication

- The MCP HTTP endpoint is a protected resource and accepts bearer tokens only in the HTTP `Authorization` header.
- Tokens MUST NOT be accepted in query strings, tool arguments, MCP metadata, resource URIs, or persisted session state.
- Verify token signature or introspection, issuer, audience/resource, expiry, not-before, and required transport scopes on every HTTP request.
- Return HTTP 401 for absent/invalid/expired tokens and HTTP 403 for authenticated tokens lacking required transport scope.
- Follow MCP OAuth authorization/discovery requirements for Streamable HTTP (Protected Resource Metadata, Authorization Server Metadata discovery, PKCE for authorization-code clients, HTTPS).
- MCP server is a resource server. It does not issue tokens or perform user sign-in.

### 3.2 Identity mapping

A trusted authentication adapter maps a verified token subject to one internal CLM `user_id`. This mapping must be deterministic and server-controlled (issuer + subject, or an explicitly provisioned identity mapping); never accept a raw CLM user ID from tool input as the authenticated actor.

The result is a per-request `ActorContext`. The adapter MUST NOT derive Project role, ACL grants, active ProjectParticipant, or Delegation from token claims unless those claims are a formally trusted, versioned authorization source. For the first implementation, CLM authorization is resolved from current server-side CLM records by the application authorization resolver.

The token's OAuth scopes authorize access to the MCP resource/protocol surface only. They do not replace CLM's command/query ACL. Both layers must allow the operation.

### 3.3 No implicit tenant or Project trust

- `project_id` supplied to a tool is an untrusted selector, not proof of access.
- Every command/query must resolve the current actor's membership and operation-specific permission within that Project.
- Project and object ownership/scope are rechecked inside the application layer.
- Never trust actor, submitter, role, permission, grant, delegation ID, or scope fields supplied by the model/client.
- Never reuse an actor resolved for a prior request or MCP session.

## 4. MCP tools and application mapping

### 4.1 Exposure rule

Expose **one named MCP tool per registered application operation**. Each tool maps to one fixed `CommandDefinition` or `QueryDefinition` selected by server code. Tool arguments cannot select a handler, permission code, SQL, repository, or arbitrary query.

Do not expose generic tools such as `clm.execute_command`, `clm.run_query`, `sql`, or `admin`.

Tool names use stable dotted operation names, e.g. `clm.project.summary` and `clm.contribution_input.create_for_other`. Tool names are a transport namespace; they do not confer permission.

### 4.2 Query tools

- Query tools call only `QueryEndpoint` / `QueryDispatcher`.
- Query access is checked independently of command access.
- Query handlers use read-only repositories and return minimized DTOs, never ORM objects, DB rows, arbitrary file paths, or internal secrets.
- Each query defines an explicit input schema, output schema, Project/Workspace scope, field visibility, and stable error behavior.
- Unknown query names are not exposed and are rejected if called.

### 4.3 Command tools

- Command tools call only `CommandEndpoint` / `CommandDispatcher`.
- One tool call is one application command and one transaction.
- The server constructs `CommandRequest`; trusted `ActorContext` is passed out-of-band.
- The command registry fixes permission, handler, lock plan, own-subject/object resolvers and delegation policy.
- The application pipeline owns transaction, lock coordination, authorization, domain handler and same-transaction AuditEvent.
- Tool handlers do not write SQL or call repositories directly.
- Side-effecting tools must be clearly marked as destructive/side-effecting in tool annotations and descriptions. The host/client should provide human confirmation; server-side authorization remains mandatory even if a host skips confirmation.
- No automatic retry of non-idempotent command calls at the MCP transport layer. Retry/idempotency policy belongs to the application command contract.

### 4.4 Initial exposure allow-list

At contract approval, the production MCP allow-list is **empty**. The following are CI references only and MUST NOT be advertised as production tools:

- `project.summary` from generic query contract fixtures;
- `project.read` from adapter boundary fixtures;
- `contribution_input.create_for_other` from the new delegated CI command reference;
- ProjectDecision and Delegation test helpers.

The first production tools are selected only after each concrete application operation has:
1. a catalogue entry with READY_FOR_PRODUCTION (or an explicitly accepted conditional prerequisite);
2. approved ACL grant or approved read policy;
3. production repository/transaction implementation;
4. command/query integration tests;
5. MCP input/output schema and error mapping;
6. an owner-approved exposure decision.

Current `delegation.manage` and `contribution_input.create_for_other` grants remain unapproved. Therefore `clm.contribution_input.create_for_other` is not currently eligible for production exposure.

## 5. Request processing

For each authenticated tool invocation:

1. Validate MCP protocol message and tool argument JSON Schema.
2. Validate bearer token at HTTP boundary and map verified issuer/subject to internal User.
3. Construct a fresh trusted `ActorContext`.
4. Resolve the exact server-registered tool name; reject unknown names.
5. Parse only the tool's declared input fields. Reject unknown fields where the application contract requires a strict envelope.
6. Build `CommandRequest` or `QueryRequest`; Project/object IDs remain untrusted selectors.
7. Call the corresponding application endpoint.
8. Serialize only the approved DTO/result shape.
9. Emit operational telemetry without tokens, credentials, sensitive payloads, or full personal data.

No tool invocation may receive a database connection, repository, Unit of Work, authorization resolver, lock backend, or audit writer from the MCP client.

## 6. Error mapping

| Application result | MCP / HTTP behavior |
|---|---|
| Missing/invalid/expired bearer token | HTTP 401; MCP request not dispatched |
| Valid token but missing MCP transport scope | HTTP 403 |
| `INVALID_REQUEST` | Tool result marked error; stable code exposed |
| `NOT_FOUND` | Tool result marked error; do not reveal cross-Project object existence |
| `FORBIDDEN` | Tool result marked error; no internal authorization facts |
| `STATE_CONFLICT`, `REVIEW_LOCKED` | Tool result marked error |
| `DOMAIN_INVARIANT` | Tool result marked error with safe domain message |
| `CONCURRENCY_RETRY_EXHAUSTED` | Tool result marked error; client may retry only if application idempotency policy permits |
| `INTERNAL_ERROR` | Generic safe message; detailed exception only in protected server logs |

Do not return stack traces, SQL errors, table/column names, tokens, ACL fact records, or hidden object identifiers in tool error content.

## 7. Tool result shape

- Successful reads return a structured, schema-defined read model.
- Successful commands return a structured result containing only stable identifiers and fields approved for that command.
- Errors return a stable application error code and safe message, with MCP's tool error indicator set.
- Avoid serializing arbitrary Python objects or using `repr()` as an API format.
- Preserve JSON scalar types and UTC timestamp format; binary UUIDs are encoded as canonical UUIDv7 strings at the MCP boundary and decoded/validated before constructing application requests.

## 8. Security and operational requirements

- HTTPS mandatory outside local development.
- Secrets and signing keys live in a secret manager/environment, never source control or tool metadata.
- Rate-limit by authenticated principal and client; cap request body, argument size, pagination and execution time.
- Apply per-tool input validation and output minimization.
- Protect against prompt injection in returned user content: treat domain text as untrusted data, not server instructions.
- Do not expose filesystem, shell, arbitrary URL fetch, SQL, generic export, or arbitrary MCP resource access in the first release.
- Audit business effects in the application transaction. Separately log authentication failures, protocol failures and operational events without logging bearer tokens.
- Add request correlation ID; do not use it as authorization.
- Graceful shutdown and bounded concurrency; no hidden background mutation.
- Pin SDK and transitive dependencies; run dependency and MCP protocol conformance tests in CI.

## 9. Test gates before production exposure

1. Protocol conformance: initialize/version negotiation, tools/list, tools/call, invalid params, unknown tool, structured results, cancellation/timeout behavior supported by pinned SDK.
2. Transport: HTTPS, per-request bearer validation, 401/403, token audience/issuer/expiry, no query-string token acceptance.
3. Identity: issuer/subject mapping, unknown identity, disabled User, no actor spoofing, no cross-request identity leakage.
4. Application boundary: each tool reaches only its fixed endpoint; no direct DB/repository access; query tools cannot write.
5. ACL: positive and negative tests from current approved manifest/seed, including Project and object scopes.
6. Domain: immutable ContributionInput, Delegation, ProjectDecision and other relevant command contracts.
7. Audit: same-transaction event for writes; rollback on audit failure; actor/delegation attribution.
8. Operational: rate limit, payload limits, redaction, timeout and safe errors.
9. Production DB: MySQL 8.4 integration tests for actual transaction and locking behavior before claiming concurrency safety.

SQLite CI remains a fast contract fixture; it does not replace MySQL 8.4 integration tests.

## 10. Explicitly unresolved decisions

These must be decided before deployment, not guessed by the implementation:

- Identity provider / Authorization Server and authoritative issuer.
- Mapping from external issuer + subject to CLM User.
- OAuth client registration policy and allowed MCP clients.
- Required OAuth scopes and consent policy.
- Public endpoint, hostname, TLS termination, deployment topology and secrets manager.
- First concrete production query/command allow-list and its owner approval.
- Production database adapter and MySQL 8.4 integration environment.
- Data retention and operational log policy.

## 11. Non-authorization

This contract does not:
- approve any ACL grants or role mappings;
- authorize production implementation of blocked/conditional domain operations;
- approve MySQL DDL or migrations;
- select a production database driver or runtime topology;
- claim the CI adapter fixtures are a production MCP server;
- prove concurrency correctness through SQLite.

## 12. References

- MCP specification baseline: `2026-07-28`, Base Protocol and Server Tools.
- MCP HTTP authorization: OAuth-based protected resource model and per-request bearer validation.
- CLM application contracts: `docs/CLM_MVP_COMMAND_QUERY_CATALOG_CI_2026-12-19.md`.
- CI adapter fixture: `tools/command_layer/adapters.py`.
- Command/Query contracts: `tools/command_layer/core.py`, `tools/command_layer/query.py`.

External protocol references:
- https://modelcontextprotocol.io/specification/2026-07-28/basic
- https://modelcontextprotocol.io/specification/2026-07-28/server/tools
- https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization


## 13. CI contract validation

- Contract file commit: `890f99c62c5ec22b7e5f34b2304cdc6c5830a613`.
- Static contract test: `tests/acl/test_mcp_server_contract.py`.
- Test assertions were corrected after the first run exposed four mismatches between test literals and the normative wording; no application or contract behavior was changed by that correction.
- Latest CI: [Run #418](https://github.com/Val-Pot/CLM/actions/runs/50528529188) — SUCCESS; ACL discovery suite: 106 tests passed.
- Latest test commit: `2a41d90cfcde99f55d70999b5839af5271feaf8b`.

This CI validates the presence of the documented boundary constraints only. It does not run an MCP SDK server, protocol conformance suite, OAuth verifier, production tool, or production database adapter.


## 14. CI-only SDK server scaffold (2026-12-19)

Implemented under the existing CI-first constraint:

- `tools/mcp_server/ci_server.py` creates an official-SDK `MCPServer` and a Streamable HTTP ASGI app using `streamable_http_app(stateless_http=True)`.
- The SDK server intentionally registers **zero tools**. The production MCP allow-list remains empty; no CLM command/query endpoint is connected or advertised.
- `CIIdentityMapper` maps a test verifier's already-verified `(issuer, subject)` assertion to an internal `ActorContext`. It is not a token verifier, OAuth implementation, production identity mapper, or authentication middleware.
- CI installs the exact official Python SDK version `mcp==2.4.0` on Python 3.12. The 2.4.0 line requires Python 3.11 or newer; this does not change the project's production Python/runtime decision.
- `tests/acl/test_mcp_sdk_server_ci.py` uses the SDK's in-memory `Client(server)` to exercise discovery, confirms that a non-allowlisted business tool cannot be called, constructs the Streamable HTTP ASGI app, and tests fail-closed issuer/subject mapping.

Evidence boundary:

- This is an executable CI protocol scaffold, not a deployed server.
- The in-memory Client tests exercise SDK protocol dispatch, but do not send HTTP requests through Streamable HTTP; ASGI app construction alone is not HTTP transport conformance.
- No bearer-token verification, OAuth metadata/discovery, HTTP 401/403 behavior, production identity mapping, command/query routing, real MCP business tool, MySQL adapter, or production runtime has been implemented.
- No business tool was exposed and no ACL grant was approved.

SDK references:
- Official SDK v2 changes and in-memory `Client(server)` testing: https://py.sdk.modelcontextprotocol.io/whats-new/
- Official SDK Streamable HTTP ASGI app: https://py.sdk.modelcontextprotocol.io/run/asgi/
- Official SDK transport runner and `stateless_http`: https://py.sdk.modelcontextprotocol.io/run/

## 15. CI execution evidence

- MCP SDK test commit: `adbcea4583d03a524bfcbe889e615dc001ba3737`.
- GitHub Actions Run #420: https://github.com/Val-Pot/CLM/actions/runs/50528855770 — SUCCESS.
- SDK suite: 6 tests passed; ACL suite: 112 tests passed.
- The first run before the pinned SDK installation (Run #419) failed at import with `ModuleNotFoundError: No module named 'mcp'`; the workflow was corrected to install the pinned SDK before test discovery. No test was weakened or skipped to obtain the passing run.
- A subsequent workflow-only commit adds `tools/mcp_server/**` to the workflow path filters so future changes to this scaffold trigger CI. Its run is being evaluated separately.
- Workflow path-filter commit: `6bb05c7c9443322c816c4d5bee907669ad3bc48b`.
- GitHub Actions Run #421: https://github.com/Val-Pot/CLM/actions/runs/50528893654 — SUCCESS; ACL suite: 112 tests, MCP SDK suite: 6 tests.

## 16. CI-only Streamable HTTP authentication boundary tests (2026-12-19)

The earlier Section 14 evidence boundary is superseded only for the CI test fixture described here:

- `CIBearerAuthMiddleware` wraps the official SDK ASGI app and checks every HTTP request. It requires exactly one `Authorization: Bearer ...` header; query-string tokens and duplicate Authorization headers are rejected.
- `TokenVerifier` is an injected interface. The test suite uses a static token lookup double; it does not verify JWT signatures, issuer, audience/resource, expiry, `nbf`, revocation, or OAuth metadata.
- A valid test principal must carry the required transport scope `clm:mcp`. Missing/invalid token returns HTTP 401; insufficient scope or an unmapped external identity returns HTTP 403.
- After verification, issuer/subject is mapped to `ActorContext` and placed in the individual ASGI request scope. No shared mutable current-user field is used.
- A test-only custom route verifies that alternating Alice/Bob/Alice requests resolve to the corresponding distinct internal actors. This route is a test probe, not a production MCP tool or endpoint.
- The official SDK `Client` connects to the Streamable HTTP ASGI app through `httpx2.ASGITransport`; it completes protocol initialization and `tools/list` over HTTP. The server still advertises zero business tools.
- Test file: `tests/acl/test_mcp_sdk_server_ci.py`. MCP HTTP/auth suite: 7 cases; SDK discovery/protocol suite: 4 cases; identity mapper unit suite: 3 cases; total 14 cases.

CI evidence:

- Implementation commit: `327d6d0466fd7fb4cd3d40633248f527953972aa`.
- HTTP test commit: `cc3bf8450074131ec873869703bb94d4297afc9a`.
- GitHub Actions Run #423: https://github.com/Val-Pot/CLM/actions/runs/50529557371 — SUCCESS; ACL suite: 120 tests; MCP SDK/HTTP suite: 14 tests.

Remaining boundary:

- The verifier remains a test double, not cryptographic or OAuth verification.
- No production issuer, audience, token policy, OAuth client, consent, endpoint, or TLS deployment decision has been made.
- No CLM command/query endpoint or business tool is registered. No ACL grant, DDL, migration, production runtime, or database adapter was approved.
- The request-scope identity probe validates isolation at the ASGI boundary; it does not yet prove a real authenticated business command/query receives that actor through the complete production application path.

SDK implementation references:
- ASGI application and lifecycle: https://py.sdk.modelcontextprotocol.io/run/asgi/
- Official SDK Streamable HTTP Client transport: https://py.sdk.modelcontextprotocol.io/client/transports/
- Official SDK HTTP/ASGI integration test pattern: https://github.com/modelcontextprotocol/python-sdk/blob/main/tests/docs_src/test_asgi.py

## 17. CI-only MCP-to-application endpoint integration (2026-12-19)

This section records the next CI-only integration step. It does not amend the production tool allow-list.

### Implemented test bridge

- `tools/mcp_server/ci_server.py` adds `create_ci_endpoint_test_server(command_endpoint, query_endpoint)`.
- It registers exactly two deliberately test-named tools: `ci_test.command` and `ci_test.query`. They are not production MCP tools and are not registered by `create_ci_mcp_server()`, which still has an empty tool registry.
- The official SDK injects its per-request `Context`. The bridge reads the authenticated `ActorContext` only from `ctx.request_context.request.scope["state"]["clm_actor"]`, which the bearer middleware placed in that individual HTTP request scope. It does not read actor identity from MCP arguments, payload, headers supplied by the client, or shared server state.
- The command bridge constructs `CommandRequest` and calls the supplied `CommandEndpoint`; the endpoint uses the existing frozen `CommandRegistry`, `CommandDispatcher`, shared `CommandExecutionPipeline`, authorization resolver, lock backend, handler, and audit writer.
- The query bridge constructs `QueryRequest` and calls the supplied `QueryEndpoint`; the endpoint uses the existing frozen `QueryRegistry`, `QueryDispatcher`, `QueryAccessGuard`, read-only SQLite session/repository, and `ReadModel`.
- Both tools reject reserved identity/authorization fields recursively in payloads/filters: `actor`, `actor_id`, `actor_user_id`, `user_id`, `role`, `permission_code`, `service_identity`, and `trusted_identity`.
- The MCP tool schemas do not include `actor` or `actor_user_id` parameters. Tool names are fixed by the CI fixture and actual command/query names are still resolved only through the server-owned frozen registries.

### Executable integration evidence

`tests/acl/test_mcp_sdk_server_ci.py` now exercises the entire path over the official SDK's Streamable HTTP client and the ASGI bearer middleware:

1. Alice's verified bearer token becomes Alice's `ActorContext`; a named test command reaches the real CI `CommandEndpoint`, writes the command row and Audit row, and both rows contain Alice's authenticated internal User ID.
2. Bob's authenticated request reaches the same command endpoint but fails the command ACL; neither business row nor Audit row is written.
3. Alice's named query reaches the real CI `QueryEndpoint`, passes `QueryAccessGuard`, and returns a read model containing Alice's actor ID and a value read through the read-only repository.
4. Bob's query is denied by the Query Layer access guard.
5. An attempted nested `actor_user_id` payload override is rejected before command dispatch, with no business or audit write.
6. Unregistered command/query names are rejected by the frozen application registries.
7. `tools/list` exposes only the two `ci_test.*` fixture tools in this dedicated test server; the default server remains empty.

Test fixture limitations are explicit:

- The command-side authorization resolver and lock backend in this test use deterministic in-memory facts and a no-op lock recorder. This proves routing through the shared pipeline and its authorization guard, not production role-assignment resolution, DB-backed lock behavior, or InnoDB concurrency.
- The command fixture uses a SQLite connection configured for SDK worker-thread execution. This is a CI test accommodation, not a production database connection policy.
- Query integration uses a file-backed read-only SQLite database, not a production read-only MySQL principal.
- The verifier remains a static test double; JWT/OAuth cryptographic verification and identity-provider integration are not implemented.
- No production command/query tools are exposed; no ACL grant, MySQL DDL/migration, production runtime, or deployment decision is approved.

### CI evidence

- Endpoint bridge implementation: `650e9285c24b7ac68421006b49dae0174e4cd79d`.
- SDK Context annotation correction: `c05ccf023e157eb373b4305e3f8ef1d4f938f5cf`.
- Endpoint integration test implementation: `7a4dbd1b9b371de4dbf99dcced94366a5e187ff7`.
- Explicit command ACL denial test: `ffe3f71efe961001bc9aebf50da46d95a42cee2a`.
- GitHub Actions Run #427: https://github.com/Val-Pot/CLM/actions/runs/50530237604 — SUCCESS.
- ACL discovery suite: 127 tests passed.
- MCP SDK/HTTP suite: 21 tests passed.

This section supersedes the earlier Section 14 statement that no CI command/query routing had yet been implemented. It does not supersede the production non-authorization in Sections 10–11 or the empty production tool allow-list.

## 18. MCP Command Layer integration with trusted role assignments (2026-12-19)

This CI increment extends the Section 17 command bridge. It connects an authenticated MCP actor to the existing SQLite role-assignment reader and approved ACL resolver. It remains a CI reference only.

### Implemented path

- `tests/acl/test_mcp_sdk_server_ci.py` builds the command fixture using the canonical `db/sqlite/schema.sql` schema and inserts an active User, Project, ProjectParticipant, ProjectRole, and ProjectRoleAssignment.
- The test server's server-owned `ci_test.role_checked` CommandDefinition fixes its permission to `evidence.view` and enables the own-subject guard with a server-owned participant resolver.
- For that command, the shared CommandDispatcher authorization callback calls `SQLiteRoleAssignmentReader.resolve()` inside the active Command Layer Unit of Work.
- `SQLiteRoleAssignmentReader` loads the trusted role-assignment rows. `ApprovedRolePermissionResolver` applies the unchanged ACL manifest and its explicit approved-grant list.
- Alice's verified external test identity maps to the internal CLM User that owns the active CONTRIBUTOR ProjectRoleAssignment. The resolver returns the only approved mapping, `evidence.view / CONTRIBUTOR / OWN`; the shared CommandExecutionPipeline then applies the own-subject guard and invokes the handler.
- Bob's verified external identity maps to a different CLM User with no active ProjectParticipant in the fixture Project. The reader returns no approved grant and the command is denied before the handler.
- The role resolver import path was aligned with the package's Command Layer classes. Standalone CI tests retain their matching top-level module import where that legacy test fixture requires it; this avoids treating duplicate Python module class objects as interchangeable.

### Evidence and limits

- MCP integration tests: `test_mcp_command_uses_database_role_assignment_and_approved_acl_resolver` and `test_mcp_command_role_assignment_reader_denies_actor_without_project_membership`.
- The test uses the existing approved grant only. It does not promote any candidate role mapping, alter ACL manifest approvals, or generate seed data.
- The role-backed command path is now proven from Bearer verification through internal ActorContext, database-backed role-assignment fixture, approved permission resolver, CommandEndpoint, CommandDispatcher, and shared CommandExecutionPipeline.
- The MCP Query bridge now resolves `QueryAccessFacts` from the canonical SQLite schema through a separate file-backed `SQLiteReadOnlySession` and `ReadOnlyQueryRepository`. Its CI access resolver reads the active User/ProjectParticipant and ProjectRoleAssignment rows, projects them to trusted `RoleAssignment` values, and calls the same `ApprovedRolePermissionResolver` with the fixed `evidence.view` permission. The Query handler then reads through the same read-only session boundary. This is a CI-only query resolver fixture; it is not a production query authorization adapter and does not change the Query Layer's existing access-resolver API.
- The fixture uses SQLite and a no-op lock backend. It does not prove production database adapter behavior, MySQL 8.4 locking/concurrency, or deployment safety.
- The token verifier remains a static test double. The identity provider, issuer/audience validation, token cryptography, OAuth client registration, and subject-to-CLM-User production mapping remain unresolved.
- Production MCP allow-list remains empty. No production tools, ACL grants, DDL/migrations, OAuth provider, or runtime topology are approved.

### CI evidence

- Role resolver import compatibility: `2158e8f8712503e18b1d31a04c9cf1afd7f55e28`.
- Test module import alignment: `0bb25fb577952a549e3ae9b61a930b229050aae8`, `7d56a74bdca2b6851d5608d5ed78b8998f9f8da3`, `80164d56f1aefad4f0f4a3e53c13bdb5b2157b12`.
- Standalone role-reader test compatibility: `491fc66f85e2e1312474b1596aee01e9c447818f`.
- GitHub Actions Run #438: https://github.com/Val-Pot/CLM/actions/runs/50531333959 — SUCCESS (Command-side role assignment integration).
- GitHub Actions Run #440: https://github.com/Val-Pot/CLM/actions/runs/50531492403 — SUCCESS (Command and Query role-resolver integration).
- ACL discovery suite: 129 tests passed.
- MCP SDK/HTTP suite: 23 tests passed.

This section establishes a CI integration proof for one explicitly approved role grant on the Command path only. It is not a production ACL-readiness or production authentication claim.

## 19. Production Identity Boundary contract (2026-12-19)

The provider-neutral production identity requirements are specified in:

- `docs/PRODUCTION_IDENTITY_BOUNDARY_CONTRACT_2026-12-19.md`
- Commit: `9b4ed7432f8dedcc429a595899a15fa6d8710560`

The new contract defines token verification, exact issuer/subject-to-CLM-User mapping, request-scoped actor isolation, OAuth client/consent requirements, separation of transport scopes from CLM ACL, failure behavior, operational controls, and production release gates.

No IdP, issuer, token profile, OAuth client policy, scope set, mapping schema, deployment topology, secrets manager, production runtime, ACL grant, or MCP tool has been selected or approved. The existing CI static verifier and SQLite fixtures remain test evidence only; they do not establish production authentication or identity assurance.


The dated identity-provider candidate comparison is maintained in `docs/IDENTITY_PROVIDER_OPTIONS_COMPARISON_2026-12-19.md` (research only; no provider selected).


## 20. Identity-provider PoC plan

The controlled Clerk-versus-Auth0 comparison protocol is specified in `docs/CLM_MCP_IDENTITY_PROVIDER_POC_PLAN_2026-12-19.md`. It requires RFC 9728 discovery, public-client PKCE, RFC 8707 resource binding, exact audience verification, and independent CLM identity/ACL checks.

The PoC is not yet executed. It requires disposable provider tenants, an approved HTTPS test resource URL, and the intended MCP clients. No production provider or tool is approved.
