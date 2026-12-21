# CLM Provider-Neutral Identity Mapping Persistence — Decision Proposal

**Date:** 2026-12-21  
**Branch:** `sqlite/identity-mapping-persistence-contract`  
**Status:** design proposal for review; no persistence implementation or schema change  
**Depends on:** `CLM Production Identity Boundary Contract`, MCP Identity Boundary Block 2, authenticated SQLite Core E2E

## 1. Purpose and boundary

The current MCP boundary proves the request path:

`Bearer token → verified (issuer, subject) → CLMIdentityResolver → ActorContext → Command/Query authorization`

The verifier and resolver are test doubles. This proposal defines the persistence seam needed to replace the resolver fake without selecting an OAuth provider or implementing token cryptography.

Identity mapping has one responsibility: resolve one exact, verified external identity to one eligible internal CLM User. It does not create users, assign project membership, select roles, grant permissions, or authorize business operations.

## 2. Recommended decision

Adopt a provider-neutral, relational identity mapping store with the following rules:

1. The canonical key is the exact pair `(issuer, subject)`.
2. Neither value is lowercased, trimmed, Unicode-normalized, URL-normalized, nor otherwise rewritten.
3. One external identity maps to at most one CLM User, enforced by a database unique constraint over the pair.
4. Multiple explicitly linked external identities may map to the same CLM User. This supports a future issuer migration or multiple approved login providers without treating email as an identity key. Linking remains an administrative operation, never an automatic login behavior.
5. A mapping is either eligible or disabled. Disabled mappings remain reserved and auditable; they are not deleted and cannot be silently reassigned.
6. Unknown identities fail closed. First-login provisioning is not permitted.
7. The resolver is read-only. Mapping creation, disablement, correction, and account linking belong to a separately authorized administrative lifecycle.
8. Every lifecycle mutation must produce an append-only audit record containing the mapping identifier, action, previous/new target where relevant, acting CLM User, timestamp, and reason. It must never contain bearer tokens or secrets.

This proposal does not authorize the administrative commands or grant any ACL permission for them.

## 3. Persistence shape — logical proposal only

A mapping record needs these logical attributes:

| Attribute | Meaning | Rule |
|---|---|---|
| `identity_mapping_id` | Internal mapping identifier | UUIDv7 / 16-byte representation consistent with repository conventions |
| `issuer` | Exact issuer identifier from the verified principal | Required; preserve exact value |
| `subject` | Exact subject from the verified principal | Required; preserve exact value |
| `user_id` | Internal CLM User | Required FK to `users.user_id` |
| `status` | Mapping eligibility | Closed values: `ACTIVE`, `DISABLED` |
| `created_at` | Initial mapping creation time | UTC |
| `created_by_user_id` | Administrative actor that created the mapping | Required for administratively created mappings; bootstrap policy remains to be approved |
| `disabled_at` | Disablement time | Required iff status is `DISABLED` |
| `disabled_by_user_id` | Administrative actor that disabled the mapping | Required iff status is `DISABLED` |

Required constraints:

- Primary key on `identity_mapping_id`.
- Unique constraint on the exact `(issuer, subject)` pair across active and disabled rows.
- FK from `user_id` to `users.user_id`.
- FKs for administrative actor references to `users.user_id`.
- Status/timestamp consistency checks.
- No uniqueness constraint on `user_id`; multiple external identities may be linked only through the approved administrative lifecycle.
- No mutable profile claim (email, phone, display name, username) participates in identity lookup.

The SQLite representation should use `TEXT COLLATE BINARY` for issuer and subject, and the repository's 16-byte BLOB UUID representation for identifiers. Length limits must be selected from the approved provider/token profile rather than guessed here. No DDL is included in this proposal.

## 4. Lookup contract

The production-facing resolver should depend on a narrow read port, not on SQLite or a provider SDK:

- Input: `VerifiedExternalIdentity(issuer, subject)`.
- Query: exact pair equality; no normalization or fallback lookup.
- Result: exactly one active mapping and an eligible CLM User.
- Unknown pair: deny as an unmapped identity.
- Disabled mapping: deny as ineligible.
- Missing/ineligible CLM User: deny; do not repair or recreate the user during authentication.
- Duplicate rows or violated invariants: fail closed and surface a protected operational error.
- Storage outage or unexpected repository error: safe service-unavailable response; never fall back to a permissive fake or cached stale mapping.

