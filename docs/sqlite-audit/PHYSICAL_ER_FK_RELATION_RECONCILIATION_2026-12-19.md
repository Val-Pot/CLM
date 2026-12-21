# B-02 — SQLite FK relation reconciliation (2026-12-19)

**Branch:** `physical/mysql-design`  
**Baseline HEAD reviewed:** `73ba476d39835ae84e1ce6b88e304b2cbe6f65db`  
**Scope:** compare the current SQLite FK tuples with the Logical ER, Physical Integrity Matrix and the five table-specification documents. This is a static relation review, not MySQL DDL or concurrency evidence.

## 1. Result

The current SQLite schema contains 160 declared FK constraints across 58 tables. The prior structural probe established that all referenced parent tables exist and every referenced parent tuple is backed by a declared PRIMARY KEY or UNIQUE key.

That result establishes referential target validity only. The present review classifies relation families by their intended enforcement boundary:

- **MATCH** — the physical FK tuple directly implements the documented relation or same-Project scope.
- **INTENTIONAL SUPPORTING FK** — reference/catalogue or technical FK; not a separate logical business relation.
- **COMMAND-LEVEL INVARIANT** — deliberately not expressible by the selected FK shape; the named transaction command must validate it.
- **DEFERRED CANDIDATE** — relation belongs to a candidate entity/field set outside the admitted 53-table schema.
- **GAP / NEEDS DECISION** — the documented invariant is not yet tied to a sufficiently explicit enforcement owner or verified command.

No missing parent tuple was found. This does not mean that every required logical relation is present.

## 2. MATCH — direct relation and same-Project FK coverage

The following relation families have physical FK tuples matching the current integrity design:

| Relation family | Current physical FK pattern | Disposition |
|---|---|---|
| ProjectDecision supersedes | `(project_id, supersedes_decision_id) → project_decisions(project_id, project_decision_id)` | MATCH — same-Project lineage |
| ProjectDecisionParticipant | Two scoped FKs from `(project_id, project_decision_id)` and `(project_id, project_participant_id)` | MATCH — both parents constrained to one Project |
| ContributionInputProfileAssignment | Scoped FKs to ContributionInput and ProfileVersion | MATCH — common Project |
| AgreementParty | Scoped FKs to Agreement and ProjectParticipant | MATCH — common Project |
| WorkLog | Scoped FK to ProjectParticipant; optional WorkItem FK scoped by Project; Input link scoped by Participant | MATCH — documented physical scope |
| WorkLogCorrection | Scoped source and replacement WorkLog FKs | MATCH — source/replacement same Project |
| WorkLogCorrectionReviewerAssignment | Scoped FKs to Correction and reviewer/assigner/revoker ProjectParticipants | MATCH — common Project |
| ContributionInputEvidence / MeasurementEvidence | Two scoped FKs to subject and Evidence | MATCH — common Project |
| GovernancePolicy / GovernanceDecision | Scoped Policy ↔ Decision approval and Decision ↔ Policy FKs | MATCH — common Project |
| GovernanceElectorateEntry | Scoped FKs to Decision and ProjectParticipant | MATCH — common Project |
| GovernanceVote | FK to the Decision/Participant pair in the electorate snapshot | MATCH — snapshot membership; eligibility and weight remain command checks |
| MeasurementRecord supersedes | Composite Input/predecessor FK | MATCH — predecessor is for the same Input |
| VerificationRecord / Acceptance supersedes | Composite Input/predecessor FK | MATCH — predecessor is for the same Input |
| Contribution supersedes | Composite Project/Participant/Type/predecessor FK | MATCH — same recognition series |
| ContributionSource exact InputValue | Composite `(contribution_input_id, contribution_input_value_id)` FK | MATCH — selected value belongs to selected Input |
| LedgerEntry | Scoped ProjectParticipant and optional Contribution FKs | MATCH — participant/contribution Project scope |
| LedgerCorrection | Scoped source/reversal/replacement LedgerEntry FKs | MATCH — all legs in the correction's Project |

These matches do not validate business conditions beyond the declared FK tuple. For example, a same-Project FK does not prove an actor has the required role.

## 3. INTENTIONAL SUPPORTING FK

The following direct references are expected and do not require an additional Project scope column in the child:

- User, Permission, role, method, contribution type, BalanceType and unit/value-role catalogue references.
- AgreementVersion → Agreement and AgreementContributionRule → AgreementVersion / ContributionType / MethodVersion.
- GovernanceDecisionRound → GovernanceDecision.
- WorkLogRevision → WorkLog and its author User.
- ReviewItem typed source/replacement references to the relevant downstream record classes.
- AuditEvent references to actor, delegation and Workspace/Project scope.
- ReviewLockRegistry typed resource references.

These are valid parent references, but their presence alone does not prove actor identity, lifecycle, stage compatibility, or full review dependency closure.

## 4. COMMAND-LEVEL INVARIANT — required explicit command ownership

The following relation semantics are intentionally broader than their current FK tuples. The Physical Integrity Matrix and specification documents assign them to transaction commands; they must not be misreported as FK-enforced.

| Relation / tables | What current FKs establish | Required command-level validation |
|---|---|---|
| ContributionInput → Rule / AgreementVersion / Project / ContributionType | Input has Project, Participant, Rule and Type references; Participant is Project-scoped | Input creation must prove Rule's AgreementVersion belongs to the Input Project and Rule ContributionType equals Input ContributionType; profile compatibility and submitter authorization also required |
| VerificationRecord / Acceptance → Input and acting Participant/User | Parent references exist; supersedes predecessor is same Input | Verify/accept command must prove actor Participant belongs to Input Project, Participant.user_id equals actor User, authority is valid, and acceptance conflict/self-acceptance rules hold |
| ContributionSource → Contribution and ContributionInput | Each parent reference exists; exact InputValue FK is scoped to its Input | Recognition command must prove Contribution/Input share Project, Participant and ContributionType; quantitative fields match the exact InputValue; active allocations remain within source caps |
| ContributionValuation → Contribution and AgreementVersion | Both parent references exist | Valuation command must prove AgreementVersion and Contribution share Project, all sources have FULL profile assignment, valuation_required is consistent, and supersedes lineage is valid |
| WorkLogMeasurement → WorkLog and MeasurementRecord | Both parent references exist | Measurement-link command must prove same Input/Project/Participant, allowed profile/rule, unit compatibility, and full-vs-partial exclusivity and sum cap |
| WorkLogCorrectionReviewItem → Correction and typed stage records | Typed records exist | Review command must validate stage ↔ typed FK mapping, source/replacement direct-successor lineage, same Project/Input/Participant, and stage decision semantics |
| GovernanceVote → electorate snapshot | Vote participant is present in the Decision snapshot | Vote command must validate ELIGIBLE status, applied_weight equality, option membership, round/deadline, version continuity and current-vote uniqueness |
| GovernanceRandomDraw → GovernanceDecision | Decision exists | Governance close/draw command must validate candidates, algorithm/version/seed and selected-candidate membership |
| LedgerCorrection → LedgerEntry legs | All legs belong to the same Project | Correction command must validate same Participant, BalanceType, measurement dimension and unit/currency; current source and allowed entry_type/sign rules |
| ReviewLockRegistry → typed resources | Referenced typed resource exists | Review-open/close commands must construct and recheck complete dependency closure under Project anchor and enforce deterministic lock order |
| AuditEvent → polymorphic object reference | Typed FK fields are constrained where populated | Command must validate object_type/object_id pairing, actor authority and event correlation/idempotency; polymorphic identity itself is not a normal FK |

The authoritative command boundaries are documented in:
- Integrity Matrix §§3.6.1 and 5;
- Recognition/Ledger spec §§11 and 13;
- Agreement/Input/Measurement spec §§8, 14 and 16;
- WorkLog/Review spec §§3.1, 5–7 and its command/closure sections;
- Decisions/Evidence/Governance spec §§15 and 17.

## 5. DEFERRED CANDIDATE — explicit scope omission

The following Allocation relations are not present in the current admitted SQLite schema because the candidate tables/fields remain outside the 53-table catalogue:

- `shared_result_allocations`;
- `shared_result_allocation_lines`;
- `contribution_sources.shared_result_allocation_line_id`;
- five PD-12 rule fields on `agreement_contribution_rules`.

This is a documented candidate-scope omission, not a broken FK. It remains a B-03 / PD-12 decision and must not be silently treated as implemented by the current schema.

## 6. GAP / NEEDS DECISION

1. **Command inventory must be made executable and traceable.** The matrix describes required semantics, but the current SQLite FK probe does not prove that every command listed above exists or enforces them. Recognition, valuation, measurement-link, vote, correction-review and ledger-correction command predicates need an explicit test inventory and evidence references.
2. **Verification / Acceptance same-Project actor checks.** Scalar participant and User FKs cannot prove that the actor Participant belongs to the Input's Project or that the two actor identifiers identify the same person. The spec assigns this to the command; this is acceptable only if that command boundary is explicit and mandatory for all writes.
3. **ReviewItem stage lineage.** The typed FKs guarantee existence, not that the replacement is the direct successor of the declared source. The current evidence covers command predicates for some stages, but equivalent coverage and production command behavior must be checked for all stages.
4. **ProjectStatusTransition** is a candidate table outside the 53-table subject catalogue. Its lifecycle/decision same-Project integrity must be reconciled separately against the candidate lifecycle spec; do not fold it into the 53-table FK match count.
5. **GovernanceDecisionRound** is in the 53-table catalogue and has a candidate column spec. Its decision FK exists, but its round-number, lifecycle and uniqueness semantics remain a row-level/constraint reconciliation item, not proven by the FK inventory.

No additional supporting `project_id` columns are recommended merely to duplicate scope in complex chains already assigned to PD-11 command enforcement. Any change to that boundary requires a separate explicit decision.

## 7. Limits and next work

