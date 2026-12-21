# CLM — Поколоночная физическая спецификация: Project Lifecycle, Self-attestation и Shared Result Allocation

**Статус:** ProjectStatusTransition и SharedResultAllocation / SharedResultAllocationLine включены владельцем в MVP scope 2026-12-19; SelfAttestation DEFERRED. Физическая сверка и MySQL DDL approval не завершены  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB  
**Основание:** актуальная `CLM_ER_MODEL.md`, Domain Model, PD-12 и PD-13.  
**Назначение:** закрыть первоначальный mapping gap логических сущностей. Это не DDL и не решение об автоматическом включении всех сущностей в MVP.

## 1. Общие соглашения

- PK/FK UUID: BINARY(16), UUIDv7, canonical RFC byte order, без time-part swapping.
- Моменты времени: DATETIME(6), UTC.
- Закрытые коды: VARCHAR с ASCII/binary collation и CHECK после подтверждения полного inventory.
- Числовые значения: DECIMAL(p,s); precision/scale/range/rounding остаются открытыми до отдельного решения по семантическим группам.
- Для project-scoped ссылок применять supporting project_id и составные candidate keys/FK, когда это действительно усиливает декларативную целостность.

## 2. PROJECT_STATUS_TRANSITIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_status_transition_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| from_status | VARCHAR(32) ASCII | YES | NULL только для начальной инициализации |
| to_status | VARCHAR(32) ASCII | NO | DRAFT, FORMING, ACTIVE, PAUSED, COMPLETED, CANCELLED, ARCHIVED |
| changed_by_user_id | BINARY(16) | NO | FK → users |
| changed_at | DATETIME(6) | NO | UTC |
| reason | TEXT | NO | Обязательное основание |
| project_decision_id | BINARY(16) | YES | Scoped FK → project_decisions |
| governance_decision_id | BINARY(16) | YES | Scoped FK → governance_decisions |
| transition_request_id | BINARY(16) | YES | Idempotency token, если используется |

Candidate key: UNIQUE(project_id, project_status_transition_id). Decision references, если заданы, должны принадлежать тому же Project. История append-only. Project.status и новая transition row изменяются атомарно под Project anchor с expected from_status; устаревший переход отклоняется. Допустимые переходы определяются Domain Model, не произвольными парами статусов. COMPLETED/CANCELLED требуют Founder authority или применимого GovernanceDecision; ARCHIVED/restore используют project.archive/project.restore. ACL остальных переходов остаётся открытым по PD-13.

**Открыто:** обязательность и область уникальности transition_request_id; необходимость initial transition row; полная матрица переходов/permissions; допустимость одновременных project_decision_id и governance_decision_id; точные индексы/retention.

## 3. SELF_ATTESTATIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| self_attestation_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; FK → projects |
| contribution_input_id | BINARY(16) | NO | Composite FK (project_id, contribution_input_id) → contribution_inputs |
| contribution_input_value_id | BINARY(16) | NO | Composite FK (contribution_input_id, contribution_input_value_id) → contribution_input_values; exact numeric source |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants |
| attested_by_user_id | BINARY(16) | NO | FK → users; must equal participant.user_id |
| status | VARCHAR(24) ASCII | NO | PENDING_AUDIT, AUDIT_CONFIRMED, AUDIT_REJECTED |
| statement | TEXT | NO | Заявление участника |
| created_at | DATETIME(6) | NO | UTC |
| audited_by_user_id | BINARY(16) | YES | FK → users; independent Reviewer |
| audited_at | DATETIME(6) | YES | UTC |
| audit_reason | TEXT | YES | Обязателен для AUDIT_CONFIRMED/AUDIT_REJECTED |

Candidate key: UNIQUE(project_id, self_attestation_id). ContributionInput и ProjectParticipant должны относиться к одному Project; ContributionInput должен принадлежать указанному ProjectParticipant. attested_by_user_id должен совпадать с users.user_id участника. PENDING_AUDIT требует NULL audit fields; AUDIT_CONFIRMED/AUDIT_REJECTED требуют заполнения всех audit fields и независимого Reviewer того же Project. Self-attestation не является VerificationRecord/Acceptance и не создаёт Contribution/LedgerEntry. CO-01/CO-02 сохраняются. Evidence связывается обычной ContributionInputEvidence.

