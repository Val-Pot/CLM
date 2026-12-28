# Trusted platform identity — control-plane integration contract

**Status:** selected HTTP/mTLS integration contract; read-only client adapter implemented; control-plane service remains an external deployment dependency  
**Applies to:** `CLM_ADMIN` and `CLM_CATALOG_AUTHOR`  
**Application port:** `tools/command_layer/platform_identity.py`  
**Database target:** SQLite remains the only project database target

## 1. Purpose and boundary

This document defines the minimum semantics required between the trusted CLM administrative control plane and a future `PlatformIdentityProvider` adapter.

The control plane is the sole authority for platform-principal assignment and revocation. The provider adapter is the only application-facing read path. Project-local application credentials, Project roles, Workspace roles, OIDC token claims, and caller-supplied request fields are not sources of platform authority.

The selected transport is HTTPS REST with mutual TLS. The application adapter uses a dedicated client certificate and has read-only access to the single-user snapshot endpoint. The control-plane implementation may share existing infrastructure, but it is a separate authority boundary and is not the project-local SQLite database. The control-plane service and its assignment store are provisioned independently of the CLM project application.

## 2. Supported identities and principals

- Subject identity is an existing registered CLM User identified by its immutable 16-byte User ID (UUIDv7 in the current application model).
- The only principals recognized by this contract are `CLM_ADMIN` and `CLM_CATALOG_AUTHOR`.
- Every assignment has scope `PLATFORM`.
- An external issuer/subject pair is not a platform subject key. It must first be resolved through the approved external-identity mapping to one active CLM User.
- Email address, display name, OIDC scope, Project membership, Workspace membership, and technical deployment identity must never substitute for the CLM User ID.
- The issuer of an assignment is a different registered CLM User. Self-assignment is prohibited.

## 3. Logical read operation

The provider adapter needs one logical operation:

`load_snapshot(user_id: bytes) -> TrustedPlatformIdentitySnapshot`

The operation returns the authoritative current platform-identity read model for exactly one User.

### Request

- `user_id`: exactly 16 bytes, identifying the registered CLM User.
- The adapter derives the requesting service identity from its authenticated runtime configuration. The caller cannot supply or override that identity.

### Successful response

The response maps to the current application contract:

- snapshot subject: exact requested `user_id`;
- `user_active`: authoritative current User status;
- `source`: `TRUSTED_PLATFORM_IDENTITY_PROVISIONING`;
- `assignments`: zero or one current/latest record per recognized principal.

Each assignment contains:

- exact subject `user_id`;
- `principal_code`: `CLM_ADMIN` or `CLM_CATALOG_AUTHOR`;
- `scope`: `PLATFORM`;
- `valid_from`: canonical UTC timestamp;
- `valid_to`: canonical UTC timestamp or null;
- `status`: `ACTIVE` or `REVOKED`;
- `revoked_at`: canonical UTC timestamp or null;
- `assigned_by_user_id`: registered issuer User ID, distinct from subject;
- `source`: `TRUSTED_PLATFORM_IDENTITY_PROVISIONING`.

The response is an authorization read model, not an audit-event stream. It must not return historical assignment rows as duplicates. A revoked assignment may be returned as the latest record so that current state and provenance remain explicit. No assignment is represented by an empty assignment set for that principal.

### Snapshot consistency

- The adapter must obtain one authoritative, internally consistent view of User status and the latest assignment state for the requested User.
- The provider must not merge results from inconsistent replicas or independently timed reads if doing so could produce a contradictory snapshot.
- If it cannot establish authoritative current state, it returns an error. It must not return an empty snapshot as a substitute for uncertainty.
- The adapter performs a fresh provider read for each authorization resolution. No long-lived positive-grant cache is permitted.
- The resolver validates the subject, source, scope, principal, issuer, timestamps, duplicate principals, status, revocation, and validity interval. Invalid or contradictory data fails closed.

## 4. Assignment lifecycle semantics

The administrative control plane must support the following conceptual operations, regardless of the eventual transport:

1. Assign a recognized principal to an existing registered User.
2. Revoke an existing assignment without deleting its history.
3. Read the authoritative current snapshot for one User.
4. Inspect append-only assignment and revocation audit history for authorized administrators.

Assignment creation requires an explicit administrative actor, subject User, principal, effective-from time, optional effective-to time, reason, and audit correlation identifier.

Revocation requires an explicit administrative actor, target assignment, effective revocation time, reason, and audit correlation identifier.

The control plane must enforce:

