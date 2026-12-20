# CLM — Evidence CI boundary audit

**Date:** 2026-12-20  
**Scope:** Evidence metadata visibility and relational boundaries in the SQLite CI reference.  
**Status:** Partial CI coverage complete; upload, attachment commands and binary-content delivery remain unimplemented.  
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

## 4. Upload and content delivery are not ready for implementation

The ACL and physical specification require:
- external protected object storage; only metadata and URI/key in the database;
- server-derived `owner_user_id`;
- MIME sniffing and allowlist enforcement, not trust in client MIME;
- upload-size enforcement under PT-07;
- SHA-256 digest as 32 binary bytes;
- authorization on every metadata/content request;
- short-lived content links only after `evidence.view` and parent visibility are checked;
- no network/file-storage I/O inside a retryable database transaction.

The current repository does not provide a resolved PT-07 byte limit and MIME allowlist, a selected storage provider contract, or an upload-service implementation. Therefore no upload handler is added and no file-size/MIME policy is invented. The eventual flow must stage and validate the binary object outside the command transaction, then pass a server-trusted upload receipt into a short metadata-registration transaction. Failure/cleanup semantics for staged orphan objects still need an explicit contract.

The ACL manifest currently marks role grants for `evidence.upload` and `evidence.attach_own` as candidate mappings. `evidence.view` has an approved own grant for CONTRIBUTOR; this does not imply broad Project-wide content visibility.

## 5. Attachment commands remain separate work

Not implemented:
- `evidence.attach_own`: must prove both the target ContributionInput and Evidence belong to the trusted Actor, and both belong to the same Project; it cannot inherit delegation from `contribution_input.create_for_other`;
- `measurement.evidence.attach`: separate permission and parent MeasurementRecord visibility;
- binary-content delivery behind `evidence.view`;
- audit events for upload and attachment commands.

Evidence metadata is immutable after upload (E-01). ContributionInput/Evidence links are immutable after creation (E-02). MeasurementRecord/Evidence link sets are immutable after measurement is fixed (E-03). No detach, metadata update, or destructive delete command is introduced.

## 6. Conclusion

The first safe increment is complete: Evidence metadata is exposed only as nested data under an authorized parent ContributionInput read, without exposing storage locators. Relational Project scope and link uniqueness are tested.

The upload, own-attach, measurement-attach and content-delivery paths remain explicit gaps. They must not be simulated by accepting client-supplied URI/key or client-declared MIME/size, and they must not be added to the production MCP allow-list.

## 7. Own Evidence attachment CI reference

Added a CI-only `evidence.attach_own` command reference. It requires the exact own-attachment permission, rejects delegated context, and checks within the command UnitOfWork that:
- the ContributionInput belongs to the trusted Actor's active ProjectParticipant;
- the Evidence belongs to the same Project and is owned by the trusted Actor;
- the pair is not already linked.

The link and success AuditEvent are committed atomically. Duplicate attachment returns `STATE_CONFLICT`. Tests cover own attachment, other participant's Input, another user's Evidence, cross-Project Evidence, duplicate link, missing permission, unsupported fields and audit rollback.

CI #566 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602919864.

This is a CI reference command only. It does not upload bytes, validate MIME/size, issue a content link, or authorize attachment to another participant's Input. `measurement.evidence.attach` remains separate and unimplemented.
