# PPAM production client boundary

## Scope

CLM calls PPAM through a private service-to-service HTTP API. The client in
\`tools/mcp_server/ppam_internal_client.py\` is an application integration
component; it is intentionally not registered in the public CLM MCP tool
catalogue. No end-user tool or route is exposed by this change.

## Trust chain

1. CLM verifies the incoming bearer token using its configured verifier.
2. CLM resolves the verified issuer/subject to its own per-request
   \`ActorContext\`. The identity passed to PPAM must be the exact
   \`VerifiedExternalIdentity\` placed in the request-local ASGI scope by
   \`BearerTokenAuthMiddleware\`.
3. The client creates a versioned envelope and signs the exact serialized
   UTF-8 bytes with HMAC-SHA256.
4. PPAM verifies the service bearer token and HMAC before accepting the
   issuer/subject assertion, then resolves the actor and project membership
   from its own SQLite identity repository.
5. PPAM makes all project, principal, profile, disclosure and lifecycle
   authorization decisions. CLM does not send actor IDs, principal IDs or
   authority grants as caller-selected facts.

The service token and HMAC secret are independent secrets. Configure
\`PPAM_INTERNAL_URL\`, \`PPAM_SERVICE_TOKEN\` and
\`PPAM_IDENTITY_HMAC_SECRET\` in the CLM runtime. Use HTTPS except for
loopback-only tests. The HMAC secret must contain at least 32 bytes; the
service token must contain at least 32 characters. Neither belongs in source
control or user-visible configuration.

## Request contract

The client supports only the fixed PPAM v1 routes:
- Matching run/read and ranking run;
- negotiation start/read/propose/counterpropose/accept/reject/withdraw/complete;
- draft compose/read;
- draft inclusion snapshot read and project-side INCLUDE/EXCLUDE decisions.

Commands require an idempotency key. Read routes do not accept one. Every
request carries a UUID request ID, schema version, verified issuer/subject
and a JSON object payload. The response schema version and request ID are
validated before data is returned. Remote error text is never forwarded;
only a bounded error code and a local safe message cross the boundary.

## Failure semantics

The client does not automatically retry. A timeout, connection reset or
ambiguous transport failure is reported as \`OUTCOME_UNKNOWN\`: PPAM may have
committed the command. The caller must first read the resulting state or
explicitly retry with the same idempotency key according to the command
contract. A new key must not be generated to retry an ambiguous command.

Redirects are disabled. Response size is bounded. Unsupported routes,
unverified identity objects, malformed envelopes, mismatched response
correlation IDs and malformed response bodies fail closed.

## Persistence and deployment boundary

This change does not provision PPAM identities or memberships, migrate data,
deploy PPAM, add a production identity provider, or expose PPAM operations in
the public MCP catalogue. PPAM identity provisioning remains an operator
operation. Its persistent SQLite file, backups, private ingress, secret
rotation, monitoring and rate limiting are separate deployment prerequisites.

## Verification

The targeted test suite uses an HTTPX in-memory transport. It verifies exact
body signing, identity provenance, route allow-listing, response correlation,
safe error mapping and no automatic retry after an ambiguous timeout. The
workflow uses Python 3.12 and does not access MySQL.


## Draft inclusion lifecycle integration

The client and application gateway also support the PPAM draft-inclusion routes:

- `drafts/inclusion/get` is a query and carries no idempotency key.
- `drafts/inclusion/decide` is a command and requires an idempotency key. The gateway accepts only `INCLUDE` or `EXCLUDE`, a positive expected snapshot revision, and an optional textual reason.
- The gateway forwards only the authenticated CLM request identity. It does not accept actor, principal, authority, or timestamp fields.
- PPAM remains the authority for membership, project-principal permission, contractual/mandatory exclusion, revision checks, immutable snapshot persistence, and idempotent replay.
- A successful decision returns the persisted snapshot summary. The caller must use its returned revision for the next decision; stale revisions are not auto-incremented or retried.

These methods are application-gateway capabilities only. They do not register public MCP tools or create/modify a CLM Agreement.
