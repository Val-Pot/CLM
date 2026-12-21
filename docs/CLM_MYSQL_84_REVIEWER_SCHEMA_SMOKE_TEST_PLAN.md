# CLM — MySQL 8.4 schema smoke-test plan: WorkLog / Reviewer lifecycle

**Status:** test specification only; not executable approval and not a production migration.  
**Target:** exact pinned MySQL 8.4 patch release, InnoDB, strict SQL mode and `foreign_key_checks=1`. MySQL 8.4 enforces CHECK constraints unless an individual constraint is declared `NOT ENFORCED`; `check_constraint_checks` is a MariaDB variable and must not be used in this MySQL fixture.  
**Schema-design baseline:** `physical/mysql-design`, commit `33d4ddbddaec2913f37b3755e621a5ddfda050b1`. Fixture files were added in subsequent test-only commits.  
**Execution status:** NOT RUN. No MySQL server was available in this work session.

## 1. Purpose and boundaries

Verify that the candidate same-Project FK chain and Reviewer assignment history constraints are accepted and enforced by the selected MySQL 8.4 patch. This plan does not approve the whole Physical ER, generate production DDL, or replace domain-command and concurrency tests.

The isolated fixture should contain only the minimum parent/child tables needed to test:
- `projects`;
- `project_participants`;
- `work_items`;
- `work_logs`;
- `work_log_corrections`;
- `work_log_correction_reviewer_assignments`.

A second small fixture may add `work_log_correction_review_items` and `review_lock_registry` to verify FK creation order and typed-FK CHECK structure. Do not import application data.

## 2. Candidate-key and FK audit

All identifiers and scope keys in this chain are specified as `BINARY(16)`. BINARY columns have no text collation or signedness. The following parent keys must be explicit PRIMARY/UNIQUE keys in the test DDL; an ordinary index is not a substitute.

| Parent table | Required candidate key | Used by |
|---|---|---|
| `projects` | `PRIMARY KEY(project_id)` | direct project scope FKs |
| `project_participants` | `UNIQUE(project_id, project_participant_id)` | WorkLog and Reviewer assignment composite FKs |
| `work_items` | `UNIQUE(project_id, work_item_id)` | optional WorkLog → WorkItem FK |
| `work_logs` | `UNIQUE(project_id, work_log_id)` | Correction source/replacement FKs |
| `work_log_corrections` | `UNIQUE(project_id, work_log_correction_id)` | Reviewer assignment → Correction FK |

Required child references:

1. `work_logs.project_id → projects.project_id`.
2. `work_logs(project_id, project_participant_id) → project_participants(project_id, project_participant_id)`.
3. Nullable `work_logs(project_id, work_item_id) → work_items(project_id, work_item_id)`.
4. `work_log_corrections.project_id → projects.project_id`.
5. `work_log_corrections(project_id, source_work_log_id) → work_logs(project_id, work_log_id)`.
6. Nullable `work_log_corrections(project_id, replacement_work_log_id) → work_logs(project_id, work_log_id)`.
7. `reviewer_assignments.project_id → projects.project_id`.
8. `reviewer_assignments(project_id, work_log_correction_id) → work_log_corrections(project_id, work_log_correction_id)`.
9. `reviewer_assignments(project_id, reviewer_project_participant_id) → project_participants(project_id, project_participant_id)`.
10. `reviewer_assignments(project_id, assigned_by_project_participant_id) → project_participants(project_id, project_participant_id)`.
11. Nullable `reviewer_assignments(project_id, revoked_by_project_participant_id) → project_participants(project_id, project_participant_id)`.

The column table and detailed FK section are now aligned for item 11. The nullable FK is valid only in conjunction with the revocation CHECK described below.

### Scope not guaranteed by these FKs

- `work_log_correction_review_items` has a direct FK to its Correction and typed FKs to downstream records, but does not carry `project_id`; cross-Project/source-chain/supersedes consistency remains a domain-command invariant.
- `review_lock_registry` has typed resource FKs and a polymorphic `resource_type/resource_id` pair. Its type-to-FK and resource-id equality are row CHECKs; Project ownership and closure completeness remain command/transaction invariants.
- Reviewer role, active membership, assigning authority, Actor identity, and CO-02 are not FK invariants. They must be checked by commands under the agreed Project and lifecycle lock order.