This review does not establish:
- completeness of every required FK against every logical ER relation;
- full column/NULLability/PK/candidate-key/UNIQUE/CHECK/trigger parity;
- MySQL 8.4 DDL acceptance;
- transaction atomicity, InnoDB locking, isolation or concurrency correctness;
- runtime ACL or command-service enforcement.

Next B-02 work:
1. Reconcile UNIQUE and candidate keys against the Logical ER and the Integrity Matrix.
2. Review CHECKs, partial/generated uniqueness and trigger semantics against the specs.
3. Create a command-invariant test coverage matrix for the command-level rows above.
4. Record any genuine missing relation or unresolved enforcement owner as a blocker rather than silently changing SQLite.

**Disposition:** FK structural inventory complete; relation-family reconciliation partially complete. B-02 remains OPEN. No production MySQL DDL or migrations are authorized by this report.


## 8. Initial UNIQUE / candidate-key / CHECK spot review

The next B-02 pass has started against the current schema blob SHA `7688cd6fe82d98324a71fbb3df95ad7da072f956`. This is a targeted spot review, not a complete 58-table constraint inventory.

### Confirmed structures

- `governance_decision_rounds`: composite primary key `(governance_decision_id, round_no)`; one-open-round partial UNIQUE index on `governance_decision_id WHERE round_status='OPEN'`; round range and OPEN/CLOSED timestamp consistency CHECKs. The parent FK is to GovernanceDecision. This matches the intended one-open-round-per-Decision structure at the SQLite derivative level.
- `work_log_correction_reviewer_assignments`: scoped composite FKs to Correction and ProjectParticipants; all-or-none revocation metadata and revocation-after-assignment CHECKs; partial UNIQUE active assignment index on Correction.
- `governance_votes`: UNIQUE version identity `(governance_decision_id, round_no, project_participant_id, version_no)`; partial UNIQUE current-vote index on `(governance_decision_id, round_no, project_participant_id) WHERE valid_to IS NULL`; electorate-pair FK and local vote-status/value CHECK.
- `contribution_ledger_entries`: CHECK enforces exactly one complete measurement dimension, quantity+unit XOR amount+currency.
- `contribution_ledger_corrections`: source/reversal/replacement uniqueness, distinct-leg CHECKs and scoped same-Project FKs.
- Supersedes tables inspected in the current schema use UNIQUE predecessor keys and self-reference guards; same-Input or same-Project identity is supplied by the composite FKs where documented.

### Concrete discrepancy requiring disposition

**WorkLogMeasurement full-inclusion uniqueness:** the Integrity Matrix §4 requires a generated nullable full-inclusion key + UNIQUE to ensure no more than one `included_quantity IS NULL` row per WorkLog, in addition to command-level prohibition of full/partial mixing and the partial-sum cap. The current SQLite table has only UNIQUE `(work_log_id, measurement_record_id)` and a positive-value CHECK for non-NULL `included_quantity`; no partial/generated unique index for one NULL/full row was found in the schema index inventory.

This is a **GAP / NEEDS DECISION**, not a confirmed implementation. Decide whether the SQLite derivative should add an expression/partial UNIQUE index equivalent and define the corresponding MySQL generated-key design, or whether the integrity matrix should explicitly assign this uniqueness entirely to the mandatory measurement-link command. Do not silently claim the current schema enforces it.

### ReviewItem stage-level uniqueness

The schema has six source-specific UNIQUE constraints plus `ux_review_item_stage_level`, a conditional expression UNIQUE index for the source-less stage case. These cover duplicate source/stage rows at a structural level. They do not prove direct-successor lineage or same Project/Input identity of typed replacement records; those remain command predicates. Current review notes include a positive/negative SQLite predicate probe for MeasurementRecord lineage, but equivalent evidence for all six stages and production command execution is still required.

### Boundary

The targeted structures above do not complete the all-table PK/candidate-key/UNIQUE/CHECK/trigger reconciliation. B-02 remains OPEN. No DDL authorization is implied.


## 9. Broader UNIQUE / CHECK inventory — active membership and participation

A further targeted scan compared the active-identity requirements in Integrity Matrix §3 with the actual SQLite table declarations, explicit indexes and trigger names.

### Confirmed missing declarative active-pair uniqueness

| Table | Integrity Matrix requirement | Current SQLite schema | Disposition |
|---|---|---|---|
| `workspace_members` | At most one active row per `(workspace_id, user_id)` | No UNIQUE pair, no partial UNIQUE index on active rows, no generated active key, and no trigger enforcing the pair | GAP / NEEDS DECISION |
| `project_participants` | At most one active row per `(project_id, user_id)` | Has UNIQUE `(project_id, project_participant_id)` for scoped references, but no active-pair uniqueness on `(project_id, user_id)`, no partial UNIQUE index/generated active key, and no trigger enforcing the pair | GAP / NEEDS DECISION |

The current schema has ordinary lookup indexes on `(user_id, workspace_id)` and `(user_id, project_id)`; these are non-unique access paths and do not prevent duplicate active memberships/participations.

This is distinct from temporal role assignments. The latter intentionally allow historical intervals and require an anchor + interval-overlap transaction check; simple pair uniqueness would be incorrect. The two gaps above concern the current active membership/participation identity specifically.

### Required disposition

For each table, choose and document one enforceable design:
1. SQLite partial UNIQUE index with the active-status predicate, plus a MySQL 8.4 nullable generated active key + UNIQUE (or another engine-tested equivalent); or
2. explicit command-only uniqueness, with mandatory serialization anchor, all write paths forced through the command boundary, and positive/negative concurrency tests on MySQL 8.4.

Because these are identity invariants already stated in the Integrity Matrix, leaving them as ordinary non-unique indexes is not sufficient. Do not change the SQLite schema until the selected enforcement strategy is reconciled with the logical membership lifecycle and historical-row policy.

### Updated B-02 disposition

The targeted scan now identifies at least three concrete UNIQUE enforcement gaps:
- WorkLogMeasurement: at most one full-inclusion (NULL quantity) row per WorkLog.
- WorkspaceMember: at most one active row per Workspace/User.
- ProjectParticipant: at most one active row per Project/User.

B-02 remains OPEN. The full all-table UNIQUE/CHECK/trigger inventory and command-level test coverage are still incomplete.


## 10. CHECK / trigger semantics — first systematic pass

**Schema blob reviewed:** `7688cd6fe82d98324a71fbb3df95ad7da072f956`. The SQLite file declares 31 triggers. This pass inspected trigger bodies and grouped their actual enforcement effects; it is not yet a complete row-by-row trigger-to-spec reconciliation for all 53 subject tables.

### Trigger families and observed effects

| Table / family | Trigger protection observed | Disposition |
|---|---|---|
| `project_status_transitions` | UPDATE and DELETE rejected | Append-only history guard present; candidate table remains outside the 53-table catalogue and PD-11 same-Project decision reference remains open |
| `contribution_input_values` | INSERT and relevant UPDATE validate ValueRole ↔ unit/currency dimension and currency-vs-unit shape | Domain guard present; numeric range/scale and complete PD-12 semantics remain separate |
| `governance_decision_rounds` | opened_at/deadline immutable; only OPEN → CLOSED once; DELETE rejected | Lifecycle/history guards present; full command/concurrency contract remains outside this SQLite trigger review |
| `verification_records` | only CURRENT → SUPERSEDED; payload and identity columns must remain unchanged; DELETE rejected | Status-only and no-delete guards present |
| `acceptances` | only CURRENT → SUPERSEDED; payload and identity columns must remain unchanged; DELETE rejected | Status-only and no-delete guards present |
| `contributions` | only ACTIVE → SUPERSEDED/WITHDRAWN; payload and identity columns unchanged; DELETE rejected | Status-only and no-delete guards present |
| `contribution_valuations` | only ACTIVE → SUPERSEDED/WITHDRAWN; payload and identity columns unchanged; DELETE rejected | Status-only and no-delete guards present |
| `governance_policies` | transition guard; approved/published content guard with narrowly permitted publication/valid_to changes; non-DRAFT DELETE rejected | Lifecycle and terminal-history guards present; inspect all transition predicates against policy lifecycle spec in remaining row-level pass |
| `governance_decisions` | DRAFT → OPEN → CLOSED lifecycle; opened/deadline/round fields guarded; closed result fields immutable; options validated on INSERT and immutable on UPDATE | Lifecycle and original-options guards present; options root JSON contract remains PT-04 |
| `audit_events` | UPDATE and DELETE rejected | Append-only guard present |
| `contribution_ledger_entries` | UPDATE and DELETE rejected | Append-only guard present |
| `work_log_revisions` | UPDATE and DELETE rejected | Append-only guard present |
| `governance_random_draws` | UPDATE and DELETE rejected | Immutable history guard present |
| `governance_electorate_entries` | UPDATE and DELETE rejected | Immutable snapshot guard present |

### Confirmed open gaps / decisions

1. **MeasurementRecord immutability — GAP / NEEDS DECISION.** The source spec §15 item 9 leaves the exact database-protected field set open. §17 explicitly says the SQLite derivative has no status-only immutability trigger and currently permits payload updates. The accepted principle is that a committed measurement result and its basis are not overwritten, but the exact transition mechanism is not approved. Decide whether the entire row is immutable except a one-way ACTIVE → SUPERSEDED transition, and whether any other transitions are legitimate. Then align spec, SQLite derivative and tests. Do not silently add a trigger before that decision.
2. **WorkspaceMember / ProjectParticipant active identity.** The prior UNIQUE review found no active-pair UNIQUE guard or enforcing trigger for either table. Trigger inventory does not close those gaps.
3. **Other immutable / lifecycle tables.** A trigger being present on selected tables does not establish that every table whose specification describes immutability, append-only history or status-only updates is protected. The remaining pass must map every one of the 53 subject-table rows to: exact trigger(s), declarative constraints, mandatory command invariant, or explicit GAP / DEFERRED disposition. Trigger names alone are not evidence of equivalent semantics.

### Scope limits

