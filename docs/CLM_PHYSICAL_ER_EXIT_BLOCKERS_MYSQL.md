# CLM — Physical ER exit blockers (MySQL 8.4)

**Дата:** 2026-12-19  
**Ветка:** `physical/mysql-design`  
**Назначение:** приоритизированный список препятствий перед утверждением Physical ER. Не является утверждением модели и не разрешает создавать production MySQL DDL.

## 1. Контрольная точка

Последний подтверждённый Project lifecycle commit: `6574c60e04d0bc4b9b29bd502ed5c55b5a96d285`. GitHub Actions run #264, ID `50493134546`: job `validate` — SUCCESS. Прошли восемь Project lifecycle tests, а также включённые в этот run structural/parity/UUID/semantic checks.

Это подтверждает только выполненные SQLite derivative tests. Это не подтверждает MySQL 8.4, InnoDB concurrency, runtime ACL и полную сверку Physical ER.

При проверке актуальных файлов обнаружено:
- `db/sqlite/schema.sql` содержит **58 CREATE TABLE**;
- `SQLITE_AUDIT_CURRENT_STATUS.md` сообщает 55 таблиц / 454 колонок и описывает старый CI #211;
- PD-12 plan уже описывает последующее добавление `value_roles` и `unit_codes`;
- следовательно, старые counts и PASS claims нельзя считать актуальным inventory. В status-файл добавлена предупреждающая заметка и ссылка на этот реестр.

58 — число CREATE TABLE в SQLite-файле, не итоговое число предметных таблиц. Сначала нужна классификация.

## 2. Блокеры по приоритету

### B-01 — актуальный inventory и reconciliation (P0)

<badge>PARTIALLY CLOSED</badge>

Прямой inventory `db/sqlite/schema.sql` завершён и зафиксирован в `docs/sqlite-audit/SQLITE_SCHEMA_INVENTORY_2026-12-19.md`:
- 58 CREATE TABLE; 471 column declarations; 344 table-level constraints;
- 49 explicit CREATE INDEX; 31 CREATE TRIGGER; 0 CREATE VIEW;
- classification: 53 catalogue subject tables + supporting `balance_types`, `value_roles`, `unit_codes` + technical `review_lock_registry` + candidate `project_status_transitions`;
- of four newer candidate entities, only `project_status_transitions` is present; SelfAttestation and both Allocation tables are absent;
- parity script's 454 fields remain the scope of five primary specs; 17 additional SQLite columns are 10 ProjectStatusTransition + 3 ValueRole + 4 UnitCode columns.

Coverage matrix §6 has been updated to the current snapshot. The old 55-table / 454-total-column wording is superseded. The previous index matrix count (41 secondary + 6 conditional/generated unique = 47) differs from 49 explicit current SQLite indexes by two; the two ProjectStatusTransition indexes plausibly account for the difference, but B-11 still requires row-level index reconciliation.

Remaining B-01 work: reconcile every inventory category and object against the five specs, catalogue, integrity matrix and Decision Register; refresh dependent inventory documents/scripts where their scope is stale; validate FK/CHECK/index/trigger semantics rather than relying on syntactic counts.

**Закрытие:** reproducible inventory plus cross-document reconciliation; all discrepancies have source and RESOLVED / OPEN / DEFERRED status.

Источники: `db/sqlite/schema.sql`; `docs/sqlite-audit/SQLITE_AUDIT_CURRENT_STATUS.md`; `docs/CLM_PHYSICAL_ENTITY_SPEC_COVERAGE_MATRIX_MYSQL.md`; `docs/CLM_PHYSICAL_ER_CATALOG_MYSQL.md`.

### B-02 — row-level Physical ER coverage (P0)

Coverage matrix сейчас подтверждает mapping catalogue row → spec document, но прямо не утверждает column-level reconciliation: записи имеют статус `COLUMN SPEC DOCUMENT MAPPED — ROW-LEVEL RECONCILIATION PENDING`.

Первичный column inventory baseline зафиксирован в `docs/sqlite-audit/PHYSICAL_ER_ROW_LEVEL_RECONCILIATION_BASELINE_2026-12-19.md`: 460 specification column rows; 454 в parity-test inventory; шесть требуют явного disposition (пять отсутствующих PD-12 полей и один MySQL generated-column / SQLite partial-index equivalent). Поэтому B-02 остаётся OPEN; 454-field parity pass не является полной сверкой.