- actor and subject are distinct registered Users;
- the actor is authenticated and independently authorized to administer platform principals;
- only the two recognized principal codes and PLATFORM scope are accepted;
- validity intervals are well formed and use UTC;
- an assignment cannot be silently overwritten or physically erased;
- repeated requests are idempotent or rejected as conflicts, never applied twice ambiguously;
- concurrent assign/revoke operations produce one unambiguous current state;
- every change records actor, subject, principal, action, reason, timestamp, source, and correlation identifier;
- User deactivation immediately denies platform authorization, independently of assignment validity.

This document does not define the human approval workflow or grant the application any assignment-management command. Those remain separate administrative product decisions.

## 5. Service-to-service security

The production adapter must authenticate to the control plane using a dedicated service identity.

Minimum requirements:

- encrypted transport with server authentication;
- mutual service authentication or an equivalently strong workload identity mechanism;
- least-privilege authorization restricted to reading current platform identity snapshots;
- no assignment-write capability in the application adapter's service identity;
- service credentials unavailable to Project users, browser clients, OIDC access-token claims, and project-local database credentials;
- managed secret storage, rotation, revocation, and expiry;
- explicit audience/service binding to prevent credential reuse against another service;
- bounded request timeouts and response sizes;
- no fallback to project SQLite, stale cache, caller claims, or default grants on timeout, authentication failure, malformed response, or provider outage.

The selected mechanism is mutual TLS. The adapter verifies the server certificate and hostname and presents a client certificate/key mounted as runtime secrets. The control plane authorizes that certificate for snapshot reads only. Certificate issuance, expiry, overlap rotation, revocation, and private-key storage are deployment responsibilities; private keys are never committed to the repository or included in the application image. A static shared secret embedded in source code or distributed to Project clients is not acceptable.

## 6. Failure contract

The adapter must distinguish operational failure from a valid absence of authority:

| Condition | Adapter behavior | Authorization result |
|---|---|---|
| User exists, active, no current assignments | Return valid empty snapshot | Deny |
| User is inactive | Return authoritative inactive User snapshot | Deny |
| Assignment expired or revoked | Return latest authoritative state | Deny |
| User does not exist | Return a typed not-found/identity error | Fail closed |
| Control plane unavailable or timeout | Raise provider error | Fail closed |
| Service authentication/authorization fails | Raise provider error; security event logged | Fail closed |
| Response malformed, stale by provider's own consistency rules, or contradictory | Raise provider error | Fail closed |
| Duplicate current records for a principal | Raise provider error or allow resolver to reject | Fail closed |

The adapter must not translate provider errors into “no assignment” because doing so hides operational incidents. The application resolver may expose a generic authorization failure to callers while preserving the underlying cause in protected operational logs.

## 7. Audit and privacy

The control plane retains assignment history independently of the snapshot response. At minimum, the audit record contains:

- immutable event and assignment identifiers;
- action (assigned, revoked, or corrected through a separately auditable action);
- actor User ID and subject User ID;
- principal and PLATFORM scope;
- effective interval and revocation time;
- reason and correlation identifier;
- event timestamp and source/service identity.

Audit history is append-only from the application perspective. The snapshot endpoint does not expose unrelated Users or bulk assignment listings. Operational logs must not contain access tokens, service credentials, or unnecessary personal data.

## 8. Mapping to the current application port

The current `TrustedPlatformIdentitySnapshot` and `TrustedPlatformAssignment` dataclasses are the application boundary. The production adapter must map the control-plane response into these exact types and must not expand their trust by constructing records from unverified caller input.

The existing resolver already enforces:

- exact registered User ID and active User state;
- trusted source marker;
- only the two platform principals and PLATFORM scope;
- distinct issuer and subject;
- no duplicate principal assignments;
- UTC validity and revocation checks;
- fresh provider lookup per resolution;
- fail-closed behavior on provider exceptions;
- explicit approved permission catalog and separation of duties.

If future integration requires fields beyond this port (for example, provider revision, snapshot timestamp, assignment ID, or correlation metadata), extend the port and tests deliberately before implementing the adapter. Do not smuggle extra semantics into an untyped dictionary.

## 9. Integration acceptance tests

A production adapter is not ready until contract/integration tests prove all of the following against the selected control-plane implementation:

1. Exact User ID returns only that User's snapshot.
2. Active `CLM_CATALOG_AUTHOR` grants only the approved author permission.
3. Active `CLM_ADMIN` grants only the approved publisher permission.
4. The two principals remain distinct.
5. Inactive User denies even with an otherwise active assignment.
6. Future, expired, and revoked assignments deny.
7. Revocation is observed by the next authorization check without waiting for a cache TTL.
8. Self-issued assignment is rejected, including historical/revoked records if supplied.
9. Duplicate or contradictory current assignments fail closed.
10. Unknown principal, wrong scope, malformed timestamps, and wrong subject fail closed.
11. Provider timeout, outage, invalid service credentials, and malformed response fail closed with no local fallback.
12. Concurrent assignment/revocation produces an unambiguous current snapshot.
13. Audit records attribute the real administrative actor and preserve history.
14. Application service identity can read snapshots but cannot assign or revoke principals.
15. Project credentials and client tokens cannot access administrative write operations.

