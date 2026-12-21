# CLM — Evidence CI boundary audit

**Date:** 2026-12-20  
**Scope:** Evidence metadata visibility and relational boundaries in the SQLite CI reference.  
**Status:** Metadata visibility, own-attachment, provider-neutral upload validation/staging, transactional metadata registration, MeasurementRecord attachment and per-request binary-access authorization CI contracts are covered. Durable orphan cleanup and a real storage provider remain unimplemented.  
**Boundary:** This audit does not approve production storage, change schema/migrations/seeds, or add MCP tools.

## 1. Existing data model

The SQLite reference schema contains:
- `evidence`: Project-scoped metadata, owner, type, storage provider, protected URI/key, filename, MIME, size, description, timestamp and optional 32-byte SHA-256 checksum;
- `contribution_input_evidence`: Project-scoped link between an Evidence record and a ContributionInput;
- `measurement_evidence`: separate Project-scoped link between Evidence and MeasurementRecord.

Both link tables use composite Project-scoped foreign keys to the parent and Evidence. ContributionInput/Evidence and MeasurementRecord/Evidence pairs are unique. The schema therefore prevents cross-Project links and duplicate pairs.

## 2. Parent-authorized metadata visibility

The CI ContributionInput Query read models now include nested Evidence metadata:
- Evidence ID;
- evidence type;
- filename;
- MIME type;
- size;
- description;
- creation timestamp.

Metadata is returned only for Evidence linked to an Input already included by the own-Input or Project-Input Query. No standalone Evidence catalogue/search was introduced.

The read model does **not** return:
- storage provider;
- URI or storage key;
- checksum;
- upload credentials or signed URL.

This follows the ACL distinction: metadata visibility follows the permitted parent ContributionInput; binary content separately requires `evidence.view`. Knowing an `evidence_id` or a storage key is not authorization.

The own-Input query now filters to the Actor's currently active ProjectParticipant row. Rejoining with a new ProjectParticipant does not restore visibility to Inputs submitted under a previous participation row.

## 3. CI tests and evidence

Tests cover:
- own-Input metadata visibility without cross-participant Evidence leakage;
- Project-Input metadata visibility under the separate Project permission;
- nested metadata fields and omission of URI/key;
- cross-Project link rejection by composite foreign keys;
- duplicate ContributionInput/Evidence link rejection;
- old participation history remaining hidden after a user rejoins under a new ProjectParticipant.

CI:
- Run #563 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602729083.
- Commit: `32226366c97fb5fb9a93a696b33dc16eb5dce56a`.
- Run #562 FAILED before the fixture correction because the test checksum literal was accidentally encoded as a multi-byte string rather than a 32-byte BLOB. The fixture now uses `bytes([1]) * 32` / `bytes([2]) * 32`; #563 passed the full workflow.

## 4. Upload policy and provider-neutral staging boundary

PT-07 is resolved in the physical decision register (USER APPROVED; OPERATIONAL DEFAULT APPROVED):
- maximum upload size: **25 MiB**;
- allowed detected formats: **PDF, JPEG, PNG and WebP**;
- MIME is determined server-side from file content, not accepted from client headers or filename;
- archives and executable files are prohibited;
- SHA-256 is mandatory;
- URI/storage-key normalization is mandatory.

The storage provider is not selected. The CI reference therefore defines a provider-neutral storage adapter contract and an in-memory fake only; it does not select or deploy an object-storage product.

The new CI upload boundary:
- validates non-empty bytes and the 25 MiB ceiling before storage I/O;
- sniffs PDF/JPEG/PNG/WebP signatures and rejects unknown content (including common archive/executable signatures);
- derives a safe display filename, an opaque server-generated key and SHA-256;
- calls the exact upload authorization callback before staging;
- stages bytes outside the DB registration callback and passes a server-sealed receipt containing provider, key, detected MIME, byte count and checksum;
- invokes registration only after successful staging; on registration failure it attempts staged-object cleanup.

A cleanup failure is surfaced with the staged key for operator handling. **A durable orphan-cleanup outbox/reconciler is not yet implemented**; this remains an operational gap and must be resolved before production storage is connected. The CI fake is not a production adapter.

The registration callback contract is deliberately narrow: it owns a short atomic metadata + AuditEvent transaction and derives owner_user_id from the trusted Actor. That transactional registration command is implemented and covered by CI. Production binary delivery is not implemented. No storage I/O belongs inside a retryable DB transaction.

Binary content still requires a separate evidence.view authorization check and parent visibility on every request; short-lived links may be issued only after those checks.
## 5. Attachment and content-access boundaries

Implemented as CI-only references:
- `evidence.attach_own`: own Input + own Evidence, with atomic link and AuditEvent;
- `measurement.evidence.attach`: separate permission, parent visibility and MeasurementRecord mutability checks, with atomic link and AuditEvent;
- binary access policy: separate `evidence.view` authorization and parent visibility checked for each request before provider access.

Not implemented:
- production storage provider or real signed-URL delivery;
- durable orphan-cleanup outbox/reconciliation;
- production wiring of parent visibility and ACL adapters;
- production command registration or MCP allow-list entries.

Evidence metadata remains immutable after upload (E-01). ContributionInput/Evidence links are immutable after creation (E-02). MeasurementRecord/Evidence link sets are immutable after measurement is fixed (E-03). No detach, metadata update, or destructive delete command is introduced.

## 6. Conclusion

The SQLite CI reference now covers nested metadata visibility, relational Project scope, own Evidence attachment, provider-neutral upload validation/staging, transactional metadata registration, MeasurementRecord attachment and per-request binary-access authorization boundaries.

