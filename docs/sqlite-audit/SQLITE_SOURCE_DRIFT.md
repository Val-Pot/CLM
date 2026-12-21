# CLM schema drift register — repository artifacts

**Status:** preliminary repository comparison.  
**Scope:** MySQL design documents, historical SQLite prototype migrations and MySQL test fixtures in this repository. No external/live database is in scope.

## 1. Source status

| Artifact | Repository evidence | Status |
|---|---|---|
| MySQL production DDL | No complete executable production DDL found in inspected branch tree | NOT CREATED |
| MySQL Physical ER catalogue | 53 table rows: 52 subject + supporting balance_types | MODEL_ONLY |
| MySQL Physical Model | Explicitly a design specification, not executable DDL | MODEL_ONLY |
| Subject-area table specifications | Six detailed specification documents | MODEL_ONLY; reconcile |
| Integrity matrix and decision register | Repository design artifacts | MODEL_ONLY / USER_APPROVED entries as stated |
| Historical SQLite migrations | 21 tables, 12 triggers, 13 explicit indexes | REPO_SQLITE |
| MySQL reviewer smoke fixture | Six test tables | TEST_ONLY |

## 2. MySQL catalogue versus historical SQLite migrations

The MySQL Physical ER catalogue uses plural table names and lists 52 subject tables plus supporting `balance_types`. The historical SQLite migrations define 21 tables with mostly singular names. Examples:
- `app_user` versus `users`;
- `workspace` versus `workspaces`;
- `project` versus `projects`;
- `project_participant` versus `project_participants`;
- `agreement` versus `agreements`;
- `contribution_input` versus `contribution_inputs`;
- `acceptance` versus `acceptances`.

These are naming candidates only, not accepted semantic mappings. Every column, relationship, constraint, lifecycle and authorization rule must be compared before mapping.

SQLite-specific constructs in historical migrations (including SQLite trigger syntax, `INSERT OR IGNORE`, `strftime` and JSON functions) must not be mechanically translated to MySQL.

## 3. Test fixture coverage

The MySQL 8.4 reviewer smoke fixture covers six test tables:
- projects;
- project_participants;
- work_items;
- work_logs;
- work_log_corrections;
- work_log_correction_reviewer_assignments.

It is a focused test fixture, not a full CLM production schema. Its definitions must be checked against the current approved physical model before reuse.

## 4. Known repository-level gaps

1. No complete executable MySQL production DDL has been created.
2. The Physical ER catalogue has 52 subject tables plus one supporting reference table; table-level column and constraint coverage must be reconciled against all specifications.
3. Historical SQLite migrations define only 21 tables and are from an earlier prototype lineage.
4. Six MySQL smoke-fixture tables cannot establish completeness or consistency of the full model.
5. The current set of MySQL design documents must be checked for duplicate, conflicting or stale decisions before DDL.

No claims are made about objects in an external database.

## 5. Candidate name correspondences — NOT semantic equivalence

| SQLite migration table | MySQL catalogue candidate | Status |
|---|---|---|
| app_user | users | NAME_CANDIDATE_ONLY |
| workspace | workspaces | NAME_CANDIDATE_ONLY |
| workspace_member | workspace_members | NAME_CANDIDATE_ONLY |
| project | projects | NAME_CANDIDATE_ONLY |
| project_participant | project_participants | NAME_CANDIDATE_ONLY |
| project_role | project_roles | NAME_CANDIDATE_ONLY |
| project_role_assignment | project_role_assignments | NAME_CANDIDATE_ONLY |
| audit_event | audit_events | NAME_CANDIDATE_ONLY |
| agreement | agreements | NAME_CANDIDATE_ONLY |
| agreement_party | agreement_parties | NAME_CANDIDATE_ONLY |
| agreement_version | agreement_versions | NAME_CANDIDATE_ONLY |
| agreement_term | agreement_terms | NAME_CANDIDATE_ONLY |
| contribution_type | contribution_types | NAME_CANDIDATE_ONLY |
| agreement_contribution_rule | agreement_contribution_rules | NAME_CANDIDATE_ONLY |
| contribution_input | contribution_inputs | NAME_CANDIDATE_ONLY |
| contribution_input_value | contribution_input_values | NAME_CANDIDATE_ONLY |
| evidence | evidence | NAME_CANDIDATE_ONLY |
| contribution_input_evidence | contribution_input_evidence | NAME_CANDIDATE_ONLY |
| acceptance | acceptances | NAME_CANDIDATE_ONLY |
| contribution | contributions | NAME_CANDIDATE_ONLY |
| contribution_source | contribution_sources | NAME_CANDIDATE_ONLY |

The remaining catalogue entities without obvious counterparts in the 21 legacy SQLite CREATE TABLE statements require explicit review. Their absence from the legacy SQLite prototype is not evidence that they are absent from the current MySQL design.