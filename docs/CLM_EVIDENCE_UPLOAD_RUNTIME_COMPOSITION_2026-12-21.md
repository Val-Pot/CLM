# Durable Evidence upload runtime composition — 2026-12-21

## Scope

This block connects the durable upload infrastructure to an explicit ASGI
application lifecycle. It remains a CI/reference composition boundary. It does
not enable the routes in the default MCP server or publish production MCP tools.

## Runtime composition

`tools/mcp_server/evidence_upload_runtime.py` provides
`create_durable_evidence_upload_runtime`. The factory composes:

- `FilesystemEvidenceStorage` for durable local file objects;
- `EvidenceUploadCoordinator` and the one-time capability service;
- a separate file-backed SQLite upload registry;
- `SQLiteEvidenceReferenceLookup`, which opens the canonical Core SQLite file
  read-only and checks the `evidence` table by provider and storage locator;
- the durable cleanup worker;
- the authenticated HTTP adapter with explicit Core authorization and
  registration callbacks.

The upload registry path is rejected if it is the same file as the Core DB.
A missing Core DB fails construction. A missing or incompatible Evidence table
raises during lookup; it is never interpreted as “not referenced”.

## Worker lifecycle

`ManagedEvidenceUploadJanitor` runs the worker in a supervised daemon thread.
The opt-in mount helper wraps the host ASGI lifespan: it starts the janitor
after host startup and stops/joins it before host shutdown completes. Worker
exceptions are logged and left to the durable retry queue.

The worker runs immediately on startup, then at the configured interval.
Shutdown has a bounded wait and raises if the worker cannot stop cleanly.

## Safety boundary

- Routes are mounted only when a caller explicitly invokes the mount helper.
- Core authorization and Evidence registration remain injected trusted adapters.
- The authoritative reference lookup is built from the canonical Core SQLite
  database path; callers cannot substitute a permissive predicate.
- The registry remains a separate infrastructure database.
- SQLite only. No MySQL DDL, schema, migrations, or workflows are added.
- This is local filesystem storage, not S3/MinIO/cloud object storage.

## Remaining work

The runtime factory does not invent a Core command adapter. The host must pass
the existing trusted Evidence upload ACL check and the real Core Evidence
registration command as `authorize` and `register`. Production deployment
still requires operational policy for malware scanning, quotas, rate limiting,
retention, backup/restore, storage capacity, and process supervision.