Структурный FK inventory: 160 FK constraints, ноль отсутствующих parent tables и ноль ссылок на parent tuples без PK/UNIQUE. Отдельная relation reconciliation классифицировала семейства связей как MATCH, INTENTIONAL SUPPORTING FK, COMMAND-LEVEL INVARIANT, DEFERRED CANDIDATE и GAP / NEEDS DECISION. Composite same-Project FK покрывают основные association families; сложные цепочки (ContributionSource, Valuation, WorkLogMeasurement, Verification/Acceptance actor identity, ReviewItem lineage, GovernanceVote semantics, LedgerCorrection dimensions и review-lock closure) требуют обязательных транзакционных команд. Выявленные command-boundary проверки перечислены в отчёте; FK existence не подтверждает их выполнение. Allocation entities/fields — явный DEFERRED CANDIDATE, а не отсутствующая сломанная FK.

Подробный отчёт: `docs/sqlite-audit/PHYSICAL_ER_FK_RELATION_RECONCILIATION_2026-12-19.md`.

Проведён первый проход по телам 31 SQLite trigger. Подтверждены guards для ProjectStatusTransition history, ContributionInputValue domain, GovernanceDecisionRound lifecycle, VerificationRecord/Acceptance/Contribution/ContributionValuation status-only transitions, GovernancePolicy/GovernanceDecision lifecycle, AuditEvent/LedgerEntry/WorkLogRevision append-only и GovernanceRandomDraw/GovernanceElectorateEntry immutable history.\n\nСопоставление Integrity Matrix §6 с фактическими триггерами выявило дополнительные GAP / NEEDS DECISION: `agreement_versions`, `project_process_profile_versions`, `project_decisions`, `work_log_corrections`, `work_log_correction_review_items`, `measurement_records`, `contribution_ledger_corrections` и `governance_votes` не имеют соответствующих SQLite trigger guards. Это не автоматически означает, что все таблицы должны получить триггеры: для каждой требуется явный command/DB-privilege enforcement contract, точный перечень защищённых полей и допустимых переходов, а также тесты всех write paths. GovernanceVote должен разрешать контролируемое закрытие valid_to, не позволяя переписывать payload. Подробная карта добавлена в §11 отчёта.\n\nЭто пока не полная сверка 53 subject tables. MeasurementRecord остаётся GAP / NEEDS DECISION: spec §15 item 9 не определяет точный protected field set, а §17 подтверждает отсутствие status-only trigger в SQLite и возможность обновлять payload. WorkspaceMember и ProjectParticipant active-pair gaps также не закрыты. Подробности добавлены в §10 relation reconciliation report. B-02 остаётся OPEN.\n\nНачат targeted UNIQUE/CHECK spot review: GovernanceDecisionRound composite PK + one-open-round partial UNIQUE, ReviewerAssignment active uniqueness/revocation checks, GovernanceVote version/current uniqueness and Ledger dimension/correction checks обнаружены в SQLite. Выявлен конкретный разрыв: WorkLogMeasurement не имеет partial/generated UNIQUE, ограничивающего число NULL/full-inclusion rows на один WorkLog, хотя Integrity Matrix §4 указывает такой механизм. Требуется решение: добавить derivative equivalent + определить MySQL generated-key design либо явно закрепить этот предел за обязательной measurement-link command. См. отчёт §§8–9.

Расширенная сверка выявила ещё два отсутствующих declarative active-pair uniqueness guards: `workspace_members(workspace_id,user_id)` и `project_participants(project_id,user_id)` не имеют partial UNIQUE / generated active key / enforcing trigger, хотя Integrity Matrix §3 требует не более одной активной строки на пару. Существующие lookup indexes не уникальны и не обеспечивают инвариант. Вместе с WorkLogMeasurement full-inclusion uniqueness это уже три конкретных UNIQUE gaps. Нужно определить SQLite/MySQL enforcement strategy либо доказать обязательный command-only boundary и concurrency contract; до этого считать матрицу реализованной нельзя.

Следующий B-02 этап: сверить UNIQUE/candidate keys, CHECK, partial/generated uniqueness и trigger semantics с Logical ER и Integrity Matrix; отдельно проверить `governance_decision_rounds`. Явно решить включение в MVP или исключение четырёх candidate entities: `project_status_transitions`, `self_attestations`, `shared_result_allocations`, `shared_result_allocation_lines`.

**Закрытие:** у каждой catalogue row есть точные section anchors и disposition; все candidate entities имеют явное решение.

