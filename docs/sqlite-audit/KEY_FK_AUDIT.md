# SQLite ↔ MySQL Physical Specifications — PK / UNIQUE / FK audit

Date: 2026-12-16  
Branch: `physical/mysql-design`

## Scope and method

Compared the current SQLite `CREATE TABLE` declarations with explicit PK, candidate-key, UNIQUE, and composite-FK statements in the five physical table specifications. The comparison preserves column order. This is a static source audit plus SQLite DDL/smoke validation; it is not a MySQL 8.4 DDL test.

## Findings and corrections

The following explicit constraints were missing from SQLite and have now been added:

| Table | Constraint added | Source requirement |
|---|---|---|
| `agreement_parties` | UNIQUE(`agreement_id, project_participant_id, party_role`) | AgreementParty restrictions |
| `agreement_contribution_rules` | UNIQUE(`agreement_version_id, contribution_type_id`) | One rule per contribution type in an AgreementVersion |
| `contribution_inputs` | UNIQUE(`project_participant_id, contribution_input_id`) | Parent candidate key required by WorkLog composite FK |
| `project_decision_participants` | UNIQUE(`project_decision_id, project_participant_id`) | No duplicate participant entry per ProjectDecision |
| `contribution_input_evidence` | UNIQUE(`contribution_input_id, evidence_id`) | No duplicate evidence link for one ContributionInput |
| `measurement_evidence` | UNIQUE(`measurement_record_id, evidence_id`) | No duplicate evidence link for one MeasurementRecord |

A substantive FK gap was also corrected:

- `work_logs` already had nullable `contribution_input_id`, but had no FK for it.
- Added composite FK (`project_participant_id, contribution_input_id`) → `contribution_inputs(project_participant_id, contribution_input_id)`.
- Added the exact parent candidate key to `contribution_inputs` in the same change.
- This now enforces that a WorkLog's optional ContributionInput belongs to the same ProjectParticipant. NULL remains valid for standalone WorkLog.

A local CHECK was added to `agreement_contribution_rules`: `measurement_required = 0 OR method_version_id IS NOT NULL`, as explicitly required by that specification.

## Intentionally not added

The following source statements are conditional or deferred rather than mandatory at this stage, so they were not silently promoted to schema constraints:

- Candidate keys described as needed "при необходимости".
- Optional uniqueness for ContributionSource allocation pairs, pending confirmation whether multiple allocations of the same pair/role are allowed.
- Cross-entity semantic checks that require a command/transaction (for example rule Project/type compatibility, author identity, role validity, and lifecycle checks).
- Engine-specific generated-key designs: SQLite partial/expression indexes remain separate from MySQL generated STORED columns.

## Verification

- SQLite schema validation workflow run **#51**, run ID **49878613052**, completed SUCCESS after the DDL change. Both `Validate SQLite DDL` and `Run semantic constraint smoke tests` passed.
- Regression assertions were added to `tests/sqlite_semantic_smoke.py` for the six candidate keys and the WorkLog → ContributionInput composite FK column mapping.
- The test-file-only commit did not produce a separate workflow run in the retrieved Actions run list. Therefore the new assertions are committed but are **not yet independently confirmed by CI**. Run #51 validates the DDL at its schema commit, with the pre-existing test script.
- MySQL 8.4 DDL execution, cross-project/participant runtime tests on MySQL, and concurrency behavior remain untested.

## Remaining audit work

1. Complete comparison of all PK and UNIQUE keys, including conditional/generated uniqueness and ordered composite columns.
2. Complete FK comparison for every source/target column pair and referential action.
3. Compare CHECK semantics and NULL handling.
4. Continue with type/default/domain parity only after key/FK discrepancies are resolved.

No claim of full Physical Model parity is made by this pass.


## Full FK metadata validation — completed

The semantic smoke test now enumerates every SQLite foreign-key constraint using `PRAGMA foreign_key_list` and verifies:

1. Child and parent column counts match.
2. Every referenced parent column exists.
3. The ordered referenced parent tuple is backed by an exact PRIMARY KEY or UNIQUE key (not merely a left-prefix index).
4. Every FK currently uses `ON UPDATE NO ACTION` and `ON DELETE NO ACTION`; no implicit cascade is accepted.

CI run **#60**, run ID **49879195037**, commit `6935582124c317528dafbd7c508750428952ffee`: **SUCCESS**. The run executed DDL validation, all semantic smoke cases, and the global FK audit. Result: **152 FK constraints checked**, `FK_STRUCTURAL_AUDIT=PASS`, `SEMANTIC_SMOKE=PASS`.

