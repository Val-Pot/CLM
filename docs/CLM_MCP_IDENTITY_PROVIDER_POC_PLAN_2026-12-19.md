# CLM MCP Identity Provider PoC Plan — Clerk vs Auth0

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** Test plan — execution blocked on external test resources and credentials  
**Decision:** No provider selected

## 1. Objective

Run a controlled, comparable proof-of-concept for Clerk and Auth0 as OAuth Authorization Servers for the CLM remote MCP resource.

The PoC answers one narrow question: can each candidate complete the MCP authorization flow with the intended MCP clients and issue a token that the CLM server can validate as intended specifically for the CLM MCP resource?

The PoC does not implement production authentication, provision real CLM users, connect production data, approve ACL changes, or expose business tools.

## 2. Why these two candidates

### Clerk

Current official Clerk documentation provides an MCP-specific server registration and checking workflow. Its CLI can register an HTTPS MCP resource URL, check its Protected Resource Metadata, verify that the resource is registered, and inspect audience-claim and client-registration settings. Clerk's MCP integration documentation describes verification of token signature, expiry, audience, and required scopes. The generic OAuth verification documentation warns that verifying an OAuth token alone does not establish that it was issued for the intended resource; the verifier must explicitly check the CLM resource audience.

Important caveats:
- The CLI check validates registration/settings and the Protected Resource Metadata response; it does not exercise sign-in, consent, token issuance, or an MCP tool call.
- Clerk's documentation describes JWT and opaque OAuth token formats. The PoC must pin one supported token profile or explicitly test both; opaque tokens require the documented verification API path and a separate audience check.
- Enabling audience claims and CIMD can affect all OAuth clients in the Clerk instance, not only the PoC resource. Use a disposable development instance.
- Clerk SDK examples are not automatically the implementation choice for CLM. The PoC should verify tokens behind CLM's narrow provider-neutral verifier interface.

### Auth0

Auth0's current MCP guidance identifies an interoperability issue: MCP clients send the RFC 8707 `resource` parameter, while a tenant without its Resource Parameter Compatibility Profile may fall back to the UserInfo audience and reject a third-party MCP client. The profile must be enabled and the resulting token audience inspected.

Important caveats:
- Verify the exact behavior of the tenant and plan being tested; do not assume a dashboard setting alone proves conformance.
- Confirm which authorization and token flows accept `resource` in the current tenant configuration.
- If both `resource` and Auth0's legacy `audience` are supplied, confirm the resulting audience follows the intended resource contract.
- Do not treat a successful generic Auth0 OIDC login as an MCP pass.

## 3. Fixed test environment

Use the same test application behavior for both providers:

- One disposable CLM MCP resource URL, HTTPS, with a stable canonical value such as `https://<test-host>/mcp`.
- Matching Protected Resource Metadata at the RFC 9728 well-known location for that resource.
- One isolated test environment per provider (Clerk development instance; Auth0 development tenant).
- At least two intended MCP clients:
  - one public client using authorization code + PKCE;
  - one additional intended client to detect client-specific registration or consent differences.
- One test CLM identity mapping fixture with two external test subjects:
  - Alice → internal test User A;
  - Bob → internal test User B.
- No production data, production secrets, production users, or real business tools.
- One read-only or inert test operation at most, returning a fixed test response after identity and application authorization checks. Prefer the existing test-only endpoint bridge; never register it in the default server.

The canonical resource URI, hostname, client list and actual test accounts must be supplied/approved before external setup. Do not invent these values.

## 4. Identical test protocol

For each provider, run the same sequence and capture redacted request/response evidence:

1. **Discovery**
   - Unauthenticated request to the protected resource metadata URL returns HTTP 200.
   - `resource` exactly equals the canonical MCP resource URI.
   - `authorization_servers` identifies the selected issuer.
   - Authorization Server Metadata or OIDC discovery is reachable and internally consistent.

2. **Client registration**
   - The intended MCP client can use a supported registration method (CIMD and/or DCR).
   - Public-client redirect URI handling is exact and rejects unregistered redirects.
   - Client metadata is treated as untrusted input; no client-supplied metadata changes CLM authorization.

3. **Authorization**
   - Authorization Code + PKCE succeeds for a public client.
   - User sees the expected provider login and consent experience.
   - The authorization request carries the canonical `resource` parameter.
   - The authorization server does not silently downgrade the request to a generic UserInfo or default audience.

4. **Token issuance**
   - Token endpoint succeeds for the selected flow.
   - Record only redacted/non-secret token metadata: token format, `iss`, `sub`, `aud`, `exp`, `nbf` if present, `scope`, token type, and relevant client identifier.
   - Never commit bearer tokens, refresh tokens, authorization codes, cookies, client secrets, or signing material.
   - Confirm the token is explicitly bound to the canonical MCP resource.

5. **Server-side verification**
   - Valid token for the exact resource is accepted.
   - Wrong audience is rejected.
   - Wrong issuer is rejected.
   - Expired token is rejected.
   - Missing required transport scope is rejected.
   - Unsupported token format or algorithm is rejected.
   - Signature/key rotation behavior is exercised or documented as a release blocker.
   - For opaque tokens, test the provider verification endpoint and independently enforce audience in the returned verification response.

