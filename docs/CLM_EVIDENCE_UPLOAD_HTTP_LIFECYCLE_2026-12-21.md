# Authenticated Evidence upload HTTP lifecycle — 2026-12-21

## Purpose

Add a CI-only HTTP transport boundary for the existing server-side Evidence upload capability. This closes the transport gap between staged bytes and the trusted Core registration command without publishing an MCP business tool or enabling production upload deployment.

## HTTP contract

- `POST /evidence/uploads/{project_id}`
  - Requires the existing authenticated Bearer transport boundary and an authenticated `ActorContext`.
  - Accepts raw bytes as `application/octet-stream` and one `X-Evidence-Filename` header.
  - Enforces the 25 MiB request limit while streaming, validates the filename and content signature, then invokes the exact `evidence.upload` authorizer before storage staging.
  - Returns HTTP 201 with only an opaque, short-lived capability. It does not return a storage key, checksum, receipt, or Evidence metadata.
- `POST /evidence/uploads/{project_id}/register`
  - Requires the same authenticated actor and exact JSON shape `{"capability":"..."}`.
  - Rejects extra client fields, including owner, storage locator, checksum, and serialized UploadReceipt data.
  - Consumes the capability once, resolves the trusted UploadReceipt on the server, and dispatches the existing Core Evidence registration command.
  - Returns only the registered Evidence UUID.

The project identifier is UUIDv7 and is bound into the capability together with the authenticated actor. The Core authorizer remains authoritative for Project membership and the exact `evidence.upload` permission. Authentication alone does not grant upload permission.

## Failure and cleanup behavior

- Authentication, scope, malformed request, and upload-size failures are rejected before staging.
- Wrong actor, wrong Project, expired capability, and replay are rejected.
- If Core registration or its AuditEvent transaction fails after capability consumption, the service removes the staged object.
- When an expired capability is presented, the store removes it and the service attempts to delete its staged object; cleanup failure is surfaced only as an operator reconciliation error.
- If object cleanup also fails, the HTTP response is generic and the server emits an operator reconciliation error; the storage key is not returned to the client.
- The capability is consumed even when registration fails, so retry requires a new upload.

## Verification

`tests/mcp/test_evidence_upload_http.py` drives both HTTP routes through the authenticated ASGI middleware and a file-backed SQLite Evidence registration fixture. It verifies successful staging and registration, AuditEvent creation, actor/Project binding, replay rejection, ACL denial before staging, malformed payload rejection, size/content validation, and cleanup after a failed Core transaction.

The test uses the CI in-memory storage adapter and in-process capability store. It does not establish durable capability storage, external object storage, malware scanning, resumable uploads, rate limiting, or production deployment readiness.

## Explicitly out of scope

- No production MCP operation is published or allow-listed.
- No production upload route is enabled by the local runtime.
- No durable capability store or production object-storage adapter is selected.
- No MySQL schema, DDL, migration, workflow, or test is added or changed.
- No change to `main`; this work remains on the SQLite PR branch.
