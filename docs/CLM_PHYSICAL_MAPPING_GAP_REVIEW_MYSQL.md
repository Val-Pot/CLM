# CLM — Review of physical mapping gaps and PT-03 dependency closure

**Date:** 19.12.2026  
**Branch:** physical/mysql-design  
**Status:** analysis recorded; unresolved business choices remain open; no DDL created.

## 1. Scope reviewed

The review compared:
- `CLM_ER_MODEL.md`;
- `CLM_PD12_MANUAL_ALLOCATION_SPEC.md`;
- `CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md`;
- `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md` §7.6 and §7.2–7.3;
- `CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md`;
- `CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md`.

The four logical entities have candidate column mappings, but are not yet fully physically approved.

## 2. PT-03 dependency-closure impact

The approved PT-03 typed whitelist is:
CONTRIBUTION_INPUT, CONTRIBUTION_INPUT_VALUE, WORK_LOG, MEASUREMENT_RECORD, VERIFICATION_RECORD, ACCEPTANCE, CONTRIBUTION, CONTRIBUTION_VALUATION, LEDGER_ENTRY.

The global lock order additionally includes WorkLogCorrection, ReviewerAssignment, ReviewItem, ReviewLockRegistry, ProjectParticipant and ProjectRoleAssignment after the PT-03 typed resources. Do not silently change this approved order.

| New entity | Potential relationship to WorkLogCorrection closure | Assessment |
|---|---|---|
| PROJECT_STATUS_TRANSITION | No direct dependency on WorkLog or ContributionInput is specified | No PT-03 closure expansion indicated by current ER |
| SELF_ATTESTATION | References ContributionInput; audit status may become stale after a correction affecting that input | Potential closure dependency; must define correction semantics and whether attestation is superseded/invalidated/re-audited |
| SHARED_RESULT_ALLOCATION | References WorkItem and AgreementVersion, not ContributionInput directly | No direct closure membership established |
| SHARED_RESULT_ALLOCATION_LINE | References ContributionInput and ProjectParticipant; ContributionSource may reference the line | Potential closure dependency; a WorkLogCorrection can affect source facts used by an allocation line and downstream ContributionSource |

### Required decision before implementation

Do not add SelfAttestation or AllocationLine to the PT-03 whitelist by inference. First decide whether WorkLogCorrection:
1. invalidates/blocks an existing SelfAttestation;
2. requires an allocation line to be revised or re-confirmed;
3. requires downstream ContributionSource re-review when the input is corrected.

If any such effect is required, update the logical correction semantics, add typed lock resources and/or dependency edges, and revise the global lock order in one coordinated change. If not, document why these records remain immutable and independent after correction.

Until then PT-03 dependency closure remains OPEN for the new entities. This is a real gate for implementation and concurrency testing.

## 3. PD-12 physical design decisions still open

The manual allocation specification confirms the business rule: parties agree the distribution manually; no algorithm derives shares from WorkLog, AI use or indirect signals. It explicitly leaves the following open:

- allocation rule storage in existing AgreementContributionRule: DECIDED; normalized candidate controls are documented in §11 and the logical ER; no separate rule entity for MVP;
- multiple allocatable components within one WorkItem/result: CLOSED for MVP — separate WorkItems;
- changed or partially rejected result;
- partial allocation and carry-forward of remaining value;
- distinction between quantity, contractual value and monetary accrual;
- commands, permissions and party confirmations;
- physical keys, constraints, indexes and transaction serialization.

The current candidate schema has one `total_value` and one `unit_or_currency` per Allocation, with one line per ContributionInput. It therefore models one scalar allocation pool per WorkItem/allocation version. It does **not** yet model multiple components, component-specific units, or an independent Agreement allocation-rule structure. This limitation must be explicit in any MVP scope.

### ContributionSource reconciliation

