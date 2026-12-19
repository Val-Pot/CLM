# CLM — Consolidated Physical ER table disposition (2026-12-19)

**Branch:** `physical/mysql-design`  
**Purpose:** consolidate the current per-table row-level findings for the canonical 53-table subject catalogue.  
**Evidence base:** current SQLite schema, five primary physical specification documents, Logical ER, Physical Integrity Matrix, and the family reviews in `PHYSICAL_ER_FK_RELATION_RECONCILIATION_2026-12-19.md` §§11–18.  
**Status:** working audit register; not Physical ER approval.

## 1. Reading the dispositions

- **MATCH (base)** — the inspected SQLite table has the principal specified columns/keys/row-local constraints. This does not imply every cross-row invariant is declaratively enforced.
- **MATCH + COMMAND** — base structure is present; one or more specified invariants intentionally belong to a named transactional/ACL command and still need complete write-path and negative-test evidence.
- **GAP** — a concrete missing or incomplete declarative protection, domain, or immutable-history contract was observed.
- **PARTIAL** — the family has been inspected, but full column-by-column or predicate-level parity remains unverified.
- **DEFERRED** — a candidate field/entity is outside the current admitted SQLite scope and requires a separate inclusion decision.

The labels are not additive scores. A table may have MATCH base structure and still carry GAP and COMMAND obligations.

## 2. Consolidated 53-table register

