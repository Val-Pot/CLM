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


## 5. Candidate name correspondences — NOT semantic equivalence

The following 21 pairs are only name-based candidates between the legacy SQLite migrations and the MySQL catalogue. They must be compared column-by-column and constraint-by-constraint before any mapping is accepted.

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

The following catalogue entities have no same-name or obvious singular/plural counterpart in the 21 legacy migration CREATE TABLE statements and require explicit review: workspace_roles, workspace_role_permissions, workspace_role_assignments, project_role_permissions, permissions, delegations, project_decisions, project_decision_participants, project_process_profile_versions, contribution_input_profile_assignments, work_items, work_logs, work_log_revisions, work_log_corrections, work_log_correction_review_items, work_log_correction_reviewer_assignments, measurement_methods, method_versions, measurement_records, work_log_measurements, measurement_evidence, verification_records, contribution_valuations, balance_types, contribution_ledger_entries, contribution_ledger_corrections, governance_policies, voting_weight_assignments, governance_decisions, governance_electorate_entries, governance_votes, governance_random_draws.

This list is a repository-level comparison only. It does not establish that a table is absent from the live database.
