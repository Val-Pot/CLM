# CLM — SQLite legacy fixture inventory and mapping

**Branch:** `physical/mysql-design`  
**Status:** inventory only; no migration or test execution  
**Purpose:** document the exact table set found in the four historical SQLite migrations and map it to the current physical catalog.

## 1. Source files inspected

| File | Tables created | SHA |
|---|---:|---|
| `db/migrations/0001_bootstrap.sql` | 8 | `3bf12c5246accb87008961f22426b4717fcd24cf` |
| `db/migrations/0002_agreements.sql` | 6 | `d63b6f9d9648d9a3efcdf702b73530626143f282` |
| `db/migrations/0003_contribution_workflow.sql` | 7 | `71e2a4fca71b70daaeff444351487e773a5bb4b3` |
| `db/migrations/0004_json_parameters.sql` | 0 new tables; adds JSON columns | `c70d43e2367dfe22d64e57c0ba123da8281e7b4d` |

Total: **21 SQLite tables**. The seed `db/seeds/0001_self_pilot_bootstrap.sql` inserts bootstrap rows into the legacy schema; it is not a schema definition.

## 2. Legacy-to-current name mapping

| SQLite legacy table | Current physical catalog candidate | Mapping status |
|---|---|---|
| workspace | workspaces | NAME/SHAPE ADAPTATION REQUIRED |
| app_user | users | NAME/SHAPE ADAPTATION REQUIRED |
| workspace_member | workspace_members | NAME/SHAPE ADAPTATION REQUIRED |
| project | projects | NAME/SHAPE ADAPTATION REQUIRED |
| project_participant | project_participants | NAME/SHAPE ADAPTATION REQUIRED |
| project_role | project_roles | NAME/SHAPE ADAPTATION REQUIRED |
| project_role_assignment | project_role_assignments | NAME/SHAPE ADAPTATION REQUIRED |
| audit_event | audit_events | NAME/SHAPE ADAPTATION REQUIRED |
| agreement | agreements | NAME/SHAPE ADAPTATION REQUIRED |
| agreement_party | agreement_parties | NAME/SHAPE ADAPTATION REQUIRED |
| agreement_version | agreement_versions | NAME/SHAPE ADAPTATION REQUIRED |
| agreement_term | agreement_terms | NAME/SHAPE ADAPTATION REQUIRED |
| contribution_type | contribution_types | NAME/SHAPE ADAPTATION REQUIRED |
| agreement_contribution_rule | agreement_contribution_rules | NAME/SHAPE ADAPTATION REQUIRED |
| contribution_input | contribution_inputs | NAME/SHAPE ADAPTATION REQUIRED |
| contribution_input_value | contribution_input_values | NAME/SHAPE ADAPTATION REQUIRED |
| evidence | evidence | NAME/SHAPE ADAPTATION REQUIRED |
| contribution_input_evidence | contribution_input_evidence | NAME/SHAPE ADAPTATION REQUIRED |
| acceptance | acceptances | NAME/SHAPE ADAPTATION REQUIRED |
| contribution | contributions | NAME/SHAPE ADAPTATION REQUIRED |
| contribution_source | contribution_sources | NAME/SHAPE ADAPTATION REQUIRED |

A matching name does not mean matching attributes, constraints, lifecycle, or semantics. Each mapping requires column-level comparison against the current ER and physical specifications.

## 3. Current catalog entities not represented in the legacy SQLite migrations

The 21-table prototype does not create the following major current-model groups, among others:

- Workspace/Project ACL expansion: WorkspaceRoleAssignment, WorkspaceRolePermission, ProjectRolePermission, Permission, Delegation.
- Project decisions and process profiles: ProjectDecision, ProjectDecisionParticipant, ProjectProcessProfileVersion, ContributionInputProfileAssignment.
- Work and correction: WorkItem, WorkLog, WorkLogRevision, WorkLogCorrection, WorkLogCorrectionReviewItem, WorkLogCorrectionReviewerAssignment.
- Measurement: MeasurementMethod, MethodVersion, MeasurementRecord, WorkLogMeasurement, MeasurementEvidence.
- Verification and valuation: VerificationRecord, ContributionValuation.
- Ledger: BalanceType, ContributionLedgerEntry, ContributionLedgerCorrection.
- Governance: GovernancePolicy, VotingWeightAssignment, GovernanceDecision, GovernanceDecisionRound, GovernanceElectorateEntry, GovernanceVote, GovernanceRandomDraw.

Four additional logical ER entities also remain outside the physical catalog pending mapping decisions: ProjectStatusTransition, SelfAttestation, SharedResultAllocation, SharedResultAllocationLine. They must not be treated as absent from the logical model or silently omitted from future scope.

## 4. Known semantic incompatibility

In `0003_contribution_workflow.sql`, `contribution_input.agreement_contribution_rule_id` is `NOT NULL`. Current ER permits a raw ContributionInput without an applicable AgreementContributionRule. The legacy migration therefore fails the current business rule and cannot be used as the audit fixture unchanged.

The legacy schema also uses TEXT identifiers and timestamps, SQLite partial unique indexes, triggers, SQLite JSON functions, and legacy status values. The MySQL design uses UUIDv7/BINARY(16), DATETIME(6), MySQL-specific physical mechanisms, and separately defined command-level invariants. Fixture adaptations must preserve the invariant being tested and be documented individually.

## 5. Decision

Do not retrofit the old migration sequence into a purported current schema by a sequence of ad hoc ALTER statements. Keep it as a historical prototype. Prepare a separate SQLite audit fixture only after:
1. the current physical catalog and column specs are reconciled;
2. the 53 current catalog subject rows have complete column/key/constraint coverage; GovernanceDecisionRound already has a candidate column specification (§11.1 of the governance physical spec) but still needs matrix reconciliation and DDL-level verification;
3. the four new logical ER entities have explicit MVP inclusion/exclusion and physical mapping decisions;
4. the nullable AgreementContributionRule rule and other known semantic differences are represented correctly.

No SQLite test is marked PASS by this inventory. No MySQL DDL or migration is created by this document.