| # | SQLite table | Logical entity | Review evidence | Current disposition / unresolved items |
|---:|---|---|---|---|
| 1 | `users` | User | §16 | MATCH base; status catalogue and full field parity remain to be closed. |
| 2 | `workspaces` | Workspace | §16 | MATCH base; status catalogue and full field parity remain to be closed. |
| 3 | `workspace_members` | WorkspaceMember | §§13, 16 | GAP: no active (workspace_id,user_id) uniqueness; ACTIVE/status/left_at predicate requires decision. |
| 4 | `workspace_roles` | WorkspaceRole | §16 | MATCH base; complete role-code/status inventory and runtime ACL mapping remain. |
| 5 | `workspace_role_assignments` | WorkspaceRoleAssignment | §§13, 16 | MATCH + COMMAND: interval positivity check present; overlap prevention requires serialized WorkspaceMember command and tests. |
| 6 | `workspace_role_permissions` | WorkspaceRolePermission | §16 | MATCH base; seed mapping does not prove runtime ACL enforcement. |
| 7 | `projects` | Project | §16 | MATCH base; Project lifecycle/authority command mapping remains separate. |
| 8 | `project_participants` | ProjectParticipant | §§13, 16 | GAP: no active (project_id,user_id) uniqueness; ACTIVE/status/left_at predicate requires decision. |
| 9 | `project_roles` | ProjectRole | §16 | MATCH base; complete role-code/status inventory and runtime ACL mapping remain. |
| 10 | `project_role_assignments` | ProjectRoleAssignment | §§13, 16 | MATCH + COMMAND: interval positivity check present; overlap prevention requires serialized Participant command and tests. |
| 11 | `project_role_permissions` | ProjectRolePermission | §16 | MATCH base; seed mapping does not prove runtime ACL enforcement. |
| 12 | `permissions` | Permission | §16 | MATCH base; closed code/scope inventory and command mapping remain. |
| 13 | `delegations` | Delegation | §14.2, §16 | MATCH row-local shape/FKs; COMMAND: permission scope, authority ceiling, no subdelegation, object Project/type and expiry/revocation enforcement; bypass tests pending. |
| 14 | `audit_events` | AuditEvent | §16 | MATCH base; append-only triggers present; polymorphic object existence/Project match and actor authorization are COMMAND. |
| 15 | `project_decisions` | ProjectDecision | §14.4 | GAP: same-Project supersedes relation and status shape present, but original payload UPDATE/DELETE is not blocked; exact supersession-only lifecycle required. |
| 16 | `project_decision_participants` | ProjectDecisionParticipant | §17 | MATCH + COMMAND: scoped keys/FKs present; acknowledgement transitions and participant/decision consistency require command tests. |
| 17 | `project_process_profile_versions` | ProjectProcessProfileVersion | §14.5 | GAP: published-version immutable boundary and no-DELETE protection are not represented; do not invent a publication status. |
| 18 | `contribution_input_profile_assignments` | ContributionInputProfileAssignment | §§13, 17 | MATCH + COMMAND: one current assignment enforced by partial UNIQUE; arbitrary interval overlap/continuity requires Input anchor command. |
| 19 | `agreements` | Agreement | §15 (family review) | PARTIAL: agreement lifecycle and cross-row ownership require final exact row/command mapping. |
| 20 | `agreement_parties` | AgreementParty | §15 (family review) | PARTIAL: party identity, same-Project/Participant constraints and write-path mapping require final exact check. |
| 21 | `agreement_versions` | AgreementVersion | §§11, 14.3 | GAP: keys/date interval match; immutable-after-effective boundary, permitted pre-effective edits, status/hash domain and no-delete enforcement unresolved. |
| 22 | `agreement_terms` | AgreementTerm | §15.2 | MATCH base discriminator/JSON object shape; numeric domains, immutable boundary and exact term catalogue remain. |
| 23 | `contribution_types` | ContributionType | §15 (family review) | PARTIAL: reference/catalogue shape reviewed at family level; full code inventory and lifecycle semantics remain. |
| 24 | `agreement_contribution_rules` | AgreementContributionRule | §15.2 | MATCH base Boolean/method-required checks; PT-02 numeric and PD-12 allocation fields/scope remain open. |
| 25 | `contribution_inputs` | ContributionInput | §15.2 | MATCH base scoped keys/FKs and JSON root shape; lifecycle/immutability, authorization and profile/Agreement applicability require command mapping. |
| 26 | `contribution_input_values` | ContributionInputValue | §§12.2, 15.2 | MATCH domain triggers; GAP: conditional immutability after confirmed AllocationLine reference and DELETE protection are absent; PD-12 scope remains. |
| 27 | `work_items` | WorkItem | §18.1 | MATCH base columns, candidate key and FKs; creator/Project command predicates remain. |
| 28 | `work_logs` | WorkLog | §18.1 | GAP: UPDATE/DELETE and author-only pre-lock boundary lack demonstrated protection; WorkLog+Revision atomicity and post-lock correction-only path require command tests; PT-02 quantity domain. |
| 29 | `work_log_revisions` | WorkLogRevision | §18.3 | MATCH; append-only UPDATE/DELETE triggers present; atomicity with WorkLog mutation is COMMAND. |
| 30 | `work_log_corrections` | WorkLogCorrection | §§13, 18.3 | GAP: field-level lifecycle/no-delete protection unresolved; source/replacement identity, lock and actor checks are COMMAND. |
| 31 | `work_log_correction_review_items` | WorkLogCorrectionReviewItem | §§13, 18.4 | MATCH row-local stage/decision shape and uniqueness; GAP: post-decision immutability/no-delete; stage completeness and typed lineage are COMMAND. |
| 32 | `work_log_correction_reviewer_assignments` | WorkLogCorrectionReviewerAssignment | §§13, 18.5 | MATCH same-Project FKs and active uniqueness; GAP: revocation-only lifecycle and delete protection; reviewer authority is ACL/COMMAND. |
| 33 | `evidence` | Evidence | §14.6, §17.3 | MATCH base metadata/uint64/checksum shape; GAP: metadata immutability and deletion/revocation boundary; binary content ACL separate. |
| 34 | `contribution_input_evidence` | ContributionInputEvidence | §§14.6, 17.4 | MATCH project-scoped association FKs and pair uniqueness; binary content access remains ACL/COMMAND. |
| 35 | `measurement_methods` | MeasurementMethod | §15.3 | MATCH base unique code and required fields; status/code catalogue and full parity remain. |
| 36 | `method_versions` | MethodVersion | §15.3 | GAP: conditional immutability after use; PT-04 definition JSON-vs-DSL/schema contract; status and temporal applicability remain. |
| 37 | `measurement_records` | MeasurementRecord | §§10, 14.7 | GAP: committed payload/basis immutability and exact allowed status-only transition are unresolved; PT-02 numeric domain. |
| 38 | `work_log_measurements` | WorkLogMeasurement | §18.2 | GAP: no uniqueness guard for one full-inclusion NULL row per WorkLog; same-Project/sum/full-vs-partial/post-fixation are COMMAND; PT-02 numeric domain. |
| 39 | `measurement_evidence` | MeasurementEvidence | §§14.6, 17.4 | MATCH project-scoped association FKs and pair uniqueness; binary content access remains ACL/COMMAND. |
| 40 | `verification_records` | VerificationRecord | §18.6 | MATCH; same-Input lineage and status-only immutable/no-delete triggers present; actor/Participant identity and applicability are COMMAND. |
| 41 | `acceptances` | Acceptance | §18.6 | MATCH; same-Input lineage and status-only immutable/no-delete triggers present; no-self-acceptance and authorization are COMMAND. |
| 42 | `contributions` | Contribution | §18.6 | MATCH; scoped supersedes keys and status-only immutable/no-delete triggers present; recognition eligibility and source consistency are COMMAND. |
| 43 | `contribution_sources` | ContributionSource | §18.7 | MATCH base qualitative/quantitative shape; DEFERRED: shared_result_allocation_line_id absent with Allocation candidate scope; source immutability and allocation caps are COMMAND/GAP. |
| 44 | `contribution_valuations` | ContributionValuation | §18.8 | MATCH; status-only immutable/no-delete triggers present; FULL/profile/Agreement/basis consistency are COMMAND; PT-02 amount domain. |
| 45 | `contribution_ledger_entries` | ContributionLedgerEntry | §18.9 | MATCH append-only, BalanceType FK and XOR dimension; PT-02 sign/numeric and entry_type compatibility remain COMMAND/domain gates. |
| 46 | `contribution_ledger_corrections` | ContributionLedgerCorrection | §18.10 | GAP: append-only/no-delete contract absent; exact full reversal and same Participant/BalanceType/unit-or-currency compatibility are COMMAND. |
| 47 | `governance_policies` | GovernancePolicy | §§13, 17.5 | MATCH lifecycle triggers and interval row checks; GAP: decision_rules JSON schema_version; overlap/approval semantics COMMAND. |
| 48 | `voting_weight_assignments` | VotingWeightAssignment | §§13, 17.5 | GAP: numeric canonical/positive-or-zero PT-02 domain; interval overlap requires Participant anchor command. |
| 49 | `governance_decisions` | GovernanceDecision | §§12.1, 17.6 | MATCH partial lifecycle/option guards; GAP: context payload freeze and complete options/result JSON contract; opening/electorate/round consistency COMMAND. |
| 50 | `governance_decision_rounds` | GovernanceDecisionRound | §§8, 17.6 | MATCH row shape, opened/deadline immutability and OPEN→CLOSED/no-delete guards; one-open-round SQLite enforcement needs confirmation. |
| 51 | `governance_electorate_entries` | GovernanceElectorateEntry | §17.7 | MATCH immutable snapshot and scoped keys; GAP: applied_weight numeric domain; eligibility and snapshot calculation COMMAND. |
| 52 | `governance_votes` | GovernanceVote | §§12.3, 17.8 | MATCH version/current uniqueness; GAP: field-level history protection/no-delete; eligibility, saved-option membership, deadline and interval continuity COMMAND. |
| 53 | `governance_random_draws` | GovernanceRandomDraw | §17.9 | MATCH append-only base shape; GAP: candidate canonicalization, selected-candidate membership and algorithm/purpose consistency (PT-08 + command tests). |

