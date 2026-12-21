# Cross-table command-invariant test audit

Date: 2026-12-16  
Branch: `physical/mysql-design`  
Test: `tests/sqlite_semantic_smoke.py`

## Purpose and test boundary

Several CLM rules are intentionally command-/transaction-level, not row-local CHECK or FK constraints. This iteration adds executable SQL probes over a controlled SQLite fixture. Each probe first confirms a valid fixture is clean, then inserts a deliberately invalid row that the physical schema permits, and confirms the corresponding command predicate detects it.

These probes validate the rule and its SQL predicate against the current schema. They do **not** implement or prove a production command service, enforce permissions on direct database writes, or prove transactional serialization/concurrency. Production writes must be routed through the domain command layer and the Project serialization-anchor protocol in the source specifications.

## 1. ContributionSource identity, unit and allocation ceiling

Tested command predicates:

- Contribution and ContributionInput must share Project, ProjectParticipant and ContributionType.
- If an InputValue is allocated, ContributionSource.unit must equal ContributionInputValue.unit.
- Sum of `allocated_value` across sources whose parent Contribution is ACTIVE must not exceed the original InputValue.value.

Fixtures:
- A valid source allocation of 5 against an InputValue of 10.
- A deliberate cross-identity source row (same Project, different Participant and ContributionType) that passes the current independent FKs but is detected by the command guard.
- A deliberate unit mismatch (`MINUTE` against source `HOUR`) detected by the unit guard.
- A second valid-identity allocation of 6; exact Python `Decimal` aggregation detects 5 + 6 > 10. SQLite `REAL` and `CAST(... AS NUMERIC)` are not used for this arithmetic.

The source specification requires Project-anchor serialization and a locking/current read for allocation sums. This SQLite test does not simulate InnoDB locks or concurrent recognition commands.

## 2. GovernanceVote snapshot consistency

Tested command predicate:

- `round_no` equals GovernanceDecision.current_round_no.
- `applied_weight` exactly equals the immutable GovernanceElectorateEntry.applied_weight snapshot.
- An ACTIVE vote's `vote_value` is a key/value from the saved GovernanceDecision.options list.

The fixture first confirms a valid vote is clean. It closes the previous vote version, inserts a new version with deliberately mismatched weight and an unknown option, and confirms the command predicate flags it. This illustrates that the electorate FK proves participant membership but does not prove snapshot-weight or option validity.

## 3. LedgerCorrection leg compatibility

The declared composite FKs already guarantee all legs belong to the correction's Project. The added command predicate additionally compares source, reversal and optional replacement for:

- ProjectParticipant;
- balance_type_id;
- unit;
- currency.

A same-Project reversal leg with a different balance type and unit is accepted by the current physical FK set and detected by the command predicate. Amount/sign/reversal arithmetic is not asserted because the source precision/scale, entry-type catalogue and posting arithmetic rules are not yet fully specified.

## CI verification

GitHub Actions run **#121**, run ID **49885417791**, commit `ee8a4c63a632bc14fac45f247a22a6025ab351b2`: **SUCCESS**.

- `PHYSICAL_SPEC_PARITY=PASS` (447 source columns).
- `SEMANTIC_SMOKE=PASS`.
- `FK_STRUCTURAL_AUDIT=PASS` (152 FK constraints).
- `APPEND_ONLY_AUDIT=PASS` (10 triggers).
- UUIDv7 canonical binary vector and all prior row-level smoke cases passed.
- New case groups: `CONTRIBUTION_SOURCE_COMMAND_GUARDS`, `GOVERNANCE_VOTE_SNAPSHOT_GUARDS`, `LEDGER_CORRECTION_COMMAND_GUARDS`.

## Remaining command/transaction test backlog

