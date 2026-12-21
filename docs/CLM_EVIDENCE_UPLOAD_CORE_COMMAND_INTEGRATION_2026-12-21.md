# Evidence upload through the Core CommandEndpoint — 2026-12-21

## Delivered

The durable upload runtime now has a Core-bound composition path:
`create_core_command_evidence_upload_runtime`.

It composes the upload runtime with the existing Core command pipeline:

1. The runtime creates its own `FilesystemEvidenceStorage` and
   `EvidenceUploadCoordinator`.
2. `RegisterEvidenceUpload` receives the coordinator's exact
   `receipt_is_trusted` validator. A receipt from another coordinator or a
   client-supplied metadata object is not accepted.
3. The server-owned command registry contains only
   `evidence.upload.register`, with the fixed `evidence.upload` permission.
4. Pre-staging authorization uses `EvidenceUploadAuthorizer` and the injected
   trusted ACL resolver.
5. Registration dispatches a `CommandRequest` through the real
   `CommandEndpoint`; the shared Core pipeline owns authorization, lock plan,
   Unit of Work, Evidence metadata INSERT, and audit event in one transaction.
6. The janitor's reference check reads the canonical Core SQLite `evidence`
   table read-only.

## End-to-end coverage

`tests/mcp/test_evidence_upload_core_command_integration.py` uses a file-backed
SQLite business database and exercises the actual HTTP routes and Core
CommandEndpoint. It checks:

- upload capability is opaque; storage locator is not returned to the client;
- successful registration creates the canonical Evidence row and
  `EVIDENCE_UPLOADED` audit event;
- the object remains on local storage and is found by the authoritative Core
  reference lookup;
- capability replay is denied;
- ACL denial happens before any file is staged;
- audit failure rolls back Evidence metadata and removes the staged object;
- janitor starts and stops under the ASGI application lifespan.

## Boundaries

- This is still the SQLite CI/reference runtime, not a production deployment.
- The host supplies its trusted ACL resolver, Unit of Work factory, lock
  backend, IDs, and clock. No caller-supplied registration callback is used.
- The command registry created by this composition contains only the Evidence
  upload registration command; it does not enable the 23 MCP business tools.
- Local filesystem storage remains local filesystem storage, not S3/MinIO.
- No MySQL schema, DDL, migrations, or workflows are touched.
- Malware scanning, quotas, rate limiting, retention/backup policy, and
  production process supervision remain outside this block.
