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