**Открытая неоднозначность ER:** аудитная история названа неизменяемой, но изменение результата допускается новой записью/событием. Не выбрано, будет ли это новая SelfAttestation с supersedes, отдельная SelfAttestationAuditEvent или AuditEvent. Поэтому lineage/UNIQUE design не утверждается. Включение режима и ACL команды также открыты.

## 4. SHARED_RESULT_ALLOCATIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| shared_result_allocation_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; FK → projects |
| work_item_id | BINARY(16) | NO | Composite FK (project_id, work_item_id) → work_items |
| agreement_version_id | BINARY(16) | NO | Scoped FK to agreement_versions in same Project |
| agreement_contribution_rule_id | BINARY(16) | NO | Composite FK with agreement_version_id to the exact rule of this AgreementVersion |
| allocation_version_no | INT UNSIGNED | NO | > 0; version within WorkItem/result series |
| total_value | DECIMAL(p,s) | NO | Positive agreed total |
| unit_or_currency | VARCHAR(64) ASCII | NO | Explicit unit/currency code |
| status | VARCHAR(24) ASCII | NO | DRAFT, CONFIRMED, SUPERSEDED, WITHDRAWN |
| created_by_user_id | BINARY(16) | NO | FK → users |
| created_at | DATETIME(6) | NO | UTC |
| confirmed_at | DATETIME(6) | YES | UTC |
| reason | TEXT | NO | Required basis |
| supersedes_allocation_id | BINARY(16) | YES | Same-Project self-FK |

Candidate keys: UNIQUE(project_id, shared_result_allocation_id), UNIQUE(project_id, work_item_id, allocation_version_no). WorkItem and AgreementVersion must belong to the same Project. Allocation references one exact AgreementContributionRule belonging to that AgreementVersion; all AllocationLines' ContributionInputs must match the rule's ContributionType. The rule's shared_result_allocation_required must be TRUE and its allocation_unit_or_currency must equal Allocation.unit_or_currency. supersedes predecessor must refer to the same Project and WorkItem; no self-reference; linearity requires a unique predecessor successor if confirmed. CONFIRMED allocation is immutable; correction creates a new version. Only one effective CONFIRMED set may cover the same result series. total_value > 0; precision/scale/range/rounding remain open. Aggregate line sum <= total_value; equality only where Agreement explicitly requires full allocation. Aggregate enforcement is transactional under Allocation anchor, not CHECK. Allocation does not mean payment or create Contribution automatically.

**Открыто:** definition of result series; active confirmed uniqueness; status timestamp rules; exact Agreement rule storage; numeric precision; partial recognition semantics.

## 5. SHARED_RESULT_ALLOCATION_LINES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| shared_result_allocation_line_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column |
| shared_result_allocation_id | BINARY(16) | NO | Composite FK (project_id, allocation_id) → shared_result_allocations |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants |
| contribution_input_id | BINARY(16) | NO | Composite FK (project_id, contribution_input_id) → contribution_inputs |
| contribution_input_value_id | BINARY(16) | NO | Mandatory scoped FK (contribution_input_id, contribution_input_value_id) → contribution_input_values |
| allocated_value | DECIMAL(p,s) | NO | Positive absolute allocation; exact source semantic/unit |
| unit_or_currency | VARCHAR(64) ASCII | NO | Exact same dimension code as parent Allocation and source InputValue |
| rationale | TEXT | NO | Individual allocation basis |

UNIQUE(shared_result_allocation_id, contribution_input_id): one line per ContributionInput within an Allocation. ContributionInput.project_participant_id must equal line.project_participant_id; this requires a composite candidate key/FK or command check. Allocation, WorkItem, ContributionInput and ProjectParticipant must belong to the same Project. allocated_value > 0; sum of lines <= total_value. Full allocation is required only if Agreement says so. No allocation_ratio column is stored; display ratio is derived exactly as allocated_value / total_value. When full allocation is not required, remainder is derived as total_value minus the exact sum of lines; it is not stored or carried forward. Confirmed lines are immutable. AllocationLine does not create Contribution. ContributionSource may reference a line and must reference the same ContributionInput and participant. Cumulative recognized amount against a source line must not exceed its allocated_value; enforce transactionally.

## 6. Transaction and lock implications

