# Remote MCP OAuth PoC — CI contract

Status: contract/specification only. This document does not claim that remote HTTP transport,
OAuth, Clerk, or Auth0 integration is implemented.

## 1. Purpose

Define the provider-neutral contract that can be tested in CI without external OAuth accounts.
The real-provider smoke tests are a separate, explicitly gated stage.

The MCP server must retain its existing transport and add a separate Streamable HTTP entry
point without breaking current behavior. Do not expose write-capable tools during the first
remote PoC; default remote surface is read-only.

## 2. Protocol and security invariants

1. MCP endpoint is served over HTTPS in the deployed environment. Local tests may use HTTP
   on loopback only.
2. OAuth authorization-code flow uses PKCE with S256. No implicit flow and no password grant.
3. The MCP resource server publishes Protected Resource Metadata (RFC 9728) for the MCP URL.
4. Authorization-server discovery uses the issuer's metadata (RFC 8414 / OIDC discovery as
   supported by the provider); endpoints and issuer are not hard-coded per request.
5. Authorization requests identify the MCP server as the protected resource using the
   Resource Indicator (RFC 8707) where supported. Tokens must be intended for this MCP
   resource; a token for an unrelated API must be rejected.
6. Validate JWT signature using the issuer's JWKS, exact issuer, audience/resource, expiry,
   not-before, and allowed signing algorithm. Reject unsigned tokens and algorithm confusion.
7. Never accept an identity from client-supplied headers, tool arguments, or an unverified
   token payload. Identity is derived only from a successfully validated token.
8. Map external identity by the stable pair (issuer, subject), not email alone. Email is
   profile data, not the primary identity key.
9. Authentication and authorization are separate. A valid external identity does not grant
   CLM permissions. Resolve project membership and role through the CLM ACL layer.
10. Missing/invalid credentials return an OAuth/MCP-compatible authentication response;
    they must not fall back to anonymous access for protected tools.
11. Do not log access tokens, refresh tokens, authorization codes, client secrets, cookies,
    or raw Authorization headers.
12. Keep provider-specific adapters behind a common interface. Provider configuration is
    environment-based; secrets must never be committed.

## 3. Provider adapter contract

Each provider adapter must expose the same normalized result:

- issuer: exact configured/discovered issuer URL;
- subject: stable provider subject identifier;
- audiences: validated audience/resource values;
- scopes: normalized granted scopes;
- expiresAt: token expiry;
- claims: allowlisted non-secret claims needed by the application.

The adapter must fail closed on issuer mismatch, missing subject, invalid signature,
expired token, not-yet-valid token, audience/resource mismatch, unsupported algorithm,
or discovery/JWKS errors. No provider adapter may assign CLM roles.

## 4. CI tests (no external provider credentials)

The following are deterministic tests and must run on every pull request:

### Discovery and metadata
- Protected Resource Metadata is served at the path required by RFC 9728.
- Metadata names the correct MCP resource and configured authorization-server issuer.
- Unknown or malformed metadata configuration fails startup or returns a controlled error.
- Discovery issuer must exactly match the configured issuer; redirects to a different issuer
  are rejected.

### PKCE and authorization flow
- Authorization code flow requires a valid S256 code challenge.
- Missing verifier, wrong verifier, reused code, expired code, and state mismatch are rejected.
- Redirect URI is exact-match validated against registered callbacks.
- No implicit/password grant path is accepted.

### Token validation
- Valid signature + issuer + resource/audience + time claims is accepted.
- Bad signature, unknown key, expired token, future nbf, wrong issuer, wrong audience,
  missing subject, and disallowed algorithm are rejected.
- JWKS rotation is supported; a key refresh does not silently disable signature checks.
- A token issued for another API cannot access the MCP endpoint.

### Identity and ACL boundary
- Same subject under two issuers creates two distinct external identities.
- Same email with different subjects does not merge identities.
- A valid identity without CLM project membership is denied.
- A member with read permission cannot invoke a write operation.
- Client-supplied identity/role headers and tool arguments cannot elevate privileges.
- Authorization is checked on every protected tool call, not only at session creation.

### MCP transport and regression
- Streamable HTTP initialize, negotiated protocol version, session handling, and tool call
  work with an authenticated request.
- Missing/invalid bearer token is rejected before protected tool execution.
- Existing transport entry point and its current tool registration remain operational.
- Remote PoC exposes only the explicitly allowlisted read-only tools.
- No credential or token appears in logs or error responses.

## 5. Real-provider tests (manual / gated)

Run only after test applications exist in both Clerk and Auth0 and callback URLs are registered.
These tests must not run on ordinary pull requests and must never use production tenants.

For each provider, record:
- tenant/domain and issuer;
- application/client type and client ID (client secret stored only in CI secret storage if
  the selected flow requires one);
- exact callback URL;
- configured resource/audience and granted scopes;
- discovery document URL and observed issuer;
- actual token claims relevant to iss, sub, aud, scope, exp, nbf;
- pass/fail evidence for login, callback, token validation, ACL denial, and logout/session expiry.

Do not paste secrets, tokens, or full authorization callback URLs containing codes into issues,
logs, screenshots, or this repository.

## 6. Environment contract

Names below are proposed names; implementer must align them with the existing config conventions
and document the final names before merge:

- MCP_TRANSPORT=stdio|streamable-http
- MCP_HTTP_HOST (default loopback for local development)
- MCP_HTTP_PORT
- MCP_PUBLIC_URL (HTTPS public resource URL)
- OAUTH_ISSUER
- OAUTH_CLIENT_ID
- OAUTH_REDIRECT_URI
- OAUTH_RESOURCE (exact MCP resource identifier)
- OAUTH_REQUIRED_SCOPES

Secrets (if required by a provider) must be injected through the deployment/CI secret store.
Never add a real secret to .env.example, repository history, test fixtures, or CI output.

## 7. Definition of done

The provider-neutral CI suite passes with synthetic keys/tokens and a local test authorization
server. Existing tests and typecheck pass. The existing transport behavior is unchanged.
HTTP transport is separately selectable and exposes only read-only tools. The implementation
includes operational documentation and a reproducible local test command.

Clerk/Auth0 compatibility is not considered proven by these CI tests. It is proven only by
the gated real-provider test evidence described in section 5.