The CI fake is not a production storage adapter. No schema, migration, seed, production endpoint, or MCP allow-list changes were made. Production storage must not be connected until the provider, durable orphan cleanup, real parent visibility/ACL adapters, and short-lived access semantics are implemented and reviewed.

## 7. Own Evidence attachment CI reference

Added a CI-only `evidence.attach_own` command reference. It requires the exact own-attachment permission, rejects delegated context, and checks within the command UnitOfWork that:
- the ContributionInput belongs to the trusted Actor's active ProjectParticipant;
- the Evidence belongs to the same Project and is owned by the trusted Actor;
- the pair is not already linked.

The link and success AuditEvent are committed atomically. Duplicate attachment returns `STATE_CONFLICT`. Tests cover own attachment, other participant's Input, another user's Evidence, cross-Project Evidence, duplicate link, missing permission, unsupported fields and audit rollback.

CI #566 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602919864.

This is a CI reference command only. It does not upload bytes, issue a content link, or authorize attachment to another participant's Input. `measurement.evidence.attach` remains separate and unimplemented. The provider-neutral upload validation/staging contracts are covered separately in `tests/evidence_upload_boundary_contract_test.py`.

## 8. Trusted upload registration CI reference

Added a CI-only `evidence.register_upload` command handler. It accepts exactly one server-created `UploadReceipt`, verifies the receipt seal against the upload coordinator, validates the canonical generated storage key and immutable metadata, and rejects duplicate storage locators.

A separate `EvidenceUploadAuthorizer` performs the exact `evidence.upload` ACL check before any staging I/O, using the shared `AuthorizationGuard` and a Project anchor. Registration rechecks the permission through the normal Command Dispatcher. Delegated upload is denied. The owner is always derived from the trusted ActorContext.

The command writes the Evidence metadata row and the `EVIDENCE_UPLOADED` AuditEvent in the same Unit of Work. Tests cover successful registration, server-derived ownership, pre-staging denial, forged receipts, extra client fields, duplicate locator, storage-before-registration ordering, and rollback/cleanup when audit insertion fails.

The CI reference remains provider-neutral and uses only the in-memory storage fake. It does not create a production endpoint, storage provider, schema change, migration, seed, or MCP allow-list entry. Durable cleanup reconciliation for a staged object whose deletion fails remains open. Binary content delivery remains separate and requires `evidence.view` plus parent visibility.

## 9. MeasurementRecord Evidence attachment CI reference

Added a separate `measurement.evidence.attach` handler reference. It does not reuse `evidence.attach_own` and does not inherit ownership restrictions from that command. The command:
- requires the separate `measurement.evidence.attach` permission through the shared Command Dispatcher;
- checks that the MeasurementRecord and Evidence are both in the command Project;
- invokes an explicit parent-visibility policy adapter (the handler does not infer `measurement.view` from the attach permission);
- invokes an explicit MeasurementRecord mutability adapter; a fixed MeasurementRecord rejects changes to its Evidence set;
- rejects delegated execution and duplicate links;
- writes the `measurement_evidence` link and its `EVIDENCE_ATTACHED_TO_MEASUREMENT` AuditEvent in the same command transaction.

The CI test exercises same-Project linking, cross-Project denial, parent visibility denial, immutable MeasurementRecord denial, duplicate rejection and audit output. No schema, migration, seed or MCP allow-list changes were made.

## 10. Binary Evidence access policy boundary

Added a provider-neutral `EvidenceContentAccess` service reference. Each access request:
- requires a linked Evidence object under a named ContributionInput or MeasurementRecord in the current Project;
- checks visibility of that exact parent;
- invokes the separate `evidence.view` authorization callback on every request;
- only then asks the provider adapter for a short-lived read-only access descriptor (CI TTL constrained to 1–300 seconds).

The storage key is not returned in the access grant. The CI provider fake returns a non-routable `ci-private://` descriptor and is not a signed URL implementation. Real signed URL issuance, revocation semantics, provider credentials and durable cleanup remain unimplemented. Permission to attach Evidence does not imply permission to retrieve its binary content.

## 11. VerificationRecord and Acceptance command references

Added CI-only contribution_input.verify and acceptance.decide handlers in tools/command_layer/contribution_review.py. Both are registered in the frozen test CommandRegistry and execute through the shared CommandDispatcher, AuthorizationGuard, Project anchor and UnitOfWork pipeline.

The command contracts:
- require their own exact permissions (contribution_input.verify and acceptance.decide);
- derive the reviewer identity from trusted ActorContext and the active ProjectParticipant; request payloads cannot supply reviewer, Project, status or timestamp fields;
- reject self-verification and self-acceptance, cross-Project Inputs, inactive owners/reviewers, delegated execution and unsupported payload fields;
- keep Verification and Acceptance independent; a positive Verification does not create an Acceptance;
- preserve immutable result history. A current result cannot be overwritten: replacement must explicitly name the current record, which is superseded in the same UnitOfWork as insertion of the new version;
- require Acceptance only when the linked AgreementContributionRule says acceptance_required=1; when a rule is linked but does not require Acceptance, the command rejects the decision;
- write the result row and its AuditEvent in one transaction.

The new shared-pipeline contract suite covers exact-permission denial, owner self-review denial, cross-Project isolation, independent Verification and Acceptance, explicit supersession, stale/wrong supersession targets, payload field injection and audit failure rollback (including rollback of the supersede status transition).

This is a SQLite CI reference, not production command registration. The older tests/contribution_review_commands_smoke.py remains as a legacy SQL probe and is not treated as proof of the shared Command Layer contract. No schema, migration, seed, production endpoint, MCP allow-list or MySQL implementation was changed.
