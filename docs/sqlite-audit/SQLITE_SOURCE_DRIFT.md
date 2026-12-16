# SQLite audit — source drift register

**Status:** preliminary repository comparison; live comparison BLOCKED.

## 1. MySQL live schema versus repository

| Area | Repository evidence | Live MySQL evidence | Status |
|---|---|---|---|
| Full production MySQL DDL | No complete production DDL file found in branch tree | Not accessible | BLOCKED |
| Physical table inventory | 53 rows in MySQL Physical ER catalogue | Not read | UNVERIFIED |
| Expected live table count | User-provided expectation: 51 | Not read | UNVERIFIED |
| Column definitions | Physical model and table-design docs are specifications, not executable full DDL | Not read | BLOCKED |
| PK/FK/index/CHECK definitions | Candidate designs in docs; reviewer test fixture only for six tables | Not read | BLOCKED |
| Triggers/routines/events | Some SQLite prototype triggers; no full MySQL routine source found | Not read | BLOCKED |

## 2. MySQL catalogue versus historical SQLite migrations

The MySQL Physical ER catalogue lists plural table names and 53 table rows. The historical SQLite migrations define 21 tables with mostly singular names. Examples:
- app_user versus users;
- workspace versus workspaces;
- project versus projects;
- project_participant versus project_participants;
- agreement versus agreements;
- contribution_input versus contribution_inputs;
- acceptance versus acceptances.

These pairs are plausible naming correspondences only. They are not declared equivalent until every column, relationship, constraint and lifecycle rule is compared.

SQLite migrations 0001–0003 contain 12 SQLite triggers for cross-project/actor consistency and 13 explicit indexes. Those constructs cannot be assumed to exist in the live MySQL schema. Migration 0004 uses SQLite JSON functions and ALTER TABLE syntax; it is not portable MySQL DDL.

## 3. MySQL design docs versus executable DDL

The MySQL Physical Model and Physical ER catalogue are design documents. The repository contains a focused MySQL 8.4 Reviewer smoke fixture, but it covers only:
- projects;
- project_participants;
- work_items;
- work_logs;
- work_log_corrections;
- work_log_correction_reviewer_assignments.

It does not provide a full CLM schema or establish that these definitions match the live valpotapov database.

## 4. Known discrepancies and blockers

1. User expectation is 51 live tables; current MySQL Physical ER catalogue explicitly states 52 subject tables after addition of work_log_correction_reviewer_assignments. The 53rd table row is supporting balance_types. Review Lock Registry is described as technical and does not increase the subject-table count; balances is a VIEW. The live count remains unverified, so the live schema may be an earlier 51-subject-table revision.
2. Live MySQL connection is unavailable from this execution environment. No claim about actual live table count or schema drift is possible.
3. Repository SQLite migrations define 21 tables, not the full catalogue.
4. No full production MySQL DDL file is present in the inspected branch tree.
5. The live database name valpotapov must be confirmed as the intended CLM source rather than inferred from repository context.

No discrepancies were silently reconciled.
