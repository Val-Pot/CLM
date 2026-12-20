# Command Transaction Integrity Audit — SQLite CI Reference

## Scope and verdict

This audit checks that application mutations which are composed as one command are committed or rolled back as one SQLite transaction. It covers the persistence-neutral Command Layer and the currently implemented CI application slices.

SQLite is the reference test adapter only. This document does not establish MySQL/InnoDB lock behavior, serializable execution, deadlock recovery, or concurrent uniqueness guarantees.

## Transaction contract

The shared command pipeline performs the following operations inside one Unit of Work:

1. Acquire Project serialization anchors.
2. Resolve authorization and acquire typed resource locks.
3. Execute the named handler.
4. Append the success AuditEvent through the configured audit writer.
5. Commit the Unit of Work.

A command handler does not own commit/rollback. If authorization, handler, audit writer, or commit fails, the Unit of Work exits without a successful commit and rolls back its writes. A successful audit record is therefore in the same transaction as the business mutation, not a separate best-effort write.

## Verified command groups

| Command group | Atomic state covered | Executable evidence |
|---|---|---|
| ContributionInput create-own | Input, profile assignment, input value, success audit | `tests/contribution_input_create_own_contract_test.py` |
| Evidence upload registration | Evidence metadata and success audit in DB; staged object cleanup when registration fails | `tests/evidence_registration_contract_test.py`, `tests/evidence_upload_boundary_contract_test.py` |
| Contribution recognition | Contribution, source rows, success audit | `tests/contribution_recognition_command_contract_test.py` |
| Recognition with initial valuation and posting | Contribution, source rows, initial valuation, ledger posting and both success audit events | `tests/ledger_posting_correction_contract_test.py` |
| Valuation create/supersede/withdraw | Valuation lifecycle and audit; rollback on audit failure | `tests/contribution_recognition_command_contract_test.py` |
| Verification and Acceptance | New record, predecessor supersession, history and audit | `tests/contribution_review_command_contract_test.py` |
| ProjectDecision create/supersede/acknowledgement | Decision, participant snapshot, idempotency/history records and audit | `tests/project_decision_application_contract_test.py`, `tests/project_decision_mutation_reference_test.py` |
| Ledger correction | Reversal entry, optional replacement entry, correction row and audit | `tests/ledger_posting_correction_contract_test.py` |
| Contribution supersession/withdrawal | Contribution status transition, reversal/correction rows, successor posting and audit | `tests/ledger_posting_correction_contract_test.py` |
| Shared Unit of Work | Handler/audit failure rollback and commit-time deferred-constraint failure rollback | `tests/command_layer_core_test.py` |

## Added regression coverage in this audit

- A deferred SQLite foreign-key constraint is violated only at commit time. The pipeline returns a sanitized application error, and both the business row and audit row are absent after rollback.
- A LedgerCorrection audit failure rolls back the reversal entry, replacement entry, correction record and audit write together. The original LedgerEntry remains unchanged.
- The existing command-level tests continue to verify rollback for ContributionInput, Evidence, recognition, review supersession and ProjectDecision supersession.

## Evidence upload boundary

Evidence bytes are staged outside the database transaction. The metadata registration and its success AuditEvent are atomic in the database. If registration fails, the upload coordinator attempts to delete the staged object. If cleanup itself fails, an operator-facing cleanup error carries the orphan storage key; this is a cross-system compensation path, not a distributed ACID transaction.

## Failure and audit semantics

- Authorization denial occurs before the business handler and success audit callback.
- Handler or audit failure does not commit business writes.
- Commit-time constraint failure does not leave business or audit rows committed.
- A successful business mutation and its success AuditEvent are committed together in the covered command compositions.
- A durable security-event stream for rejected attempts is not implemented by this CI reference.
- Tests prove the listed scenarios, not every possible injected failure point in every command.

## Explicit limits / next-stage work

1. SQLite tests do not prove concurrent execution, lock ordering under real contention, deadlock handling, or InnoDB current-read semantics.
2. SQLite commit and rollback behavior is not a substitute for MySQL 8.4 transaction tests.
3. Evidence storage cleanup is compensating behavior; a process crash between staging and cleanup can leave an orphan requiring reconciliation.
4. The current CI application compositions are reference fixtures, not a deployed production service.
5. The audit does not claim that every possible command has an exhaustive fault-injection matrix.

## Acceptance

The SQLite transaction-integrity reference is covered by the executable tests listed above. The new commit-time rollback and LedgerCorrection audit-failure cases are required regression tests. Production transaction/concurrency acceptance remains a separate MySQL 8.4 stage and is intentionally not performed here.
