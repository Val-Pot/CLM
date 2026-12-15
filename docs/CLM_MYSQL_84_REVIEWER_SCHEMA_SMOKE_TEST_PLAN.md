# CLM — MySQL 8.4 schema smoke-test plan: WorkLog / Reviewer lifecycle

**Status:** test specification only; not executable approval and not a production migration.  
**Target:** exact pinned MySQL 8.4 patch release, InnoDB, strict SQL mode, `foreign_key_checks=1`, `check_constraint_checks=ON`.  
**Branch baseline audited:** `physical/mysql-design`, HEAD `d0d7ac46fd76a2413076b9d9e5fa416a0a3b890b`.  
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