Источники: `docs/CLM_PHYSICAL_ENTITY_SPEC_COVERAGE_MATRIX_MYSQL.md`; `docs/CLM_PHYSICAL_ER_CATALOG_MYSQL.md`; `docs/CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md`; `docs/CLM_PHYSICAL_INTEGRITY_MATRIX_MYSQL.md`.

### B-03 — PD-12 Allocation (P0, если включается в MVP)

Уже подтверждены: series identity `(project_id, work_item_id)`; ratio/remainder derived, not stored; exact unit/currency match, no conversion; SQLite decimal TEXT + Python Decimal; ValueRole EFFORT/TIME, QUANTITY/QUANTITY, CONTRACTUAL_VALUE/CURRENCY, MONETARY_AMOUNT/CURRENCY; codes MIN, HOUR, UNIT, MAD, EUR, USD, RUB. Monetary InputValue: unit=NULL and currency_code required.

Открыты: PT-02 precision/scale/range/sign/rounding; Allocation lifecycle/version lineage/effective uniqueness; AuditEvent action/actor and discovery/decision/remediation lifecycle; full reconciliation of normalized rule fields and exact InputValue binding; correction impact vs PT-03 closure; inventory of all seed/fixture values before schema admission. Unknown codes must not be silently mapped.

**Закрытие:** ER, candidate spec, integrity matrix and PD-12 SQLite plan agree; actual-schema tests pass, or Allocation is explicitly excluded from MVP.

Источники: `docs/sqlite-audit/PD12_SQLITE_VALIDATION_PLAN.md`; `docs/sqlite-audit/PD12_VALUE_ROLE_UNIT_CATALOG_SPEC.md`; `docs/CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md`; `docs/CLM_PHYSICAL_INTEGRITY_MATRIX_MYSQL.md`.

### B-04 — PT-02 numeric domains and Ledger signs (P0)

For each semantic group define precision, scale, magnitude, sign, rounding and boundary rules: money, quantity, measured_value, included_quantity/allocated_value, valuation, voting weight, risk_coefficient and AgreementTerm typed values. Complete `entry_type` ↔ sign / amount-or-quantity / balance-dimension compatibility. Do not infer scale solely from currency minor units.

**Закрытие:** approved numeric-domain table and complete Ledger compatibility matrix.

Источник: `docs/CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md` (PD-02, PD-04, PT-02); Recognition/Ledger spec; integrity matrix.

### B-05 — PT-04 JSON contracts (P0)

Resolve explicit ambiguities: `GovernanceDecision.options` root shape and `MethodVersion.definition` JSON-vs-DSL. Inventory every JSON field with root type, required keys, value types, enums, schema_version, compatibility/read policy and immutability rules. “JSON object + schema_version” alone is not a field contract.

**Закрытие:** complete JSON schema register with positive/negative tests.

Источник: Decision Register PT-04; SQLite current status; relevant table specs.

### B-06 — MeasurementRecord immutability (P1)

Earlier SQLite status records PASS for VerificationRecord, Acceptance, Contribution and ContributionValuation status-only transitions/payload immutability. MeasurementRecord remains OPEN because source spec §15 item 9 leaves the DB-protected field set unresolved; the current SQLite derivative has no status-only immutability trigger and permits payload updates (§17). The accepted no-overwrite principle does not settle the exact protected columns or allowed status transitions. Decide the row-level contract, then align spec, derivative and tests.

Define immutable payload fields, permitted status/lineage transitions, supersession rules and post-use immutability. Then sync spec and add guards/tests or document a justified command-only exclusion.

**Закрытие:** source decision and matching spec/tests.

Источник: `docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md` §15; SQLite current status.

### B-07 — PT-03 dependency closure and lock lifecycle (P1)

