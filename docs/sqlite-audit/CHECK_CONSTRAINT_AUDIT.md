# SQLite CHECK and row-level invariant audit

Date: 2026-12-16  
Branch: `physical/mysql-design`

## Scope

Static comparison of the five MySQL physical specifications with the 383 CHECK expressions currently present in `db/sqlite/schema.sql` (54 tables). This pass distinguishes row-local conditions that can be expressed as CHECK from cross-row, cross-table, authorization, lifecycle and transaction invariants.

## Row-local conditions represented in SQLite

| Area | Implemented condition | Assessment |
|---|---|---|
| UUID representation | BLOB length 16 for identifier columns | SQLite representation of BINARY(16) |
| JSON objects | JSON validity and object root for object-valued columns | Implemented where defined |
| AgreementVersion | positive version number; valid_to not earlier than valid_from; optional raw_text_hash and parameterized_text_hash are BLOBs up to 64 bytes | Matches source VARBINARY(64); hash algorithm/format remains unresolved |
| AgreementTerm | exact HOURLY_RATE / RISK_COEFFICIENT shape; rejects unknown type | Matches explicit CHECK candidate |
| AgreementContributionRule | measurement_required implies method_version_id | Matches explicit local CHECK |
| MethodVersion | positive version; half-open interval with valid_to > valid_from | Matches source |
| MeasurementRecord | prohibits self-supersession | Matches source; cycles require transaction/trigger |
| WorkLog | ended_at >= started_at; quantity requires unit; status allowlist | Matches source row-local requirements |
| WorkLogRevision | previous_values object; change_type UPDATE/CANCEL | Row-local portion implemented |
| WorkLogCorrection | REPLACE requires replacement; CANCEL forbids it; review metadata/status consistency | Row-local portion implemented |
| ReviewItem | stage/source/replacement mapping, decision values, review metadata, rationale and stage-specific replacement shape | Broadly represented and covered by semantic smoke tests |
| ReviewerAssignment | revocation fields all-null/all-present; revoked_at > assigned_at | Matches source |
| ProjectDecisionParticipant | acknowledgement status and timestamp consistency | Matches source |
| ProjectProcessProfileVersion | positive version; BASIC/EXTENDED/FULL allowlist | Implemented |
| ContributionInputProfileAssignment | positive interval | Implemented |
| GovernancePolicy | positive version; valid_to > valid_from; JSON object | Row-local portion implemented |
| GovernanceDecision | positive round; voting_deadline > opened_at when both supplied | Implemented |
| GovernanceVote | positive round/version; valid interval; ACTIVE requires value and WITHDRAWN forbids it | Implemented |
| GovernanceRandomDraw | purpose allowlist; candidates JSON array; seed commitment representation | Implemented |
| Evidence | size_bytes is stored as a decimal TEXT string, constrained to unsigned 64-bit range 0…18446744073709551615; checksum is optional 32-byte BLOB | SQLite preserves the full MySQL BIGINT UNSIGNED domain without signed 64-bit overflow; adapter must bind/parse decimal text |
| VerificationRecord / Acceptance / Contribution / Valuation | status/result allowlists and self-supersession prohibition | Implemented |
| ContributionSource | allocation fields either all absent or all present | Row-local portion implemented |
| LedgerEntry | exactly one complete quantity/unit or amount/currency pair | Matches PD-02 |
| LedgerCorrection | source/reversal/replacement IDs are distinct | Row-local portion implemented |
| ReviewLockRegistry | resource allowlist and exactly one matching typed ID | Implemented |

## Explicitly not CHECK-enforceable or still unresolved

1. GovernancePolicy `approved_by_decision_id` is required when published. The status catalogue is explicitly not yet fixed, so a status-dependent CHECK cannot be authored without inventing the publication code. Once the catalogue is approved, add the local CHECK.
2. GovernancePolicy intervals must not overlap within one Project. This is a cross-row invariant and belongs to the Project-anchored transaction/command.
3. GovernancePolicy approval must reference a closed, positive GovernanceDecision approved under the previous policy. The same-Project FK exists; result/status and temporal policy checks require a command.
4. AgreementContributionRule / ContributionInput Project, AgreementVersion and ContributionType compatibility is cross-table and remains command-level.
5. MeasurementRecord eligibility under BASIC/EXTENDED/FULL and rule/method compatibility are cross-table command checks.
6. Verification/Acceptance participant identity, same-Project checks and self-acceptance are cross-table command checks.
7. ContributionSource same-Project / same-Participant / same-ContributionType consistency and aggregate allocation cap are transaction-level checks; ordinary CHECK cannot sum other rows.
8. ContributionValuation FULL-only eligibility, source-profile aggregation and AgreementVersion Project match are command-level.
9. LedgerEntry sign/zero rules by entry_type and LedgerCorrection leg compatibility/reversal arithmetic are not yet fully specified or are transaction-level.
10. GovernanceVote electorate eligibility, applied_weight equality and option-key validity require snapshot-aware command validation.
11. WorkLogMeasurement full-vs-partial mutual exclusion and profile eligibility require transaction/locking logic.
12. ACL scope, delegation validity, role membership, actor identity and review authorization are command-level checks.
13. Supersession cycle detection and cross-row immutability are not guaranteed by self-FK plus self-link CHECK alone.
14. Strict append-only protections are now represented by 10 SQLite triggers on AuditEvent, ContributionLedgerEntry, WorkLogRevision, GovernanceRandomDraw and GovernanceElectorateEntry. Conditional immutability and lifecycle-bearing entities remain command-/column-level rules; see `APPEND_ONLY_IMMUTABILITY_AUDIT.md`.

## Known CHECK implementation caveats to validate

- SQLite CHECK expressions that evaluate to NULL are accepted. Required columns must therefore remain NOT NULL; nullable columns need explicit predicates where NULL must be rejected.
- Decimal values are stored as TEXT. Numeric range/sign comparisons using SQLite CAST are not equivalent to exact MySQL DECIMAL semantics. Use command validation or exact decimal test helpers; do not claim numeric precision parity.
- JSON1 availability is a runtime requirement for this SQLite test schema.
- MySQL 8.4 CHECK evaluation and generated-column interactions require a separate clean-install engine test.

## Result

This is a static row-level inventory, not a full proof of parity. No additional DDL was changed during this pass because the remaining candidates depend on unresolved status catalogues, cross-table rules, transaction protocols, or explicit immutability scope. The next concrete DDL candidate is the status-dependent GovernancePolicy approval CHECK once status codes are fixed; the next implementation review is append-only trigger scope.


## Follow-up: physical text and temporal domains

The derived SQLite schema now applies binary, printable-ASCII semantics to 75 coded fields and validates three currency fields as exactly three uppercase ASCII letters. The 65 DATETIME(6) fields use a canonical UTC representation with six fractional digits and calendar checks; four DATE fields use calendar-date checks. Positive/negative examples are part of semantic smoke. These checks do not validate membership in the ISO 4217 registry and do not replace MySQL 8.4 engine tests. See `SQLITE_DDL_STATUS.md` for the CI run and limitations.