The observed guards are SQLite derivative behavior only. They do not establish MySQL 8.4 trigger syntax/acceptance, InnoDB concurrency behavior, ACL enforcement, or completeness of all command paths. CHECK constraints and triggers cannot replace the command-level same-Project, actor-identity, profile/rule, temporal-overlap, aggregate-cap and review-closure validations listed in §4.

**Disposition:** first trigger-body pass complete; full 53-table CHECK/trigger reconciliation remains OPEN. B-02 remains OPEN. No production MySQL DDL or migrations are authorized.


## 11. Immutable-history coverage against Integrity Matrix §6

This pass compared the Integrity Matrix §6 candidate list with the actual 31 SQLite trigger bodies and the current physical specifications. The result is a protection-ownership inventory, not a claim that every candidate must use a SQLite trigger.

| Table / record family | Integrity Matrix §6 intent | SQLite trigger protection | Current disposition |
|---|---|---|---|
| `agreement_versions` | After agreement, content is not rewritten; changes use a new version | No table trigger found | GAP / NEEDS DECISION — define exact post-agreement boundary, permitted interval/status changes, and mandatory command/DB protection |
| `project_process_profile_versions` | Published version immutable | No table trigger found | GAP / NEEDS DECISION — publication boundary and immutable payload protection not represented by trigger; prove command/privilege enforcement or add derivative guard after decision |
| `project_decisions` | Decision is superseded by a new row; original decision text is not updated | No table trigger found | GAP / NEEDS DECISION — no SQLite trigger prevents payload UPDATE/DELETE; define whether status-only SUPERSEDED is allowed and prove command/DB boundary |
| `work_log_revisions` | Append-only | UPDATE and DELETE triggers present | TRIGGER GUARD PRESENT |
| `work_log_corrections` | After decision, history should not be rewritten/deleted | No table trigger found | GAP / NEEDS DECISION — specify whether protection begins at creation, review-open, or terminal decision; define permitted lifecycle updates |
| `work_log_correction_review_items` | Accepted decisions remain immutable and retained | No table trigger found | GAP / NEEDS DECISION — stage outcome and decision immutability need explicit update/delete contract |
| `measurement_records` | Committed measurement result/basis not overwritten | No table trigger found | GAP / NEEDS DECISION — already documented in §10 and source spec §§15/17 |
| `verification_records` / `acceptances` | Immutable payload; only CURRENT → SUPERSEDED | Status-only UPDATE and no-DELETE triggers present | TRIGGER GUARD PRESENT |
| `contributions` / `contribution_valuations` | Immutable payload; only documented terminal/supersession transitions | Status-only UPDATE and no-DELETE triggers present | TRIGGER GUARD PRESENT |
| `contribution_ledger_entries` | Append-only | UPDATE and DELETE triggers present | TRIGGER GUARD PRESENT |
| `contribution_ledger_corrections` | Correction history retained; no rewriting of completed correction legs | No table trigger found | GAP / NEEDS DECISION — define whether any status/metadata transition is allowed and establish enforcement |
| `governance_electorate_entries` / `governance_random_draws` | Immutable snapshot / draw protocol | UPDATE and DELETE triggers present | TRIGGER GUARD PRESENT |
| `governance_votes` | Vote versions are historical records; interval/version history must not be overwritten | No table trigger found | GAP / NEEDS DECISION — define allowed closure of valid_to and immutable vote payload; current-vote uniqueness alone does not protect history |
| `audit_events` | Append-only | UPDATE and DELETE triggers present | TRIGGER GUARD PRESENT |
| `governance_policies` / `governance_decisions` | Published/terminal policy and decision lifecycle; original decision options immutable | Lifecycle/content triggers present | TRIGGER GUARD PRESENT for the inspected lifecycle predicates; full field-by-field parity still required |

### Interpretation and limits

- Integrity Matrix §6 calls these **candidates** for UPDATE/DELETE protection and explicitly allows documented status-only transitions. Absence of a SQLite trigger is therefore not by itself proof of a design defect if a mandatory command/DB-privilege boundary is specified and tested.
- However, the current evidence does not provide a complete per-table mapping from each immutable-history requirement to a concrete trigger, privilege restriction, stored command or application command with complete write-path coverage and negative tests.
- For the tables marked GAP / NEEDS DECISION, do not infer that ordinary application convention is sufficient. The protection owner, exact protected columns, allowed transitions and all write paths must be named.
- `governance_votes` needs special care: closing a prior version's `valid_to` is a permitted history operation, but the vote identity/value/actor/round/version payload must not be rewritten. A blanket no-UPDATE trigger would be incorrect; a status/interval-only guard or mandatory atomic command is required.
- `work_log_corrections` and `work_log_correction_review_items` similarly need an explicit distinction between mutable in-progress workflow fields and immutable source/decision history. A blanket trigger must not block legitimate lifecycle progression.

**Disposition:** immutable-history ownership is not fully reconciled. Several required protections are present, but multiple table families still lack a demonstrated DB/command enforcement contract. B-02 remains OPEN; no SQLite schema change is made in this pass.


## 12. Follow-up: payload fields not covered by existing lifecycle triggers

A second body-level inspection identified two additional concrete protection gaps and one partial-coverage issue.

### 12.1 GovernanceDecision payload is only partially guarded

The current `trg_governance_decision_lifecycle_guard` protects:
- status transitions DRAFT → OPEN → CLOSED;
- opened_at and overall_voting_deadline after first assignment;
- voting_deadline/current_round_no changes under the stated next-round conditions;
- closed_at, result, close_reason and closed_by_user_id after CLOSED.

A separate trigger protects `options` from UPDATE.

However, the lifecycle trigger does not compare or freeze these other GovernanceDecision columns:
- `project_id`;
- `governance_policy_id`;
- `decision_type`;
- `subject`;
- `description`;
- `created_by_user_id`.

The current trigger therefore does not, by itself, enforce the complete immutable decision identity/context described by the physical specification. This is **GAP / NEEDS DECISION**: establish which fields are mutable while DRAFT and which become immutable at OPEN (or earlier), then extend the SQLite guard or document and test a mandatory command/DB privilege boundary. The same-Project FK protects referential validity, but it does not protect against changing a valid reference to another valid row.

### 12.2 ContributionInputValue conditional immutability is not enforced by its triggers

The two current ContributionInputValue triggers validate role/unit/currency domain on INSERT and relevant UPDATE. They do not prevent changing `value`, `unit`, `currency_code`, `value_role` or parent identity after the value has been referenced by a CONFIRMED AllocationLine.

The WorkLog/Allocation specification states that a ContributionInputValue referenced by a CONFIRMED AllocationLine is immutable and direct UPDATE/DELETE is prohibited. No trigger enforcing this conditional rule was found. This is **GAP / NEEDS DECISION**. Candidate enforcement must be defined for both UPDATE and DELETE, and the command path must serialize against Allocation confirmation/line creation under the approved Project anchor and InputValue lock protocol. Do not add a blanket immutable trigger unless pre-confirmation editing semantics are also explicitly decided.

### 12.3 GovernanceVote remains unguarded as historical version data

The table has version identity uniqueness, current-version partial uniqueness, and local status/value/time CHECKs. No UPDATE/DELETE trigger was found. Those constraints do not protect vote payload or identity from in-place rewriting and do not guarantee that closing a prior interval is the only permitted UPDATE.

Required disposition: allow only the explicitly required version-closing operation (if that remains the approved lifecycle), freeze vote identity/value/weight/actor/round/version fields, and prohibit DELETE. Validate interval continuity and competing version creation under the GovernanceDecision serialization anchor. This remains **GAP / NEEDS DECISION**.

These findings extend §11's protection map. They are static schema observations only; no fixture or MySQL 8.4 behavior is claimed.


## 13. Follow-up: temporal intervals, current-row uniqueness and lifecycle CHECKs

This pass compared the temporal-assignment and governance interval rules in the physical specifications and Integrity Matrix with the actual SQLite indexes and table CHECKs.

### 13.1. Confirmed structural coverage

- `contribution_input_profile_assignments` has a partial UNIQUE index on `contribution_input_id WHERE valid_to IS NULL`. This enforces at most one open/current profile assignment per ContributionInput in SQLite. It does **not** prevent overlap between two closed/future intervals; the specification correctly assigns general overlap prevention and atomic profile transfer to the ContributionInput anchor command.
- `governance_votes` has a partial UNIQUE index on `(governance_decision_id, round_no, project_participant_id) WHERE valid_to IS NULL`. This enforces one current version per decision/round/participant. It does not establish continuity or non-overlap of historical intervals; those remain GovernanceDecision-anchor command invariants.
- `work_log_correction_reviewer_assignments` has a partial UNIQUE index on `work_log_correction_id WHERE revoked_at IS NULL`, enforcing at most one active Reviewer assignment per Correction.
- WorkspaceRoleAssignment, ProjectRoleAssignment and VotingWeightAssignment have `valid_to IS NULL OR valid_to > valid_from` CHECKs. Their specifications explicitly require overlap detection under the relevant member/participant anchor in a transaction; a plain UNIQUE constraint would not be sufficient.
- AgreementVersion has the calendar-date interval check `valid_to IS NULL OR valid_to >= valid_from`. This matches its specification's inclusive lower/end-date rule; it must not be changed to the strict timestamp rule used by other interval families.
- ContributionInputProfileAssignment, GovernanceVote and ReviewerAssignment therefore do not share one generic interval implementation. Their distinct predicates and command anchors must be retained.

### 13.2. Active membership identity remains structurally unprotected

The earlier gaps are reconfirmed:
- `workspace_members`: no partial UNIQUE/generated active key on `(workspace_id, user_id)`.
- `project_participants`: no partial UNIQUE/generated active key on `(project_id, user_id)`.

The non-unique lookup indexes do not enforce the Integrity Matrix §4 active-pair uniqueness requirements. The identity specification requires a generated active key + UNIQUE or a separate current-membership table, and explicitly leaves the definition of ACTIVE/status/left_at consistency to be agreed. This remains **GAP / NEEDS DECISION**; do not invent an ACTIVE predicate before that semantic decision.