The ER model requires ContributionSource to reference AllocationLine for distributed results. It also permits multiple ContributionSources from the same ContributionInput in partial recognition. Therefore:
- same-Project and same-Participant consistency must be enforceable across AllocationLine, ContributionInput and ContributionSource;
- cumulative recognized value sourced from one AllocationLine must not exceed that line's allocated_value;
- cumulative source allocation against a ContributionInputValue must not exceed that input value;
- both aggregate invariants require transactional serialization, not row-level CHECK alone;
- the exact lock set and order must be reconciled with PT-03 before implementation.

## 4. SelfAttestation unresolved lifecycle

Current ER has one SelfAttestation row with status PENDING_AUDIT/AUDIT_CONFIRMED/AUDIT_REJECTED and states that audit history is immutable, while a changed audit result is recorded as a new record/event. It does not define the new record's identity or supersession relation.

The physical candidate intentionally does not invent a supersedes column. Before DDL, select one explicit representation:
- append-only SelfAttestationAuditEvent child table;
- new SelfAttestation row with a defined supersedes chain;
- AuditEvent as the only history mechanism, with a precise event payload and uniqueness rules.

Also define whether the audit outcome can be changed, by whom, and whether the initial attestation content is immutable. CO-01/CO-02 remain mandatory in all variants.

## 5. GovernanceDecisionRound reconciliation

GovernanceDecisionRound has a candidate column specification in governance physical spec §11.1. It is not part of the previous 52-table audit coverage. The integrity matrix now records its checks, but the MySQL-specific active-round uniqueness mechanism is not yet implemented or tested.

The documented partial-unique-index syntax must be replaced before DDL by a MySQL 8.4-supported mechanism, such as a nullable STORED generated active key plus UNIQUE, subject to smoke test. The cross-row invariant between GovernanceDecision.status/current_round_no and round rows remains a transaction-command responsibility.

## 6. Numeric precision and unit semantics

PT-02 already requires separate DECIMAL precision/scale by semantic group and prohibits intermediate rounding. The new Allocation candidate must not invent p/s values. Before DDL, decide whether total_value/allocated_value use the existing quantity, measured_value, included_quantity or valuation precision family, or a distinct contractual allocation-value family. Also define whether unit_or_currency is a stable catalog code, an existing unit/currency field, or a normalized pair; the current ER only states a unit or currency and does not define a code registry.

## 7. ProjectStatusTransition / PD-13

Candidate table mapping is possible, but lifecycle guards and authorization are not closed. Existing status semantics do not provide the full transition/permission matrix for DRAFT, FORMING, ACTIVE, PAUSED, COMPLETED, CANCELLED and ARCHIVED. The table must not be treated as authorization enforcement. Before DDL, define:
- exact transition graph including restore semantics;
- permission/authority per transition;
- PAUSED operation allowlist;
- completion/cancellation guards and treatment of pending ContributionInput/Agreement/Allocation;
- whether ProjectDecision and GovernanceDecision references are mutually exclusive or may coexist.

## 8. Readiness decision

| Area | Current state | Gate |
|---|---|---|
| 53 subject rows in catalog | Counted; not all fully verified by DDL | Complete entity-to-column-spec matrix |
| GovernanceDecisionRound | Candidate column spec exists; matrix reconciliation recorded | MySQL 8.4 DDL smoke |
| Four newer logical entities | Candidate mapping exists | Resolve semantics and MVP inclusion |
| PT-03 closure for new dependencies | Potential SelfAttestation/AllocationLine edges identified | Explicit correction semantics + revised closure |
| PD-12 scalar allocation | Candidate model only | Confirm one scalar pool limitation or extend to components |
| PD-13 lifecycle | Logical mapping only | Transition/ACL/guard matrix |
| DECIMAL | Semantic groups approved; numeric boundaries open | p/s/ranges/rounding and unit semantics |
| SQLite fixture | Not created | Physical design gates above |

**No MySQL DDL, SQLite fixture, migration or test was created or executed in this review.**


## 9. PD-12 reconciliation — implementable invariants vs unresolved product choice