Abstract graph and relational extraction probes previously passed (#203/#206), but full closure against every canonical write command is still open. Check typed resource whitelist, no partial lock set on failed review creation, lock retention while review is pending, atomic release on close/rollback, current reads and deterministic lock order. Reconcile PD-12 correction/allocation impact without expanding whitelist unless required.

SQLite cannot prove Project-anchor serialization, InnoDB locking, races, deadlocks or retry. Keep these as MySQL/application gates.

**Закрытие:** all SQLite-testable invariants pass or are explicitly classified; command/lock contract matches every write command.

Источник: PT-03 in Decision Register; Integrity Matrix; PD-12 plan and candidate spec.

### B-08 — ACL boundary and lifecycle authority (P1)

Static ACL manifest/role matrix validation is not runtime authorization. Remaining gates: exact role→permission→command mapping, project/workspace scope, delegation invalidation, Reviewer authority and CO-01/CO-02, Evidence metadata vs binary access, protected Ledger operations, Project transition/archive/restore authority and no unauthorized side effects.

Project lifecycle currently represents authority through boolean command parameters, not integrated ACL/Policy runtime. Do not treat this as production authorization or convert candidate grants into seed data.

**Закрытие Physical ER:** ACL entities/FKs/scopes reconciled; candidate grants classified. Runtime enforcement remains an application gate.

Источники: `docs/CLM_ACL_OPEN_DECISIONS.md`; `docs/CLM_ACL_PERMISSION_COMMAND_AUDIT.md`; `docs/CLM_ACL_SEED_VALIDATION_AND_TESTS.md`; lifecycle implementation/tests.

### B-09 — PT-05 code inventory (P1)

Inventory all status/action/result/role/permission/BalanceType/entry_type/review-stage/ValueRole/unit/currency codes. Classify closed technical codes vs extensible business catalogues, reconcile with ACL seed matrix and fixtures, assign ownership/deprecation rules. Use VARCHAR+CHECK for closed technical codes and lookup tables for extensible business catalogues as decided.

**Закрытие:** one canonical code register; no unexplained legacy/unknown values.

Источник: Decision Register PT-05; ACL catalogue/matrix; PD-12 ValueRole/UnitCode specs.

### B-10 — PD-11 cross-Project integrity (P1)

ReviewerAssignment composite-key/FK chain is documented as candidate, not DDL-proven. Review every cross-Project edge. In particular, ProjectStatusTransition decision reference must be same-Project: a simple independent FK to decision ID is insufficient. Use project-scoped composite key/FK where appropriate, otherwise explicitly define the transactional invariant and its lock/read/test contract. ReviewItem downstream typed FK chains also need command-level same-Project/supersedes validation where FKs cannot express it.

**Закрытие:** each edge is enforced by composite FK or explicitly classified as command invariant with tests.

Источник: Decision Register PD-11; Integrity Matrix; lifecycle and Reviewer specs.

### B-11 — index workload review (P2)

Previous matrix count (41 secondary + 6 conditional/generated unique = 47) is not re-certified against the current schema. Refresh index inventory and justify each index by integrity or named query/command; identify redundant indexes and hot Project/lock paths. SQLite EXPLAIN is derivative evidence; MySQL EXPLAIN is post-DDL.

**Закрытие:** refreshed index matrix and disposition for each candidate.

Источник: `docs/sqlite-audit/INDEX_ACCESS_PATH_MATRIX.md`; table specs; Integrity Matrix.

### B-12 — PT-09/PT-10 operational decisions (P2, production gate)

Set retention period and basis, archive policy, backup/PITR, migration runner/history and deployment settings. These do not replace or block decisions about business meaning of fields. MySQL 8.4 LTS/InnoDB and forward-only migrations are the target direction.

**Закрытие:** approved operational record before production rollout.

Источник: Decision Register PT-09/PT-10.

## 3. Narrow interpretation of CI #264

Run #264 is a valid PASS for the tests it executed:
- eight Project lifecycle tests passed;
- status update + transition history and stale expected-from guard are covered;
- authority/decision-basis scenarios are exercised.

It does not prove ACL runtime integration (authority remains boolean inputs), MySQL concurrency, or same-Project integrity of decision references. Review the latter against PD-11. Do not reopen passing lifecycle tests without a new failing signal.

## 4. Exit sequence

1. B-01 current inventory.
2. B-02 row-level Physical ER reconciliation and candidate-entity decisions.
3. Close applicable domain gates B-03–B-06.
4. Close B-07–B-10.
5. Refresh B-11; record B-12 separately.
6. Produce final report with PASS / OPEN / DEFERRED / NOT TESTABLE IN SQLITE.
7. Present Physical ER for explicit user approval.
8. Only after that approval create MySQL 8.4 DDL and forward-only migrations; then run MySQL schema, transaction and concurrency tests.

**Hard boundary:** this register does not authorize production MySQL DDL, migrations or MySQL test implementation before explicit Physical ER approval.

Дополнительная проверка trigger bodies выявила неполную защиту payload:
- GovernanceDecision lifecycle trigger не фиксирует project_id, governance_policy_id, decision_type, subject, description, created_by_user_id; options защищён отдельным trigger. Требуется определить freeze boundary и защитить полный immutable context.
- ContributionInputValue INSERT/UPDATE triggers проверяют только role/unit/currency domain. Условная неизменяемость после ссылки из CONFIRMED AllocationLine и запрет DELETE не обеспечены trigger-ами.
- GovernanceVote имеет version/current uniqueness и local CHECK, но не имеет UPDATE/DELETE guard; текущие ограничения не запрещают переписывать payload/identity.
Эти пункты добавлены в §12 relation reconciliation report. Все три остаются GAP / NEEDS DECISION до определения exact permitted transitions и обязательной command/DB enforcement с negative tests.

Дополнительный проход по temporal CHECK/indexes (relation reconciliation report §13): подтверждены partial UNIQUE для текущей profile assignment, текущей GovernanceVote и активного ReviewerAssignment. Для role/weight/profile исторических интервалов произвольное пересечение остаётся явно command-level инвариантом под соответствующим anchor; отсутствие exclusion trigger не классифицировано как schema defect. AgreementVersion использует DATE и `valid_to >= valid_from`, что соответствует его отдельной спецификации и не должно унифицироваться с timestamp-интервалами. GovernanceDecision status/timestamp/result CHECKs и GovernancePolicy lifecycle guards соответствуют заявленным локальным правилам, при этом GovernanceDecision context payload gap остаётся открытым (§12.1 relation report). GovernanceVote local CHECK не проверяет membership vote_value в options/ABSTAIN — это command-level invariant. WorkspaceMember/ProjectParticipant active pair uniqueness по-прежнему не реализована и остаётся GAP / NEEDS DECISION до определения ACTIVE predicate.

Очередной row-level проход по Identity/ACL, Agreement, ProjectDecision/ProfileVersion, Evidence и MeasurementRecord зафиксирован в relation reconciliation report §14. Подтверждены Delegation row-local CHECK/FK и Evidence uint64/checksum/project-scoped link shapes; оставшиеся Delegation authority/object checks являются ACL-command invariants. AgreementVersion DATE interval and key structure match. ProjectDecision has correct RECORDED/SUPERSEDED domain, same-Project supersedes FK and self-reference guard, but no UPDATE/DELETE protection for original decision payload. ProjectProcessProfileVersion has correct keys/profile domain but no immutable-published-version guard. AgreementVersion, Evidence and MeasurementRecord likewise have unresolved exact immutable-field/allowed-transition enforcement. WorkspaceMember/ProjectParticipant active pair uniqueness remains open pending agreed ACTIVE predicate; left_at > joined_at is conditional in spec and is not marked defect absent that decision. No schema change was made. B-02 remains OPEN.

Дополнительный проход по AgreementTerm/Rule, ContributionInput/Value, MethodVersion, Verification/Acceptance, Contribution/Source/Valuation, Ledger и WorkLog/Review записан в relation reconciliation report §15. Подтверждены: AgreementTerm discriminator и JSON object CHECK; AgreementContributionRule Boolean/method-required CHECKs; InputValue domain triggers; MethodVersion key/date checks; Verification/Acceptance/Contribution/Valuation status-only immutable triggers; ContributionSource qualitative/quantitative row shape; LedgerEntry append-only; ReviewLockRegistry typed-resource shape and active-resource uniqueness. Открытые пункты: PT-02 decimal domains; PT-04 MethodVersion definition JSON-vs-DSL; conditional immutability MethodVersion; ContributionSource source-lineage protection; LedgerCorrection payload/lifecycle protection; WorkLogCorrection/ReviewItem field-specific lifecycle; complete command/negative-test mapping. Existing gaps WorkLogMeasurement full inclusion and PT-03 dependency closure remain. B-02 remains OPEN; no schema changes.

Identity/ACL family (14 subject tables) received a further structural pass; findings are in relation reconciliation report §16. Confirmed base PK/FK/unique-key/timestamp/row-shape coverage, append-only AuditEvent triggers and Delegation same-Project delegator FK. Explicitly retained: WorkspaceMember and ProjectParticipant active-pair uniqueness unresolved pending ACTIVE definition; role-assignment interval overlap requires serialized command enforcement; Delegation authority/scope/object checks and runtime ACL command coverage are not proven by catalogue FKs/seed validator; AuditEvent polymorphic object checks remain command-level. No SQLite schema changes. B-02 remains OPEN.


### Table-count convention clarification

The two current counts are intentionally different: **53 canonical subject tables** in the coverage matrix versus **58 executable SQLite CREATE TABLE definitions**. The five-table delta is classified as three supporting reference tables (`balance_types`, `value_roles`, `unit_codes`), one technical table (`review_lock_registry`) and one candidate logical entity (`project_status_transitions`). This is not an arithmetic discrepancy. All 58 remain in scope for SQLite physical schema audits; 53 is only the subject-catalogue coverage count. The normative explanation is `docs/PHYSICAL_TABLE_REGISTER_AND_SQLITE_INVENTORY.md`. This clarification does not close B-01 or B-02 and does not approve ProjectStatusTransition for the canonical catalogue.


Дополнительный row-level проход по оставшимся таблицам Decisions / Profiles / Evidence / Governance зафиксирован в `docs/sqlite-audit/PHYSICAL_ER_FK_RELATION_RECONCILIATION_2026-12-19.md` §17. Сверены 12 таблиц: ProjectDecisionParticipant, ContributionInputProfileAssignment, Evidence, обе Evidence-связи, GovernancePolicy, VotingWeightAssignment, GovernanceDecision, GovernanceDecisionRound, GovernanceElectorateEntry, GovernanceVote и GovernanceRandomDraw.

Подтверждены scoped composite FK и candidate keys для association tables; current assignment uniqueness для ContributionInputProfileAssignment; Evidence checksum/uint64 shape and access indexes; GovernanceElectorate snapshot immutability; GovernanceVote current-version partial UNIQUE; GovernanceRandomDraw append-only guards; GovernanceDecisionRound lifecycle guards.

Новые явно зарегистрированные GAP / NEEDS DECISION:
- Evidence metadata immutability and deletion/revocation boundary;
- GovernancePolicy.decision_rules JSON schema_version is not checked in SQLite (only JSON object root);
- GovernanceDecision.options validates root/version/non-empty array but not per-option object/key/label/uniqueness; result contract is only partially checked;
- GovernanceDecision context payload (project/policy/type/subject/description/creator) is not frozen by inspected triggers;
- VotingWeightAssignment.weight and GovernanceElectorateEntry.applied_weight lack canonical decimal / positivity-or-zero / PT-02 domain checks;
- GovernanceVote has no field-level UPDATE/DELETE protection; current-version partial UNIQUE does not protect historical payload;
- GovernanceRandomDraw does not validate selected_candidate membership, canonical/unique candidates or algorithm/purpose consistency.
Command-level items include profile/policy/weight temporal non-overlap, approval/eligibility/snapshot predicates, vote value/deadline/continuity and draw reproducibility. ProjectDecisionParticipant acknowledgement transitions remain command-level.

B-02 remains OPEN. No SQLite schema changes were made. This pass does not certify MySQL 8.4 compatibility or concurrency.


Дополнительный row-level проход по WorkLog / Review, Recognition и Ledger зафиксирован в `docs/sqlite-audit/PHYSICAL_ER_FK_RELATION_RECONCILIATION_2026-12-19.md` §18. Сверены 16 таблиц: WorkItem, WorkLog, WorkLogMeasurement, WorkLogRevision, WorkLogCorrection, WorkLogCorrectionReviewItem, ReviewerAssignment, ReviewLockRegistry, VerificationRecord, Acceptance, Contribution, ContributionSource, ContributionValuation, BalanceType, LedgerEntry и LedgerCorrection.

Подтверждены: WorkItem/WorkLog scope candidate keys and composite FKs; append-only WorkLogRevision; ReviewItem six-stage source uniqueness and stage-level expression UNIQUE; active ReviewerAssignment uniqueness; typed ReviewLockRegistry resource whitelist and active-resource uniqueness; immutable status-only lifecycle guards for VerificationRecord/Acceptance/Contribution/ContributionValuation; ContributionSource qualitative/quantitative row shape; LedgerEntry explicit BalanceType, XOR measurement shape and append-only guards; LedgerCorrection same-Project leg FKs and unique legs.

Новые/уточнённые GAP / NEEDS DECISION:
- WorkLog UPDATE/DELETE and author-only pre-lock boundary are not protected by schema triggers; atomic WorkLog+Revision and post-lock correction-only writes need mandatory command/DB boundary and negative tests.
- WorkLogMeasurement still has no full-inclusion NULL uniqueness/mixing guard; choose SQLite/MySQL key design or mandatory serialized command enforcement.
- WorkLogCorrection, ReviewItem, ReviewerAssignment and LedgerCorrection lack field-level lifecycle/no-delete guards. Define exact permitted transitions and immutable payload fields or enforce mandatory command/DB boundary with negative tests.
- ContributionSource lacks candidate spec's shared_result_allocation_line_id; explicitly DEFERRED with PD-12/Allocation candidate scope, not an unnoticed mismatch.
- BalanceType status is not constrained to ACTIVE/RETIRED; confirm final domain.
- PT-02 numeric domains remain open for WorkLog quantity, included_quantity, allocated_value, valuation amount, Ledger quantity/amount and related numeric groups.

Command-level requirements retained: same-Project/Participant/ContributionType lineage; WorkLog lock detection and creator identity; WorkLogMeasurement sum/full-vs-partial and post-fixation; six-stage review completeness and typed supersedes lineage; Reviewer ACL/CO-02; PT-03 dependency closure and InnoDB locking; ContributionSource allocation caps; ContributionValuation FULL/profile and Agreement scope; Ledger sign/entry_type compatibility and full reversal leg equality.

No SQLite schema changes were made. B-02 remains OPEN; no MySQL DDL or migration authorization is implied.


Consolidated 53-table disposition register created: `docs/sqlite-audit/PHYSICAL_ER_CONSOLIDATED_TABLE_DISPOSITION_2026-12-19.md`. It maps each canonical subject table to current review evidence and records MATCH base / COMMAND / GAP / PARTIAL / DEFERRED findings. This improves traceability but does not close B-02: exact full-column parity, six baseline field dispositions, per-table constraints/trigger parity, command ownership/negative tests and candidate entity decisions remain required. No SQLite schema change or MySQL DDL/migration authorization.


## 5. Decision ownership split — 2026-12-19

Created `docs/sqlite-audit/PHYSICAL_ER_USER_DECISIONS_VS_TECHNICAL_ACTIONS_2026-12-19.md`. It separates already-confirmed decisions (not to be reopened), unresolved product/owner decisions and engineering follow-ups. The principal owner decisions are: active membership predicate; admission/defer/exclusion of candidate entities; remaining partial-allocation/changed-result semantics; per-family immutable-history boundaries; numeric business bounds/rounding; retention and recovery ownership. Implementation choices such as partial/generated unique keys, command mapping, lock protocol, JSON schema mechanics and index review are classified as technical actions once their semantic inputs are settled.

This classification does not close any blocker. B-02 remains OPEN; no SQLite schema change or MySQL DDL/migration authorization.


## 6. Owner decisions confirmed — 2026-12-19

The owner confirmed all proposed choices in one response. The seven decision groups are now resolved at the product-rule level and recorded in `docs/CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md` §5. The prior decision agenda in `docs/sqlite-audit/PHYSICAL_ER_USER_DECISIONS_VS_TECHNICAL_ACTIONS_2026-12-19.md` §3 is historical, not a list of still-pending owner decisions.

Resolved: ACTIVE membership predicate; candidate entity dispositions; partial allocation and superseding-version policy; per-family immutable-history boundaries; semantic numeric domains and rounding; category-specific retention; backup + PITR + restore verification.

Still open: engineering actions T-01–T-15, exact numeric p/s and ranges, legal retention durations/bases, operational owner and RPO/RTO, full reconciliation and tests. B-01/B-02 and other technical blockers are not closed by this confirmation.

**No Physical ER approval is implied. No MySQL DDL or forward-only migrations are authorized.**


## 7. Scope and SQLite implementation refresh — 2026-12-19

Owner-confirmed admitted MVP subject scope is 56 entities: the original 53 plus ProjectStatusTransition, SharedResultAllocation and SharedResultAllocationLine. SelfAttestation is DEFERRED. Current SQLite executable inventory: 60 tables, 499 columns, 367 table-level constraints, 50 explicit indexes, 39 triggers, 169 FK constraints. The two Allocation tables, four rule controls and nullable ContributionSource AllocationLine link are now implemented.

CI workflow run #298 / ID 50501231286: SUCCESS. DDL execution, table count, integrity check, FK check, expanded parity, Allocation schema probe, UUID, semantic, Project lifecycle, review-closure, governance and ACL checks all passed.

B-01 remains PARTIALLY CLOSED pending complete cross-document inventory reconciliation and index/trigger inventory alignment. B-02 remains OPEN pending full 56-entity field/key/FK/UNIQUE/CHECK/index/trigger and command/write-path reconciliation. PD-12 aggregate predicates, numeric p/s/ranges, recognition caps, ACL boundary, PT-03 locking and MySQL 8.4 concurrency are not proven by SQLite CI. No production MySQL DDL/migration is authorized.


## 8. Latest Allocation lifecycle and scoped-FK validation — 2026-12-19

A dedicated SQLite trigger now rejects invalid Allocation status transitions. Allowed transitions are DRAFT → CONFIRMED/WITHDRAWN, CONFIRMED → SUPERSEDED/WITHDRAWN, with terminal SUPERSEDED/WITHDRAWN states. Payload immutability is independently enforced.

The Allocation schema probe now asserts exact composite FK tuples for Allocation→WorkItem, Allocation→AgreementContributionRule, AllocationLine→Allocation, AllocationLine→ContributionInput/Participant, AllocationLine→ContributionInputValue, ContributionSource→AllocationLine, and ProjectStatusTransition→ProjectDecision/GovernanceDecision.

GitHub Actions run #301 (ID 50501368175) completed SUCCESS; all workflow steps passed. Current SQLite inventory: 60 tables, 499 columns, 367 table-level constraints, 50 indexes, 40 triggers, 169 FKs. B-01 remains PARTIALLY CLOSED and B-02 remains OPEN. This CI is SQLite evidence only, not MySQL/InnoDB concurrency proof.


## 8. PD-12 command invariants and PT-03 lock closure — 2026-12-19

A consolidated engineering contract is now recorded in `docs/sqlite-audit/PD12_ALLOCATION_COMMAND_INVARIANTS_AND_PT03_LOCK_CLOSURE_2026-12-19.md`. It separates three independent exact-decimal caps:
- P1: sum of AllocationLine.allocated_value <= Allocation.total_value, with equality when full_allocation_required=TRUE;
- P2: active ContributionSource recognition against one AllocationLine <= that line's allocated_value;
- P3: active ContributionSource recognition against one exact ContributionInputValue <= that InputValue.value.

The contract specifies Project-anchor-first serialization, existing PT-03 typed resource order, sorted BINARY(16) lock acquisition, current reads after locks, no Allocation lock-type expansion, correction-review exclusion and the narrow correction-linked remediation exception.

A deterministic Python Decimal reference probe is added at `tests/pd12_allocation_decimal_invariant_smoke.py`. It rejects float inputs and checks exact 0.1 + 0.2 arithmetic, partial/full pool behavior and independent P2/P3 failures. It is a reference predicate test, not production command code and not evidence of concurrent correctness.

**B-03 remains OPEN. PT-03 remains OPEN.** Production write-path integration, ACL/bypass enforcement and MySQL 8.4 two-session tests are not implemented. Do not claim that SQLite tests close these blockers.


## 9. PD-12 / PT-03 production write-path inventory — 2026-12-19

A repository-level write-path inventory is recorded in `docs/sqlite-audit/PD12_PRODUCTION_WRITE_PATH_INVENTORY_2026-12-19.md`.

Finding: the inspected branch contains no production Allocation command service and no production ContributionSource/Contribution recognition command service. `tools/project_lifecycle.py` is a SQLite lifecycle helper used by tests, not a general production command layer. Allocation Decimal tests and ContributionSource SQL predicate probes are test oracles only.

Consequences:
- P1 has a pure Decimal reference probe but no command integration.
- P2 and P3 have documented predicates / test evidence but no production recognition command that checks both atomically.
- Project-anchor acquisition, canonical PT-03 lock ordering, ACL enforcement and direct-write bypass protection cannot currently be verified for these paths.
- WorkLogCorrection allocation impact/remediation is specified and has deferred MySQL scenarios, but no production command implementation.

**B-03 remains OPEN. PT-03 remains OPEN.** The next implementation work is command-boundary design and write-path implementation, not additional schema objects. No MySQL DDL or migrations were created or authorized.


## 10. Command Layer architecture baseline — 2026-12-19

The deployment-neutral Command Layer contract is recorded in `docs/sqlite-audit/CLM_COMMAND_LAYER_ARCHITECTURE_CONTRACT_2026-12-19.md`.

It defines the only permitted business write path as delivery adapter → command handler → server-side authorization → Unit of Work → Project serialization/PT-03 lock coordinator → domain invariants → repositories → AuditEvent → commit. It explicitly prohibits adapter-owned business logic and direct business-table writes by application principals. It preserves the existing global lock order and does not add Allocation/AllocationLine to the persistent review-lock whitelist.

The architecture separates existing `contribution.recognize` permission from Allocation operations. **Allocation ACL remains unresolved**; this document does not invent a permission or assume that contribution.recognize grants allocation authority. Runtime packaging/language, database grants, idempotency contracts and adapter error formats also remain open.

**Status:** architecture baseline only. No runtime Command Layer code, MySQL DDL or migrations were created. B-03 and PT-03 remain OPEN until command implementations, ACL/bypass tests and MySQL 8.4 concurrency evidence exist.