These are deliberate boundaries in the current candidate design, not claims of declarative database enforcement.

## 3. Nullable composite-FK semantics

MySQL InnoDB uses MATCH SIMPLE behavior: if any child component is NULL, the composite FK does not require a parent match. Here `project_id` remains NOT NULL while the optional ID is NULL.

Expected valid cases:
- WorkLog with `work_item_id IS NULL`;
- Correction with `replacement_work_log_id IS NULL` for CANCEL;
- active Reviewer assignment with all three revocation fields NULL.

Expected invalid cases:
- non-NULL optional ID paired with a Project ID that does not match the referenced parent;
- a revoked assignment whose revoker is NULL;
- an active assignment with any revocation metadata populated.

Do not use `MATCH FULL` as a substitute; enforce the all-or-none rule with CHECK constraints.

## 4. Reviewer assignment generated key and CHECKs

Candidate generated column:

```sql
active_correction_id BINARY(16)
  GENERATED ALWAYS AS (
    CASE
      WHEN revoked_at IS NULL THEN work_log_correction_id
      ELSE NULL
    END
  ) STORED,
UNIQUE KEY uq_reviewer_assignment_active_correction (active_correction_id)
```

Candidate CHECK rules:
- `revoked_at`, `revoked_by_project_participant_id`, and `revocation_reason` are either all NULL or all NOT NULL;
- when `revoked_at` is NOT NULL, `revoked_at > assigned_at`.

Use explicit `IS NULL` / `IS NOT NULL` predicates. Test the CHECK behavior with the actual MySQL 8.4 patch and the intended SQL mode. The generated expression and UNIQUE key must be tested as a combined definition, not inferred solely from documentation.

## 5. Test matrix

Each negative test must assert the exact MySQL error class/code (FK, duplicate key, or CHECK violation) and confirm the transaction leaves no partial rows.

| ID | Scenario | Expected |
|---|---|---|
| FK-01 | Insert Project and same-Project Participant | PASS |
| FK-02 | Insert WorkItem; insert WorkLog referencing same-Project Participant and WorkItem | PASS |
| FK-03 | WorkLog has NULL work_item_id | PASS |
| FK-04 | WorkLog uses a Participant from another Project | FK FAIL |
| FK-05 | WorkLog uses a WorkItem from another Project | FK FAIL |
| FK-06 | Insert Correction with same-Project source WorkLog | PASS |
| FK-07 | Correction replacement_work_log_id is NULL | PASS |
| FK-08 | Correction source WorkLog belongs to another Project | FK FAIL |
| FK-09 | Correction replacement WorkLog belongs to another Project | FK FAIL |
| FK-10 | Insert assignment with same-Project Correction, Reviewer and assigner | PASS |
| FK-11 | Assignment references Correction from another Project | FK FAIL |
| FK-12 | Assignment references Reviewer from another Project | FK FAIL |
| FK-13 | Assignment references assigner from another Project | FK FAIL |
| FK-14 | Revoke assignment with same-Project revoker | PASS |
| FK-15 | Revoke assignment with revoker from another Project | FK FAIL |
| FK-16 | Active assignment has NULL revoker and all revoke metadata NULL | PASS |
| CK-01 | revoked_at set, revoker NULL | CHECK FAIL |
| CK-02 | revoked_at set, revocation_reason NULL | CHECK FAIL |
| CK-03 | revoked_at NULL, revoker populated | CHECK FAIL |
| CK-04 | revoked_at <= assigned_at | CHECK FAIL |
| UK-01 | Insert first active assignment for Correction | PASS |
| UK-02 | Insert second active assignment for same Correction | DUPLICATE FAIL |
| UK-03 | Revoke first assignment, then insert new active assignment | PASS |
| UK-04 | Retain multiple revoked historical assignments for same Correction | PASS |
| UK-05 | Revoke and replace in one transaction; rollback on forced failure | no partial state |
| FK-17 | Attempt DELETE of referenced Project/Participant/WorkLog/Correction | RESTRICT/NO ACTION |
| DDL-01 | Create all FKs in documented dependency order with FK checks enabled | PASS |
| DDL-02 | Verify generated column metadata, STORED status and UNIQUE index | PASS |
| DDL-03 | Verify all CHECK constraints are present and enforced | PASS |

