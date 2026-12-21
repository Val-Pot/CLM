# MySQL Physical Schema — coverage checkpoint

**Branch:** `physical/mysql-design`  
**Audit mode:** repository-only static review  
**Checkpoint:** table-level catalogue-to-specification coverage  
**Result:** table-level specification coverage is present for all 52 subject tables and the supporting `balance_types` reference table. This is not approval of the Physical ER and not evidence of executable DDL.

## 1. Coverage method

Compared the table inventory in `CLM_PHYSICAL_ER_CATALOG_MYSQL.md` with the named table sections in the five subject-area specifications:
- `CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md`;
- `CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md`;
- `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md`;
- `CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md`;
- `CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md`.

A table is counted as covered when a dedicated table section exists. This check does not establish that every attribute, FK, candidate key, CHECK, index, ACL rule or transaction invariant is complete or mutually consistent.

## 2. Crosswalk

| Subject area | Tables in catalogue | Specification | Coverage |
|---|---:|---|---|
| Identity, Workspace, Project and ACL | 14 | IDENTITY_ACL | 14/14 sections |
| Agreements, inputs and measurement | 11 | AGREEMENT_INPUT_MEASUREMENT | 11/11 sections |
| WorkLog and review | 7 | WORKLOG_REVIEW | 7/7 sections |
| Decisions, profiles, Evidence and Governance | 14 | DECISIONS_EVIDENCE_GOVERNANCE | 13/13 sections |
| Verification, recognition and Ledger | 7 | RECOGNITION_LEDGER | 7/7 sections |
| Supporting reference | 1 | RECOGNITION_LEDGER, section 7 | 1/1 sections |
| **Total** | **54** | **5 specifications** | **54/54 sections** |

### 2.1 Identity, Workspace, Project and ACL — 14

`users`, `workspaces`, `workspace_members`, `workspace_roles`, `workspace_role_assignments`, `workspace_role_permissions`, `projects`, `project_participants`, `project_roles`, `project_role_assignments`, `project_role_permissions`, `permissions`, `delegations`, `audit_events`.

### 2.2 Agreements, inputs and measurement — 11

`agreements`, `agreement_parties`, `agreement_versions`, `agreement_terms`, `contribution_types`, `agreement_contribution_rules`, `contribution_inputs`, `contribution_input_values`, `measurement_methods`, `method_versions`, `measurement_records`.

### 2.3 WorkLog and review — 7

`work_items`, `work_logs`, `work_log_measurements`, `work_log_revisions`, `work_log_corrections`, `work_log_correction_review_items`, `work_log_correction_reviewer_assignments`.

The technical Review Lock Registry is documented in the WorkLog/review specification but is not counted as a subject table.

### 2.4 Decisions, profiles, Evidence and Governance — 13

`project_decisions`, `project_decision_participants`, `project_process_profile_versions`, `contribution_input_profile_assignments`, `evidence`, `contribution_input_evidence`, `measurement_evidence`, `governance_policies`, `voting_weight_assignments`, `governance_decisions`, `governance_decision_rounds`, `governance_electorate_entries`, `governance_votes`, `governance_random_draws`.

### 2.5 Verification, recognition and Ledger — 7

`verification_records`, `acceptances`, `contributions`, `contribution_sources`, `contribution_valuations`, `contribution_ledger_entries`, `contribution_ledger_corrections`.

### 2.6 Supporting reference table — 1

`balance_types` has a dedicated section in the Recognition/Ledger specification. It is included in the 53 catalogue rows but excluded from the 52 subject-table count.

## 3. Confirmed classification

- Subject tables: 53, including `governance_decision_rounds` introduced by GD-05.
- Supporting reference tables: 1 (`balance_types`).
- Technical `review_lock_registry`: implemented in SQLite as an additional technical table; it is not a subject table in the catalogue.
- `balances`: derived VIEW / optional cache; not a base table in the subject-table count.
- Total catalogue table rows: 54; SQLite DDL contains 55 tables including the technical lock registry.

The catalogue and the specifications therefore agree at the level of table names and section coverage.

## 4. What this checkpoint does not prove

The following work remains open:
1. Column-by-column Domain Model ↔ ER Model ↔ physical specification verification.
2. Exact PK, UNIQUE/candidate key and FK coverage, including composite project-scope relationships.
3. CHECK constraints and cross-column invariants.
4. Index completeness and duplicate/redundant index review.
5. ACL coverage for every command and every protected object.
6. Consistency of temporal/history/supersedes rules.
7. DECIMAL precision, scale and numeric ranges.
8. Full JSON schema and version inventory.
9. Lock closure coverage against every downstream write command.
10. MySQL 8.4 feasibility and DDL validation.

**Status:** table-section coverage PASS after GD-05 reconciliation; full Physical ER audit NOT COMPLETE; DDL NOT AUTHORIZED. This count reconciles the 54 catalogue/specification tables plus the SQLite-only technical lock registry.
