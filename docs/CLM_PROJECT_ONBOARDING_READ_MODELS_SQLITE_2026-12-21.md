# Project onboarding read models — SQLite reference

**Branch:** `sqlite/project-onboarding-read-models`  
**Base:** PR #52, `sqlite/project-onboarding-lifecycle`  
**Scope:** read-only QueryEndpoint definitions and CI contracts. No MCP catalog or publication changes.

## Query surface

The frozen internal QueryRegistry contains three names:

- `project.onboarding.invitations.list` — list invitation metadata, optionally filtered by `PENDING`, `CLAIMED`, or `REVOKED`.
- `project.onboarding.invitations.get` — retrieve one invitation by UUIDv7, scoped to the requested Project.
- `project.onboarding.participants.list` — list Project participants, optionally filtered by membership status or currently effective role code.

Lists use bounded pagination: default 50 rows, maximum 100, with an explicit `has_more` flag. Invitation rows expose lifecycle timestamps and actor IDs only. They never expose the raw one-time token or stored token hash. Participant rows expose active role codes but not external identity issuer/subject values.

## Authorization

Every query resolves the current actor's Project membership and active Project/Workspace role assignments from a fresh read-only SQLite session. The existing `ApprovedRolePermissionResolver` must resolve the approved `project.view` permission. The generic QueryAccessGuard then verifies the active user, active membership, actor ownership, requested Project boundary, and query authorization.

No caller-supplied role, user ID, or permission flag is accepted. Cross-Project reads and roles without approved `project.view` grants are denied.

## Read-only boundary

Handlers receive only `ReadOnlyQueryRepository` backed by a fresh `SQLiteReadOnlySession` opened in URI `mode=ro` with a SQLite authorizer that denies mutation, schema, transaction, attach/detach, and pragma actions. Query filters are allow-listed and SQL values are parameterized.

## Publication and evidence limits

These names are registered only in the internal QueryRegistry. They are not added to `OPERATION_DTO_CONTRACTS`, `OPERATION_SURFACES`, `OPERATION_ENDPOINTS`, the fixed MCP business catalog, or any production allow-list. CI exercises the QueryEndpoint directly; no production HTTP/MCP publication is claimed.

SQLite is the only database used here. Its read-only mode and CI tests do not establish production database isolation or concurrency behavior.

## End-to-end lifecycle acceptance

The E2E suite `tests/mcp/test_sqlite_project_onboarding_e2e.py` exercises one complete governed Project onboarding scenario using the real SQLite application service, the composed ASGI claim route, and the read-only QueryEndpoint:

1. Founder issues a one-time Contributor invitation; the test verifies the stored SHA-256 hash, PENDING read model, and audit event.
2. A previously unmapped external identity claims through `POST /onboarding/claim` with a verifier-produced `VerifiedPrincipal` and the dedicated `clm:onboarding` scope. User, identity mapping, ProjectParticipant, initial role assignment, invitation consumption, and audit are checked in SQLite.
3. Project Admin reads the newly created participant through `project.onboarding.participants.list`; the response contains neither identity issuer/subject nor invitation secret material.
4. Project Admin assigns REVIEWER and revokes the initial CONTRIBUTOR role. The read model and audit trail are checked after each command.
5. Project Admin creates and revokes a separate OBSERVER invitation; invitation detail and list read models expose the resulting REVOKED state without token/hash fields.
6. Founder revokes Project Admin. The former Admin is denied both QueryEndpoint access and further invitation creation; Founder retains access.
7. Final assertions reconcile active roles, role-assignment history, invitation states, and audit events.

Business writes are performed through `SQLiteProjectOnboardingService` command methods and the dedicated HTTP claim route. Direct SQL is used only for fixture setup and persisted-state assertions. The test does not publish onboarding operations as MCP business tools and does not modify any MCP allow-list.

This is a SQLite application-boundary E2E acceptance test. It does not claim provider-specific OAuth verification, production deployment, MySQL behavior, or production concurrency guarantees.


## Failure and concurrency acceptance

The resilience suite in `tests/mcp/test_sqlite_project_onboarding.py` supplements the successful lifecycle E2E with failure-path checks:

- Replaying an already-claimed one-time token is rejected; the existing one-time test confirms no second active membership is created.
- A revoked invitation cannot be claimed and does not provision a User or external identity mapping.
- An expired invitation is rejected without changing its PENDING state or provisioning identity data.
- Two independent SQLite connections race to claim the same invitation. SQLite's `BEGIN IMMEDIATE` serializes the writers; exactly one claim succeeds, with one mapping, participant, and success audit event.
- An injected failure while writing the claim audit event proves that the transaction rolls back the newly created User, identity mapping, participant, initial role assignment, invitation state change, and success audit event.

The concurrency check is deliberately limited to the SQLite adapter and its database-wide writer lock. It is not evidence of row-level locking, production database isolation, or MySQL concurrency behavior. The failure injection uses a test-only SQLite trigger; direct SQL remains confined to fixture setup and persisted-state assertions.