## 3. Scope outside the 53-table subject catalogue

These objects remain separately inventoried and are not silently folded into the 53 rows:

| Object | Current status |
|---|---|
| `balance_types` | Supporting reference table; reviewed with Ledger in §18.9; status domain ACTIVE/RETIRED needs confirmation. |
| `value_roles`, `unit_codes` | Supporting reference tables; PD-12 catalogue and dimension rules remain part of domain closure. |
| `review_lock_registry` | Technical table; typed whitelist/shape and active uniqueness present; full PT-03 dependency closure and InnoDB lifecycle/race evidence remain. |
| `project_status_transitions` | Candidate logical entity present in SQLite; explicit admission/disposition and PD-11 same-Project decision reference remain open. |
| `self_attestations`, `shared_result_allocations`, `shared_result_allocation_lines` | Candidate entities absent from SQLite; require explicit MVP/Physical ER disposition. |
| `balances` | Derived VIEW/optional cache; not a base table and no SQLite CREATE VIEW exists. |

## 4. Cross-cutting gates (not additional table rows)

1. **Column parity:** baseline is 460 specification field rows, 454 fields in the current parity-test inventory, and six explicit dispositions (five absent Allocation-related fields and one generated-column/partial-index equivalent). The test's 454-field coverage is not complete PK/FK/UNIQUE/CHECK/index/trigger parity.
2. **Membership identity:** active uniqueness for WorkspaceMember and ProjectParticipant requires an agreed ACTIVE predicate.
3. **Immutable history:** exact protected fields, allowed transitions, DELETE prohibition, owning command/DB privilege boundary and negative tests remain incomplete for several tables.
4. **Numeric domains (PT-02):** money, quantity, measured value, included quantity, allocation, valuation, voting weight and risk coefficient precision/scale/sign/rounding.
5. **JSON (PT-04):** versioned contracts for GovernancePolicy, GovernanceDecision options/result and MethodVersion definition.
6. **ACL:** role/permission seed mappings must be connected to every runtime command and binary Evidence access path.
7. **PD-11:** cross-Project references must be composite-FK protected or explicitly command-enforced with anchor/read/test contract.
8. **PT-03:** lock dependency closure, lifecycle, global lock order, InnoDB isolation/current reads, retry/deadlock and race tests.
9. **PD-12 Allocation:** absent candidate entities/fields, ContributionInputValue conditional immutability, ContributionSource AllocationLine lineage and caps.
10. **PT-05 / index workload / PT-09/PT-10:** closed code inventory, query-backed index review, retention/backup/PITR/migration/deployment policy.

