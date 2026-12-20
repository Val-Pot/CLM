# CLM MCP Identity Boundary — Block 2

**Status:** provider-neutral boundary implemented and CI-tested. No OAuth provider,
issuer, JWT profile, production mapping store, or production credential verifier
has been selected or implemented.

## Implemented

- `VerifiedExternalIdentity`: immutable exact `(issuer, subject)` identity.
  Values are not lowercased, trimmed, or otherwise normalized.
- `VerifiedPrincipal`: verifier-produced identity plus immutable transport scopes.
- `AccessTokenVerifier`: narrow adapter contract for a future approved JWT or
  introspection verifier.
- `CLMIdentityResolver`: narrow adapter contract for exact external identity
  to internal CLM User resolution.
- `BearerTokenAuthMiddleware`: validates one Bearer header, calls the verifier
  on every request, enforces the MCP transport scope, resolves the internal
  identity, and attaches a fresh `ActorContext` only to the current ASGI scope.
- Missing, malformed, duplicate, invalid, or unverifiable credentials fail
  closed. Missing MCP scope and unknown/ineligible identity are denied.
- Verifier and mapping infrastructure failures return safe generic errors.
  Credentials and internal diagnostics are not included in response bodies.

## Tests

`tests/mcp/test_mcp_auth_boundary.py` covers:
- valid bearer token and exact issuer/subject mapping;
- missing, malformed, duplicate and invalid Authorization headers;
- missing required transport scope;
- unknown external subject;
- concurrent Alice/Bob/Alice requests and actor isolation;
- verifier and identity-resolver failures;
- exact preservation of issuer and subject strings.

The test verifier and identity resolver are deterministic fakes. They do not
provide cryptographic token verification or persistent identity mapping.

## Deliberately unresolved

The following require an explicit decision and are not guessed by this block:
- provider/issuer and discovery metadata;
- token format, allowed signing algorithms, audience/resource URI, clock skew,
  expiry/nbf/iat policy, JWKS or introspection, revocation and cache policy;
- OAuth clients, PKCE, registration, consent and scopes;
- production mapping storage, uniqueness, account linking, disablement and
  deprovisioning;
- HTTPS, proxy trust, secret storage, rate limits and deployment topology.

No mapping table, DDL, migration, OAuth provider, ACL grant, or business tool
was added. The local runtime remains loopback-only and its default tool registry
remains empty. This block establishes the application-facing identity seam,
not production authentication readiness.