1. WorkLogMeasurement: same Project/Participant/Input linkage; included_quantity sum <= WorkLog.quantity; NULL full inclusion mutually exclusive with any other link; no links added after MeasurementRecord is fixed.
2. ContributionValuation: all source Inputs have historical ProfileAssignment FULL; all applicable rules agree on valuation_required; optional AgreementVersion belongs to the Contribution Project; supersedes series preserves basis and currency/unit.
3. MeasurementRecord: profile BASIC/EXTENDED/FULL eligibility and AgreementRule/MethodVersion compatibility.
4. VerificationRecord and Acceptance: same-Project reviewer/decider identity, User-to-Participant correspondence, self-acceptance prohibition and lifecycle.
5. Contribution recognition: accepted basis when required, AgreementRule applicability, source identity and atomic creation/status transitions.
6. LedgerCorrection: current-effective source, one correction per source, compatible participant/balance/unit/currency, reversal/replacement arithmetic, and atomic three-row creation.
7. ACL and delegation: actor identity, permission scope, delegation window and object scope.
8. Supersession graph cycle detection and immutable/conditional-update lifecycle.
9. WorkLogCorrection review: complete dependency closure, persistent lock overlap, atomic revised-result and lock-release protocol.
10. MySQL 8.4/InnoDB tests for Project-anchor serialization, current reads, deadlock/lock ordering, rollback atomicity and concurrent attempts.

SQLite command probes are not a substitute for the MySQL 8.4 transaction/concurrency stage.


## 4. WorkLogMeasurement identity, inclusion and exact aggregate

Added an isolated FK-enabled SQLite fixture with two participants/inputs, four MeasurementRecords and two WorkLogs. The command probe verifies:

- WorkLog and MeasurementRecord share Project, Participant and ContributionInput.
- If included_quantity values are supplied, their exact Decimal sum does not exceed WorkLog.quantity.
- NULL means full inclusion and cannot coexist with another WorkLogMeasurement row for that WorkLog.

Positive fixtures: partial inclusion 4 + 5 against WorkLog quantity 10; one full-inclusion NULL row. Negative fixtures:
- 4 + 5 + 2 exceeds 10;
- a full-inclusion NULL row plus a second partial link;
- a link from a WorkLog to a MeasurementRecord belonging to another Input.

All three violations are detected by the command probes. Exact arithmetic uses Python Decimal; SQLite numeric casts are not used.

CI run **#122**, run ID **49885662315**, commit `4bc91f9023a5b4a4ff744a09d92a5479cf89f8ff`: **SUCCESS**. The full 447-column parity, semantic smoke, 152-FK audit and 10 append-only triggers passed.


## 5. ContributionValuation FULL-profile, rule agreement and Project scope

An isolated FK-enabled fixture now tests the PD-09 / PD-11 command rules:

- Every ContributionSource Input must have a historical ProfileAssignment of FULL effective for that Input.
- All source AgreementContributionRules must agree on `valuation_required`; a missing rule or conflicting values blocks valuation.
- Optional AgreementVersion must belong to the same Project as the Contribution.

The positive fixture has two FULL source Inputs, agreeing rules and an AgreementVersion in the Contribution Project. Negative probes switch one source Input to EXTENDED, assign it a rule with a conflicting `valuation_required`, and point the valuation at an AgreementVersion belonging to another Project. Each is detected by the command predicate.

The fixture uses a single assignment row per Input; the query resolves the assignment effective at Input submission time. This test does not settle every possible policy for retroactive profile corrections or overlapping historical assignments.

## 6. MeasurementRecord profile/rule/MethodVersion eligibility

An isolated fixture tests:
- FULL and EXTENDED profiles allow MeasurementRecord when the source rule requires measurement and specifies a MethodVersion.
- BASIC forbids MeasurementRecord.
- A source rule with `measurement_required=0` or no matching MethodVersion makes the record ineligible.

Positive FULL and EXTENDED fixtures pass. BASIC and measurement-not-required negative fixtures are detected. The predicate also verifies that the MeasurementRecord uses the exact MethodVersion selected by the source AgreementContributionRule.

CI run **#125**, run ID **49886204953**, commit `d83901ea047b7eca6d7052270c4772fcc3409ec1`: **SUCCESS**. The full physical parity (447 columns), semantic smoke, 152-FK audit and 10 append-only triggers passed.