The source review separates constraints that follow from the current logical model from choices that cannot be settled by physical mapping alone.

### 9.1 Constraints that can be carried forward as candidate physical requirements

1. Allocation, WorkItem and AgreementVersion belong to one Project.
2. AllocationLine, its Allocation, ContributionInput and ProjectParticipant belong to one Project.
3. AllocationLine.project_participant_id equals ContributionInput.project_participant_id.
4. A ContributionSource referencing an AllocationLine must preserve the same ContributionInput and Participant identity; its Contribution must be in the same Project and belong to that Participant. Existing ContributionSource consistency with ContributionType also remains.
5. AllocationLine unit/currency matches its parent Allocation; recognition must not aggregate unlike units, currencies or value roles.
6. AllocationLine sum does not exceed Allocation.total_value; equality is conditional on the applicable Agreement rule.
7. Active recognized amounts sourced from one AllocationLine do not exceed that line's allocated_value.
8. Active recognized amounts sourced from one ContributionInputValue do not exceed that input value. This is a separate existing ContributionSource invariant, not replaced by the AllocationLine cap.
9. Aggregate checks are transactional and serialized; row-level CHECK is insufficient. Confirm/revise/recognize commands must share a compatible lock protocol, with PT-03 order explicitly reconciled before implementation.

These are candidate requirements, not a claim that the current schema or runtime enforces them. Scoped composite FK/candidate keys should be preferred for same-Project and same-owner relationships; aggregate limits require commands.

### 9.2 Product-shape question — resolved by user decision in §10

The present candidate schema represents one scalar pool per Allocation: one `total_value`, one `unit_or_currency`, and lines with values in that same unit. The manual allocation specification explicitly leaves multiple components open. The physical model cannot safely infer whether a result such as a deliverable may contain separately distributed components (for example, quantity plus contractual value, or components with different units/currencies).

**Resolution (user-confirmed):** one scalar allocation pool per WorkItem for MVP; distinct independently allocatable components are separate WorkItems. Multiple historical Allocation versions are permitted, with at most one effective CONFIRMED set for a WorkItem/result. See §10 for the complete decision.

This decision removes the need for a component identity/value/unit layer inside one WorkItem. It does not mark PD-12 physically closed; the remaining gates are listed in §10.

### 9.3 Consequence for current design

The scalar candidate is retained. Distinct components require distinct WorkItems; any parent grouping among those WorkItems is outside this PD-12 decision. The remaining work is to close rule binding, partial recognition/reallocation semantics, numeric semantics, ContributionSource caps and transaction/lock design.

No DDL, SQLite schema change or tests were created by this reconciliation.


## 11. PD-12 Agreement rule storage decision applied

**USER DECISION:** store the PD-12 allocation rule in the existing `AGREEMENT_CONTRIBUTION_RULE`; do not introduce a separate AllocationRule entity/table for MVP.

The logical rule is scoped to the existing unique pair `(agreement_version_id, contribution_type_id)` and receives three normalized controls:
- `shared_result_allocation_required`;
- `allocation_unit_or_currency` — one permitted code for the scalar pool, required when allocation is enabled;
- `full_allocation_required` — whether line totals must equal the parent total or an explicit remainder is allowed.

The rule is immutable once published/used; changes go through a new AgreementVersion/rule. Allocation and AllocationLine must use the rule's unit/currency, and the linked ContributionInputs must match its AgreementVersion and ContributionType. `rule_parameters` is supplementary and is not the sole storage for these key controls.

Still open: exact code registry/normalization for unit and currency; semantic family of scalar value; DECIMAL precision/scale; how an allowed remainder is represented and whether it can carry forward; command/party confirmation; active Allocation uniqueness and PT-03 lock integration; MySQL DDL and tests. The selected rule location closes only the choice between extending AgreementContributionRule and introducing a separate rule entity.


## 12. PD-12 scalar value semantics review

### Findings from the current domain model

