# CLM Production Identity Boundary Contract

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** Provider-neutral architecture contract; CI/design only  
**Decision state:** Requirements defined; provider and deployment decisions remain OPEN

## 1. Purpose and boundary

This document defines the production identity boundary required before CLM exposes MCP tools to external clients. It is provider-neutral. It does not select an Identity Provider (IdP), OAuth Authorization Server, token format, deployment platform, or production runtime.

The identity boundary has one responsibility: convert a successfully authenticated external principal into a trusted internal CLM `ActorContext` for one request. It does not grant CLM permissions, establish Project membership, or authorize a command/query.

The required trust chain is:

`HTTPS request → bearer-token verification → verified external identity (issuer, subject) → internal CLM User mapping → per-request ActorContext → application Command/Query authorization`

Every arrow is a server-controlled boundary. A failure at any stage MUST fail closed.

## 2. Normative requirements

The terms MUST, MUST NOT, SHOULD and MAY are normative.

### 2.1 Token acceptance and verification

1. For remote MCP over Streamable HTTP, accept bearer credentials only in the HTTP `Authorization` header.
2. Reject tokens in query strings, URL fragments, cookies unless a separately approved design explicitly requires them, MCP tool arguments, MCP metadata, resource URIs, and session identifiers.
3. Require exactly one unambiguous Authorization header. Reject duplicate or malformed authorization values.
4. Verify every request independently. Do not treat an MCP session ID, connection, client-supplied actor field, or previous request as proof of identity.
5. The verifier MUST validate, as applicable to the selected token profile:
   - trusted issuer;
   - intended audience/resource;
   - signature using an explicitly allowed algorithm and trusted key set, or a documented introspection-based validation method;
   - expiry (`exp`) and not-before (`nbf`);
   - issued-at (`iat`) plausibility and configured clock-skew limits;
   - required MCP resource scopes;
   - token status/revocation where supported by the selected profile.
6. Algorithm selection MUST be configured by the server. Never trust an algorithm choice solely because it appears in an untrusted token header. Reject unsigned tokens and algorithm/key confusion.
7. Key discovery, key rotation, stale-key behavior, introspection, revocation, and cache lifetime MUST have explicit policies. A cache MUST NOT extend acceptance beyond token expiry or the configured revocation freshness bound.
8. The verifier MUST reject unknown issuers, unsupported token profiles, invalid audiences, expired tokens, malformed claims, and ambiguous identities.
9. Bearer tokens, refresh tokens, client secrets, signing keys, and complete Authorization headers MUST NOT be written to application logs, traces, metrics, error messages, or audit payloads.
10. Production transport MUST use HTTPS. TLS termination and trusted proxy boundaries must be explicit; forwarded identity headers from untrusted clients MUST be ignored.

### 2.2 External identity to CLM User mapping

1. The canonical external identity key is the exact pair `(issuer, subject)`, compared according to a documented normalization policy. Do not lowercase, trim, or otherwise rewrite values unless the issuer's identity contract explicitly defines that transformation.
2. The mapping to internal CLM `User` MUST be server-controlled, deterministic, and unique for an active external identity.
3. Email address, display name, phone number, username, or other mutable/profile claims MUST NOT be used as the sole identity key.
4. A token MUST NOT be allowed to choose an internal `user_id`. Tool payloads, MCP metadata, client headers, and resource identifiers cannot override the mapping.
5. Unknown, ambiguous, disabled, deleted, or otherwise ineligible mappings MUST fail closed. Do not silently create a CLM User on first login unless a separate provisioning policy is approved.
6. Account linking, unlinking, issuer migration, subject changes, duplicate resolution, user disablement, and deprovisioning require explicit lifecycle procedures and auditability.
7. Mapping changes MUST be protected by administrative authorization and produce an auditable record. The mapping store and its uniqueness guarantees are production design decisions; no schema change is authorized by this contract.
8. The output is a fresh per-request `ActorContext` containing only the internal identity and trusted authentication context required by the application. It MUST NOT contain client-authoritative Project roles or ACL grants.

### 2.3 Scope separation and CLM authorization