### 13.3. Role/weight interval overlap is a command contract, not a missing UNIQUE

The physical specifications explicitly require transactional interval overlap checks under:
- WorkspaceMember anchor for WorkspaceRoleAssignment;
- ProjectParticipant anchor for ProjectRoleAssignment and VotingWeightAssignment;
- ContributionInput anchor for ContributionInputProfileAssignment.

No exclusion constraint or trigger exists in SQLite for these arbitrary intervals. That absence is not a schema mismatch by itself because the specs explicitly assign this invariant to the serialized command. The remaining B-02 evidence requirement is to map each command and its negative/competing-write tests; MySQL 8.4 race tests remain later work.

### 13.4. GovernancePolicy and GovernanceDecision CHECK/lifecycle observations

- GovernancePolicy table CHECKs require `valid_from` for every non-DRAFT row and require `valid_to > valid_from` when closed. Trigger bodies implement DRAFT → APPROVED → PUBLISHED and DRAFT → REJECTED/WITHDRAWN, permit APPROVED → PUBLISHED with no payload change, and permit a PUBLISHED row's `valid_to` to be set once. These predicates align with the specification's listed lifecycle, subject to the already-recorded GovernanceDecision payload-context gap in §12.1.
- GovernanceDecision table CHECKs align status with required timestamp/result presence: DRAFT has no opened/deadline/closed/result values; OPEN requires opened_at, voting_deadline and overall_voting_deadline but no close result; CLOSED requires all close fields/result. Deadline ordering is checked. Its trigger permits only DRAFT → OPEN → CLOSED and constrained round advancement. The unguarded identity/context fields remain the separate §12.1 gap.
- GovernanceVote CHECKs require a positive round/version, a valid positive interval when closed, ACTIVE with a non-NULL vote_value and WITHDRAWN with NULL vote_value. The schema does not validate that an ACTIVE vote_value is an allowed saved option key or ABSTAIN; the specification assigns that check to the transactional vote command against the immutable options and draw history. It also does not enforce interval continuity; see §12.3 and §12.1/§12.3 above.
- WorkLogCorrection CHECKs enforce REPLACE/CANCEL replacement shape, review status domain, reviewer/time all-or-none, and terminal review status requiring reviewer/time. ReviewItem CHECKs enforce stage-specific source/replacement columns and decision/rationale shape. These are row-local guards only: they do not establish that all six stages exist, that a decision is immutable after acceptance, or that downstream typed references are in the same Project. Those remain command/lineage/history requirements already recorded in §§7, 11 and 12.

### 13.5. Disposition

No SQLite schema change is made. The current evidence supports:
- profile current-row uniqueness, GovernanceVote current-row uniqueness and active ReviewerAssignment uniqueness are present;
- arbitrary interval overlap/continuity is deliberately command-level;
- active WorkspaceMember and ProjectParticipant pair uniqueness is still missing pending an agreed ACTIVE predicate;
- vote option membership and cross-row WorkLogCorrection completion/lineage are command-level checks, not expressible by the inspected row-local CHECKs.

B-02 remains OPEN because full 53-table row-level reconciliation and explicit command/negative-test mapping are not yet complete. This pass does not claim MySQL 8.4 compatibility or concurrency correctness.


## 14. Follow-up: identity, Agreement, Evidence and Measurement table-level reconciliation

This pass inspected the current SQLite DDL for the named tables and compared it with the relevant physical-spec sections. Findings are separated into confirmed matches, known semantic decisions and protection gaps.

### 14.1. WorkspaceMember and ProjectParticipant

- Both tables have UUID/BLOB length checks, required parent FKs, UTC timestamp shape checks for `joined_at` and nullable `left_at`, and the required ProjectParticipant candidate key `UNIQUE(project_id, project_participant_id)`.
- Neither table has a row CHECK requiring `left_at > joined_at`. The identity specification describes this as a CHECK **if** business policy requires a strictly positive membership period. This is not classified as a defect until that condition is confirmed.
- Neither table has active-pair uniqueness. This is the previously recorded **GAP / NEEDS DECISION**: choose and define ACTIVE consistently from status/left_at before adding a partial/generated active key or current-membership table. Historical rows and re-entry must remain separate.
- Status values are deliberately unresolved in the specification ("catalogue to clarify"). The SQLite ASCII/length checks therefore cannot yet be judged against a final closed status domain.

### 14.2. Delegation

The SQLite table matches the currently specified row-local rules:
- Project FK and composite same-Project delegator Participant FK;
- Permission FK;
- object_type/object_id all-null-or-all-present CHECK;
- strict valid_to > valid_from CHECK;
- revoked_at >= created_at CHECK;
- UUID, ASCII and length checks for typed identifiers/codes.

The following remain command/ACL responsibilities by specification: Permission scope must be PROJECT; delegate must not receive more authority than delegator can pass; no subdelegation; object_type/object_id must resolve to a valid object of the declared type in the same Project; actor, membership and temporal permission must be checked at action time. No table trigger was found. This is not independently labelled a schema defect because the spec assigns these rules to the centralized ACL command. However, the current evidence still needs a concrete write-path/negative-test mapping proving direct writes cannot bypass the command boundary. Delegation status catalogue is explicitly unresolved, so no final enum-domain parity claim is made.

### 14.3. AgreementVersion

Confirmed matches:
- UNIQUE(agreement_id, version_no) and UNIQUE(agreement_id, agreement_version_id);
- required agreement/user FKs;
- positive bounded version_no;
- canonical DATE shape for valid_from/valid_to;
- valid_to >= valid_from, correctly preserving the inclusive calendar-date semantics;
- both agreed text payloads required.

No UPDATE/DELETE trigger exists. The specification says content cannot be rewritten after the version takes effect and changes use a new AgreementVersion. It does not yet fully settle the permitted pre-effective edits, status transitions, overlap policy or exact DB/command enforcement boundary. Therefore this remains **GAP / NEEDS DECISION** for immutable payload enforcement, not a claim that all UPDATE must be prohibited. Hash algorithm/format and status domain are explicitly open.

### 14.4. ProjectDecision

Confirmed matches:
- status domain is exactly RECORDED/SUPERSEDED;
- same-Project composite self-FK for supersedes_decision_id;
- self-reference CHECK;
- project-scoped candidate key;
- decision text is required.

No trigger prevents UPDATE/DELETE. The specification requires a change to create a new superseding row and says original decision text is not updated. Current SQLite does not enforce that payload immutability, nor does it constrain status changes to the intended supersession lifecycle. This is a **GAP / NEEDS DECISION**: specify whether only RECORDED → SUPERSEDED is permitted, freeze all decision payload/identity fields, and prohibit DELETE through trigger or mandatory command/DB privilege boundary with negative tests.

### 14.5. ProjectProcessProfileVersion

Confirmed matches:
- positive bounded version_no;
- UNIQUE(project_id, version_no);
- UNIQUE(project_id, project_process_profile_version_id);
- Project and creator FKs;
- profile_code closed domain BASIC/EXTENDED/FULL;
- required revision, valid_from, created_at and reason fields.

No trigger protects the published version from UPDATE/DELETE. The specification says a published version is immutable and changes create a new version. The table does not have an explicit publication status; valid_from is present at creation and is not itself a complete publication marker. The precise publication boundary and immutable-field protection must therefore be stated in the command contract or represented by a derivative guard. This is **GAP / NEEDS DECISION**, not a recommendation to add a guessed status column.

### 14.6. Evidence and Evidence links

Evidence row-level checks match the current spec for UUIDs, ASCII/length metadata, canonical unsigned size_bytes stored as decimal TEXT with uint64 upper bound, and a 32-byte binary checksum. The UNIQUE(project_id, evidence_id) candidate key is present. Upload-service validation of actual MIME and byte size remains outside SQLite CHECK by design.

ContributionInputEvidence and MeasurementEvidence have supporting project_id and composite Project-scoped FKs to both ends, plus pair uniqueness as specified. Their row shape does not itself grant binary-file access; metadata and content authorization remain separate ACL checks. Evidence metadata immutability after upload and the separately audited content-access/revocation behavior still require explicit enforcement/write-path mapping; no Evidence immutability trigger was found in the inspected schema.

### 14.7. MeasurementRecord

Confirmed matches:
- supporting project_id with composite FK to the exact ContributionInput in that Project;
- candidate keys for Project-scoped links and same-Input supersession;
- UNIQUE predecessor prevents two direct successors;
- self-reference CHECK;
- method/user FKs and required measured payload/timestamps;
- successor lineage must retain the same ContributionInput.

Open or incomplete enforcement:
- no UPDATE/DELETE trigger; the physical spec requires measured result and basis to remain immutable after fixation, while the exact permitted status-only transition remains open in spec §15 item 9;
- status is only ASCII/length constrained in SQLite; the specification says it includes ACTIVE and SUPERSEDED, but the complete status catalogue/transition contract must be confirmed before treating the two values as exhaustive;
- cycle prevention and profile/rule applicability are explicitly server command/transaction responsibilities, not proven by the self-FK alone.

The existing MeasurementRecord immutability gap remains open; no trigger was added.

### 14.8. Disposition

No SQLite schema change is made. The pass confirms several structural matches and refines the open items:
- active membership pair uniqueness and ACTIVE predicate remain unresolved;
- AgreementVersion, ProjectDecision, ProjectProcessProfileVersion, Evidence and MeasurementRecord require exact immutable-field and permitted-transition enforcement contracts;
- Delegation's cross-row authority/object checks remain centralized ACL-command responsibilities, with bypass/negative-test evidence still required;
- status catalogues explicitly marked open are not treated as finalized parity failures.

B-02 remains OPEN. This is a static specification/schema reconciliation only; no MySQL 8.4 acceptance or concurrency result is claimed.


## 15. Follow-up: Agreement terms, Input values, recognition, Ledger and WorkLog structures

This pass inspected the remaining core table families in the current SQLite schema. It focuses on declarative coverage and does not infer command correctness from the existence of an FK or CHECK.

### 15.1. AgreementTerm and AgreementContributionRule