For each positive row, also query the resulting rows and inspect `SHOW CREATE TABLE`, `SHOW INDEX`, and `INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS` / `KEY_COLUMN_USAGE` to verify the actual deployed definitions.

## 6. Concurrency tests — separate integration gate

The isolated DDL smoke test cannot prove command-level race safety. After DB commands exist, run at least:
- two concurrent assignments to one Correction: exactly one active assignment;
- revoke/reassign racing with a second assignment;
- Reviewer role loss racing with ReviewItem decision;
- ProjectParticipant termination racing with Reviewer assignment;
- review close racing with final ReviewItem decision;
- two review-open commands with overlapping resource closure;
- deadlock/lock-timeout rollback followed by bounded full retry.

All transactions must follow the canonical lock order in the ACL manifest and WorkLog/Review physical specification. A deadlock victim must rollback the entire transaction, reacquire Project anchor, and revalidate every precondition.

## 7. Acceptance criteria

This smoke-test gate passes only when:
1. clean fixture creation succeeds on the pinned MySQL 8.4 patch with FK checks enabled;
2. all positive/negative FK, CHECK, generated UNIQUE and RESTRICT cases behave as expected;
3. same-Project composite FKs reject cross-Project references even where the referenced entity's global PK exists;
4. nullable composite-FK behavior is confirmed for each optional link;
5. `SHOW CREATE TABLE` matches the intended definitions;
6. exact patch version, SQL mode, test output and schema dump are retained as evidence.

Until then, PT-11 remains **LOGICAL ENTITY APPROVED; COLUMN/INDEX/FK DESIGN CANDIDATE; DDL PENDING**. No production DDL, migration, or runtime-readiness claim follows from this specification.


## 8. Test fixture files and run procedure

The isolated fixture is stored separately from production schema documentation:

- `tests/mysql84/reviewer_schema_smoke_fixture.sql` — creates the dedicated `clm_mysql84_reviewer_smoke` schema and six minimal InnoDB tables with candidate keys, composite FKs, CHECK constraints, and the STORED generated UNIQUE key.
- `tests/mysql84/reviewer_schema_smoke_seed.sql` — inserts only valid positive-path data: two Projects, four Participants, four WorkLogs, three Corrections, two revoked assignment history rows, and two active assignments.

The fixture sets a strict session SQL mode and leaves `foreign_key_checks=1`. It does not reference `check_constraint_checks`, which is not a MySQL 8.4 system variable. MySQL CHECK constraints are enforced by default unless individually declared `NOT ENFORCED`.

The fixture deliberately omits unrelated business columns and tables. It is a narrow executable probe of the FK and generated-key mechanism, not a faithful complete production schema. The fixture uses a dedicated schema and contains no DROP statements. It is not safe to run against a production database. For a fresh repeat, remove the disposable test schema manually after retaining test output.

Run from a shell with the MySQL 8.4 client:

```sh
mysql --default-character-set=utf8mb4 --show-warnings < tests/mysql84/reviewer_schema_smoke_fixture.sql
mysql --default-character-set=utf8mb4 --show-warnings < tests/mysql84/reviewer_schema_smoke_seed.sql
```

Expected seed summary:
- project_count = 2
- participant_count = 4
- work_log_count = 4
- correction_count = 3
- assignment_count = 4
- active_assignment_count = 2
- revoked_history_count = 2

The grouped active-assignment query should return two Correction IDs, each with count 1. Save the initial server metadata row, all five `SHOW CREATE TABLE` outputs, and the seed summary with the exact MySQL patch version.

### 8.1. Manual negative probes

Run each statement separately after the positive seed. Each statement below is expected to fail; verify the error class/code and confirm the original fixture rows remain unchanged.

Cross-Project Participant FK rejection:

```sql
INSERT INTO work_logs
  (work_log_id, project_id, project_participant_id, work_item_id, started_at)
VALUES
  (UNHEX('00000000000000000000000000003001'),
   UNHEX('00000000000000000000000000000001'),
   UNHEX('00000000000000000000000000000021'),
   NULL, '2026-12-15 13:00:00.000000');
```

Cross-Project WorkItem FK rejection:

```sql
INSERT INTO work_logs
  (work_log_id, project_id, project_participant_id, work_item_id, started_at)
VALUES
  (UNHEX('00000000000000000000000000003002'),
   UNHEX('00000000000000000000000000000001'),
   UNHEX('00000000000000000000000000000011'),
   UNHEX('00000000000000000000000000000201'),
   '2026-12-15 13:01:00.000000');
```

Second active assignment for the same Correction (duplicate-key rejection):

```sql
INSERT INTO work_log_correction_reviewer_assignments
  (work_log_correction_reviewer_assignment_id, project_id,
   work_log_correction_id, reviewer_project_participant_id,
   assigned_by_project_participant_id, assigned_at, assignment_reason)
VALUES
  (UNHEX('0000000000000000000000000000A005'),
   UNHEX('00000000000000000000000000000001'),
   UNHEX('0000000000000000000000000000C001'),
   UNHEX('00000000000000000000000000000011'),
   UNHEX('00000000000000000000000000000012'),
   '2026-12-15 13:02:00.000000', 'Must be rejected');
```

Partial revocation metadata (CHECK rejection):

```sql
INSERT INTO work_log_correction_reviewer_assignments
  (work_log_correction_reviewer_assignment_id, project_id,
   work_log_correction_id, reviewer_project_participant_id,
   assigned_by_project_participant_id, assigned_at, assignment_reason,
   revoked_at, revoked_by_project_participant_id, revocation_reason)
VALUES
  (UNHEX('0000000000000000000000000000A006'),
   UNHEX('00000000000000000000000000000001'),
   UNHEX('0000000000000000000000000000C002'),
   UNHEX('00000000000000000000000000000011'),
   UNHEX('00000000000000000000000000000012'),
   '2026-12-15 13:03:00.000000', 'Must be rejected',
   '2026-12-15 13:04:00.000000', NULL, 'Missing revoker');
```

A full test run must add the remaining cases from Section 5 (Correction cross-Project source/replacement, Reviewer/assigner/revoker cross-Project references, invalid timestamp order, valid revoke-and-reassign, and RESTRICT deletes). Do not interpret the positive seed alone as a passing smoke test.

## 9. Current execution state

The fixture and positive seed were committed as test-only SQL. Static inspection confirmed that every `UNHEX(...)` literal in the seed has 32 hexadecimal characters. The local environment has no MySQL or MariaDB client, so SQL syntax, CREATE TABLE execution, FK enforcement, CHECK enforcement, generated-column indexing, and seed inserts have **not** been executed. The fixture remains unverified until run on the pinned MySQL 8.4 patch.


## 9. Executed MySQL 8.4 evidence — 16.12.2026

**Status:** EXECUTED / PASS on the GitHub Actions MySQL service.

- Workflow run **#7**, run ID **49890710235**, commit `695c00b7bc76bbbc6c8f800aab97acd7baf82442`.
- Exact server reported by the fixture: **MySQL 8.4.13**.
- The six-table isolated DDL fixture was created successfully with InnoDB, strict SQL mode and `foreign_key_checks=1`.
- Metadata assertions confirmed all fixture CHECK constraints are enforced, `active_correction_id` is STORED GENERATED, and its active-correction UNIQUE key exists.
- Positive seed and negative assertions passed: duplicate active assignment, incomplete revocation tuple, non-increasing revocation timestamp, cross-Project Reviewer assignment, and cross-Project replacement WorkLog were rejected as expected.
- Two-session race test passed: exactly one concurrent active Reviewer assignment committed; the other failed on the expected duplicate-key conflict.
- Forced failure during revoke-and-replace rolled back the prior revocation and left no replacement row (`MYSQL84_REVIEWER_REPLACEMENT_ROLLBACK=PASS`).

**Scope boundary:** this is real MySQL 8.4 engine evidence for the isolated six-table Reviewer/WorkLog FK and generated-key design. It is not the full CLM schema, not production migration DDL, and not runtime authorization/role/membership/CO-02 enforcement. The test uses a dedicated disposable schema and no production data. The warning about legacy SQL modes `NO_ZERO_DATE`, `NO_ZERO_IN_DATE` and `ERROR_FOR_DIVISION_BY_ZERO` was informational; the job completed successfully.
