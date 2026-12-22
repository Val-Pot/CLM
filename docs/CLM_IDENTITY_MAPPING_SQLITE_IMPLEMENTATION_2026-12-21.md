# CLM SQLite Identity Mapping — Runtime Implementation Block

**Date:** 2026-12-21  
**Status:** implemented in the SQLite reference environment; CI validation pending  
**Branch:** `sqlite/identity-mapping-persistence-runtime`

## 1. Implemented persistence contract

Added `external_identity_mappings` to `db/sqlite/schema.sql`:

- UUIDv7-compatible 16-byte BLOB primary key.
- Exact `issuer` and `subject` values stored with `COLLATE BINARY`.
- Unique constraint on the exact pair across active and disabled mappings.
- Foreign key to an existing CLM User.
- `ACTIVE` / `DISABLED` mapping lifecycle states.
- Disabled rows require both disablement timestamp and disabling User.
- Optional creator User supports the explicitly documented one-time bootstrap path.
- Index by `user_id`; multiple external identities may point to one CLM User.

The database does not derive or store project roles, ACL permissions, membership, or OAuth scopes in the mapping.

## 2. Implemented read-side architecture

Added `tools/mcp_server/sqlite_identity.py`:

- `IdentityMappingReader` read-port contract.
- `SQLiteIdentityMappingRepository` adapter over the existing read-only SQLite session factory.
- `SQLiteCLMIdentityResolver` implementing the existing `CLMIdentityResolver` protocol.

Every lookup opens a fresh read-only session. It performs exact issuer/subject equality, joins the canonical `users` record, and returns a fresh `ActorContext` only when both mapping and User are `ACTIVE`.

Unknown, disabled, or inactive mappings fail closed with `FORBIDDEN`. A violated uniqueness invariant or malformed internal User identifier is an internal error; storage failures propagate to the existing middleware's safe 503 path. No fallback, auto-provisioning, normalization, process-global cache, or write method exists.

## 3. Test coverage added

`tests/mcp/test_sqlite_identity_mapping.py` covers:

1. Exact mapping to the internal actor.
2. Case-sensitive issuer and subject matching; no normalization.
3. Unknown identity denial and no just-in-time provisioning.
4. Disabled mapping denial and permanent key reservation.
5. Multiple external identities mapping to one User.
6. Unique issuer/subject constraint.
7. Inactive User denial.
8. Read-side non-mutation.
9. Fresh read-only session per request.

`tests/mcp/test_mcp_application_composition.py` adds an MCP Streamable HTTP integration test using the persisted SQLite resolver and the actual SQLite Core Command and Query endpoints. It verifies the actor persisted in the Command path is the User resolved from the mapping store.

## 4. Explicitly deferred write lifecycle

This block intentionally does not add mapping creation, linking, disablement, re-enablement, reassignment, or audit-write commands. These operations must be introduced through a separately authorized administrative application service and must atomically write the existing append-only `audit_events` record. No new ACL permission or production MCP tool is implied.

The first mapping is still a controlled offline/bootstrap operation. No unauthenticated HTTP bootstrap endpoint is introduced.

## 5. CI changes

- SQLite schema expected table count increments from 74 to 75.
- SQLite schema workflow runs the new identity persistence test module.
- Python Command Layer workflow runs the new identity persistence test module.
- The existing MCP application composition suite now exercises the persisted resolver through the real SQLite Core endpoints.

## 6. Evidence and boundaries

This is SQLite logical/persistence evidence only. It does not prove production-engine concurrency behavior, production identity administration, or OAuth provider validation.

No Clerk/Auth0 verifier, JWT/JWKS/introspection implementation, provider discovery, HTTPS deployment, production identity mapping store, MySQL DDL, MySQL migration, candidate ACL mapping, new permission, or production MCP publication entry is included.

`OAUTH_PROVIDER_VALIDATION_PENDING` remains. `main` is unchanged.