Confirmed:
- AgreementTerm has a row-local discriminator CHECK: HOURLY_RATE requires rate_amount and currency_code and excludes risk_coefficient; RISK_COEFFICIENT requires risk_coefficient and excludes rate_amount/currency_code.
- AgreementTerm.parameters is valid JSON object when present.
- AgreementContributionRule has required Boolean-domain checks for measurement/acceptance/valuation flags, unique (agreement_version_id, contribution_type_id), and requires method_version_id when measurement_required=1.
- Rule parameters are valid JSON objects when present.

Open:
- AgreementTerm's two supported term_type branches must be compared with the current agreed term catalogue; unsupported terms are rejected by the CHECK. This is correct only while the catalogue remains exactly those two types.
- Numeric shape/range/scale for rate_amount and risk_coefficient remains PT-02; TEXT storage alone does not validate canonical decimal format or numeric domain.
- Rule-level method/profile/AgreementVersion applicability and cross-row consistency remain transactional command checks.
- No immutable payload trigger was found for AgreementTerm or AgreementContributionRule. The exact freeze boundary (draft vs effective AgreementVersion) and permitted lifecycle changes need explicit enforcement. Do not add blanket immutability without resolving pre-effective editing.

### 15.2. ContributionInput and ContributionInputValue

Confirmed:
- ContributionInput has same-Project participant composite FK, candidate keys for project and participant scope, typed creator FK, and parameters_json root-object JSON check.
- ContributionInputValue has scoped candidate key (contribution_input_id, contribution_input_value_id), FK to ContributionInput and catalogue FKs for ValueRole and unit/currency code.
- INSERT and domain-changing UPDATE triggers verify ValueRole dimension against selected unit/currency dimension and currency flag. The row CHECK enforces exactly one of unit/currency_code.
- Unit/currency code shape is bounded and uppercase three-letter currency form is checked.

Gaps / boundaries:
- The table CHECK alone only enforces unit XOR currency; role-to-dimension semantics depend on triggers. Both INSERT and UPDATE trigger bodies must remain in the parity test and be tested with positive and negative cases.
- Conditional immutability after a CONFIRMED AllocationLine reference and DELETE protection are still missing, as documented in §12.2.
- PT-02 canonical decimal text, precision, scale, magnitude and sign rules for value remain unresolved.
- ContributionInput status catalogue, input_kind domain and whether occurred_at is required for each input kind remain open in the spec.
- Agreement rule applicability, Participant/User actor identity and submission authorization are command-level checks.

### 15.3. MeasurementMethod and MethodVersion

Confirmed:
- MeasurementMethod has unique code and required status/name fields with basic ASCII/length checks.
- MethodVersion has positive bounded version_no, UNIQUE(method_id, version_no), parent/creator FKs, canonical DATE valid_from/valid_to checks and strict valid_to > valid_from.
- No UPDATE/DELETE trigger was found for MethodVersion.

Open:
- The spec requires a used MethodVersion to be immutable. The exact meaning of "used" and the command/DB enforcement boundary are not represented by a trigger or FK. This is **GAP / NEEDS DECISION** for conditional immutability.
- Definition is stored as required TEXT, but the spec has not resolved whether it is JSON or DSL nor supplied a versioned schema contract (PT-04).
- Status catalogue and overlap/selection semantics remain open; applicability to the active Input profile and Agreement rule is command-level.

### 15.4. VerificationRecord and Acceptance

Confirmed:
- Both tables have same-Input self-lineage composite FKs, unique predecessor keys, self-reference guards and typed result/status checks.
- Their triggers permit only CURRENT → SUPERSEDED while keeping payload and identity unchanged, and prohibit DELETE.
- This is a good example of the required conditional status-only lifecycle rather than blanket UPDATE denial.

Remaining command-level invariants:
- reviewer/acceptor Participant and User identity, same-Project membership, no self-acceptance and authorization;
- applicability of Verification/Acceptance to the AgreementContributionRule and Input lifecycle;
- linear history/cycle prevention beyond direct predecessor uniqueness where required.
These must be tied to explicit commands and tested; FKs on Participant/User independently do not prove the User is the same person as the Participant.

### 15.5. Contribution and ContributionSource

Confirmed:
- Contribution has closed status domain ACTIVE/SUPERSEDED/WITHDRAWN, Project/Participant/type references, scoped supersedes composite FK and unique predecessor key.
- Trigger allows only ACTIVE → SUPERSEDED/WITHDRAWN with all payload fields unchanged; DELETE is prohibited.
- ContributionSource enforces qualitative vs quantitative shape: a quantitative source has exact InputValue FK plus allocated_value and unit; a qualitative source has all three NULL.
- InputValue composite FK ensures a selected value belongs to the referenced Input.

Open:
- ContributionSource does not itself enforce that its Contribution and Input share Project/Participant/ContributionType; that complex chain is assigned to recognition command.
- Quantitative source amount/unit matching, sum cap against the exact source value, active-contribution aggregation and source-role compatibility remain command-level.
- No immutable-history trigger was found for ContributionSource. Its insert/freeze/delete lifecycle needs explicit enforcement as part of Contribution recognition/supersession; otherwise source lineage can be rewritten independently of the protected parent Contribution.
- Canonical numeric representation and bounds remain PT-02.

### 15.6. ContributionValuation

Confirmed:
- Valuation rows have supersedes lineage and the current schema's status-only trigger protects valuation payload on ACTIVE → SUPERSEDED/WITHDRAWN; DELETE is prohibited.

Command-level / open:
- FULL measurement coverage, valuation_required consistency, same-Project AgreementVersion, currency/unit compatibility and supersedes-series basis consistency remain command invariants.
- Numeric amount precision/scale/sign remains PT-02.
- Verify the exact candidate key and trigger field list against the complete table spec during the remaining row-by-row pass; this section does not certify full parity.

### 15.7. LedgerEntry and LedgerCorrection

Confirmed:
- ContributionLedgerEntry is append-only under UPDATE/DELETE triggers.
- Current schema requires exactly one measurement dimension (quantity+unit XOR amount+currency) and includes mandatory BalanceType reference.
- Ledger correction structure uses distinct source/reversal/replacement legs and same-Project scoped FK families as previously inventoried.

Open:
- PT-02 must still define numeric domains/sign compatibility and validate entry_type ↔ BalanceType/dimension semantics.
- LedgerCorrection has no inspected status-only/append-only trigger in this pass. Its lifecycle, immutability and permitted metadata updates need explicit disposition; source legs must not be rewritten.
- Same Project/Participant/BalanceType/unit-or-currency consistency and reversal/replacement accounting semantics remain command-level.
- No claim is made here that the full LedgerCorrection payload protection or transaction protocol has been proven.

### 15.8. WorkLog, WorkLogCorrection and Review

Confirmed:
- ReviewLockRegistry has a closed resource_type domain, row-shape CHECK ensuring exactly the matching typed resource column is populated, and a partial UNIQUE active-resource key on (resource_type, resource_id) where released_at IS NULL.
- ReviewItem has stage-specific source/replacement shape CHECKs and a stage-level unique index; existing report §§7, 11–13 document the deeper lineage/closure command invariants and PD-12 impact protocol.
- WorkLogCorrection/ReviewItem CHECKs validate row-local decision and stage payload shape.

Open:
- ReviewLockRegistry's FK family verifies individual typed resources exist, but does not by itself prove every lock resource is in the Correction's Project or that the complete dependency closure was acquired. This is the PT-03 command/lock-closure contract.
- WorkLogMeasurement's single-full-inclusion uniqueness gap remains open as previously documented.
- WorkLogCorrection, ReviewItem and LedgerCorrection need field-by-field permitted-update/delete contracts; mutable in-progress workflow columns must be distinguished from immutable source and accepted decision payload.
- WorkLog author/participant/input identity, reviewer active role, correction stage completeness, downstream same-Project lineage and PD-12 allocation impact remain command-level checks with concurrency tests pending.

### 15.9. Scope and disposition

This pass adds structural observations but does not close the row-level reconciliation. The following concrete follow-ups remain:
1. AgreementTerm/Rule immutable boundary and PT-02 numeric domains.
2. MethodVersion conditional immutability and PT-04 definition format.
3. ContributionSource immutable source lineage.
4. LedgerCorrection lifecycle/payload protection and PT-02 semantic compatibility.
5. WorkLogCorrection/ReviewItem mutable-vs-immutable field contracts.
6. Command/write-path and negative-test mapping for all cross-row invariants.
7. Complete per-column parity for all 53 catalogue tables, including exact FK tuples, candidate keys, CHECK predicates and trigger field lists.

No SQLite schema changes were made. B-02 remains OPEN. No MySQL 8.4 compatibility or concurrency result is claimed by this static review.


## 16. Identity, membership, role assignment and ACL table-family pass

The current SQLite schema and Identity/ACL physical specification were rechecked together for all 14 subject tables in this family.

### 16.1. Confirmed declarative structures

- `users`: primary UUID key; status and created_at fields have basic domain/format constraints.
- `workspaces`: primary UUID key; name/status/created_at have basic row-local constraints.
- `workspace_members`: Workspace and User FKs; UUID/timestamp/status checks. No active (workspace_id,user_id) uniqueness constraint/index exists.
- `workspace_roles` and `project_roles`: unique role code and row-local code/name/status shape checks.
- `workspace_role_assignments`: role/member/assigner FKs, canonical UTC timestamp checks and `valid_to IS NULL OR valid_to > valid_from`.
- `projects`: Workspace FK and candidate key `(workspace_id, project_id)`.
- `project_participants`: Project/User FKs and candidate key `(project_id, project_participant_id)`; no active (project_id,user_id) uniqueness constraint/index exists.
- `project_role_assignments`: Participant/Role/assigner FKs and strict positive interval CHECK when valid_to is supplied.
- `permissions`: unique permission code and scope field.
- `project_role_permissions` and `workspace_role_permissions`: composite primary keys and FKs to role and permission catalogues.
- `delegations`: same-Project composite FK for delegator Participant; Permission/User FKs; object_type/object_id all-or-none CHECK; valid_to > valid_from; revoked_at >= created_at.
- `audit_events`: Workspace/Project/actor/delegation FKs; composite (workspace_id, project_id) FK to Project; delegation requires Project; UPDATE/DELETE triggers make the table append-only.