## 7. VerificationRecord and Acceptance actor identity

Added an isolated fixture with two Users and two ProjectParticipants. The valid external reviewer/decider case passes. Two negative cases prove that independent foreign keys alone do not enforce:
- the supplied actor User is the User bound to the supplied ProjectParticipant;
- a contributor cannot verify or accept their own ContributionInput.

The command predicate checks Project membership, Participant-to-User correspondence and self-actor exclusion for both VerificationRecord and Acceptance. It does not decide the full reviewer/decider permission matrix, which remains an ACL/command-layer responsibility.

CI run **#126**, run ID **49886480954**, reports SUCCESS: 447-column physical parity, semantic smoke, 152-FK audit and 10 append-only triggers. The run's head SHA is `d7c67a53741fd94bcc8060006ed9b50f8913c626`; a later commit is currently at branch HEAD, so this run is not represented as validation of that later SHA. A fresh CI run is being triggered.


## 8. Supersession cycle detection across version chains

Added a recursive-CTE command predicate and exercised it against five existing fixture chains:

- MeasurementRecord;
- VerificationRecord;
- Acceptance;
- Contribution;
- ContributionValuation.

For each chain, the positive fixture is acyclic. The test then updates the root to point to its tail, creating a multi-row cycle while preserving the self-FK and UNIQUE(supersedes_id) constraints. The recursive predicate detects the cycle; the fixture is restored and rechecked as acyclic.

This demonstrates a material schema boundary: the self-FK, self-link CHECK and UNIQUE predecessor constraint prevent invalid references, direct self-links and branching, but do not by themselves prevent a longer cycle introduced by UPDATE. The source specifications assign cycle validation to the server transaction/command layer. Do not add SQLite triggers as a substitute for the MySQL command implementation.

CI run **#130**, run ID **49887224217**, commit `7cc00f6f06649f5923d5e8a516a5251f15384a9b`: **SUCCESS**. Physical parity 447/447, semantic smoke, 152-FK structural audit and 10 append-only triggers passed. The failed run #129 was an intermediate test-query construction error and is superseded by the successful run #130.


## 9. Contribution recognition rule and Acceptance gate

Added a command-predicate probe against the FK-enabled fixture. The recognition gate checks:
- a source ContributionInput has an applicable AgreementContributionRule;
- the rule's ContributionType matches the Input;
- the rule's AgreementVersion belongs to the same Project;
- when `acceptance_required=1`, a positive CURRENT Acceptance (`ACCEPTED` in the existing fixtures) exists;
- when `acceptance_required=0`, missing or negative Acceptance alone does not block recognition.

Positive and negative fixtures cover an accepted Input, a rejected-only Input, optional Acceptance, a rule with the wrong ContributionType and a rule tied to an Agreement in another Project. The Acceptance decision catalogue remains open; the probe uses the existing `ACCEPTED` / `REJECTED` values and does not claim the catalogue is finalized.

CI run **#138**, run ID **49888189793**, commit `ca95d91da63a52eb889805677a25c1e86590fdba`: **SUCCESS**. Physical parity 447/447, semantic smoke, 152-FK structural audit, 10 append-only triggers and all 26 ACL design unit tests passed.



## 10. LedgerCorrection full reversal arithmetic

The approved MVP policy requires full reversal, not partial reversal. Added exact-arithmetic probes for both quantity/unit and amount/currency forms. A valid correction has reversal magnitude exactly equal to the source magnitude. The test uses Python `Decimal` and text-backed fixture values; SQLite `REAL` and numeric casts are not used, and no DECIMAL(p,s) has been selected. The test checks exact equality of absolute magnitudes, not the sign convention. The physical specification explicitly leaves the source/reversal/replacement `entry_type` and sign matrix open; therefore the test does not infer that every reversal is implemented by simply negating a number. Sign direction and allowed entry-type transitions remain a pre-DDL decision.