- ProjectStatusTransition: lock Project anchor; compare expected from_status; update Project and insert transition atomically.
- SelfAttestation audit: lock Project anchor and SelfAttestation; re-check independent Reviewer, active participation/role, CO-01/CO-02 before audit decision.
- SharedResultAllocation create/confirm/revise: lock Project anchor, WorkItem, Allocation series anchor and Allocation row in the established PT-03-compatible order.
- AllocationLine insert/revise: lock Project anchor, Allocation anchor, then referenced ContributionInputValue if any; check aggregate total and unit/currency before commit.
- ContributionSource from AllocationLine: additionally lock source line and enforce cumulative recognized amount; coordinate with ContributionInputValue locking order.
- Exact typed lock resource whitelist/dependency closure must be checked against PT-03 before implementation. Do not silently add new resource types or change the global lock order.

## 7. Status and gates

| Item | Status |
|---|---|
| Logical fields mapped | MAPPED |
| Candidate physical columns/types | PROPOSED |
| Candidate scoped keys/FK | PROPOSED |
| Numeric precision/scale and rounding | OPEN |
| ACL commands/permissions | OPEN |
| SelfAttestation audit history lineage | OPEN |
| Allocation series identity | USER CONFIRMED; partial recognition semantics | OPEN |
| PT-03 lock dependency closure | OPEN |
| MySQL DDL / tests | NOT CREATED / NOT RUN |
| SQLite fixture | NOT CREATED |

This is a candidate specification only. It does not assert that these entities are approved for the MVP physical schema.


## 8. Cross-document dependency review

The PT-03 whitelist and global order are defined in `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md` §7.6. The new candidate entities are not silently added to that approved whitelist.

- SELF_ATTESTATION and SHARED_RESULT_ALLOCATION_LINE reference ContributionInput, so WorkLogCorrection may affect their validity or downstream recognition. Correction behavior is not yet defined.
- PROJECT_STATUS_TRANSITION has no direct dependency on the WorkLogCorrection closure in the current ER.
- SHARED_RESULT_ALLOCATION references WorkItem and AgreementVersion; no direct ContributionInput dependency is established for the parent row.

Before implementation, define whether correction invalidates/requires re-audit of SelfAttestation and whether AllocationLine/ContributionSource must be revised or re-confirmed. If yes, revise the typed whitelist/dependency closure and global lock order as one coordinated change. If no, document the immutability/independence rule. Until then PT-03 closure validation for these dependencies remains OPEN.

See `CLM_PHYSICAL_MAPPING_GAP_REVIEW_MYSQL.md` for the complete review.


## 9. PD-12 invariant refinement — candidate, not approval

The following constraints are derivable from the current logical model and manual allocation rule. They clarify enforcement without selecting the unresolved business model for multiple components or partial recognition.

### 9.1 Declarative scope and identity candidates

- Allocation, its WorkItem and its AgreementVersion must resolve to the same Project. Use supporting `project_id` plus scoped candidate keys/composite FKs; do not rely only on application-side checks where a composite FK is possible.
- Each AllocationLine must resolve to its parent Allocation, ContributionInput and ProjectParticipant in the same Project.
- The line's `project_participant_id` must equal the owner of its ContributionInput. A candidate composite key on ContributionInput, such as UNIQUE(project_id, contribution_input_id, project_participant_id), can make this equality declarative; confirm exact key shape against the existing ContributionInput spec before DDL.
- ContributionSource linked to an AllocationLine must refer to the same ContributionInput and ProjectParticipant as that line, and its Contribution must belong to that same Project and Participant. The current ContributionSource spec already requires Contribution/ContributionInput Project, Participant and ContributionType consistency; add the allocation-line consistency to that same recognition-command contract.
- A line's unit/currency must equal its parent Allocation's unit/currency. A ContributionSource amount sourced from the line must use the same semantic unit/currency; do not aggregate unlike units, currencies or value roles.

### 9.2 Aggregate invariants — transactional commands

- For a confirmed Allocation, the sum of its AllocationLine absolute values must not exceed `total_value`. Equality is required only where the applicable Agreement rule explicitly requires full allocation.
- For each AllocationLine, the cumulative amount recognized by active ContributionSources linked to that line must not exceed `allocated_value`. Superseded/withdrawn Contribution histories remain stored but are excluded from the active recognized total, consistently with the ContributionSource rule for ContributionInputValue.
- For each ContributionInputValue, cumulative active ContributionSource allocation must not exceed the source value. This existing invariant remains independently necessary even when an AllocationLine is also referenced.
- The Allocation total, line sum, line recognition sum and ContributionInputValue recognition sum are separate aggregates. Each must be checked under a shared transaction/serialization protocol; CHECK constraints cannot enforce cross-row sums.
- Allocation confirmation and Contribution recognition must not be allowed to bypass the command that checks the corresponding aggregate. Direct writes require DB privilege/command-boundary protection consistent with the existing architecture.