### 16.2. Confirmed gaps and boundaries

**Active membership and participation uniqueness remain unresolved.** The physical spec explicitly requires an active-key mechanism but leaves the definition of ACTIVE and the exact status/left_at relationship open. SQLite currently has no partial UNIQUE index or equivalent generated active key for either WorkspaceMember or ProjectParticipant. This remains GAP / NEEDS DECISION, not an already-enforced invariant.

**Temporal role assignment overlap is not prevented by the row CHECK.** The current CHECK only guarantees valid_to > valid_from. It does not prevent overlapping intervals for the same member/role or participant/role. This is a command-level temporal invariant and requires a stable serialization anchor, mandatory write path, and positive/negative concurrency tests. Do not replace it with a simplistic UNIQUE pair because role history permits non-overlapping repeated intervals.

**Delegation scope and authority remain command-level.** Declarative constraints prove that the delegator belongs to the stated Project and that the Permission exists, but do not prove:
- the delegated permission is Project-scoped;
- the delegator currently holds that permission at the relevant instant;
- the delegate does not receive greater authority than the delegator;
- subdelegation is prohibited;
- the polymorphic object belongs to the stated Project and is of the permitted object type;
- revocation/expiry is applied to every authorization decision.
These are centralized ACL-command requirements already described in the spec; the remaining evidence must connect each write/read path to runtime enforcement and negative tests.

**Role catalogue and permission seed are not runtime ACL.** The role/permission mapping tables are structurally keyed, but the static seed validator does not prove that every application command consults the effective role, scope, temporal assignment and delegation chain. The spec's normative seed matrix and authorization tests must be tied to actual command entry points and DB principal boundaries.

**AuditEvent polymorphic object integrity is intentionally not an ordinary FK.** Its object_type/object_id pair is not constrained to a single entity table. The Project/Workspace scope FK is present, but typed object existence, object-to-Project consistency and actor/action authorization remain command-level. Append-only trigger coverage is present.

### 16.3. Disposition

This pass confirms the base structural mapping for all 14 Identity/ACL subject tables and identifies the outstanding declarative and command-level boundaries. It does not close the active membership gap, temporal overlap enforcement, runtime ACL, or polymorphic AuditEvent checks. Full field-by-field parity and MySQL 8.4 validation remain outstanding. B-02 remains OPEN. No SQLite schema changes were made.


## 17. Project decisions, profiles, Evidence and Governance — row-level family pass

This pass compares the current SQLite table definitions, indexes and trigger inventory with the corresponding sections of `CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md` and the Logical ER / Integrity Matrix. It covers the remaining subject tables in this family. “MATCH” below means the inspected declarative structure matches the stated shape; it does not imply MySQL 8.4 validation.

### 17.1. ProjectDecisionParticipant

**MATCH — declarative structure.**
- All eight specified columns are present with expected nullability and SQLite UUID/timestamp/text representations.
- Both scoped composite FKs are present: (project_id, project_decision_id) and (project_id, project_participant_id).
- Candidate key UNIQUE(project_id, project_decision_participant_id) and pair uniqueness UNIQUE(project_decision_id, project_participant_id) are present.
- acknowledgement_status is closed to NOT_REQUIRED/PENDING/ACKNOWLEDGED/DISAGREED; CHECK ties acknowledged_at presence to ACKNOWLEDGED/DISAGREED.

**COMMAND-LEVEL.**
- Status transition legality, actor authority and any immutability after acknowledgement are not proved by the row CHECKs. The specification assigns exact transitions to the command. No dedicated trigger was found for this table.

### 17.2. ContributionInputProfileAssignment

**MATCH — declarative structure.**
- All eight columns, candidate key, two same-Project composite FKs, assigned_by_user FK and positive interval CHECK are present.
- Partial UNIQUE index `ux_contribution_input_profile_assignment_current` on contribution_input_id WHERE valid_to IS NULL enforces at most one current assignment per Input.

**COMMAND-LEVEL.**
- Non-overlap and continuity of historical intervals are not proven by the partial UNIQUE index. The required ContributionInput anchor serialization and atomic close/open command remain necessary.
- Assignment creation must be atomic with initial ContributionInput creation; this is not a table constraint.

### 17.3. Evidence and Evidence links

**MATCH — base structure.**
- Evidence has all 12 specified columns; project and owner FKs; UNIQUE(project_id, evidence_id); checksum is a 32-byte BLOB when present.
- size_bytes is represented as canonical unsigned decimal TEXT with a uint64 upper bound, matching the SQLite precision-preserving convention for BIGINT UNSIGNED.
- The three specified Evidence access indexes are present: (project_id, created_at), (owner_user_id, created_at), (evidence_type, created_at).
- ContributionInputEvidence and MeasurementEvidence each contain the supporting project_id, both scoped composite FKs, candidate key (project_id, association_id) and pair uniqueness required by their specs. The FKs prove both ends share a Project.

**GAP / NEEDS DECISION — immutable Evidence metadata and deletion.**
- The specification says Evidence must not be deleted while referenced and describes audited content-access revocation. The SQLite table has no UPDATE/DELETE trigger and no FK delete restriction is explicitly declared beyond default NO ACTION on referencing rows.
- Referencing rows block deletion while present, but that alone does not define post-upload metadata immutability, deletion after link removal, storage-object revocation, or audit behavior. Define protected metadata fields, permitted administrative transitions, and the mandatory service/DB boundary. Do not assume the URI/key grants access.

**COMMAND-LEVEL.**
- Actual upload MIME/size validation, binary object access authorization, checksum verification, same-Project authorization and audit of revocation remain service/ACL commands, not row-local CHECKs.

### 17.4. GovernancePolicy

**MATCH — base keys and row shape.**
- All 11 specified columns and candidate keys are present, including UNIQUE(project_id, version_no), UNIQUE(project_id, governance_policy_id), and UNIQUE(project_id, approved_by_decision_id).
- The composite approval FK (project_id, approved_by_decision_id) targets GovernanceDecision in the same Project.
- Status is constrained to DRAFT/APPROVED/PUBLISHED/REJECTED/WITHDRAWN. valid_from is required outside DRAFT; valid_to must be later than valid_from.
- Policy lifecycle/content trigger guards exist. The approved-content guard permits the documented status-only APPROVED → PUBLISHED transition and the controlled PUBLISHED valid_to closure; terminal lifecycle deletion is guarded.

**GAP / NEEDS DECISION — JSON schema_version is not enforced by SQLite.**
- The physical specification requires decision_rules to be a JSON object with mandatory schema/version. Current SQLite CHECK validates only json_valid(...) and root type object. It does not require schema_version or validate its value/type.
- PT-04 must define the exact decision_rules schema and version contract; then align CHECK/command validation and positive/negative tests. Do not invent required keys before the schema decision.

**COMMAND-LEVEL.**
- Policy interval non-overlap, valid approval decision state/result, approval under a previously effective Policy, and atomic closure of the previous Policy are cross-row command invariants. The same-Project FK alone does not prove these predicates.

### 17.5. VotingWeightAssignment

**MATCH — base columns and interval shape.**
- All eight specified columns and both user/participant FKs are present.
- valid_to > valid_from is checked.

**GAP / NEEDS DECISION — positive weight and numeric domain.**
- The specification requires a positive DECIMAL weight. SQLite stores weight as TEXT, but the current table has no canonical-decimal, positivity, precision, scale or magnitude CHECK. PT-02 already owns the numeric domain decision; until settled, this is an explicit gap rather than a claimed match.
- There is no candidate key or FK carrying project_id, which is consistent with the specification's participant-derived Project scope.

**COMMAND-LEVEL.**
- Non-overlapping assignments for one ProjectParticipant require serialization under the ProjectParticipant anchor. The row CHECK does not prevent overlapping intervals.

### 17.6. GovernanceDecision and GovernanceDecisionRound

**MATCH — core GovernanceDecision shape.**
- All 16 specified GovernanceDecision columns are present, including overall_voting_deadline.
- Same-Project Policy composite FK and UNIQUE(project_id, governance_decision_id) are present.
- Status/timestamp/result shape CHECK covers DRAFT, OPEN and CLOSED combinations; deadline ordering checks are present.
- GovernanceDecisionRound has the specified composite PK, 1–10 round range, OPEN/CLOSED row shape, immutable opened_at/deadline trigger, OPEN → CLOSED lifecycle trigger and no-DELETE trigger.
- Round history therefore has declarative row constraints plus explicit transition guards. The one-open-round partial unique index is not a SQLite table index in the inspected schema; verify whether the current SQLite round trigger/command provides the equivalent. The isolated MySQL GD-05 patch's generated key is separate evidence and is not proof of the SQLite implementation.

**GAP / NEEDS DECISION — options JSON contract is only partially checked.**
- Current CHECK requires root object, schema_version=1, a non-empty options array. It does not verify that every array item is an object with non-empty key and label, that keys are unique/stable, or that labels are non-empty as required by the specification.
- The options insert/update triggers protect options from later mutation, but do not replace complete structural validation. PT-04 needs a precise JSON schema and negative tests.

**GAP / NEEDS DECISION — result JSON contract is partial.**
- Current CHECK validates root object, schema_version=1, WINNER/NO_WINNER and presence/absence of option_key. It does not prove that WINNER.option_key belongs to the original options after draw exclusions, nor does it reject all unrecognized/contradictory payload fields. The former is necessarily a command invariant; exact JSON shape/unknown-key policy needs PT-04 definition.

**GAP / NEEDS DECISION — GovernanceDecision context immutability.**
- The lifecycle trigger protects status/deadline/close fields, and dedicated triggers protect options. The trigger inventory does not show a guard freezing project_id, governance_policy_id, decision_type, subject, description or created_by_user_id after creation/opening. This is consistent with the previously recorded context-payload gap; define the freeze boundary and exact allowed changes.

