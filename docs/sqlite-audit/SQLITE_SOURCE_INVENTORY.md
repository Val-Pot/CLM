# SQLite audit — source inventory

**Status:** repository-derived catalogue inventory complete; live MySQL inventory BLOCKED.  
**Authority:** this document does not claim that the following objects exist in the live MySQL database.

## 1. Live database status

The configured source is database valpotapov on sql.z1q.ru. A TCP connection attempt from the current execution environment to 93.123.30.209:3306 returned Connection refused. No SQL query was executed. Consequently, the actual BASE TABLE, VIEW, column, key, index, trigger, routine, event and partition counts remain UNKNOWN.

## 2. Repository physical catalogue

The MySQL physical ER catalogue contains 53 table rows across seven subject areas. It explicitly identifies balance_types as a supporting reference table, not a subject table. The catalogue's later note states that the MVP contains 52 subject tables after adding work_log_correction_reviewer_assignments. It also states that Review Lock Registry is technical and does not increase the subject-table count, while balances is a derived SQL VIEW, not a primary table.

Therefore the current repository catalogue says 52 subject tables + 1 supporting reference table, while the user-provided expectation for the live database is 51 tables. A plausible explanation is that the live schema predates the added reviewer-assignment entity, but this is only a hypothesis until live MySQL inventory is available.

### 2.1 Identity, Workspace and Project — 14

| Candidate table | Provenance |
|---|---|
| users | MODEL_ONLY |
| workspaces | MODEL_ONLY |
| workspace_members | MODEL_ONLY |
| workspace_roles | MODEL_ONLY |
| workspace_role_assignments | MODEL_ONLY |
| workspace_role_permissions | MODEL_ONLY |
| projects | MODEL_ONLY |
| project_participants | MODEL_ONLY |
| project_roles | MODEL_ONLY |
| project_role_assignments | MODEL_ONLY |
| project_role_permissions | MODEL_ONLY |
| permissions | MODEL_ONLY |
| delegations | MODEL_ONLY |
| audit_events | MODEL_ONLY |

### 2.2 Decisions and process-profile versions — 4

| Candidate table | Provenance |
|---|---|
| project_decisions | MODEL_ONLY |
| project_decision_participants | MODEL_ONLY |
| project_process_profile_versions | MODEL_ONLY |
| contribution_input_profile_assignments | MODEL_ONLY |

### 2.3 Agreements and contribution rules — 6

| Candidate table | Provenance |
|---|---|
| agreements | MODEL_ONLY |
| agreement_parties | MODEL_ONLY |
| agreement_versions | MODEL_ONLY |
| agreement_terms | MODEL_ONLY |
| contribution_types | MODEL_ONLY |
| agreement_contribution_rules | MODEL_ONLY |

### 2.4 Facts, work and evidence — 15

| Candidate table | Provenance |
|---|---|
| contribution_inputs | MODEL_ONLY |
| contribution_input_values | MODEL_ONLY |
| work_items | MODEL_ONLY |
| work_logs | MODEL_ONLY |
| work_log_revisions | MODEL_ONLY |
| work_log_corrections | MODEL_ONLY |
| work_log_correction_review_items | MODEL_ONLY |
| work_log_correction_reviewer_assignments | MODEL_ONLY |
| evidence | MODEL_ONLY |
| contribution_input_evidence | MODEL_ONLY |
| measurement_methods | MODEL_ONLY |
| method_versions | MODEL_ONLY |
| measurement_records | MODEL_ONLY |
| work_log_measurements | MODEL_ONLY |
| measurement_evidence | MODEL_ONLY |

### 2.5 Verification, acceptance, recognition and valuation — 5

| Candidate table | Provenance |
|---|---|
| verification_records | MODEL_ONLY |
| acceptances | MODEL_ONLY |
| contributions | MODEL_ONLY |
| contribution_sources | MODEL_ONLY |
| contribution_valuations | MODEL_ONLY |

### 2.6 Ledger — 3

| Candidate table | Provenance |
|---|---|
| balance_types | MODEL_ONLY; explicitly identified as supporting reference table |
| contribution_ledger_entries | MODEL_ONLY |
| contribution_ledger_corrections | MODEL_ONLY |

Balances is described in the catalogue as a derived VIEW or optional cache, not counted among the 53 table rows.

### 2.7 Governance and voting — 6

| Candidate table | Provenance |
|---|---|
| governance_policies | MODEL_ONLY |
| voting_weight_assignments | MODEL_ONLY |
| governance_decisions | MODEL_ONLY |
| governance_electorate_entries | MODEL_ONLY |
| governance_votes | MODEL_ONLY |
| governance_random_draws | MODEL_ONLY |

## 3. Repository SQLite migration inventory

The existing historical SQLite migrations define 21 tables:
- 0001_bootstrap.sql: 8 tables;
- 0002_agreements.sql: 6 tables;
- 0003_contribution_workflow.sql: 7 tables;
- 0004_json_parameters.sql: no new table; adds parameters_json to contribution_input and acceptance.

The migrations also define 12 triggers and 13 explicit indexes. Their table names are predominantly singular (for example project, app_user, contribution_input), whereas the MySQL physical catalogue uses plural names (for example projects, users, contribution_inputs). This is a naming and model-version difference to investigate, not evidence that the objects are equivalent.

The separate MySQL 8.4 reviewer smoke fixture contains six test-only tables. It is not a full schema source.

## 4. Inventory status

| Source | Objects observed | Status |
|---|---:|---|
| Live MySQL valpotapov | UNKNOWN | BLOCKED — no TCP connection |
| MySQL physical ER catalogue | 53 table rows | MODEL_ONLY |
| Catalogue support object balance_types | 1 of the 53 rows | MODEL_ONLY / supporting |
| balances | VIEW or optional cache, not a table row | MODEL_ONLY |
| Historical SQLite migrations | 21 tables | REPO_SQLITE |
| MySQL reviewer test fixture | 6 tables | TEST_ONLY |

No object above is marked MYSQL_LIVE until confirmed by live MySQL metadata.
