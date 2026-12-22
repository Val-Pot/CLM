# Evidence and Measurement — Domain Port and Application Lifecycle

**Status:** SQLite reference composition and E2E contracts.  
**Scope:** staged upload receipt registration, Evidence attachment to ContributionInput and MeasurementRecord, read projections, and parent-scoped access checks.  
**Not included:** production storage provider, production DB adapter, MySQL DDL/migrations/tests, production MCP publication.

## 1. Application composition

`build_evidence_measurement_application` is the adapter-neutral composition root for the Evidence/Measurement slice. It receives a `RepositoryBundleFactory`, UnitOfWork and read-only session factories, trusted authorization callbacks, receipt validation, and parent visibility/state policies.

The SQLite convenience adapter is injected by the caller. The composition itself does not import or select SQLite.

Commands:
- `evidence.register_upload`: accepts only a server-created trusted UploadReceipt. Binary staging occurs before the command; metadata and audit commit atomically.
- `evidence.attach_own`: attaches the actor's Evidence to their own active ContributionInput. Project and ContributionInput locks are acquired before validation and mutation.
- `measurement.evidence.attach`: attaches same-Project Evidence to a visible, attachable MeasurementRecord. Project and MeasurementRecord locks are acquired before validation and mutation.

Queries:
- `evidence.list_for_input`
- `evidence.list_for_measurement`

Both queries require Project-level `evidence.view` access and a separate parent-visibility check. Responses contain Evidence metadata only; storage provider and storage locator are never exposed.

## 2. Domain repository contracts

The Evidence read port now supports both ContributionInput and MeasurementRecord attachment projections. `get_attached_storage_locator` remains the narrow storage lookup used only after parent visibility and Evidence authorization checks. The write port contains receipt registration and attachment operations. Measurement reads remain in the MeasurementReadRepository.

The SQLite adapter implements these contracts with Project-scoped joins. Read-only bundles expose the projection method but not mutation methods. Write bundles use the active UnitOfWork; all metadata/link/audit writes for a command remain atomic.

## 3. Security and lifecycle invariants

1. Upload bytes are staged outside the database transaction. The command accepts only a receipt sealed by the active upload coordinator.
2. Evidence owner is the trusted ActorContext user; client payload cannot choose owner, storage key, MIME type, checksum or size.
3. Duplicate storage locators are rejected within a Project.
4. ContributionInput attachment requires actor ownership of both the Evidence and active input; delegated attachment is denied.
5. Measurement attachment requires same-Project Evidence, parent visibility, mutable Measurement state and an active non-delegated command context.
6. Binary access rechecks parent visibility and `evidence.view` for each request, then issues a short-lived provider capability. The storage locator is never returned by list queries.
7. Attachment queries verify parent existence and visibility before listing Evidence metadata.
8. Evidence metadata, attachment links and AuditEvent are committed in one command transaction. A failure rolls all three back.
9. SQLite tests establish reference behavior only. They do not establish production storage guarantees or MySQL concurrency behavior.

## 4. Acceptance coverage

The integrated test suite exercises:
- staged upload and trusted receipt registration;
- metadata and audit atomicity, duplicate locator rejection and staged-object cleanup;
- actor-owned input attachment and measurement attachment;
- cross-Project and foreign-owner rejection;
- immutable MeasurementRecord rejection and duplicate attachment;
- read projections for both parent types;
- parent visibility and Evidence ACL re-check before binary access;
- injected repository factory composition and rollback.

## 5. Production boundary

The composition is not a production runtime or transport. Production storage, token identity, database adapters, concurrency semantics, public DTOs and release allow-lists remain separately gated. No MCP tool is published by this block.