1. ContributionInputValue.value is not semantically self-describing: it is interpreted together with unit, value_role and optional currency_code. A single ContributionInput may carry several values with different roles/units; these values must not be aggregated together.
2. ContributionSource.allocated_value is a recognized portion of one selected ContributionInputValue. Its unit/scale and value role follow that source value, and cumulative active recognition is capped by the source value.
3. ContributionValuation.amount is a separate valuation of an already recognized Contribution. It is not the original fact, not the AllocationLine amount by definition, and not a payment or Ledger posting.
4. ContributionLedgerEntry has separate quantity and monetary legs, constrained by balance_type/unit/currency. A Ledger entry is an accounting consequence, not the shared-result allocation itself.
5. Existing PT-02 grouping keeps unit-based quantities, monetary values, valuation amounts and Ledger amounts in separate DECIMAL semantic families. No p/s is approved by the existing grouping.

### Design conclusion

Do not define SHARED_RESULT_ALLOCATION.total_value as synonymous with ContributionValuation.amount or ContributionLedgerEntry.amount. Allocation is the agreed scalar distribution basis for a shared WorkItem result. It may be quantity-based or money-based only when the applicable AgreementContributionRule explicitly defines the semantic role and unit/currency. The allocation itself does not create a ContributionValuation or LedgerEntry.

The current fields allocation_unit_or_currency and unit_or_currency are insufficient to distinguish a quantity unit from a currency and to distinguish contractual value from a monetary amount. The physical mapping therefore needs one explicit semantic discriminator before DDL, for example a closed allocation_value_kind/value-role code (quantity vs contractual value vs monetary amount) or a strict reuse of an existing ContributionInputValue.value_role catalog. Do not add both mechanisms redundantly.

### Recommended MVP boundary — proposal, not user approval

Keep one scalar pool per WorkItem, and require every pool to declare exactly one semantic value kind and one compatible unit/currency. For MVP, do not treat Allocation as a Ledger posting or auto-create valuation. If the scalar kind is quantity, all line/source values must be compatible quantities; if contractual value, it remains a contractual allocation basis and not a payable balance; if monetary amount, it is a currency-denominated allocation basis but still does not post to Ledger until a separate recognized Contribution and Ledger command applies.

Before choosing numeric precision, resolve the semantic discriminator and the supported unit/currency catalogue. The existing DECIMAL grouping says no universal p/s and no intermediate rounding. Candidate total_value/allocated_value must use a precision family compatible with their chosen semantic kind and exact source values.

### Physical consequences to resolve

- Whether AllocationLine must reference a specific ContributionInputValue (rather than only ContributionInput) to prove value_role/unit/currency compatibility and enforce source cap.
- Whether a line may represent an allocation basis that is not identical to any one ContributionInputValue (in which case it needs its own explicitly typed semantic basis).
- How allocation_ratio is reconciled with allocated_value and total_value without implicit rounding.
- How an allowed unallocated remainder is represented and whether it can carry forward.

No field, enum, DECIMAL precision/scale or DDL is approved by this review. This is a semantic gap analysis, not a product decision.


## 13. PD-12 AllocationLine binding — decision applied

The user decision closes the source-binding choice: every AllocationLine must reference one exact ContributionInputValue belonging to its ContributionInput. The existing value_role is reused through normalized AgreementContributionRule.allocation_value_role; no second semantic enum is introduced. Qualitative-only inputs and independent contractual bases without a matching numeric InputValue are excluded from MVP.

Physical consequences: mandatory FK plus scoped composite ownership key; role and unit/currency match checks against the exact InputValue and AgreementContributionRule; both AllocationLine and InputValue recognition caps remain independently enforced transactionally. This does not close PT-03 lock integration or approve DECIMAL precision/scale and DDL.


## PD-12 decision — exact source and PT-03 implementation boundary

