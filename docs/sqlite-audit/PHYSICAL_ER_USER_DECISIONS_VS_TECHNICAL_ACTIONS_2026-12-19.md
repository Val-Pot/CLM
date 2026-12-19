# CLM — Physical ER: user decisions vs technical actions (2026-12-19)

**Branch:** `physical/mysql-design`  
**Purpose:** prevent technical implementation questions from being escalated as business decisions, and prevent unresolved product semantics from being silently decided by developers.  
**Status:** working decision agenda; no Physical ER approval and no DDL authorization.

## 1. Decision-handling rule

A question requires explicit owner/user confirmation only when it changes product meaning, user-visible lifecycle, rights, accounting/recognition semantics, retention obligations or MVP scope.

A question is a technical action when the applicable business rule is already settled and the remaining work is to choose a sound implementation, prove write-path coverage, define tests or reconcile documentation. Technical choices must remain consistent with the approved model and must not create new business semantics.

Where the source material already records **USER CONFIRMED**, do not ask the same question again. Carry the decision forward and verify implementation consistency.

## 2. Already confirmed — do not reopen

| Decision area | Confirmed position | Evidence |
|---|---|---|
| PD-12 allocation pool | One scalar allocation pool per WorkItem for MVP; independently allocatable components are separate WorkItems. | Decision Register §8; candidate spec §10 |
| Allocation rule location | Store normalized allocation controls in existing AgreementContributionRule; no separate AllocationRule entity for MVP. | Decision Register §6; candidate spec §11 |
| AllocationLine source | Every AllocationLine references one exact numeric ContributionInputValue; reuse its value_role domain through allocation_value_role. | Decision Register §7; candidate spec §13 |
| Allocation arithmetic | No stored allocation_ratio or remainder; derive both exactly. Full allocation requires zero remainder. | Decision Register §8 |
| Unit/currency semantics | Exact code equality; no conversion or aliases in MVP. | Decision Register §8 and §10 |
| SQLite decimal handling | Canonical TEXT and Python Decimal; SQLite REAL prohibited. | Decision Register §8 |
| PD-12 ValueRole/UnitCode | EFFORT/TIME, QUANTITY/QUANTITY, CONTRACTUAL_VALUE/CURRENCY, MONETARY_AMOUNT/CURRENCY; MIN, HOUR, UNIT, MAD, EUR, USD, RUB. | Decision Register §10 |
| WorkLogCorrection vs Allocation | Correction does not rewrite InputValue or Allocation; immutable referenced values, explicit impact audit, no automatic reallocation. | Decision Register PD-12 correction sections |
| PT-03 lock boundary for Allocation | No new persistent typed lock resource; Project anchor first, existing InputValue lock in approved order. | Decision Register PD-12 source/lock decision |
| ACL open-decision package | U-01/W-01 etc. and CO-01/CO-02 package recorded as approved in ACL open-decisions document. | `CLM_ACL_OPEN_DECISIONS.md` |

## 3. Explicit owner/user decisions still needed

These are the items where a technical implementation cannot safely invent the product rule.

### U-PER-01 — Active membership and participation meaning

**Affected tables:** `workspace_members`, `project_participants`.

The Integrity Matrix requires at most one active row per (workspace_id,user_id) and (project_id,user_id), but the physical spec leaves the ACTIVE predicate/status relationship unresolved.

**Decision needed:** define what makes a membership/participation active and how status relates to `left_at` (including re-entry/history). The answer determines the partial/generated unique key predicate and valid transitions.

**Not asking:** whether to use a SQLite partial index or MySQL generated nullable key. That is a technical implementation choice after the predicate is approved.

### U-SCOPE-01 — Candidate entity admission to MVP Physical ER

**Affected candidates:** `project_status_transitions`, `self_attestations`, `shared_result_allocations`, `shared_result_allocation_lines`.

These four entities are outside the canonical 53 subject-table catalogue. ProjectStatusTransition exists in SQLite; the other three do not. Presence/absence is not an admission decision.

**Decision needed:** for each candidate, include in the MVP Physical ER, explicitly defer, or exclude. PD-12 structural semantics are substantially decided, but this does not by itself approve Allocation table admission. Project lifecycle persistence also has CI evidence, but candidate catalogue admission and PD-11 same-Project decision reference still require formal disposition.

### U-PD12-01 — Partial allocation and changed-result policy

