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