1. OAuth scopes authorize access to the MCP protected resource/protocol surface only.
2. OAuth scopes MUST NOT be interpreted as CLM Project roles, ACL permission codes, delegation rights, ownership, or evidence visibility.
3. After identity mapping, the Command Layer or Query Layer MUST independently resolve current CLM User status, Project membership, role assignments, object scope, and exact operation permission from trusted server-side records.
4. A client-supplied `project_id` or object identifier is an untrusted selector, not evidence of access.
5. The actor, role, permission, grant, delegation, owner, submitter, or service identity MUST never be accepted from tool input as authoritative.
6. Command authorization and Query authorization remain separate application checks. Passing the MCP transport scope check does not imply either is allowed.
7. The approved ACL manifest and grant set remain authoritative. This identity contract does not approve candidate role mappings, new permissions, delegation grants, or a production tool.

### 2.4 Per-request processing and isolation

For each HTTP request, the server MUST:

1. Parse and validate the transport request.
2. Verify the bearer token and obtain a verified external identity.
3. Resolve the exact external identity to one eligible internal CLM User.
4. Construct a new immutable or otherwise safely isolated `ActorContext`.
5. Bind that context only to the current request execution scope.
6. Dispatch to the fixed server-registered MCP operation.
7. Let the application endpoint perform independent CLM authorization and business processing.
8. Discard request-scoped identity state when request processing ends.

No mutable process-global or shared-session “current user” is permitted. Concurrent requests from different principals MUST remain isolated. Background jobs, callbacks, and asynchronous work MUST receive an explicitly constructed trusted actor/service context under a separately approved policy; they MUST NOT inherit ambient request state.

### 2.5 OAuth clients and consent

The production design MUST define:
- which MCP clients are allowed to connect;
- client registration method and trust level;
- supported OAuth grant types and redirect URI policy;
- PKCE requirements for authorization-code clients;
- required scopes and resource indicators/audience;
- user consent and administrator consent policy;
- client revocation and compromised-client response;
- whether public and confidential clients are supported.

The MCP server is a protected resource server. It MUST NOT issue access tokens or implement an independent user sign-in flow unless a separate architecture decision explicitly changes this boundary.

### 2.6 Operational security

Before production, the implementation MUST define and test:
- public endpoint, hostname, HTTPS/TLS termination, trusted proxy configuration, and network exposure;
- secret/key storage, access control, rotation, backup, and emergency revocation;
- request and token size limits, rate limits, concurrency limits, and timeouts;
- safe 401/403 behavior and non-disclosing error responses;
- authentication, mapping, and authorization event logging with redaction;
- audit and operational log retention, access, and deletion policy;
- monitoring for invalid-token spikes, issuer/key failures, mapping failures, and suspected abuse;
- incident response for leaked credentials, compromised clients, issuer compromise, and erroneous identity mappings.

Correlation IDs are for observability only and MUST NOT be treated as credentials or authorization inputs.

## 3. Failure behavior

- Missing, malformed, invalid, expired, or unverifiable bearer token: HTTP 401; do not dispatch an MCP request.
- Valid token with insufficient MCP resource scope: HTTP 403.
- Unknown issuer, unknown/ambiguous external identity mapping, or ineligible internal User: deny access (HTTP 403 unless the selected protocol profile requires a non-enumerating alternative).
- Application-level missing Project membership or permission: stable application `FORBIDDEN` result through the Command/Query endpoint; do not expose internal ACL facts.
- Identity provider, key-discovery, or introspection outage: fail closed. Any bounded stale-key or cached-introspection behavior must be explicitly specified and tested; never silently accept unverifiable tokens.
- Internal verifier/mapping errors: safe generic response and protected operational diagnostics without credentials or sensitive claims.

## 4. Evidence boundary: current CI implementation

The existing CI implementation proves only the following fixture-level properties:

- a static test `TokenVerifier` can supply a verified-principal test assertion;
- the middleware rejects missing/invalid test tokens, query-string tokens, duplicate Authorization headers, and missing `clm:mcp` scope;
- the test fixture maps issuer/subject to an internal actor and stores it in request-local ASGI scope;
- Alice/Bob/Alice request probes demonstrate request-scope actor isolation;
- the official SDK Streamable HTTP client can exercise the CI server and its test-only command/query bridges;
- the role-backed command and read-only query fixtures call the approved ACL resolver for the one approved grant.

