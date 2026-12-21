# Durable Evidence upload infrastructure — 2026-12-21

## Scope

This block replaces the in-process-only capability registry for the durable CI/reference composition with a file-backed SQLite registry and a local filesystem object adapter. The business CLM schema remains unchanged. The infrastructure registry is a separate SQLite database owned by the upload subsystem.

It does not introduce MySQL DDL, migrations, production MCP tools, or production HTTP deployment.

## Durable capability registry

\`SQLiteUploadCapabilityStore\` stores only a SHA-256 hash of the opaque capability. The raw token is returned once to the authenticated caller and is not persisted.

The registry stores the actor UUID, Project UUID, storage provider/key, filename, MIME type, byte count, SHA-256 checksum, expiry, and lifecycle status. It is created in a private directory and the database file is restricted to owner read/write permissions.

Lifecycle:
- \`STAGED\`: file is durably written and capability can be consumed.
- \`REGISTERING\`: capability has been atomically consumed; a bounded registration lease protects an in-flight Core command.
- \`REGISTERED\`: Core Evidence registration returned successfully.
- \`CLEANUP_PENDING\`: expiry, abandoned registration, or failed registration requires object cleanup.
- \`CLEANED\`: object cleanup completed.

Consumption uses a SQLite \`BEGIN IMMEDIATE\` transaction, deletes the capability row exactly once, and moves the object to \`REGISTERING\`. Actor or Project mismatch does not consume the capability. A new process can restore a trusted receipt from the private registry metadata using the active coordinator's seal; no client-supplied receipt is accepted.

## Local filesystem object adapter

\`FilesystemEvidenceStorage\` uses server-generated fixed-format storage keys only. It:
- rejects traversal and all keys outside \`evidence/{32 lowercase hex characters}\`;
- refuses symlinked Evidence directories and symlink object reads/deletes;
- writes to an exclusive temporary file with mode 0600, fsyncs it, and atomically publishes it without overwriting an existing object;
- uses private 0700 directories;
- supports bounded reads and idempotent deletion.

The adapter is a durable local filesystem implementation, not an S3-compatible/cloud object-storage adapter. Deployment still needs a separately reviewed storage provider, backup/retention policy, malware scanning, and operational secrets/configuration.

## Cleanup and crash recovery

\`EvidenceUploadCleanupWorker\`:
1. queues expired \`STAGED\` objects and abandoned \`REGISTERING\` objects whose lease elapsed;
2. claims due cleanup jobs under a SQLite write transaction;
3. checks the authoritative Core Evidence reference before deletion;
4. retains and marks an object \`REGISTERED\` if Core already references it;
5. otherwise deletes the object and marks it \`CLEANED\`;
6. retains failed jobs with exponential retry delay, capped at one hour.

The Core-reference callback is mandatory. It protects the cross-database crash window where Core registration committed but the upload registry did not yet record \`REGISTERED\`. A production composition must implement that callback as an authoritative lookup in the same canonical Evidence repository used by registration.

The registration lease is 30 seconds minimum and 300 seconds by default. Production composition must choose a lease longer than the maximum expected registration transaction or implement lease renewal.

## Tests

\`tests/mcp/test_durable_evidence_upload.py\` covers:
- capability consumption after constructing a new coordinator/store (restart simulation);
- hash-only token persistence and private DB/file permissions;
- wrong actor and Project binding;
- concurrent double-consumption with exactly one winner;
- expiration and janitor cleanup;
- preservation when Core already references the object;
- registration failure cleanup;
- durable retry after a transient filesystem deletion failure;
- path traversal and symlink-directory rejection;
- bounded object read and private file mode.

The suite runs in the SQLite schema validation workflow. It does not alter the canonical CLM SQLite business schema or MySQL artifacts.

## Not production-ready

- No S3/MinIO adapter or cloud object storage is implemented.
- No background scheduler/daemon is wired into the application runtime; the cleanup worker is an explicit callable that an operational scheduler must invoke.
- The Evidence-reference callback is injected and must be bound to the authoritative Core repository by the eventual application composition.
- No malware scanning, content disarm/reconstruction, upload rate limiting, quotas, or resumable/multipart uploads.
- No production HTTP endpoint or MCP operation is enabled or allow-listed.