**COMMAND-LEVEL.**
- Opening a Decision must atomically create the full electorate snapshot and round 1. Decision/round consistency, current_round_no progression, electorate completeness, vote deadline and result computation remain transaction command invariants.

### 17.7. GovernanceElectorateEntry

**MATCH — declarative structure.**
- All eight specified columns are present.
- Both same-Project composite FKs, candidate key UNIQUE(project_id, governance_electorate_entry_id), and UNIQUE(governance_decision_id, project_participant_id) are present.
- eligibility_status is constrained to ELIGIBLE/NOT_ELIGIBLE.
- UPDATE/DELETE triggers make the snapshot immutable.

**GAP / NEEDS DECISION — applied_weight numeric domain.**
- applied_weight is stored as TEXT but has no canonical-decimal, non-negative, precision/scale or magnitude CHECK. The spec requires zero for NOT_ELIGIBLE without a current assignment and a snapshot of the effective weight otherwise. PT-02 must define the domain and the command must enforce status-to-weight semantics.

**COMMAND-LEVEL.**
- Snapshot completeness, eligibility calculation, applied weight capture and denominator/numerator semantics are not proven by the FKs or immutable trigger.

### 17.8. GovernanceVote

**MATCH — keys and active-version uniqueness.**
- All 14 specified columns are present.
- Version identity UNIQUE(decision, round, participant, version_no) is present.
- Composite FK (governance_decision_id, project_participant_id) to ElectorateEntry ensures the participant belongs to the decision snapshot.
- Partial UNIQUE index `ux_governance_vote_current` on (decision, round, participant) WHERE valid_to IS NULL enforces one current version per logical vote.
- valid_to > valid_from and ACTIVE/WITHDRAWN ↔ vote_value presence are checked.

**GAP / NEEDS DECISION — vote history payload protection.**
- No UPDATE/DELETE trigger exists for GovernanceVote. The partial unique index prevents duplicate current rows but does not prevent rewriting or deleting historical vote versions. The specification allows controlled closure of valid_to on a prior version, while protecting identity, vote value, actor, applied weight and creation data. Define and implement this exact field-level transition guard (or a mandatory DB/command boundary with negative tests).

**GAP / NEEDS DECISION — eligibility and snapshot weight are not declaratively enforced.**
- The composite FK proves snapshot membership but not eligibility_status=ELIGIBLE and not equality of vote.applied_weight to electorate.applied_weight. These remain command-level predicates; specify mandatory write path and negative tests.

**COMMAND-LEVEL.**
- vote_value membership in immutable options minus eliminated options, deadline checks, interval continuity/non-overlap and same-Decision anchor serialization remain command invariants. Numeric applied_weight remains PT-02.

### 17.9. GovernanceRandomDraw

**MATCH — base shape and history protection.**
- All 11 specified columns are present; UNIQUE(governance_decision_id, round_no) and Decision FK are present.
- candidates is constrained to a JSON array; draw_purpose is constrained to TIE_WINNER/ELIMINATE_OPTION.
- UPDATE/DELETE triggers make draw records immutable.

**GAP / NEEDS DECISION — candidate/result consistency is not checked.**
- The schema does not prove selected_candidate is a member of candidates, nor that candidates are canonical/unique, nor that the draw_purpose is consistent with candidate count and round outcome. These require the PT-08 algorithm/canonicalization contract plus command validation and reproducibility tests.

### 17.10. Family disposition

| Table | Disposition |
|---|---|
| project_decision_participants | MATCH + COMMAND-LEVEL acknowledgement transitions |
| contribution_input_profile_assignments | MATCH + COMMAND-LEVEL interval continuity/non-overlap |
| evidence | MATCH base shape; GAP metadata immutability/deletion contract |
| contribution_input_evidence | MATCH |
| measurement_evidence | MATCH |
| governance_policies | MATCH base/lifecycle; GAP JSON schema_version; COMMAND-LEVEL interval/approval predicates |
| voting_weight_assignments | GAP numeric positivity/domain; COMMAND-LEVEL interval overlap |
| governance_decisions | MATCH base lifecycle shape; GAP options/result JSON completeness and context immutability |
| governance_decision_rounds | MATCH row shape/history guards; verify one-open-round SQLite enforcement |
| governance_electorate_entries | MATCH base/snapshot immutability; GAP numeric domain; COMMAND-LEVEL eligibility/snapshot semantics |
| governance_votes | MATCH keys/current uniqueness; GAP payload history protection; COMMAND-LEVEL eligibility/value/deadline/interval predicates |
| governance_random_draws | MATCH base/immutability; GAP candidate/selection/algorithm contract |

This pass is limited to this table family and does not complete the 53-table row-level reconciliation. It does not change SQLite schema, close B-02, or establish MySQL 8.4 compatibility/concurrency. All candidate and command-level dispositions remain visible for subsequent closure.


## 18. WorkLog / Review, Recognition and Ledger — row-level family pass

This pass inspects the current SQLite definitions for the WorkLog/review and Recognition/Ledger families against their two primary physical specifications and the Integrity Matrix. It distinguishes row-local declarative checks from mandatory command-level predicates. No schema changes were made.

### 18.1. WorkItem and WorkLog

**MATCH — base structure and direct scope keys.**
- WorkItem contains the seven specified columns, PK, UNIQUE(project_id, work_item_id), Project FK and creator FK.
- WorkLog contains all 14 specified columns, UNIQUE(project_id, work_log_id), same-Project WorkItem and ProjectParticipant composite FKs, and the same-participant ContributionInput FK.
- ended_at >= started_at is checked; quantity requires unit when quantity is present.
- status is closed to ACTIVE/CANCELLED/SUPERSEDED.
- Five candidate access indexes are present for participant/time, Input, WorkItem, creator/time and status/time.

**GAP / NEEDS DECISION — WorkLog immutability and author update boundary.**
- The specification prohibits physical deletion and permits pre-downstream updates only by the WorkLog author, atomically with WorkLogRevision. The inspected trigger inventory has no WorkLog UPDATE/DELETE guard.
- The relational schema does not prove created_by_user_id equals the User of project_participant_id, nor that only that author can update before downstream lock. Define mandatory command/DB-principal boundary and negative tests for direct UPDATE/DELETE, wrong actor, missing revision and update-after-lock. A blanket no-UPDATE trigger would be incompatible with permitted pre-lock edits unless the write mechanism is redesigned.

**GAP / NEEDS DECISION — numeric domain.**
- quantity is stored as TEXT in SQLite with only “unit required when quantity is present”. Canonical decimal syntax, positivity/sign, scale and magnitude are not constrained. PT-02 owns this domain.

**COMMAND-LEVEL.**
- WorkLog/Input/Participant/Project identity and creator-user equality beyond the available FKs; downstream lock detection; and the atomic WorkLog + Revision write remain command predicates.

### 18.2. WorkLogMeasurement

**MATCH — pair identity and references.**
- PK, UNIQUE(work_log_id, measurement_record_id), both parent FKs and positive-if-present included_quantity CHECK are present.
- Reverse access index (measurement_record_id, work_log_id) is present.

**GAP / NEEDS DECISION — full inclusion uniqueness.**
- No partial UNIQUE index or generated nullable active key limits one NULL included_quantity row per WorkLog. The specification explicitly says NULL means full inclusion and prohibits any other link for that WorkLog.
- Current pair uniqueness does not enforce this. This is the previously identified concrete gap. Decide SQLite equivalent plus MySQL generated-key design, or explicitly assign enforcement to a mandatory serialized measurement-link command with positive/negative concurrency tests. The command must also prohibit mixing NULL/full and partial rows.

**COMMAND-LEVEL.**
- Same Project/Participant/Input between WorkLog and MeasurementRecord; partial included_quantity sum cap; full/partial mutual exclusion; and prohibition on adding links after MeasurementRecord fixation require the Project/WorkLog serialization protocol and current reads.
- included_quantity precision/scale/magnitude remains PT-02.

### 18.3. WorkLogRevision and WorkLogCorrection

**MATCH — revision base shape.**
- WorkLogRevision has the seven specified fields; previous_values is valid JSON object; change_type is UPDATE/CANCEL.
- UPDATE/DELETE triggers make WorkLogRevision append-only.

**GAP / NEEDS DECISION — WorkLogCorrection lifecycle/history protection.**
- WorkLogCorrection has the specified 11 columns, same-Project source/replacement composite FKs, unique source and replacement identities, REPLACE/CANCEL shape, closed review-status domain and paired reviewer/time checks.
- No UPDATE/DELETE trigger exists for WorkLogCorrection. Yet review workflow must permit controlled status progression and final reviewed_by/reviewed_at, while preserving correction identity, source/replacement, type, reason, actor and corrected_at. Define field-level allowed transitions and post-terminal immutability, or mandatory command/DB boundary with negative tests. Physical DELETE must be prohibited.
- Correction's actor must equal source WorkLog creator; replacement WorkLog must preserve Project/Participant/Input/creator; source must be ACTIVE and downstream-locked. These remain command predicates, not proven by current FKs/CHECKs.

### 18.4. WorkLogCorrectionReviewItem

**MATCH — stage shape and duplicate identity protections.**
- All specified source/replacement typed FK columns, decision/rationale/reviewer fields and row-local stage/decision checks are present.
- Six UNIQUE(work_log_correction_id, source_<stage>_id) constraints prevent duplicate source items per stage (NULLs in other stage columns remain allowed).
- Expression UNIQUE index `ux_review_item_stage_level` limits stage-level items with all source IDs NULL to one per Correction/stage.
- CHECKs tie stage_code to the permitted source and replacement columns; REVISED requires source and replacement; NO_CHANGE_REQUIRED requires source, no replacement and rationale; NOT_APPLICABLE/NO_EXISTING_RESULT require no source/replacement; decision and reviewer/time are paired.

