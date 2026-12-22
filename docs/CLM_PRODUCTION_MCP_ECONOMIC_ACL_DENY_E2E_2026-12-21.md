# Production MCP economic ACL deny-by-default E2E

**Scope:** authenticated production MCP adapter, persisted SQLite project roles, candidate economic ACL grants.  
**Database:** canonical SQLite.  
**Authorization state:** candidate grants remain non-authorizing.

## Scenario

The test builds the production economic application with the real `SQLiteEconomicAuthorizationResolver`, not the fixture's permissive authorization callback. It seeds persisted Founder and Contributor project-role assignments, maps authenticated CI identities to the corresponding persisted users, and publishes two exact MCP tools under explicit application and transport allow-lists.

The Founder invokes `clm.agreement.create`; the Contributor invokes `clm.work_log.record`. Both operations have candidate role mappings in the economic ACL proposal, but no approved grant. Both calls must be denied by the Core authorization boundary before domain handlers execute.

## Acceptance assertions

- Only the two explicitly allow-listed MCP tools are visible.
- Founder and Contributor requests both return MCP errors.
- No Agreement, WorkLog, audit event or idempotency receipt is persisted.
- Caller-supplied actor IDs and party roles are not part of the operation DTOs.
- The real persisted-role authorization resolver is used throughout.

## Security boundary

This is a CI SQLite integration test using injected test token verification and identity mapping. It proves that candidate grants do not authorize operations through the production MCP composition. It does not approve role mappings, publish production tools, or validate an external identity provider.