6. **MCP transport**
   - Real MCP client completes initialization and `tools/list`.
   - Protected tool invocation without a token receives the correct 401 challenge and metadata pointer.
   - Client obtains a token and retries successfully.
   - Invalid token receives 401; valid token with insufficient MCP scope receives 403.
   - No token is accepted from query parameters or tool arguments.

7. **CLM identity and authorization**
   - Alice's verified `(issuer, subject)` maps to the intended internal test User.
   - Bob maps to a distinct internal test User.
   - Unknown and ambiguous subject mappings fail closed.
   - Disabled internal User fails closed.
   - Client-supplied `user_id`, actor, role, permission, or Project membership cannot override the mapped identity.
   - An authenticated user without ProjectParticipant / approved ACL grant is denied by the application layer.
   - Alternating and concurrent Alice/Bob requests do not leak ActorContext across requests.

8. **Lifecycle and operations**
   - Refresh and reauthorization behavior is understood.
   - Revocation, key rotation, provider outage, account disablement and client revocation behavior is documented.
   - Secret storage, log redaction, retention, export/deletion, data residency, support and incident response are reviewed.
   - Current commercial plan limits and pricing are rechecked at decision time.

## 5. Pass/fail criteria

A candidate passes the protocol gate only if all mandatory requirements hold:

- Protected Resource Metadata and Authorization Server discovery work for intended clients.
- Public-client authorization code + PKCE works.
- RFC 8707 `resource` is honored end-to-end.
- The access token is verifiably bound to the exact CLM MCP resource.
- Wrong issuer/audience, expired token and insufficient scope are rejected.
- The selected token profile can be validated in the proposed CLM runtime without trusting client-provided claims.
- The verified issuer/subject maps to a stable internal User and cannot be spoofed.
- MCP request actor isolation and independent CLM ACL checks pass.

A missing mandatory capability is a fail, not a score deduction. An undocumented behavior is OPEN, not PASS. Operational, commercial, privacy and support requirements are evaluated separately after protocol pass.

## 6. Evidence capture

For each provider, record:

- provider product/plan and tenant type (no tenant secrets);
- date and version of documentation/SDK/CLI used;
- canonical resource URI and metadata response (non-secret);
- authorization server metadata response (non-secret);
- client type and registration method;
- redacted authorization request parameter list;
- redacted token claim summary, never the token itself;
- verifier test results;
- MCP client and transport test results;
- lifecycle/operations findings;
- open issues and reproducible failure descriptions.

Store evidence in a separate PoC report. Do not store secrets or raw bearer credentials in GitHub.

## 7. What can be done in the repository now

The repository can prepare and test the provider-neutral adapter contract and deterministic CI cases for:
- exact issuer/subject mapping;
- expected issuer and audience enforcement;
- scope enforcement;
- token expiry and not-before policy;
- unknown/disabled identity rejection;
- per-request actor isolation;
- fail-closed verifier errors.

The existing static `TokenVerifier` fixture is not a production verifier. CI must use fake signed/test assertions or injected deterministic verifier results, never live provider credentials. Passing these tests does not establish provider compatibility.

No provider-specific production SDK, secret, callback URL, issuer, or audience is to be added until the PoC resources are approved.

## 8. Inputs required to execute the external PoC

External execution requires:
1. Approval of a temporary HTTPS hostname/resource URL (or an already deployed disposable test endpoint).
2. Access to disposable Clerk development and Auth0 development tenants, or explicit authorization to create them.
3. The two MCP clients to test.
4. Confirmation that provider settings may be changed in those disposable tenants.
5. A maintainer to perform any provider dashboard/CLI consent and account-owner actions.

These are external prerequisites. The repository work alone cannot create provider tenants, approve OAuth consent, or test a live authorization flow.

## 9. Current source references

- MCP authorization specification, discovery and resource indicators: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- MCP authorization security considerations, audience validation and token passthrough prohibition: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/security-considerations
- RFC 8707 Resource Indicators: https://www.rfc-editor.org/rfc/rfc8707.html
- Clerk MCP server registration/check CLI: https://clerk.com/docs/guides/ai/mcp/register-with-cli
- Clerk MCP server implementation and token verification: https://clerk.com/docs/expressjs/guides/ai/mcp/build-mcp-server
- Clerk OAuth token verification and audience requirements: https://clerk.com/docs/guides/configure/auth-strategies/oauth/verify-oauth-tokens
- Auth0 MCP audience error and Resource Parameter Compatibility Profile: https://support.auth0.com/center/s/article/mcp-audience-error-with-auth0
- Auth0 Resource Parameter Compatibility Profile: https://auth0.com/docs/secure/authorization/authorization-code-flow/resource-parameter-compatibility-profile

## 10. Non-authorization

This plan does not select Clerk or Auth0, authorize production authentication, create external tenants, authorize provider setting changes, expose any MCP business tool, change ACL, add DDL/migrations, or approve a production runtime. The PoC must remain isolated and disposable.