**USER DECISION APPLIED:** AllocationLine references an exact ContributionInputValue by mandatory composite FK. The existing value_role domain is reused through AgreementContributionRule.allocation_value_role. No new persistent typed lock resource is introduced. Project anchor is the first serialization lock; the existing CONTRIBUTION_INPUT_VALUE lock follows in the approved PT-03 order. Confirmed Allocation/AllocationLine are immutable and revision is versioned.

Three aggregate caps remain separate and transactional: Allocation line sum vs total_value; active recognition per AllocationLine; active recognition per ContributionInputValue. WorkLogCorrection dependency semantics for a source InputValue referenced by an AllocationLine remain open and are not silently treated as closed.


## 8. PD-12 correction dependency — resolved decision

WorkLogCorrection does not rewrite ContributionInputValue, Allocation or AllocationLine. A correction to WorkLog evidence is separate from amendment of the registered numeric InputValue. A ContributionInputValue referenced by a CONFIRMED AllocationLine is immutable; any replacement is a new InputValue and preserves the old historical row.

Correction review must discover affected AllocationLines through the affected ContributionInputs and their referenced InputValues under the Project anchor. Reviewer records an explicit allocation-impact decision in correction audit context. If the InputValue remains valid, record NO_ALLOCATION_IMPACT. If its basis is invalidated, correction review cannot close until each affected effective CONFIRMED Allocation is superseded or withdrawn; any replacement Allocation must reference valid InputValues and satisfy all three PD-12 caps. No automatic recalculation or transfer of line values is permitted.

Allocation/AllocationLine are not added to the PT-03 typed whitelist or persistent review locks. The impact decision is correction-level audit data, not a seventh review stage. All discovery, supersession/withdrawal and close operations serialize through the Project anchor.


## PD-12 allocation-impact audit decision

Use the existing append-only AuditEvent, one event per affected AllocationLine. `object_type` is `SHARED_RESULT_ALLOCATION_LINE`, `object_id` is the exact line ID, `project_id` is the Project, `actor_user_id` is the assigned Reviewer, `context_reference` is `WLC:<work_log_correction_id>`, and `result` is `SUCCESS`. `action_code` is either `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`.

The event is the authoritative binary decision. Correction close requires a decision for each discovered line; an impact_detected decision requires superseding or withdrawing the affected effective CONFIRMED Allocation first. No new table, seventh ReviewItem stage or rationale field is added. The existing correction reason and ReviewItem rationale retain their existing roles.


## PD-12 correction-impact transaction — decision

The affected AllocationLine set is the set of effective CONFIRMED lines whose exact ContributionInputValue belongs to the full transitive WorkLogCorrection dependency closure, including sibling ContributionInputs reached through shared Contribution. Historical superseded/withdrawn Allocation versions and DRAFT versions are excluded. Discovery occurs after Project anchor and PT-03 closure locks; close recomputes the set using current reads.

To freeze this set, all allocation create/edit/confirm/revise commands must check the active WorkLogCorrection review lock on the relevant ContributionInput after acquiring Project anchor and existing PT-03 ContributionInput/InputValue locks. No new typed lock resource is introduced. One immutable AuditEvent decision is required per Correction/AllocationLine pair; same-decision retries are idempotent and opposite decisions fail. Close requires every line to have a decision and every impact_detected Allocation to be superseded/withdrawn. Correction status, close event and lock release are atomic. MySQL 8.4 two-session tests are mandatory for race and rollback guarantees.


## PD-12 correction-impact snapshot

The affected AllocationLine set is recorded at review-open as one system-authored append-only AuditEvent per discovered effective CONFIRMED line, action_code `work_log_correction.allocation_source.discovered`. Reviewer decisions are separate events; close validates one decision per discovery event. Normal allocation mutations against locked ContributionInputs are blocked, except a correction-linked remediation command backed by an `impact_detected` decision, which may supersede/withdraw the affected Allocation and create a replacement version under Project anchor and PT-03 InputValue locks. Replacement lines are outside the original snapshot. This exception is necessary to permit remediation while preserving the correction review lock.
