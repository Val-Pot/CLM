# CLM Command Layer — Python CI harness

**Date:** 2026-12-19  
**Status:** CI-ONLY TEST IMPLEMENTATION  
**Runtime status:** Not production code; no deployment or runtime placement decision is implied.

## Purpose

The Python package under `tools/command_layer/` is an executable test harness for validating Command Layer orchestration contracts in GitHub Actions. It exists only to support automated tests at different levels while production architecture and runtime technology remain undecided.

## Implemented slices

### Command orchestration

- Trusted actor context is passed separately from command payload.
- A command must declare a non-empty Project ID and explicit permission.
- One command executes inside one injected Unit of Work.
- Project anchor acquisition is the first business lock.
- Current Project-scoped authorization is evaluated after the Project anchor.
- Command execution and success AuditEvent append occur in the same Unit of Work.
- Authorization failure prevents command execution and audit append; the Unit of Work rolls back.
- Stable error codes are represented by `CommandError`.

### PT-03 lock plan

- Requires at least one Project anchor for a Project-scoped write command.
- Deduplicates and sorts Project anchors by canonical 16-byte UUID value.
- Enforces the typed-resource whitelist and global order:
  ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord →
  VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry →\n  WorkLogCorrection → WorkLogCorrectionReviewerAssignment → WorkLogCorrectionReviewItem →\n  ReviewLockRegistry → ProjectParticipant → ProjectRoleAssignment.\n- Sorts resource IDs by canonical 16-byte binary value within each type.
- Deduplicates identical (type, ID) lock requests.
- Validates the complete lock set before acquiring the first lock, avoiding partial acquisition caused by an invalid later resource.
- Does not add Allocation or AllocationLine to the persistent PT-03 resource whitelist.
- Acquires one complete plan once per command transaction; callers cannot append a later, potentially out-of-order lock set.

## Deliberate limits

- The harness uses dependency-injected protocols and test doubles; it does not connect to SQLite or MySQL.
- It does not implement real SQL transactions, row locks, isolation levels, deadlock retry, or concurrency guarantees.
- It models the lock order but does not prove that a future production adapter issues the corresponding SQL in the same order.
- ACL policy data and Allocation permissions are not invented.
- No Allocation or Contribution business command is implemented.
- No HTTP, MCP, PHP, deployment, or production adapter is created.
- No MySQL DDL or migration is created or modified.

## Tests

Run:

`python -m compileall -q tools/command_layer tests/command_layer`

`python -m unittest discover -s tests/command_layer -p 'test_*.py' -v`

The lock tests cover Project-first order, cross-Project sorting, the complete PT-03 plus correction/reviewer lock order, within-type binary sorting, deduplication, unknown-type rejection, malformed IDs, missing Project anchors, full-plan prevalidation and single-plan enforcement.

### ACL manifest permission catalog adapter

- Added a read-only adapter for `config/acl/acl-manifest.v1.json`.
- Command declarations must use an exact, case-sensitive registered permission code.
- The declared command scope must match the manifest scope; `BOTH` is accepted for either supported scope.
- Unknown codes and scope mismatches are rejected before opening the Unit of Work.
- The adapter exposes only permission registration and scope. It does not interpret candidate role grants as effective grants and does not replace the injected runtime `AuthorizationGuard`.
- The current Command Handler harness is Project-scoped. Workspace command execution is not implemented by this slice.
- Allocation permissions remain unresolved and are not introduced by this adapter.

### Transactional command and audit atomicity

- Added a transactional in-memory test double with isolated per-transaction state.
- A successful command commits its business write and success AuditEvent together.
- A domain exception after a business write discards the write and leaves no AuditEvent.
- An AuditEvent writer exception after appending to the transaction-local audit collection discards both the audit row and the earlier business write.
- ACL denial leaves both collections unchanged.
- These tests validate the handler/UoW contract using a test double; they do not prove database transaction behavior, durability, isolation, or InnoDB correctness.

## Next test slices

1. Add domain command models for Project lifecycle, Allocation and Contribution recognition, keeping unresolved Allocation ACL decisions explicit.
2. Add MySQL 8.4 integration tests only when a canonical approved schema and safe test fixture are available.
3. Add two-session InnoDB concurrency tests before making any race-safety claim.

## Interpretation of CI results

A passing run proves only that this Python harness satisfies the tests implemented for it. It does not prove that a future production Command Layer has the same behavior, nor that SQLite behavior predicts MySQL/InnoDB locking behavior.
