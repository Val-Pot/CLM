# CLM — Physical ER entity-to-specification coverage matrix

**Branch:** `physical/mysql-design`  
**Purpose:** map every row in the current physical catalog to its column-specification document. This is a document coverage inventory, not proof that every constraint is closed or that DDL has been tested.

## 1. Subject tables

The admitted MVP subject scope contains **56 subject tables** (53 baseline plus ProjectStatusTransition and both Allocation entities). The matrix lists exactly those 53 subject tables; supporting `balance_types` is excluded from this table. The `balance_types` row is a supporting reference table and is listed separately below. `balances` is a VIEW/optional cache, not a subject table.

| Physical table | Logical entity | Specification group | Column specification | Coverage status |
|---|---|---|---|---|
| `users` | `User` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §2 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `workspaces` | `Workspace` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §3 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `workspace_members` | `WorkspaceMember` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §4 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `workspace_roles` | `WorkspaceRole` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §5 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `workspace_role_assignments` | `WorkspaceRoleAssignment` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §6 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `workspace_role_permissions` | `WorkspaceRolePermission` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §13 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `projects` | `Project` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §7 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `project_participants` | `ProjectParticipant` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §8 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `project_roles` | `ProjectRole` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §9 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `project_role_assignments` | `ProjectRoleAssignment` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §10 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `project_role_permissions` | `ProjectRolePermission` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §12 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `permissions` | `Permission` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §11 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `delegations` | `Delegation` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §14 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `audit_events` | `AuditEvent` | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §15 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `project_decisions` | `ProjectDecision` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §2 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `project_decision_participants` | `ProjectDecisionParticipant` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §3 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `project_process_profile_versions` | `ProjectProcessProfileVersion` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §4 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_input_profile_assignments` | `ContributionInputProfileAssignment` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §5 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `agreements` | `Agreement` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §2 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `agreement_parties` | `AgreementParty` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §3 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `agreement_versions` | `AgreementVersion` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §4 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `agreement_terms` | `AgreementTerm` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §5 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_types` | `ContributionType` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §6 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `agreement_contribution_rules` | `AgreementContributionRule` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §7 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_inputs` | `ContributionInput` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §8 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_input_values` | `ContributionInputValue` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §9 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `work_items` | `WorkItem` | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md §2 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `work_logs` | `WorkLog` | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md §3 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `work_log_revisions` | `WorkLogRevision` | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md §4 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `work_log_corrections` | `WorkLogCorrection` | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md §5 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `work_log_correction_review_items` | `WorkLogCorrectionReviewItem` | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md §6 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `work_log_correction_reviewer_assignments` | `WorkLogCorrectionReviewerAssignment` | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md §6.3 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `evidence` | `Evidence` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §6 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_input_evidence` | `ContributionInputEvidence` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §7 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `measurement_methods` | `MeasurementMethod` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §12 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `method_versions` | `MethodVersion` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §13 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `measurement_records` | `MeasurementRecord` | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §14 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `work_log_measurements` | `WorkLogMeasurement` | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md §3.1 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `measurement_evidence` | `MeasurementEvidence` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §8 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `verification_records` | `VerificationRecord` | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md §2 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `acceptances` | `Acceptance` | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md §3 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contributions` | `Contribution` | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md §4 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_sources` | `ContributionSource` | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md §5 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_valuations` | `ContributionValuation` | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md §6 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_ledger_entries` | `ContributionLedgerEntry` | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md §8 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `contribution_ledger_corrections` | `ContributionLedgerCorrection` | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md §9 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `governance_policies` | `GovernancePolicy` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §9 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `voting_weight_assignments` | `VotingWeightAssignment` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §10 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `governance_decisions` | `GovernanceDecision` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §11 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `governance_decision_rounds` | `GovernanceDecisionRound` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §11.1 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `governance_electorate_entries` | `GovernanceElectorateEntry` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §12 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `governance_votes` | `GovernanceVote` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §13 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |
| `governance_random_draws` | `GovernanceRandomDraw` | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §14 | COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING |

| Physical table | Logical entity | Specification group | Column specification | Coverage status |
|---|---|---|---|---|
| `project_status_transitions` | `ProjectStatusTransition` | LIFECYCLE / ALLOCATION | docs/CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md §2 | SQLITE IMPLEMENTED — ROW-LEVEL / ACL / COMMAND RECONCILIATION PENDING |
| `shared_result_allocations` | `SharedResultAllocation` | LIFECYCLE / ALLOCATION | docs/CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md §4 | SQLITE IMPLEMENTED — ROW-LEVEL / AGGREGATE / PT-03 RECONCILIATION PENDING |
| `shared_result_allocation_lines` | `SharedResultAllocationLine` | LIFECYCLE / ALLOCATION | docs/CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md §5 | SQLITE IMPLEMENTED — ROW-LEVEL / AGGREGATE / PT-03 RECONCILIATION PENDING |

## 2. Supporting and technical structures

| Structure | Classification | Specification |
|---|---|---|
| `balance_types` | Supporting reference table; not one of the 53 subject tables | `CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md` §7 |
| `balances` | Derived VIEW / optional cache; not a base subject table | `CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md` §10 |
| Review Lock Registry | Technical table; not a business entity and not included in 53 | `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md` §7 |
| Migration history | Infrastructure table, if required by selected migration runner | Outside subject-table count |

## 3. New logical entities with candidate mappings

These are outside the current 53-row catalog count. Candidate column mappings exist in `CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md`, but physical approval and MVP inclusion remain open.

| Logical entity | Candidate table | Status |
|---|---|---|
| ProjectStatusTransition | `project_status_transitions` | Candidate spec; lifecycle guards/ACL open |
| SelfAttestation | `self_attestations` | Candidate spec; audit lineage and PT-03 correction semantics open |
| SharedResultAllocation | `shared_result_allocations` | Candidate spec; PD-12 allocation-rule/component semantics open |
| SharedResultAllocationLine | `shared_result_allocation_lines` | Candidate spec; PT-03 closure and downstream ContributionSource semantics open |

## 4. What this matrix does and does not prove

- It establishes a traceable catalog-row → specification-document mapping.
- It does not prove that all columns match the latest ER, or that each FK, CHECK, UNIQUE, index and transaction invariant has passed review.
- GovernanceDecisionRound has a candidate column section (§11.1) and a separate integrity review; MySQL 8.4 DDL verification is still pending.
- Four newer logical entities are not silently added to the 53-table count.
- Exact numeric precision, complete code catalogs, JSON schemas, unresolved PD-12/PD-13 rules and PT-03 dependency closure remain gates.
- This inventory does not create or change DDL, the existing SQLite schema, migrations or tests. The existing SQLite schema and its verified CI status are documented in §§6–7.

## 5. Next audit step

Exact section anchors are now recorded for all 53 subject tables. The first row-level baseline is documented in `docs/sqlite-audit/PHYSICAL_ER_ROW_LEVEL_RECONCILIATION_BASELINE_2026-12-19.md`: 460 specification column rows were found, 454 are in the current parity-test inventory, and six require explicit disposition (five absent PD-12 fields and one generated-column/partial-index platform equivalent). This is not complete row-level reconciliation. Continue with per-table column/type/NULLability and PK/candidate-key/FK/UNIQUE/CHECK/index comparison against Logical ER and Integrity Matrix. Update the existing SQLite schema only after relevant decisions are closed.


## 6. Current SQLite schema snapshot — reconciled 2026-12-19

A direct inventory of the current `db/sqlite/schema.sql` is recorded in `docs/sqlite-audit/SQLITE_SCHEMA_INVENTORY_2026-12-19.md`.

Current syntactic snapshot:
- 58 CREATE TABLE statements;
- 471 declared columns across those tables;
- 344 table-level constraints;
- 49 explicit named CREATE INDEX statements;
- 31 explicit CREATE TRIGGER statements;
- no CREATE VIEW statement.

Classification of the 58 tables:
- 53 subject tables from §1;
- three supporting reference tables: `balance_types`, `value_roles`, `unit_codes`;
- one technical table: `review_lock_registry`;
- one candidate logical entity present in SQLite but outside the 53-row catalogue: `project_status_transitions`.

The four newer logical entities remain outside the 53-row subject-table count. Of these, only `project_status_transitions` is present in SQLite. `self_attestations`, `shared_result_allocations` and `shared_result_allocation_lines` are absent. Presence in SQLite is not Physical ER approval.

The `balances` VIEW is listed as a planned derived view in §2 but is not created in the SQLite schema. This is consistent with the current plan to derive Balance as a SQL VIEW / optional cache rather than a base table.

The parity script still checks 454 fields across the five primary column-spec documents. The current SQLite schema has 471 column declarations; the additional 17 are the 10 ProjectStatusTransition columns, 3 ValueRole columns and 4 UnitCode columns. Therefore 454 is the parity-test scope, not the total number of columns in the SQLite schema.

The old 55-table snapshot in this section has been superseded. Do not use historical counts as current inventory.

## 7. CI evidence and scope

GitHub Actions run #264 (run ID `50493134546`) on commit `6574c60e04d0bc4b9b29bd502ed5c55b5a96d285` completed job `validate` successfully. The run included eight Project lifecycle tests and the workflow's configured schema/parity/UUID/semantic checks.

This is evidence only for the checks executed by that workflow at that commit. It does not validate MySQL 8.4 DDL, InnoDB transaction isolation/locking, MySQL concurrency, production ACL runtime, or all candidate entities not represented by the SQLite schema.

**Disposition:** retain the SQLite schema as a model-derived audit artifact. Continue row-level reconciliation against canonical Logical ER, Physical specs and Integrity Matrix. Do not infer Physical ER approval from SQLite presence or CI success.


## 8. Normative table-count convention

This matrix contains **53 canonical subject-table rows**. It is not the total count of executable SQLite tables. The current `db/sqlite/schema.sql` contains **58 CREATE TABLE definitions**: the 53 subject tables plus three supporting reference tables (`balance_types`, `value_roles`, `unit_codes`), one technical table (`review_lock_registry`) and one candidate logical entity (`project_status_transitions`).

Use 53 for subject-catalogue coverage and 58 for the complete current SQLite physical-table inventory. All 58 definitions remain in scope for executable schema audits. Do not force the counts to match by silently promoting supporting/technical structures or the candidate entity into the subject catalogue. The candidate `project_status_transitions` requires explicit Physical ER/MVP disposition.

See the normative [Physical Table Register and SQLite Inventory](PHYSICAL_TABLE_REGISTER_AND_SQLITE_INVENTORY.md) and the detailed [SQLite Schema Inventory](sqlite-audit/SQLITE_SCHEMA_INVENTORY_2026-12-19.md).


## 9. Row-level reconciliation progress — 2026-12-19

Further row-level family passes are recorded in `docs/sqlite-audit/PHYSICAL_ER_FK_RELATION_RECONCILIATION_2026-12-19.md`:
- §14 — Identity / Agreement / Evidence / Measurement follow-up;
- §15 — Agreement terms, Input values, Recognition, Ledger and WorkLog structures;
- §16 — Identity / membership / role assignment / ACL;
- §17 — ProjectDecision, ProfileAssignment, Evidence and Governance;
- §18 — WorkLog / Review, Recognition and Ledger.

These sections record per-table MATCH, COMMAND-LEVEL, GAP / NEEDS DECISION and DEFERRED CANDIDATE dispositions. They are family-level passes, not a declaration that all 53 catalogue rows are fully reconciled. The six field dispositions from the baseline remain tracked, and unresolved gaps must be resolved or explicitly accepted before B-02 can close.

**Current disposition:** B-02 remains OPEN. No SQLite schema change and no production MySQL DDL/migration authorization.


## 10. Consolidated per-table disposition

The current consolidated 53-row register is `docs/sqlite-audit/PHYSICAL_ER_CONSOLIDATED_TABLE_DISPOSITION_2026-12-19.md`. It summarizes the table-family evidence in the FK relation reconciliation report §§11–18 and distinguishes MATCH base structure, command-level ownership, concrete GAPs and deferred candidate scope. The register is an audit index, not closure evidence: B-02 remains OPEN until all column/key/constraint/trigger parity and command/write-path tests are reconciled.


## 11. Candidate admission decisions — owner confirmation 2026-12-19

The owner confirmed the proposed MVP dispositions:
- INCLUDE `project_status_transitions` (ProjectStatusTransition);
- DEFER `self_attestations` (SelfAttestation);
- INCLUDE `shared_result_allocations` (SharedResultAllocation);
- INCLUDE `shared_result_allocation_lines` (SharedResultAllocationLine).

The catalogue count in §§1–2 above is the historical 53-subject baseline and must not be presented as the current post-decision admitted scope. The admitted subject scope is now **56 entities** (53 baseline + ProjectStatusTransition + SharedResultAllocation + SharedResultAllocationLine). `self_attestations` remains outside MVP.

This is a scope admission, not a declaration of physical parity. ProjectStatusTransition and Allocation tables still require exact column/key/FK/CHECK/index/trigger/command reconciliation. The two Allocation tables are not yet present in SQLite. Do not authorize MySQL DDL or migrations from this admission.


## 12. Admitted MVP subject scope — 2026-12-19

The owner-confirmed MVP subject scope is 56 entities: the 53 baseline rows plus ProjectStatusTransition, SharedResultAllocation and SharedResultAllocationLine. SelfAttestation is deferred.

The current SQLite derivative contains 60 tables (56 admitted subject tables + three supporting reference tables + one technical lock table). ProjectStatusTransition was already present; the two Allocation tables have now been added. The candidate Allocation physical mappings are still subject to row-level, key/FK/constraint, command and concurrency reconciliation; this does not constitute Physical ER approval.


## 13. Expanded 56-entity subject scope and CI evidence — 2026-12-19

The 56-row subject scope comprises the original 53 rows plus ProjectStatusTransition, SharedResultAllocation and SharedResultAllocationLine. SelfAttestation is deferred. SQLite now implements all 56 subject tables (60 total including 3 supporting reference tables and 1 technical table). CI run #298 / ID 50501231286 passed the configured SQLite and ACL validation suite. B-02 remains OPEN until full row-level and command/lock reconciliation is complete.