Positive fixtures: +1 HOUR / -1 HOUR and +10.25 EUR / -10.25 EUR. Negative fixtures: +2 HOUR / -1 HOUR and +12.50 EUR / -12.49 EUR. The current physical FK/row checks accept the deliberately incorrect arithmetic, while the command predicate detects exactly those two violations. Dimension compatibility remains a separate guard (Project, Participant, balance type, unit/currency).

CI run **#140**, run ID **49888525398**, commit `a1bdbd2e141acc67a2e74f431f6333584adb1a78`: **SUCCESS**. Full parity 447/447, semantic smoke, 152 FK structural checks, 10 append-only triggers and 26 ACL design tests passed.



## 11. LedgerCorrection current-source eligibility

Added a command predicate that rejects a source LedgerEntry which has already been used as a reversal leg in an earlier correction. A previous replacement leg remains eligible as the next correction's source, as required by the approved correction chain. The negative fixture uses a prior reversal as a new source; the physical FK/UNIQUE constraints accept the row, but the current-source predicate rejects it.

CI run **#142**, run ID **49888864152**, commit `9715fcdf68551f4de575236fae556e2eeae98216`: **SUCCESS**. Physical parity 447/447, semantic smoke, 152 FK structural checks, 10 append-only triggers and 26 ACL design tests passed.



## 9. GovernancePolicy effective-interval overlap predicate

Added a command-level half-open interval predicate for GovernancePolicy. Tests cover: (1) an overlapping candidate interval in the same Project is detected; (2) the same dates in another Project do not conflict; (3) adjacent intervals `[start, end)` and `[end, next_end)` are accepted. The fixture's `valid_to` is restored after the adjacency probe. This is a predicate test only; it does not provide transactional serialization against concurrent publishers or prove approval/result semantics.

CI run **#143**, run ID **49891661351**, commit `f310a7e6e6ea5a81619516a6d59b3be14d27d5f0`: **SUCCESS**. DDL, 447-column physical parity, UUID vectors, semantic smoke, ACL validator and 21 ACL design tests passed.


## 12. WorkLogCorrection review completion gate

The relational SQLite fixture now tests the completion predicate for a linked WorkLogCorrection. Positive case: all six stages are present and decided, including the valid case where all six decisions are `NO_EXISTING_RESULT`. Negative cases: one required stage is absent, or one item remains undecided. Both block completion.

This is a business-rule predicate test against the SQLite derivative schema. It is not evidence of production command atomicity, lock release, concurrent review closure or MySQL/InnoDB behavior.


## 13. WorkLogCorrection REVISED MeasurementRecord lineage

Added a cross-table predicate over actual SQLite tables. A valid `REVISED` Measurement item requires the replacement MeasurementRecord to directly supersede the declared source and to share its Project and ContributionInput. The positive direct-successor fixture passes; an existing replacement row with no matching supersedes link is rejected even though both ReviewItem FKs are valid.

This first probe is limited to MeasurementRecord. Other five review stages need their own lineage predicates. It is SQLite business-logic evidence only, not production command or MySQL engine evidence.


## 14. WorkLogCorrection REVISED lineage across the remaining five stages

Extended the actual-schema relational SQLite fixture with positive and negative lineage cases for VerificationRecord, Acceptance, Contribution, ContributionValuation and LedgerCorrection.

VerificationRecord and Acceptance replacements must directly supersede the declared source and share its ContributionInput. Contribution replacement must directly supersede the source while preserving Project, ProjectParticipant and ContributionType. ContributionValuation replacement must directly supersede the source and retain the same Contribution. Ledger ReviewItem must reference a LedgerCorrection whose source_entry_id equals the declared source_ledger_entry_id and whose replacement leg belongs to the same Project.

Each stage has a positive direct-successor case and a negative case where all referenced rows exist but the replacement is not the declared successor (for Ledger, the correction names a different source). This isolates the command-level lineage invariant from FK existence checks.

SQLite predicate evidence only. It does not prove production command atomicity or MySQL/InnoDB behavior. Ledger dimension compatibility and full reversal arithmetic are separate predicates.
