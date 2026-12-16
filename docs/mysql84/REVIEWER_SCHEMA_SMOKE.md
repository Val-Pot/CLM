# MySQL 8.4 Reviewer schema smoke

Date: 2026-12-16  
Branch: `physical/mysql-design`  
Workflow: `.github/workflows/mysql84-reviewer-schema-smoke.yml`

## Scope

This is a disposable MySQL 8.4 engine test of a deliberately limited DDL slice, not a production migration and not the full CLM schema. It executes the Reviewer-assignment schema fixture for:

- Project;
- ProjectParticipant;
- WorkItem;
- WorkLog;
- WorkLogCorrection;
- WorkLogCorrectionReviewerAssignment.

The test runs in a fresh GitHub Actions MySQL service container. It does not connect to an external or user database.

## Executed result

CI workflow run **#1**, run ID **49889189544**, commit `7f76e0301067333c40eb0036a10effeee6015a2c`: **SUCCESS**.

Actual server reported by the test: **MySQL 8.4.13**.

DDL creation and positive fixture seed passed. Expected positive fixture counts:

| Entity | Rows |
|---|---:|
| Projects | 2 |
| ProjectParticipants | 4 |
| WorkLogs | 4 |
| WorkLogCorrections | 3 |
| ReviewerAssignments | 4 |
| Active ReviewerAssignments | 2 |
| Revoked historical assignments | 2 |

Each of the two corrections with active assignments has exactly one active row.

Metadata assertions passed:
- every CHECK constraint in this fixture is enforced;
- `active_correction_id` is a STORED generated column;
- the unique key on `active_correction_id` exists.

Negative assertions passed by observing the expected MySQL errors:
- duplicate active ReviewerAssignment: **1062** (duplicate key);
- partial revocation metadata: **3819** (CHECK);
- revocation timestamp not later than assignment: **3819** (CHECK);
- ReviewerAssignment with a Correction from another Project: **1452** (FK);
- WorkLogCorrection with a replacement WorkLog from another Project: **1452** (FK).

The final SQL marker was `MYSQL84_REVIEWER_SCHEMA_SMOKE=PASS`.

## What this proves

The tested MySQL 8.4.13 engine accepts this exact DDL subset and enforces the generated-column unique active-assignment pattern, the declared CHECK constraints, and the tested composite Project-scope FKs. The positive and negative fixtures execute on InnoDB, rather than being inferred from SQLite behavior.

## What this does not prove

- It is not the complete CLM MySQL DDL and does not validate all 54 canonical SQLite tables.
- It does not implement or test command/service authorization, Reviewer role eligibility, actor permissions, AuditEvent atomicity or CO-02 conflict-of-interest checks.
- It does not test concurrent Reviewer assignment/reassignment, isolation behavior, deadlocks, Project serialization-anchor locking or rollback across multi-command workflows.
- It does not validate production migrations or generated-column designs outside this fixture.

The next MySQL engine gate remains the complete DDL migration set, followed by multi-connection transaction/concurrency tests. No external database was used.


## Concurrent active-assignment race

A second MySQL 8.4.13 run added a two-session race against the same Correction. Session A inserted an active assignment and held its transaction open. Session B attempted a different active assignment for that same Correction while A's unique-key lock was held. After A committed, B received the expected duplicate-key error **1062**. A final query confirmed exactly one active row, the one committed by A.

CI workflow run **#3**, run ID **49889671152**, commit `0ab87a0e2d8717a49d80bb9a6c698a15f7688e9f`: **SUCCESS**. Markers:
- `MYSQL84_REVIEWER_SCHEMA_SMOKE=PASS`
- `MYSQL84_CONCURRENT_ACTIVE_ASSIGNMENT=PASS`

This proves the tested unique generated-column key prevents two concurrent active assignments in this fixture. It does not prove the wider Project-anchor lock order, Reviewer eligibility/ACL, assignment replacement atomicity, or concurrent role/membership revocation.


## Replacement rollback atomicity

The MySQL smoke now also exercises a replacement transaction in a stored-procedure test harness:

1. Begin a transaction.
2. Revoke the current active assignment.
3. Attempt to insert the replacement with deliberately invalid partial revocation metadata.
4. The CHECK violation is caught by an exception handler, which rolls back the transaction.
5. Verify the original assignment is still active and the failed replacement row does not exist.

CI workflow run **#7**, run ID **49890710235**, commit `695c00b7bc76bbbc6c8f800aab97acd7baf82442`: **SUCCESS** on MySQL 8.4.13. Both markers passed:
- `MYSQL84_REVIEWER_REPLACEMENT_ROLLBACK=PASS`
- `MYSQL84_CONCURRENT_ACTIVE_ASSIGNMENT=PASS`

This validates database rollback behavior for the focused two-table replacement operation. It is not an application command implementation and does not cover Project-anchor locking, AuditEvent insertion, role/membership revalidation or a complete Reviewer reassignment workflow.