### 9.3 Lock-order gate

The candidate lock notes in §6 are not yet an approved extension of PT-03. In particular, the Allocation anchor, AllocationLine and ContributionInputValue lock order must be mapped onto the approved global order before implementation. Do not add new typed resources or insert them into the order by inference. The same serialized command must protect competing line confirmation and recognition operations so two transactions cannot each pass a stale aggregate check.

### 9.4 Explicit non-decisions

This refinement does not decide:
- whether one WorkItem may have multiple separately allocatable components, each with its own unit/currency/value role;
- whether one Allocation is exactly one scalar pool or whether multiple scalar pools may coexist for one result;
- where the Agreement allocation rule is stored;
- partial allocation/carry-forward, changed-result and partial-rejection semantics;
- numeric precision/scale, code registry for unit/currency, or exact command/permission names.

These remain business/physical design gates. No DDL or test is implied by this candidate refinement.


## 10. PD-12 MVP scalar-pool decision

**USER DECISION:** one scalar allocation pool per WorkItem for MVP.

Physical consequences for this candidate mapping:
- `shared_result_allocations` remains one scalar parent row per allocation version, with one `total_value` and one `unit_or_currency`.
- Every line in that allocation version uses the parent's same unit/currency. Mixed unit/currency or value-role lines are invalid.
- The version series is scoped to one WorkItem. Multiple historical versions are permitted; no more than one effective CONFIRMED allocation may cover the WorkItem/result at a time. A revision creates a new immutable version and supersedes the prior confirmed version according to the command protocol.
- Multiple ContributionInput/Participant lines are permitted within the scalar pool. A line is unique per ContributionInput within an Allocation.
- Multiple independently allocatable components are not represented inside one WorkItem. Each such component must be a separate WorkItem with its own scalar allocation series. Parent grouping is outside this PD-12 MVP mapping.
- No component table, component identifier, component-specific unit or multi-pool-per-WorkItem extension is required for this MVP decision.

The scalar-pool decision closes the multiple-components scope question. The AgreementContributionRule decision closes the rule-location question; its candidate fields are documented in §11. Still open: partial allocation/carry-forward, changed/partially rejected result handling, numeric precision/scale, commands/permissions, ContributionSource recognition limits and PT-03 lock closure. Candidate keys and aggregate rules in §§4–6 remain subject to reconciliation and MySQL 8.4 validation; no DDL is authorized by this note.


## 11. PD-12 AgreementContributionRule mapping — candidate

The user selected the existing `agreement_contribution_rules` as the home of the PD-12 allocation rule. No separate AllocationRule table is introduced for MVP.

Add the following candidate columns to the existing AgreementContributionRule physical specification (the base AgreementContributionRule table remains part of the existing catalog):

| Column | Candidate type | NULL | Candidate rule |
|---|---|---:|---|
| shared_result_allocation_required | BOOLEAN / TINYINT(1) | NO | Whether PD-12 scalar allocation is required for this AgreementVersion + ContributionType rule |
| allocation_unit_or_currency | VARCHAR(64) ASCII | YES | Required when allocation is required; the one permitted unit/currency code for the scalar pool |
| full_allocation_required | BOOLEAN / TINYINT(1) | NO | TRUE requires line sum = total_value; FALSE permits a separately recorded unallocated remainder |

Candidate row checks: if shared_result_allocation_required=FALSE then allocation_unit_or_currency IS NULL and full_allocation_required=FALSE; if TRUE then allocation_unit_or_currency IS NOT NULL. Allocation.unit_or_currency and every AllocationLine.unit_or_currency must equal the rule code. A rule with shared_result_allocation_required=FALSE cannot be used to create a SharedResultAllocation. The applicable AgreementContributionRule must match the Allocation AgreementVersion and the ContributionType of each linked ContributionInput.

The fields are immutable as part of the published AgreementVersion rule. Changing them requires a new AgreementVersion/rule; no in-place mutation of a rule already used by an Allocation. `rule_parameters` remains for supplementary non-key parameters and must not duplicate these normalized controls.