**Affected candidates:** SharedResultAllocation / AllocationLine and AgreementContributionRule.

Already settled: one scalar pool per WorkItem, exact source InputValue, no carry-forward remainder, and full-allocation equality when required.

**Still needs product confirmation:** when `full_allocation_required=FALSE`, may a confirmed allocation intentionally leave an unallocated remainder permanently unassigned? What happens if the underlying result changes or is partially rejected after confirmation: supersede/withdraw the whole allocation and create a new version, or permit a defined partial revision? The current candidate model leans toward immutable version supersession; the exact business handling should be explicit before admission.

### U-HIST-01 — Immutable-history boundary for unresolved record families

**Affected tables:** AgreementVersion, ProjectDecision, ProjectProcessProfileVersion, Evidence, MeasurementRecord, WorkLogCorrection, WorkLogCorrectionReviewItem, GovernanceVote, ContributionSource, ContributionLedgerCorrection and other GAP rows in the consolidated register.

The required principle is history preservation, but exact permitted lifecycle transitions differ. Examples: AgreementVersion may permit pre-effective edits; GovernanceVote must permit closing a prior `valid_to` interval; WorkLogCorrection has mutable in-progress workflow fields; MeasurementRecord may permit a status-only supersession.

**Decision needed:** approve the domain transition contract for each affected record family: when payload freezes, which fields may change afterward, whether DELETE is ever allowed, and what event/version supersedes it. Do not apply one blanket immutable trigger to all tables.

**Technical follow-up after confirmation:** implement trigger/privilege/command enforcement and negative tests for every write path.

### U-NUM-01 — Numeric domain business bounds

**Affected families:** money, quantity, measured value, included quantity, allocated value, valuation amount, voting weight, risk coefficient and AgreementTerm values.

PT-02 already requires precision, scale, magnitude, sign and rounding rules. The technical team can recommend representational precision, but cannot invent maximum values, whether negative values are meaningful, or the rounding policy where those affect contracts, recognition or accounting.

**Decision needed:** approve the semantic bounds and rounding policy per value family. Keep Allocation, Valuation and Ledger as distinct semantic groups.

### U-OPS-01 — Retention and archive policy

**Affected area:** PT-09.

**Decision needed:** retention duration and business/legal basis for audit, work history, Evidence metadata/content, governance records and financial/ledger records; define what is archived, anonymized or retained. This affects user obligations and cannot be chosen solely as a schema detail.

### U-OPS-02 — Production operational ownership

**Affected area:** PT-10.

**Decision needed:** approve operational responsibility and service-level expectations for backup/PITR, restore testing, deployment windows and incident recovery. Selecting a migration runner or writing migration history is technical; deciding recovery objectives and who owns them is an operational/business decision.

## 4. Technical actions — no additional business approval required

Once the above semantic decisions are supplied, the following can be resolved by engineering within the approved architecture.

| ID | Technical action | Required evidence / output |
|---|---|---|
| T-01 | Complete exact 460-spec-field vs SQLite reconciliation, including the six existing dispositions. | Field-by-field parity report; no unexplained absent/extra fields. |
| T-02 | Reconcile all PKs, candidate keys, FK tuples, UNIQUE, CHECK, indexes and trigger field lists for the 53 subject tables. | Updated per-table register with exact source sections and test evidence. |
| T-03 | Choose SQLite partial-index and MySQL generated-key equivalents for active uniqueness after U-PER-01. | Schema design note and positive/negative tests. |
| T-04 | Choose WorkLogMeasurement full-inclusion uniqueness implementation after confirming the required invariant. | SQLite expression/partial unique strategy and MySQL 8.4 generated-key/equivalent design; race tests. |
| T-05 | Map every COMMAND invariant to exact command, serialization anchor, DB privilege boundary and negative tests. | Command-to-invariant coverage matrix; bypass tests. |
| T-06 | Complete PT-03 dependency closure, deterministic global lock order, current-read protocol, rollback and retry/deadlock handling. | Dependency graph, command lock map and later MySQL two-session tests. |
| T-07 | Complete PT-04 JSON schema register for each JSON field after semantic owners confirm field meaning. | Versioned JSON contracts, compatibility policy and positive/negative tests. |
| T-08 | Complete PT-05 code inventory and classify closed technical codes vs extensible business catalogues. | Canonical code register, seed/fixture reconciliation and deprecation policy. |
| T-09 | Complete PD-11 same-Project edge review. | Composite FK where possible; otherwise named command invariant, anchor and tests. |
| T-10 | Refresh index inventory and justify each index by integrity or named workload. | 49-index reconciliation, redundant-index disposition and query map; MySQL EXPLAIN after DDL approval. |
| T-11 | Verify GovernanceDecisionRound one-open-round enforcement and all lifecycle trigger predicates. | Exact SQLite trigger/index evidence and negative tests. |
| T-12 | Reconcile BalanceType status domain and all ledger sign/dimension compatibility after PT-02. | Closed status/code and Ledger compatibility matrix. |
| T-13 | Decide trigger vs stored command vs application command/DB privileges for each immutable-history contract after U-HIST-01. | Per-table enforcement owner and complete write-path tests. |
| T-14 | Reconcile project_status_transitions same-Project decision reference (PD-11) if candidate is admitted. | Scoped composite FK or serialized command check with negative cross-Project test. |
| T-15 | Refresh stale inventory/status documents that still report old 55-table/454-column snapshots. | One consistent current inventory reference; historical snapshots clearly labelled. |

