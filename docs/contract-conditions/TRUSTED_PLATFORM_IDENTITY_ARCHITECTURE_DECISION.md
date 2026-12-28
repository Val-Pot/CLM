# Trusted platform identity — architecture decision

**Status:** accepted architecture; HTTP/mTLS read adapter implemented; external control-plane service remains to be deployed  
**Applies to:** Participant Matching platform principals `CLM_ADMIN` and `CLM_CATALOG_AUTHOR`  
**Database target:** SQLite remains the only project database target

## Decision

Platform-principal assignments must come from a trusted CLM administrative control plane. This is a logical trust boundary, not a requirement for a separate physical database, database server, or deployment.

The administrative control plane is authoritative for assigning and revoking platform principals. A project-local SQLite database is not authoritative for these assignments and must not be able to grant platform authority by editing local rows.

The trusted control plane may share the product's existing infrastructure and physical database, provided that:
- platform-assignment writes are restricted to the administrative control plane;
- project application credentials cannot create, modify, or revoke platform assignments;
- reads are exposed through a trusted provider adapter, not arbitrary project SQL;
- the provider resolves the assignment against the registered CLM User identity;
- every authorization check observes current status, revocation, and validity interval;
- the source and issuer of each assignment are attributable in the audit trail.

A separate database may be chosen later for operational isolation, scaling, or security controls, but it is not a product or implementation requirement of this decision.

## Provider contract

The existing persistence-neutral port in `tools/command_layer/platform_identity.py` remains the application boundary:

- `PlatformIdentityProvider.load_snapshot(user_id)` returns a trusted snapshot for one registered User.
- The snapshot identifies the exact User, active state, trusted source, and platform assignments.
- Each assignment contains principal code, PLATFORM scope, status, validity interval, revocation timestamp, issuer User, and source attribution.
- Only `CLM_ADMIN` and `CLM_CATALOG_AUTHOR` are recognized.
- Unknown, malformed, duplicate, conflicting, self-issued, expired, or revoked assignments fail closed.
- The resolver checks the provider on every authorization decision; it must not rely on a long-lived cached grant.
- Separation of duties remains mandatory: the User preparing a global catalogue version cannot publish that same version.

The application adapter uses HTTPS REST with mutual TLS and a dedicated client certificate authorized for snapshot reads only. The selected endpoint and response contract are defined in `TRUSTED_PLATFORM_IDENTITY_CONTROL_PLANE_CONTRACT.md`; the client implementation is `tools/command_layer/platform_identity_http.py`. It must not accept caller-supplied role claims as authoritative.

## Identity and audit requirements

1. A platform principal is attached to a registered CLM User, not to an email string, display name, project role, Workspace role, or deployment credential.
2. Assignment and revocation are explicit administrative actions with actor, subject, principal, reason, timestamp, and validity interval.
3. Issuer identity must be distinct from the assigned User.
4. Assignment history is append-only or otherwise auditable; revocation does not erase the original assignment.
5. User deactivation immediately prevents platform authorization, even if an assignment's time interval is still valid.
6. The provider must fail closed when unavailable, unable to establish User identity, or unable to establish current assignment status.
7. No inheritance is allowed from FOUNDER, PROJECT_MANAGER, PROJECT_ADMIN, WORKSPACE_ADMINISTRATOR, or PLATFORM_OPERATOR.

## Selected operational model

- The control plane is a separately authorized service boundary. It may share the CLM hosting infrastructure, but it is not the project-local SQLite database and project application credentials cannot mutate its assignments.
- The provider read API is HTTPS REST: `GET /v1/platform-users/{user_id}/snapshot`.
- The application adapter authenticates with mTLS. Its certificate is read-only; assignment writes are unavailable to it.
- Assignment and revocation are performed only by the control plane's administrative API. Normal writes require an authenticated active registered CLM User with current `CLM_ADMIN); the actor and target must differ.
- Initial bootstrap is a one-time out-of-band deployment operation. It requires a separate bootstrap credential, records an active registered CLM User actor and a different target User, and consumes/revokes the bootstrap credential after the first successful `CLM_ADMIN` assignment.
- The control plane independently validates human OIDC identity mapping. OIDC scopes, Project/Workspace roles, and Platform Operator are not sources of platform authority.
- mTLS private keys and the one-time bootstrap credential are held by deployment secret management, never in Git or the project database. Rotation uses an overlap window followed by revocation of the prior certificate.

The HTTP/mTLS client adapter is implemented. The external control-plane server, authoritative assignment store, bootstrap credential, and issued certificates remain deployment-owned dependencies. No platform principal is effective until that service is deployed and its contract tests pass.

This decision does not approve any Matching permission grant. The candidate ACL extension remains inert and no Matching runtime command is enabled until the canonical ACL, ownership/delegation boundaries, dispatcher integration, and end-to-end tests are complete.

## Implementation sequence

1. Preserve the current persistence-neutral provider port and its contract tests.
2. Define the control-plane API/data contract and authenticated service-to-service boundary. (Completed in `TRUSTED_PLATFORM_IDENTITY_CONTROL_PLANE_CONTRACT.md`.)
3. Implement the read-only HTTPS/mTLS provider adapter and unit tests. (Completed in `tools/command_layer/platform_identity_http.py` and `tests/acl/test_platform_identity_http_provider.py`.)
4. Deploy the external control-plane service, provision its authoritative assignment store, and run contract integration tests for current assignment, revocation, expiry, inactive User, provider outage, and issuer attribution.
4. Extend canonical ACL manifest/schema/resolver to represent PLATFORM scope and the two distinct platform principals, without inheritance from existing role families.
5. Keep all Matching grants unapproved and empty until the complete ACL decision and command mapping are approved.
6. Only after those gates, compose Matching commands into the shared CommandDispatcher.

## Guardrails

- Do not add a platform-assignment table to project SQLite as a substitute for the trusted source.
- Do not require a separate physical database merely to establish the trust boundary.
- Do not activate candidate Matching permissions or grants as part of provider implementation.
- Do not change `main`, create MySQL DDL/migrations, or merge the Draft PR without explicit authorization.

## Snapshot cardinality and outage behavior

The provider snapshot is an authorization read model, not the assignment audit ledger. It must return at most one current/latest assignment record per principal for the requested User. Historical assignment and revocation events remain in the administrative audit history and must not be flattened into the snapshot as multiple rows for the same principal. If the provider cannot determine the authoritative current assignment, it must return an error; the resolver fails closed and does not consult project-local data or a cached grant.