This is candidate physical mapping only. The unit/currency code registry, scalar value semantic family, DECIMAL precision/scale, and exact AgreementVersion binding keys remain open. Cross-row line-sum equality/upper-bound checks remain transactional. No DDL is created by this mapping note.


## 13. PD-12 source binding — user decision applied

Add mandatory contribution_input_value_id to SHARED_RESULT_ALLOCATION_LINES. It must identify one numeric ContributionInputValue belonging to the same ContributionInput; enforce with a scoped composite FK/candidate key. The referenced InputValue's value_role and unit/currency must match the parent AgreementContributionRule's allocation_value_role and allocation_unit_or_currency.

Reuse existing ContributionInputValue.value_role; add normalized allocation_value_role to AgreementContributionRule. Do not create a parallel semantic enum. Qualitative-only inputs and independent contractual allocation bases without a matching numeric InputValue are outside PD-12 MVP.

This makes exact source provenance available for both active recognition caps: against AllocationLine.allocated_value and against the referenced InputValue.value. PT-03 lock closure, decimal precision/scale and DDL remain open.


## PD-12 source FK and PT-03 — candidate physical mapping revised

SHARED_RESULT_ALLOCATION_LINES gains mandatory contribution_input_value_id BINARY(16). Add/use UNIQUE(contribution_input_id, contribution_input_value_id) on contribution_input_values and composite FK (contribution_input_id, contribution_input_value_id) from AllocationLine. This proves exact InputValue ownership without duplicating a polymorphic reference. Add allocation_value_role VARCHAR(64) ASCII to agreement_contribution_rules; reuse the existing InputValue.value_role code domain. Enabled allocation rules require one role and one unit/currency; each referenced InputValue must match both. Role/unit semantic matching is a command check.

No PT-03 whitelist extension: Allocation/AllocationLine are not persistent lock resources. Every mutation and recognition command starts with Project anchor; then locks the relevant InputValue using the existing typed lock class and order. Confirmed Allocation/AllocationLine are immutable. Aggregate checks run as current/locking reads under the Project anchor. This candidate mapping still requires MySQL 8.4 DDL validation.


## 10. WorkLogCorrection and PD-12 source integrity

WorkLogCorrection does not mutate or recalculate ContributionInputValue, SharedResultAllocation or AllocationLine. Correction of a WorkLog and correction of a registered numeric ContributionInputValue are separate domain operations. ContributionInputValue referenced by a CONFIRMED AllocationLine is immutable; no in-place UPDATE/DELETE is allowed.

Correction review discovers, under the Project serialization anchor, AllocationLines referencing InputValues of affected ContributionInputs. They are not persistent PT-03 lock resources. The correction audit context records the impact set and a reviewer decision. If the exact InputValue remains valid, record NO_ALLOCATION_IMPACT and leave the confirmed Allocation unchanged. If its evidential basis/value is invalidated, review completion is blocked until each affected effective CONFIRMED Allocation is superseded or withdrawn. A replacement version references valid InputValues and is checked against all three PD-12 caps. Old values and allocation versions remain historical; no automatic reallocation occurs.

The impact decision is correction-level audit data, not a seventh PT-03 resource stage. Project anchor serializes impact discovery, allocation supersession/withdrawal and correction completion. No new typed lock resource is introduced.


## PD-12 allocation impact decision audit contract

The allocation-impact decision is stored in the existing append-only AUDIT_EVENT. It is not a seventh WorkLogCorrectionReviewItem stage and does not introduce a new table. One event is written per affected AllocationLine: object_type `SHARED_RESULT_ALLOCATION_LINE`, object_id the exact line ID, project_id, actor_user_id the assigned Reviewer, context_reference `WLC:<work_log_correction_id>`, result `SUCCESS`, and action_code either `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`.

The event is authoritative and immutable. Correction close requires one decision for every discovered affected line. Any impact_detected decision requires the affected effective CONFIRMED Allocation to be superseded or withdrawn before close. No new rationale field is added; existing correction reason and ReviewItem rationale remain unchanged. The correlation reference is not a payload.


## 14. PD-12 confirmed structural refinements for SQLite model

The user confirmed:
- Allocation series identity: `(project_id, work_item_id)`; at most one effective CONFIRMED Allocation for each WorkItem.
- Remove `allocation_ratio` from AllocationLine; derive display ratio as exact `allocated_value / total_value`.
- Do not store or carry forward remainder; derive `total_value - SUM(allocated_value)`; require zero remainder where full allocation is required.
- No unit/currency conversion or aliases in MVP; exact dimension code must match between rule, pool, line and source InputValue.
- SQLite decimal values use canonical TEXT with Python Decimal arithmetic; never REAL.

