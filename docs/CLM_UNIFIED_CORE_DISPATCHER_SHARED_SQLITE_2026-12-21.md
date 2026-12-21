# Unified Core dispatcher and shared SQLite runtime

Date: 2026-12-21

## Scope

This change replaces the transport-only routed façade from PR #33 in the CI
reference runtime with one actual Core application built from the reviewed
component command and query definitions.

The MCP integration fixture now builds Contribution Lifecycle, Agreement Draft
and Project Decision against the same file-backed SQLite database and the same
runtime adapter instances.

## Runtime composition

- `CIApplication` retains its frozen registries and explicitly exposes the
  runtime dependencies used to build it.
- `QueryRegistry.definitions` is a read-only mapping, available only after
  freeze.
- `compose_unified_core_application` merges the complete component command
  and query inventories and rejects duplicate names.
- The composition requires identical UnitOfWorkFactory,
  ReadOnlySessionFactory, authorization resolver and lock backend factory
  instances across all component applications.
- One `build_ci_application` call creates the shared CommandRegistry,
  CommandDispatcher, QueryRegistry and QueryDispatcher.
- Audit routing uses the trusted `CommandExecutionContext.command_name`.
  It does not infer ownership from permission codes, which may be reused.
- The common repository bundle factory is used by the shared dispatcher;
  reviewed component handlers retain their already-injected domain repository
  factories.

## SQLite integration fixture

The MCP E2E test no longer instantiates the Agreement and Project Decision
unit-test fixtures with their own private databases. It seeds one file-backed
SQLite database and constructs all three component applications with the same
UOW, read-only session, authorization and lock adapters.

The same unified command endpoint is used by the MCP catalogue and the
authenticated Evidence upload registration callback.

The E2E suite exercises the 23-tool MCP catalogue, successful commands from all
three component slices, query routes, Evidence upload/register/attach, audit
persistence, ACL denial and inactive membership denial.

## Boundaries

- SQLite only. No MySQL DDL, migrations, adapters or tests.
- No production MCP allow-list changes.
- No changes to `main`.
- The legacy `compose_ci_application_surfaces` remains available for
  compatibility; the integrated MCP fixture uses the real shared dispatcher.
