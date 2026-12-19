# CLM — Physical ER entity-to-specification coverage matrix

**Branch:** `physical/mysql-design`  
**Purpose:** map every row in the current physical catalog to its column-specification document. This is a document coverage inventory, not proof that every constraint is closed or that DDL has been tested.

## 1. Subject tables

The catalog contains **53 subject tables**. The `balance_types` row is a supporting reference table and is listed separately below. `balances` is a VIEW/optional cache, not a subject table.

| Physical table | Logical entity | Specification group | Column specification | Coverage status |
|---|---|---|---|---|
| `users` | User | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `workspaces` | Workspace | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `workspace_members` | WorkspaceMember | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `workspace_roles` | WorkspaceRole | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `workspace_role_assignments` | WorkspaceRoleAssignment | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `workspace_role_permissions` | WorkspaceRolePermission | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `projects` | Project | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `project_participants` | ProjectParticipant | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `project_roles` | ProjectRole | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `project_role_assignments` | ProjectRoleAssignment | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `project_role_permissions` | ProjectRolePermission | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `permissions` | Permission | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `delegations` | Delegation | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `audit_events` | AuditEvent | IDENTITY/ACL | docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `project_decisions` | ProjectDecision | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `project_decision_participants` | ProjectDecisionParticipant | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `project_process_profile_versions` | ProjectProcessProfileVersion | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_input_profile_assignments` | ContributionInputProfileAssignment | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `agreements` | Agreement | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `agreement_parties` | AgreementParty | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `agreement_versions` | AgreementVersion | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `agreement_terms` | AgreementTerm | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_types` | ContributionType | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `agreement_contribution_rules` | AgreementContributionRule | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_inputs` | ContributionInput | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_input_values` | ContributionInputValue | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `work_items` | WorkItem | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `work_logs` | WorkLog | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `work_log_revisions` | WorkLogRevision | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `work_log_corrections` | WorkLogCorrection | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `work_log_correction_review_items` | WorkLogCorrectionReviewItem | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `work_log_correction_reviewer_assignments` | WorkLogCorrectionReviewerAssignment | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `evidence` | Evidence | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_input_evidence` | ContributionInputEvidence | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `measurement_methods` | MeasurementMethod | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `method_versions` | MethodVersion | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `measurement_records` | MeasurementRecord | AGREEMENTS/INPUT/MEASUREMENT | docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `work_log_measurements` | WorkLogMeasurement | WORKLOG/REVIEW | docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `measurement_evidence` | MeasurementEvidence | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `verification_records` | VerificationRecord | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `acceptances` | Acceptance | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contributions` | Contribution | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_sources` | ContributionSource | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_valuations` | ContributionValuation | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `balance_types` | BalanceType | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_ledger_entries` | ContributionLedgerEntry | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `contribution_ledger_corrections` | ContributionLedgerCorrection | RECOGNITION/LEDGER | docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `governance_policies` | GovernancePolicy | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `voting_weight_assignments` | VotingWeightAssignment | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `governance_decisions` | GovernanceDecision | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `governance_decision_rounds` | GovernanceDecisionRound | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `governance_electorate_entries` | GovernanceElectorateEntry | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `governance_votes` | GovernanceVote | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |
| `governance_random_draws` | GovernanceRandomDraw | DECISIONS/PROFILES/EVIDENCE/GOVERNANCE | docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md | COLUMN SPEC PRESENT — SECTION MATCH TO VERIFY |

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
- No DDL, SQLite fixture, migration or test execution is implied by this inventory.

## 5. Next audit step

Perform row-by-row column reconciliation against the corresponding logical ER section, recording exact column-spec section anchors and discrepancies. Then reconcile each table against the integrity matrix. Only after these checks and explicit closure of blocking decisions should a SQLite audit fixture be generated.