These are approved structural decisions for the SQLite model. They do not set numeric bounds and do not yet approve schema inclusion.


## 15. MVP scope admission and SQLite implementation — 2026-12-19

**Owner-confirmed disposition:** ProjectStatusTransition, SharedResultAllocation and SharedResultAllocationLine are INCLUDED in MVP Physical ER scope. SelfAttestation is DEFERRED and is not implemented.

The SQLite derivative now contains the two Allocation tables and the four normalized AgreementContributionRule controls plus nullable ContributionSource AllocationLine lineage. ProjectStatusTransition was already present and remains part of the admitted subject scope.

SQLite enforcement currently includes:
- scoped WorkItem / Project allocation identity and scoped AllocationLine / ProjectParticipant / ContributionInput / InputValue references;
- exact AgreementVersion + AgreementContributionRule pair reference;
- one CONFIRMED Allocation per (Project, WorkItem) via partial UNIQUE index;
- rule-enabled and unit/value-role matching triggers for Allocation and AllocationLine;
- confirmed Allocation/AllocationLine payload immutability and no deletion of non-DRAFT history;
- same-Project composite decision references for ProjectStatusTransition.

Cross-row decimal aggregates (Allocation line sum, full-allocation equality and active recognition caps) remain transaction-command invariants. SQLite TEXT decimal values must be processed with exact Decimal arithmetic; SQLite REAL arithmetic is prohibited. The current schema does not attempt to validate decimal magnitude/scale in SQL because the approved semantic domains do not yet define exact numeric bounds.

**Important implementation boundaries / unresolved checks:**
1. Allocation ↔ AgreementVersion ↔ WorkItem same-Project consistency still requires command validation where no direct composite FK exists.
2. ContributionSource.shared_result_allocation_line_id has a composite FK with ContributionInput; same Project/Participant and active recognition cap remain recognition-command checks.
3. Allocation version supersession must be serialized by Project anchor; the partial UNIQUE index prevents two simultaneously CONFIRMED versions but does not replace command protocol or race tests.
4. PT-03 typed-resource and lock-order closure for WorkItem / Allocation / AllocationLine remains OPEN. No new lock type has been silently added.
5. No MySQL DDL, migration or InnoDB concurrency test was created.

The 56-entity admitted subject scope is not yet fully reconciled; B-02 remains OPEN.


## 16. Latest Allocation enforcement — 2026-12-19

The SQLite candidate now has a lifecycle transition guard in addition to confirmed-payload immutability. The permitted status graph is DRAFT → CONFIRMED or WITHDRAWN; CONFIRMED → SUPERSEDED or WITHDRAWN; SUPERSEDED/WITHDRAWN are terminal. AllocationLine writes are accepted only while the parent Allocation is DRAFT; confirmed history cannot be edited or deleted.

The schema probe asserts the exact scoped composite FK tuples, not merely FK presence. CI run #301 / ID 50501368175 passed all configured workflow steps. This does not close aggregate command invariants or PT-03 lock closure.

Remaining explicit candidate mapping issue: ProjectStatusTransition.transition_request_id is currently SQLite TEXT while the candidate physical spec declares BINARY(16). Existing Project lifecycle test/command token shape must be reconciled before changing the field; do not silently claim exact type parity. Also unresolved: Allocation total/line Decimal canonical grammar and numeric bounds, same-Project AgreementVersion binding, aggregate sums, active recognition caps, ACL bypass protection and PT-03 lock mapping.


## 17. PD-12 command invariants and PT-03 serialization contract

The command-level predicates and lock protocol are consolidated in `docs/sqlite-audit/PD12_ALLOCATION_COMMAND_INVARIANTS_AND_PT03_LOCK_CLOSURE_2026-12-19.md`. This contract is the current engineering baseline for P1 (Allocation pool), P2 (AllocationLine recognition) and P3 (InputValue recognition) caps, all calculated with exact decimal arithmetic.

The reference probe `tests/pd12_allocation_decimal_invariant_smoke.py` tests deterministic predicate arithmetic only. It does not implement production commands, does not exercise InnoDB locking and does not close B-03/PT-03. Production command integration and MySQL 8.4 concurrency tests remain required.
