# Authenticated MCP Identity Through SQLite Core — E2E Block

**Status:** provider-neutral integration contract tests added; production OAuth remains pending.

## Objective

Prove that the actor established by the current bearer-authentication middleware is the actor received by the real CLM Command and Query endpoints, and that application authorization remains independent of successful authentication.

## Coverage added

The extended `tests/mcp/test_mcp_application_composition.py` now exercises the authenticated application factory against the existing real SQLite CommandEndpoint and QueryEndpoint fixture:

1. **Trusted actor propagation:** valid Alice identity reaches both Command and Query through the official MCP Streamable HTTP client and the SQLite-backed Core endpoints.
2. **Identity/ACL payload spoofing:** command payload attempts to supply `actor_user_id`, `role`, and `permission_code` are rejected before a write or audit event.
3. **Query identity spoofing:** query filters attempting to supply `user_id` are rejected before the read handler.
4. **Authentication is not authorization:** Bob is successfully authenticated and mapped to a CLM User, but has no project membership in the SQLite fixture. Both Command and Query are denied and no command/audit rows are written.
5. Existing integration probes continue to cover scope failure, alternating actors, and separate Command/Query endpoint dispatch.

## Security boundary retained

- External identity comes only from the injected verifier's verified issuer/subject assertion.
- Internal `ActorContext` comes only from the server-side identity resolver.
- Project membership, role assignments, and operation permissions remain independently resolved by the Command and Query application layers.
- Client-provided identity and ACL fields remain rejected as reserved transport context.
- The CI MCP tools remain explicitly test-only. No production business tool was published or allow-listed.

## Evidence limitations

The verifier and identity resolver are deterministic test fixtures. They do not prove JWT signature validation, issuer/audience validation, expiry, JWKS rotation, revocation, Clerk/Auth0 integration, production identity mapping persistence, HTTPS deployment, or production runtime readiness.

Status: `OAUTH_PROVIDER_VALIDATION_PENDING`. No Clerk/Auth0 test instances are available.

## Environment boundary

All new end-to-end checks use SQLite fixtures. No MySQL artifacts, schema changes, migrations, candidate ACL mappings, or changes to `main` are included.
