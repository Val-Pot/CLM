# Matching Aggregate SQLite Adapter Boundary

**Date:** 2026-12-30  
**Branch:** `architecture/matching-aggregate-sqlite-adapter`

## Scope

Separate the versioned RoleTemplate and ProjectRequirementSet domain snapshots from their SQLite persistence implementation.

## Changes

- Keep `RoleTemplatePropertySnapshot`, `RoleTemplateVersion`, `ProjectRequirementSet`, `RequirementItem`, `RequirementVersion`, and validated snapshot construction in `matching_aggregates.py`.
- Move `SQLiteMatchingAggregateRepository` to `sqlite_domain_repositories.py`, where it implements the existing `MatchingAggregateRepository` port.
- Preserve transaction-scoped composition through `SQLiteWriteRepositoryBundle`.
- Update persistence tests to import the adapter from the SQLite adapter module.
- Add architecture contracts proving that the aggregate module contains no SQLite driver, SQL statements, or persistence calls, and that the bundle composes the centralized adapter.

## Preserved invariants

- RoleTemplate and RequirementVersion version numbering remains allocated inside the caller's UnitOfWork.
- Draft-author and publisher separation remains enforced.
- Publication checks continue to pin published PropertyDefinitionVersion records and validate the active Project/RoleTemplate state.
- Requirement items retain source marker and pinned version semantics.
- Existing ACL callback remains fail-closed and injected through the SQLite bundle.
- No command, query, MCP publication, or DTO contract changes.

## Validation

The existing Matching aggregate persistence suite and PPAM bundle contract are the behavioral acceptance suite. SQLite remains a CI/reference adapter only. No MySQL, production, or deployment changes are included.
