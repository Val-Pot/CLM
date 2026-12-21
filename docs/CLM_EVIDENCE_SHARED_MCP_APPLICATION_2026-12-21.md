# Evidence upload in the shared authenticated MCP/Core application — 2026-12-21

## Delivered

The SQLite CI catalogue application now mounts the durable Evidence upload HTTP routes in the same authenticated ASGI application that serves the 23 fixed MCP business tools.

The integration uses one trusted upload coordinator across both sides of the boundary:

1. The Evidence upload coordinator is created before the Contribution Lifecycle Core application.
2. The Core `evidence.upload.register` handler is built with that coordinator's `receipt_is_trusted` validator.
3. The upload runtime receives the same coordinator, so staged receipts are accepted by the already-composed Core command handler.
4. Pre-staging authorization uses `EvidenceUploadAuthorizer` backed by the same Unit of Work factory, trusted ACL resolver, and lock backend as the Contribution Lifecycle application.
5. Registration dispatches through the existing Contribution Lifecycle `CommandEndpoint`; it does not create a parallel command registry or a second Evidence registration handler.
6. The ASGI app mounts upload routes alongside MCP and supervises the durable cleanup janitor in the same lifespan.
7. The authenticated HTTP boundary resolves the same request-scoped actor for both upload routes and MCP requests.

## End-to-end verification

The expanded `test_mcp_catalog_real_sqlite_core_e2e.py` test drives:

- MCP `contribution_input.create_own`;
- authenticated binary upload over HTTP;
- one-time capability registration through the existing Core CommandEndpoint;
- Evidence metadata and durable local object persistence in the same canonical SQLite Core database/runtime;
- MCP `evidence.attach_own` against the newly registered Evidence;
- replay rejection for the consumed capability.

The test asserts that the client receives no storage locator, that the registered Evidence belongs to the authenticated actor and Project, and that the attachment row references the newly registered Evidence.

## Boundaries

- SQLite CI/reference integration only; no production MCP allow-list changes.
- The 23-tool catalogue remains unchanged.
- Evidence upload remains an authenticated HTTP capability flow, not a 24th client-callable MCP tool.
- The separate upload capability registry remains infrastructure SQLite, not part of the canonical business schema.
- Local filesystem storage remains the adapter in this block.
- No MySQL DDL, migrations, or tests are introduced.
- No changes to `main`.