This is not evidence of production authentication or identity assurance. The CI verifier does not perform JWT signature validation, trusted issuer/audience validation, expiry/`nbf` validation, key rotation, revocation/introspection, OAuth discovery, real IdP integration, production account linking, or production identity lifecycle management. SQLite fixture behavior does not prove MySQL 8.4 production behavior.

## 5. Explicitly unresolved decisions

The following remain OPEN and MUST NOT be guessed by implementation:

1. IdP / OAuth Authorization Server and authoritative issuer(s).
2. Supported token profile(s), signature algorithms, audience/resource values, and required claims.
3. JWKS versus introspection strategy, key rotation, revocation, cache bounds, and outage policy.
4. Exact issuer/subject normalization and mapping storage/uniqueness design.
5. User provisioning, account linking, deprovisioning, disablement, and issuer migration process.
6. Allowed MCP client registration model, grant types, redirect URI policy, PKCE and consent.
7. OAuth scope names and the resource indicator/audience contract.
8. Production hostname, TLS termination, proxy trust, deployment topology, secrets manager, and network controls.
9. Rate limits, operational log/audit retention, monitoring, and incident response ownership.
10. First production MCP tool allow-list and owner approval.
11. Production database adapter and MySQL 8.4 integration environment.

No provider, issuer, endpoint, secret store, schema, migration, or production runtime is selected here.

## 6. Implementation sequence and release gates

Implementation should proceed in this order after the relevant decisions are approved:

1. **Decision record:** approve issuer/provider, token profile, audiences, scopes, client policy, and operational ownership.
2. **Verifier adapter:** implement the selected cryptographic or introspection validation profile behind a narrow interface; add negative tests for every validation rule.
3. **Identity mapper:** implement exact issuer/subject mapping, lifecycle handling, uniqueness, disabled-user behavior, and audit records without trusting mutable profile claims.
4. **Request context:** bind a fresh actor to request scope and prove isolation under concurrent mixed-principal requests.
5. **Application integration:** connect only to the existing CommandEndpoint and QueryEndpoint; preserve independent application ACL checks.
6. **Production infrastructure:** configure HTTPS, proxy trust, secret/key management, rate limiting, redaction, telemetry, and incident controls.
7. **Database and ACL gates:** validate production mapping/authorization storage and transaction behavior against MySQL 8.4; retain SQLite only as supplementary CI evidence.
8. **Tool-by-tool exposure:** approve each concrete tool's catalogue state, permission/read policy, schemas, tests, owner, and allow-list entry. No blanket exposure.

A release is blocked if any identity or authorization stage is unresolved, if an identity can be spoofed from client-controlled data, or if the production tool allow-list has not been explicitly approved.

## 7. Non-authorization

This contract does not:
- select an IdP, OAuth provider, issuer, token format, or OAuth client;
- approve a production authentication implementation;
- approve database schema changes, DDL, migrations, or a mapping table;
- approve any ACL grant, role mapping, delegation permission, or production MCP tool;
- establish production deployment topology, secrets, or operational policy;
- convert CI test doubles or SQLite fixtures into production security evidence.

## 8. References

- `docs/MCP_SERVER_TRANSPORT_AND_APPLICATION_BOUNDARY_CONTRACT_2026-12-19.md`
- `docs/sqlite-audit/CLM_COMMAND_LAYER_ARCHITECTURE_CONTRACT_2026-12-19.md`
- `tools/mcp_server/ci_server.py`
- `tests/acl/test_mcp_sdk_server_ci.py`
- MCP authorization specification baseline referenced by the MCP transport contract: https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization


## 11. Provider comparison reference

A dated, provider-neutral comparison of Clerk, Auth0, Keycloak and ZITADEL is maintained in:

- `docs/IDENTITY_PROVIDER_OPTIONS_COMPARISON_2026-12-19.md`
- Commit: `df64fb6b1f13873cc0cd0d03e597a0c60ea47ec3`

The comparison is decision support only. It does not select a provider. In particular, provider compatibility with MCP resource indicators (RFC 8707) must be tested against actual MCP clients and the intended CLM runtime before selection.
