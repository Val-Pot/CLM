# MCP Authentication Spoofing Guardrails

**Status:** implemented as SQLite-independent ASGI boundary regression tests; executed in the Python CI harness. This is fixture-level evidence, not production OAuth validation.

## Scope

The provider-neutral bearer middleware already verifies a bearer credential through an injected verifier, checks the required MCP transport scope, resolves the exact issuer/subject pair to an internal CLM actor, and attaches that actor to a request-local ASGI state. This block closes a separate regression gap: untrusted request data must not be able to supply or replace that actor.

## Added regression coverage

`tests/mcp/test_mcp_auth_spoofing.py` verifies:

1. Client-controlled identity and authorization headers (`x-clm-user-id`, `x-user-id`, `x-actor-id`, `x-clm-role`, `x-clm-permissions`) do not override the actor produced by the trusted resolver.
2. Pre-populated ASGI state values for `clm_actor` and `clm_verified_identity` are overwritten after successful verification and mapping.
3. The middleware creates a separate request state mapping and preserves unrelated state values without mutating the caller's original state.
4. Query-string tokens and cookie tokens are not accepted as credentials.
5. An invalid bearer token is rejected before the downstream application is invoked, even when a forged actor is present in ASGI state.

## Security interpretation

- Only the verifier-produced `VerifiedPrincipal` can establish an external identity.
- Only the server-side identity resolver can establish the internal `ActorContext`.
- Client-provided role, permission, user, project, or actor selectors remain untrusted input.
- The Command/Query layer continues to perform its own current ACL checks; authentication does not grant project membership or permissions.
- This test block does not add grants, activate candidate mappings, expose MCP tools, add a mapping table, or change a database schema.

## Provider validation status

`OAUTH_PROVIDER_VALIDATION_PENDING`: no Clerk/Auth0 test instance or approved issuer/token profile is currently available. The fixture verifier intentionally does not claim JWT signature, issuer/audience, expiry, JWKS rotation, revocation, or live OAuth-flow validation. Production HTTPS deployment and provider-backed authentication remain release gates.

## Environment boundary

Tests are ASGI contract tests and do not use MySQL. No MySQL artifacts, migrations, production allow-list entries, or `main` changes are included.