## 5. Items that should not be escalated as fresh user decisions

- Whether SQLite parity proves MySQL concurrency: it does not; this is a testing boundary, not a preference.
- Whether all 58 SQLite tables should be counted as 58 subject entities: no; the established convention is 53 catalogue subjects and 58 executable SQLite tables.
- Whether to add a seventh PT-03 lock resource for Allocation: current approved design says no.
- Whether to use a new AllocationRule table: already decided against for MVP.
- Whether to store allocation ratio/remainder: already decided to derive them.
- Whether to allow unit conversion in PD-12 MVP: already decided against.
- Whether static ACL seed validation is runtime authorization: it is not; runtime command integration is an engineering gate.

## 6. Recommended order

1. Obtain decisions U-PER-01 and U-SCOPE-01 first; they affect catalogue shape and active uniqueness.
2. Resolve U-PD12-01 and U-HIST-01 before changing schema or triggers.
3. Approve U-NUM-01 before selecting DECIMAL precision/scale or Ledger sign constraints.
4. Resolve U-OPS-01/U-OPS-02 as production-operational gates; they need not block static Physical ER reconciliation unless they change data lifecycle.
5. Execute T-01–T-15 and update the consolidated table register.
6. Present a final Physical ER package for explicit approval.
7. Only after that approval create MySQL 8.4 DDL and forward-only migrations.

**Hard boundary:** this register is an agenda and classification aid. It does not approve unresolved decisions, change SQLite schema, close B-02 or authorize MySQL DDL/migrations.


## 7. Решения владельца подтверждены — 2026-12-19

Пользователь подтвердил все ранее предложенные варианты («Принял все»). Owner-decision items U-PER-01, U-SCOPE-01, U-PD12-01, U-HIST-01, U-NUM-01, U-OPS-01 и U-OPS-02 считаются решёнными в соответствии с подробной записью в `docs/CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md` §5.

Итоговые dispositions:
- U-PER-01: ACTIVE iff `status=ACTIVE AND left_at IS NULL`; повторное вступление — новая строка.
- U-SCOPE-01: INCLUDE `project_status_transitions`, `shared_result_allocations`, `shared_result_allocation_lines`; DEFER `self_attestations`.
- U-PD12-01: partial allocation разрешена, если не требуется full allocation; изменённый результат оформляется superseding allocation version, без автоматического перераспределения.
- U-HIST-01: принята per-family lifecycle freeze boundary (вариант B), с перечисленными field/transition contracts.
- U-NUM-01: отдельные numeric domains; промежуточное округление запрещено, rounding только на явной границе.
- U-OPS-01: category-specific retention/archive policy; конкретные сроки и правовые основания остаются к определению.
- U-OPS-02: backup + PITR + restore verification; RPO/RTO и операционный владелец остаются к определению.

Разделы §3 и §6 выше теперь являются исторической записью повестки и рекомендаций, а не перечнем всё ещё ожидаемых owner decisions. Их статусы заменяются настоящим подтверждением.

**Важно:** закрытие owner-decision вопросов не закрывает инженерные T-01–T-15 и blockers B-01/B-02…; не является утверждением Physical ER и не разрешает MySQL DDL/migrations.