Two earlier runs failed before reaching this completed test suite:
- Run #57 exposed a JSON test fixture invalidated by the AgreementTerm CHECK.
- Run #58 exposed a duplicate ProjectDecisionParticipant fixture: the test attempted a second row where the physical model requires one row per participant/decision. The scenario was corrected to update the existing acknowledgement row, while retaining negative duplicate and timestamp checks.
These were test-fixture defects, not reasons to weaken the DDL constraints.

## Remaining source-model parity boundaries

The global 152-FK check proves that every FK declared in SQLite has a valid exact parent key and the intended non-cascading action. It does **not** by itself prove that every relationship described in prose across the five source specifications has been implemented. The following relationships remain deliberately command-/transaction-level or unresolved in the source specifications and must not be misreported as database-enforced:

- ContributionInput: AgreementContributionRule must resolve through AgreementVersion/Agreement to the same Project and have matching ContributionType.
- ContributionInput submitted_by_user_id / WorkLog created_by_user_id and changed_by_user_id identity must match the relevant participant/author.
- VerificationRecord and Acceptance reviewer/decider participant must belong to the same Project as the ContributionInput; source documents defer same-Project checks.
- ContributionSource must keep Contribution, ContributionInput, ProjectParticipant and ContributionType consistent; allocation uniqueness remains a business decision.
- ContributionValuation AgreementVersion must belong to the Contribution's Project.
- LedgerCorrection legs must share Project, participant, unit/currency and balance_type; SQLite currently guarantees same Project through composite FKs, while the remaining dimensions require command-level checks or a future supporting-key design.
- GovernanceVote eligibility_status and applied_weight must match the electorate snapshot; command/transaction rule.
- Delegation permission scope and effective authorization are command-level checks.
- WorkLog and correction author identity, immutable history, reviewer authorization and lifecycle are not fully enforced by FKs.
- AuditEvent append-only requires triggers/privileges or command enforcement; FK metadata validation does not test immutability.
- ReviewLockRegistry typed resource identity and active-lock lifecycle are row CHECK/unique rules, not full transaction protocol verification.

All declared SQLite FK actions are NO ACTION. Source-level requirement says RESTRICT/NO ACTION, not CASCADE; exact MySQL 8.4 behavior still needs the dedicated clean-install DDL test.


## Candidate-key parity regression assertions — completed

The semantic smoke now asserts **32 exact ordered PRIMARY/UNIQUE candidate-key tuples** drawn from the Physical Integrity Matrix and the five table specifications. The set includes scoped keys for Project, Participant, Agreement, AgreementVersion, ContributionInput/InputValue, MeasurementRecord, WorkItem/WorkLog/WorkLogCorrection, ProjectDecision and participants, ProfileVersion/ProfileAssignment, Evidence links, GovernancePolicy/Decision/Electorate, Contribution and LedgerEntry.

CI run 49879458442, commit e27b96337f297827952c2a06d3fc6f04a1dd4f42: **SUCCESS**. The DDL validator and semantic smoke passed, including all 32 candidate-key assertions and the global FK target/action audit (152 FK constraints).

Additional row-level corrections now represented and tested in the same schema checkpoint:
- ProjectDecision composite same-Project supersedes FK, self-link prohibition and status allowlist.
- ProjectDecisionParticipant scoped candidate key and one row per decision/participant; acknowledgement timestamp/status pairing.
- ProjectProcessProfileVersion UNIQUE(project_id, version_no), positive version and BASIC/EXTENDED/FULL allowlist.
- ContributionInputProfileAssignment scoped candidate key, positive interval and at most one current assignment per Input (SQLite partial UNIQUE).
- Evidence checksum as exactly 32-byte BLOB.
- ContributionInputEvidence and MeasurementEvidence scoped candidate keys plus unique link pairs.
- AgreementTerm PD-04 typed HOURLY_RATE / RISK_COEFFICIENT shape.
- WorkLog end-time, quantity/unit and status checks; WorkLogRevision UPDATE/CANCEL code check.

The 32 assertions are a regression inventory of explicit candidate keys, not a claim that every UNIQUE constraint in every table has a separate duplicate-insert test. The unconditional AgreementParty UNIQUE is present as written in the current physical specification; AGI-01 still records the business question of conditional versus unconditional uniqueness and must be resolved before MySQL DDL approval.

## Updated boundary

- Declared SQLite FK metadata: 152/152 structurally validated for exact ordered PK/UNIQUE target and NO ACTION referential behavior.
- Candidate keys explicitly enumerated in the Physical Integrity Matrix/specification: 32 exact ordered tuples asserted.
- Row-level tests cover selected important uniqueness and temporal constraints.
- Still open: complete semantic comparison of every UNIQUE constraint and prose-level relationship; MySQL 8.4 FK/index/nullable-composite behavior; command/transaction/concurrency rules; type/default/precision parity.