## 5. What is needed to close B-02

B-02 should not close merely because every table has a row in this register. Closure requires:

1. Confirm exact column/type/nullability parity for every subject table, including all six baseline dispositions.
2. Reconcile each PK, candidate key, FK tuple, UNIQUE, CHECK, index and trigger field list against the relevant spec and Integrity Matrix.
3. For each COMMAND item, identify the exact command/write path, serialization anchor, DB privilege boundary and positive/negative tests. An application convention is not enough.
4. Resolve or explicitly defer each GAP with a documented decision owner and rationale; no guessed lifecycle/status/domain.
5. Keep SQLite static-audit evidence separate from MySQL 8.4 DDL acceptance and concurrency evidence.
6. Separately disposition ProjectStatusTransition and the absent candidate entities; preserve 53 vs 58 count convention.

**Current disposition:** B-02 remains OPEN. This register is a consolidated map of findings, not proof that all rows are closed.

**No SQLite schema change, MySQL DDL or migration was created or authorized by this document.**


## 3.1. Owner-admitted entities added to the 56-entity scope — 2026-12-19

| Table | Entity | Current SQLite disposition | Remaining closure |
|---|---|---|---|
| project_status_transitions | ProjectStatusTransition | IMPLEMENTED; same-Project decision FKs now scoped | transition_request_id type parity (TEXT vs BINARY(16)); ACL/write-path tests; full row reconciliation |
| shared_result_allocations | SharedResultAllocation | IMPLEMENTED; one-confirmed partial UNIQUE; lifecycle and immutable-history triggers | exact decimal validation, same-Project AgreementVersion command check, aggregate and PT-03 lock protocol |
| shared_result_allocation_lines | SharedResultAllocationLine | IMPLEMENTED; scoped FKs and source role/unit checks | aggregate caps, ContributionSource participant/Project check, PT-03 lock protocol |

The baseline 53-row register remains the historical original catalogue; these three entities are now admitted, bringing the subject scope to 56. SelfAttestation remains deferred. The register remains an audit index, not evidence that B-02 is closed.
