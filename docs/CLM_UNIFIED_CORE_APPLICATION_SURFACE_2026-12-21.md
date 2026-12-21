# Unified Core application surface — 2026-12-21

## Purpose

The MCP catalogue previously depended on a hard-coded mapping from each operation to one of three application objects. This made the transport aware of internal application partitioning and forced the Evidence upload registration callback to know the Contribution Lifecycle component.

## Implemented

- Added `compose_ci_application_surfaces`, which combines reviewed component command definitions into one immutable command registry.
- Added one delivery-facing CommandEndpoint and QueryEndpoint. The endpoints route each named operation to its owning component endpoint.
- Query names must be explicitly supplied by the composition root and must be present in exactly one component.
- Duplicate command names, duplicate query ownership, missing endpoints, and unknown operations fail closed.
- The fixed 23-operation MCP catalogue can now consume one unified application surface. The legacy three-component mapping remains supported for compatibility.
- Evidence upload registration now targets the same unified Core endpoint used by the MCP catalogue.
- The real SQLite MCP E2E suite now runs through the unified application surface and verifies the combined command inventory.

## Important transaction boundary

This block unifies the application/transport surface; it does not yet merge the component CommandDispatchers into one dispatcher. Existing component endpoints remain responsible for their own command transactions, authorization, locks, and audit. The current CI E2E fixture still uses isolated SQLite databases for its component-specific fixtures. Therefore this PR does not claim cross-component transactions or a single canonical database.

The next persistence/runtime block must consolidate the fixture and runtime onto one canonical SQLite database, then replace the routed facade with a single CommandRegistry/CommandDispatcher and a command-name-routed audit writer. That refactor must preserve every command's reviewed ACL, lock plan, repository bundle, and audit semantics.

## Security and compatibility

- No new command definitions or permissions are introduced by the composition function.
- All command handlers and permission codes come from frozen, reviewed component registries.
- Query access resolvers remain owned by the component that defines each query.
- MCP remains at 23 client-callable tools. The server-trusted Evidence upload registration operation is not exposed as a client tool.
- Production allow-list is unchanged.
- SQLite only. No MySQL DDL, migrations, or engine tests.
- No changes to `main`.