Tests must include positive and negative cases and verify that denied requests have no side effects.

## 10. Explicitly out of scope

This contract does not:

- implement the external control-plane service and its authoritative assignment store;
- implement the external control-plane service, its authoritative assignment store, or its deployment;
- add platform-assignment tables to project SQLite;
- change the canonical ACL manifest or enable PLATFORM scope;
- approve candidate Matching permissions or grants;
- compose Matching commands into the shared dispatcher;
- create MySQL DDL, migrations, or tests;
- authorize changes to `main` or merging this Draft PR.

Until the separate ACL and implementation gates are approved, the candidate Matching extension remains inert with zero approved grants.


## 11. Selected HTTP/mTLS wire contract

The production adapter is implemented in `tools/command_layer/platform_identity_http.py` as `HTTPSPlatformIdentityProvider`. It reads only one User snapshot and exposes no assignment-write operation.

### Read endpoint

`GET /v1/platform-users/{user_id}/snapshot`

- `user_id` is the canonical UUIDv7 string for the registered CLM User.
- The request carries no user bearer token and no caller-supplied service identity.
- The adapter presents its mTLS client certificate; the control plane authorizes it for this read endpoint only.
- The response is limited to 64 KiB and must be one internally consistent snapshot.

Example response:

```json
{
  "user_id": "019b7e00-0000-7000-8000-000000000001",
  "user_active": true,
  "source": "TRUSTED_PLATFORM_IDENTITY_PROVISIONING",
  "assignments": [
    {
      "user_id": "019b7e00-0000-7000-8000-000000000001",
      "principal_code": "CLM_CATALOG_AUTHOR",
      "scope": "PLATFORM",
      "valid_from": "2026-12-01T00:00:00.000000Z",
      "valid_to": null,
      "status": "ACTIVE",
      "revoked_at": null,
      "assigned_by_user_id": "019b7e00-0000-7000-8000-000000000002",
      "source": "TRUSTED_PLATFORM_IDENTITY_PROVISIONING"
    }
  ]
}
```

Unknown/extra fields, wrong subject, malformed IDs, untrusted source, non-200 responses, invalid JSON, oversized responses, TLS failures, timeouts, and network errors fail closed. The adapter returns typed snapshot/assignment objects; the canonical resolver performs the final principal, scope, issuer, validity, revocation, and uniqueness checks. No fallback to project SQLite, caller claims, or cached grants is permitted.

### Assignment administration

The control plane owns two write operations, unavailable to the application adapter:

- `POST /v1/platform-assignments` — assign `CLM_ADMIN` or `CLM_CATALOG_AUTHOR` to a different active registered CLM User, with validity interval, reason, and correlation ID.
- `POST /v1/platform-assignments/{assignment_id}/revocation` — append a revocation event; never delete or overwrite assignment history.

Normal assignment/revocation requires an authenticated active registered CLM User with a current `CLM_ADMIN` assignment. The control plane independently validates the user's OIDC token and exact issuer/subject-to-CLM-User mapping; token scopes are not platform authority. Actor and target must differ.

### First-administrator bootstrap

A first `CLM_ADMIN` cannot be created by an already existing `CLM_ADMIN`. The sole bootstrap exception is a one-time deployment operation guarded by a bootstrap credential held outside the application image and project runtime. The operator must identify an active registered CLM User as actor and a different active registered CLM User as the initial target. The control plane records the actor User ID, target User ID, reason, timestamp, bootstrap source, and correlation ID. The bootstrap credential is consumed/revoked after the first successful assignment and cannot be used for later assignment or revocation. It does not create a new business role or grant authority to the operator.

### Deployment and rotation

The CLM application receives only the read-only mTLS client certificate/key and server trust bundle through the deployment secret manager. The control-plane administrator receives separate write authority. Rotate by installing a new client certificate while the old certificate remains temporarily trusted, validating snapshot reads, then revoking the old certificate. Never place private keys in Git, `.env` committed to source, browser clients, or the project SQLite database.

### Remaining external dependency

This repository now contains the selected wire contract and the read-only client adapter. It does not contain the external control-plane server, its authoritative assignment store, bootstrap secret, or issued mTLS certificates. Those are deployment-owned resources. Until that service is deployed and its contract integration tests pass, platform authorization remains unavailable and the Matching candidate grants remain inert.