The returned `ActorContext` is constructed fresh for every request. It contains only the internal User identity and trusted authentication context; no project role or permission is copied from the mapping.

## 5. Lifecycle and audit rules

### Create / link

- An administrator selects an existing eligible CLM User.
- The exact verified issuer and subject are supplied by a trusted administrative workflow, not inferred from email.
- A uniqueness conflict rejects the operation; it must not move the mapping to another User.
- The operation and its audit event commit atomically.
- No public sign-up or just-in-time provisioning is introduced.

### Disable / unlink

- Disable the mapping; retain its exact issuer/subject reservation.
- Record actor, timestamp, reason, and before/after state.
- Authentication with the disabled mapping is denied immediately on the next lookup.
- Do not delete historical audit evidence.

### Re-enable / correction

- Re-enable only through an explicit, separately authorized operation after verifying that the original external identity is still controlled by the intended person.
- Reassignment to a different CLM User is not an ordinary update. It requires a dedicated correction procedure, dual review if policy requires it, and an immutable audit event.
- Issuer migration creates a new mapping for the new issuer/subject and disables the old mapping only after the new identity has been verified and linked.

## 6. Transaction, concurrency, and cache behavior

- The unique pair constraint is the final concurrency guard against duplicate mappings.
- Mapping mutation and its audit record must share one transaction.
- Resolver reads must observe committed state; no process-global current-user cache is allowed.
- Initial implementation should not cache identity mappings. This keeps disablement effective on the next request and avoids defining invalidation semantics prematurely.
- SQLite tests must cover concurrent create attempts and uniqueness conflict behavior. SQLite fixture tests are logical/persistence evidence only; they do not prove production-engine concurrency semantics.

## 7. SQLite implementation sequence after approval

1. Add the mapping table and required indexes/checks to the SQLite schema only after this decision is approved.
2. Add a repository port and SQLite implementation with exact lookup semantics.
3. Add a read-only `CLMIdentityResolver` adapter over that repository.
4. Add fixture builders for eligible, disabled, unknown, and ineligible-user mappings.
5. Test duplicate pair rejection, exact case-sensitive values, multiple identities linked to one User, disabled reservation, user eligibility, storage failure, and per-request actor isolation.
6. Wire the adapter into the authenticated SQLite Core composition test; retain independent Command/Query ACL checks.
7. Add lifecycle mutation commands and append-only audit integration only after their administrative authorization and audit contract are separately approved.

No MySQL work is part of this sequence. No MySQL DDL, migrations, or engine tests are authorized by this proposal.

## 8. Decisions still requiring owner approval

The technical recommendation above deliberately does not invent product or governance policy. Confirm these before implementation:

1. **Mapping administration:** founder-only initially, or a dedicated Identity Administrator role? Recommendation: founder-only bootstrap, then a dedicated narrowly scoped administrative permission when multi-admin operation is required.
2. **Multiple external identities per User:** allow multiple provider identities to link to one User? Recommendation: yes, with explicit audited linking; never auto-link by email.
3. **Disablement policy:** retain disabled mapping keys permanently, or permit reuse after a controlled retention period? Recommendation: permanent reservation; correction is a separately audited procedure.
4. **Bootstrap:** how is the first mapping created before any authenticated administrator exists? Recommendation: one-time offline/bootstrap operation with an explicit operator identity and audit event; no unauthenticated HTTP endpoint.
5. **User eligibility:** which existing User status values are eligible for authentication? This must use the canonical User lifecycle catalogue; this proposal does not invent status values.
6. **Audit integration:** reuse the existing append-only audit event contract or introduce a dedicated identity-mapping event stream? Recommendation: reuse the canonical audit facility if it can represent these events without weakening immutability or access controls.

## 9. Explicit non-goals and evidence boundary

This proposal does not:

- select Clerk, Auth0, or another provider;
- implement JWT signature, issuer, audience, expiry, JWKS, introspection, or revocation validation;
- implement OAuth discovery, client registration, consent, PKCE, or HTTPS deployment;
- create users at first login;
- define or grant a new ACL permission;
- publish or allow-list any MCP business tool;
- add a mapping table, DDL, migration, seed, or runtime adapter;
- modify `main` or MySQL artifacts.

The existing test verifier and resolver remain fixtures. `OAUTH_PROVIDER_VALIDATION_PENDING` remains unchanged until an approved provider profile and real test instance exist.
