# Matching Aggregate Domain and SQLite Adapter Boundary

**Date:** 2026-12-30

## Scope

Separate the RoleTemplate and ProjectRequirementSet aggregate model from its SQLite CI/reference persistence implementation. This completes the persistence boundary for the versioned matching aggregate slice without changing command or domain-port contracts.

## Changes

- `matching_aggregates.py` now contains immutable RoleTemplate, RequirementItem, ProjectRequirementSet and RequirementVersion snapshots, validation, and the shared typed requirement construction path.
- `SQLiteMatchingAggregateRepository` now lives in `sqlite_domain_repositories.py` and implements the existing `MatchingAggregateRepository` protocol.
- The adapter remains composed in the shared transaction-scoped write bundle and uses the caller's UnitOfWork.
- Existing persistence tests import the adapter from the SQLite adapter module.
- Architecture contracts assert that the aggregate module has no SQL/SQLite persistence dependency and that the bundle composes the centralized adapter.

## Invariants retained

- RoleTemplate and RequirementVersion version publication remains atomic within the caller's UnitOfWork.
- Draft authorship, publication authority, active project checks, published-version pins, and property-definition scope checks remain enforced by the adapter using the injected fail-closed ACL resolver.
- Immutable published snapshots and requirement source markers are unchanged.
- MatchingSession application and public MCP contracts are unchanged.

## Validation boundary

SQLite remains the CI/reference adapter. This change does not add MySQL, production persistence, deployment, or production MCP exposure.