**GAP / NEEDS DECISION — ReviewItem lifecycle/history protection.**
- No UPDATE/DELETE trigger exists. The workflow requires mutable pending items followed by a recorded decision; after decision, the decision and its source/replacement lineage must not be rewritten. Define exact mutable fields before decision, immutable fields after decision, allowed one-time transition, and deletion prohibition. Or document a mandatory command/DB boundary and test every direct write path.
- Stage-level completeness (exactly six stage rows when review is applicable), same-Project typed source/replacement chain, supersedes relationships, and LedgerCorrection.source_entry_id equality are not proven by local CHECKs/FKs. They remain review commands with required positive/negative tests.

### 18.5. ReviewerAssignment and ReviewLockRegistry

**MATCH — base shape and active uniqueness.**
- ReviewerAssignment has all specified fields, same-Project composite FKs to Correction and reviewer/assigner/revoker Participants, all-or-none revocation metadata and revoked_at > assigned_at.
- Partial UNIQUE index `ux_reviewer_assignment_active_correction` on work_log_correction_id WHERE revoked_at IS NULL enforces at most one active reviewer assignment per Correction.
- ReviewLockRegistry resource whitelist and discriminator-to-exactly-one-typed-ID CHECK are present; typed resource FKs and partial UNIQUE active-resource key `ux_review_lock_active_resource` are present.

**GAP / NEEDS DECISION — ReviewerAssignment history mutation.**
- No trigger prevents deletion or rewriting assignment identity/assigned_at/assigner/reason; no trigger restricts revocation to the specified one-time transition. The partial UNIQUE index enforces only one current row, not historical immutability. Define permitted revocation-only UPDATE and no-DELETE guard, or mandatory command/DB boundary with negative tests.
- Active reviewer role, authority, actor identity, CO-02 and correction state are command/ACL predicates.

**COMMAND-LEVEL / NOT TESTABLE IN SQLITE.**
- ReviewLockRegistry typed columns and resource whitelist are structurally present, but the schema does not prove complete transitive dependency closure, all lock rows are acquired atomically, retained through pending review, or released atomically on terminal close/rollback.
- Project anchor serialization, canonical lock order, InnoDB current reads, deadlock/retry and race freedom require MySQL 8.4 two-session tests. Existing SQLite relational/process probes do not establish these properties.

### 18.6. Verification, Acceptance and Contribution

**MATCH — result lifecycle and lineage.**
- VerificationRecord and Acceptance have candidate keys scoped to ContributionInput, composite same-Input supersedes FKs, unique predecessor keys and self-reference guards.
- Their closed result/status domains and Acceptance parameters_json root-object check are present.
- Contributions have same-Project Participant FK, ContributionType FK, scoped candidate keys, same-Project/Participant/Type supersedes FK, unique predecessor and closed ACTIVE/SUPERSEDED/WITHDRAWN status.
- Existing status-only UPDATE triggers and no-DELETE triggers protect VerificationRecord, Acceptance and Contribution payloads according to their permitted lifecycle.

**COMMAND-LEVEL.**
- Reviewer/acceptor Participant must belong to the Input Project and actor User must match Participant User. Acceptance self-acceptance prohibition and delegation prohibition are not established by current simple FKs.
- Contribution recognition requires applicable AgreementContributionRule, positive Acceptance when required, same Project/Participant/Type across sources and source lineage; this is the recognition command contract.

### 18.7. ContributionSource

**MATCH — local quantitative/qualitative shape.**
- Required contribution_id and contribution_input_id FKs and composite FK to the exact ContributionInputValue are present.
- CHECK enforces qualitative source (value FK, allocated_value and unit all NULL) versus quantitative source (all three non-NULL).

**DEFERRED CANDIDATE — PD-12 AllocationLine field.**
- The primary spec includes nullable shared_result_allocation_line_id, mandatory for Allocation-derived recognition. The current SQLite table has no such column and no FK; the candidate AllocationLine table is outside the admitted 53-table subject schema and the Allocation family remains gated by B-03/PD-12.
- Treat this as an explicit deferred Allocation candidate-scope omission, not an ordinary broken FK. If Allocation enters the admitted Physical ER, add/reconcile the column and same-Project/source/participant/value-role/unit constraints before approval. If excluded from MVP, update the primary spec and candidate disposition explicitly. Do not silently treat the current ContributionSource as fully matching the expanded candidate spec.

**COMMAND-LEVEL.**
- Same Project/Participant/ContributionType across Contribution and Input; source_role semantics; unit/value_role match; active allocated-value caps per InputValue and (when applicable) AllocationLine; and immutable source lineage require the recognition command and Project serialization anchor.
- allocated_value numeric domain remains PT-02. The open question whether duplicate Contribution/Input/source_role combinations are allowed remains in the primary spec.

### 18.8. ContributionValuation

**MATCH — base keys and lifecycle.**
- All ten specified columns, Contribution/AgreementVersion/User/self FKs, unique predecessor and closed ACTIVE/SUPERSEDED/WITHDRAWN status are present.
- Existing status-only UPDATE and no-DELETE triggers protect payload and lineage.

**COMMAND-LEVEL.**
- Valuation is allowed only when every source Input has FULL ProfileAssignment; valuation_required must agree across source rules; AgreementVersion must belong to the same Project; superseding versions must preserve basis and unit/currency. These cross-table conditions are not proven by current simple FKs.
- Amount precision, scale, magnitude and sign remain PT-02.

### 18.9. BalanceType and ContributionLedgerEntry

**MATCH — base shape and append-only ledger.**
- BalanceType has PK, unique code, name/description/status columns. The current SQLite schema does not close status to ACTIVE/RETIRED; the spec identifies that catalogue but says its exact code list is still to be settled.
- LedgerEntry has all 15 specified columns, same-Project Participant and optional Contribution composite FKs, BalanceType/User FKs, explicit balance_type_id and quantity/unit XOR amount/currency CHECK.
- UPDATE/DELETE triggers make LedgerEntry append-only. Four access indexes plus project/participant/time and Contribution/time paths are present.

**GAP / NEEDS DECISION — BalanceType status domain.**
- The spec says ACTIVE/RETIRED; SQLite only constrains ASCII length and does not enforce this closed domain. Confirm whether these are the final allowed states, then align CHECK and tests. Do not infer an additional status or code list.

**COMMAND-LEVEL / PT-02.**
- Ledger entry_type-to-sign/dimension compatibility, numeric domains, currency/unit catalogue validity, reason/source_reference semantic rules and balance aggregation are not proven by the XOR CHECK. PT-02 and PT-05 own these definitions.
- LedgerEntry must not be treated as a direct derivation of entry_type from balance_type; explicit balance_type_id is present as agreed.

### 18.10. ContributionLedgerCorrection

**MATCH — structural legs and same-Project scope.**
- Correction has source/reversal/optional replacement Entry FKs scoped by project_id; unique source, reversal and replacement legs; self-leg exclusion CHECKs; required reason, actor and timestamp.
- This guarantees each leg belongs to the same Project as the correction.

**GAP / NEEDS DECISION — correction immutability and exact leg compatibility.**
- No UPDATE/DELETE guard exists for ContributionLedgerCorrection. The row represents a committed correction and should not be rewritten/deleted; define and enforce append-only behavior.
- FKs do not prove source/reversal/replacement share Participant, BalanceType and measurement dimension (unit or currency), nor that reversal is a full exact compensating amount. These are required by the agreed full-reversal MVP policy and must be checked by the LedgerCorrection command with PT-02 entry_type/sign matrix.
- Replacement is optional; repeated correction is allowed only against the current replacement leg. Unique(source_entry_id) alone does not prove source is the currently effective leg. Command-level Project serialization and current read are required.

### 18.11. Family disposition

| Table | Disposition |
|---|---|
| work_items | MATCH base structure; COMMAND-LEVEL author/Project ownership |
| work_logs | MATCH base structure; GAP update/delete and author boundary; COMMAND-LEVEL lock and actor predicates; PT-02 numeric domain |
| work_log_measurements | MATCH pair/FKs; GAP full-inclusion uniqueness; COMMAND-LEVEL sum, mixing, same-Project/Participant and post-fixation |
| work_log_revisions | MATCH JSON/shape; append-only triggers present; COMMAND-LEVEL atomic WorkLog+Revision |
| work_log_corrections | MATCH row shape/FKs; GAP field-level lifecycle immutability/delete prohibition; COMMAND-LEVEL source/replacement identity |
| work_log_correction_review_items | MATCH stage/decision shape and uniqueness; GAP post-decision immutability/delete; COMMAND-LEVEL stage completeness and typed lineage |
| work_log_correction_reviewer_assignments | MATCH same-Project FKs/active uniqueness; GAP revocation-only lifecycle and delete protection; COMMAND-LEVEL ACL/CO-02 |
| review_lock_registry | MATCH typed whitelist/shape and active uniqueness; COMMAND-LEVEL closure/acquire/release/serialization |
| verification_records | MATCH; status-only immutable trigger and no-delete guard |
| acceptances | MATCH; status-only immutable trigger and no-delete guard |
| contributions | MATCH; status-only immutable trigger and no-delete guard |
| contribution_sources | MATCH base shape; DEFERRED candidate AllocationLine column; COMMAND-LEVEL recognition/source caps |
| contribution_valuations | MATCH base shape; status-only immutable trigger and no-delete guard; COMMAND-LEVEL FULL/profile/Agreement consistency |
| balance_types | MATCH base columns/unique code; GAP status domain confirmation |
| contribution_ledger_entries | MATCH shape and XOR; append-only triggers present; COMMAND-LEVEL/PT-02 sign and numeric compatibility |
| contribution_ledger_corrections | MATCH leg keys/scope; GAP append-only; COMMAND-LEVEL exact full reversal and leg compatibility |

This is a row-level pass over the WorkLog / Review and Recognition / Ledger family only. It does not complete the 53-table reconciliation, close B-02, approve deferred Allocation scope, or establish MySQL 8.4 compatibility/concurrency. No SQLite schema changes were made.
