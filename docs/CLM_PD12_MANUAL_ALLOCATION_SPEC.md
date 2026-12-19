# CLM — Ручное распределение ценности общего результата (PD-12)

**Статус:** USER_CONFIRMED — ручное согласованное распределение как стартовый подход; настоящая спецификация фиксирует границы MVP, но не вводит автоматический алгоритм.  
**Версия:** 0.1  
**Связанный вопрос:** PD-12 в CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md

## 1. Назначение

Один WorkItem или конечный результат может быть создан при участии нескольких ProjectParticipant. CLM должна сохранять персональные вклады отдельно и не приписывать каждому участнику полную ценность одного и того же общего результата, если Agreement предусматривает распределение одной общей величины.

В MVP распределение выполняется вручную на основании заранее согласованного сторонами правила. Платформа фиксирует правило, согласование, исходную общую величину и индивидуальные распределённые величины. Универсальный алгоритм определения долей не реализуется.

## 2. Разделение понятий

1. **WorkItem / Result** — общий рабочий объект или результат, в создании которого могли участвовать несколько человек.
2. **ContributionInput** — персонально зарегистрированный факт участия.
3. **Contribution** — признанный персональный вклад, имеющий собственные основания.
4. **Shared result value** — общая величина/ценность результата, если стороны договорились учитывать её как единый распределяемый объём.
5. **Allocation** — договорное распределение общей величины между персональными вкладами.

Наличие нескольких ContributionInput для одного результата не означает, что каждому участнику автоматически принадлежит 100% общей ценности. И наоборот, наличие общего результата не объединяет персональные вклады в одну запись Contribution.

## 3. Правило MVP

1. Распределение применяется только если AgreementVersion содержит явно согласованное правило для соответствующего результата/вида вклада.
2. Правило должно задавать единицу распределяемой величины и общую величину, подлежащую распределению.
3. Участники, получатели распределения, их величины или доли и основание должны быть зафиксированы явно.
4. Распределение подтверждается сторонами в порядке, установленном Agreement. CLM не выводит доли автоматически из часов, количества WorkLog, участия ИИ или иных косвенных сигналов.
5. Сумма распределённых величин не должна превышать общую распределяемую величину.
6. Нераспределённый остаток допустим только если это прямо допускает договорное правило и он явно отражён.
7. Распределение не изменяет авторство ContributionInput, WorkLog, Evidence или персонального Contribution.
8. Исправление согласованного распределения выполняется новой версией/корректирующей записью с сохранением исходной истории; ранее совершённые Ledger операции не переписываются.

## 4. Допустимые способы ручного задания

Agreement может предусмотреть один из способов:
- абсолютные величины в общей единице (например, 40/60 часов или условных единиц);
- доли/проценты от общей величины;
- ручные значения по этапам или компонентам результата.

Это варианты представления согласованного решения, а не автоматические методики оценки. Нельзя смешивать разные единицы или валюты в одном распределении.

## 5. Пример

Участник A подготовил черновик результата с помощью ИИ. Участник B выявил ошибку, исправил материал и довёл результат до принятия.

CLM регистрирует персональные факты A и B отдельно, связывает их с одним WorkItem/результатом, сохраняет Evidence и применимые решения. Если Agreement предусматривает распределение общей ценности, стороны вручную согласуют, например, 30/70. Эти числа в примере иллюстративны и не являются рекомендацией или автоматическим выводом системы.

Система сохраняет:
- общий результат и его общую распределяемую величину;
- персональные ContributionInput и их подтверждения;
- согласованные величины/доли A и B;
- AgreementVersion и правило, на основании которого принято распределение;
- актора, время, подтверждение сторон и историю изменений.

## 6. Инварианты и ограничения

- Персональный Contribution всегда относится к конкретному ProjectParticipant.
- Allocation не может создавать Contribution без применимого принятого основания.
- Для одного allocation set и одной версии общей величины сумма долей не превышает 100%, а сумма абсолютных величин не превышает общий объём.
- Единицы и валюты должны совпадать с распределяемой величиной.
- Одно и то же общее значение не может быть повторно полностью распределено в параллельных действующих allocation sets.
- Повторное распределение после изменения результата требует новой версии/корректировки и аудита.
- ИИ-инструмент сам по себе не определяет нулевой, полный или частичный вклад человека.
- Автоматическое определение качества, новизны, авторства или доли участника не входит в MVP.

## 7. Решения и оставшиеся вопросы

**Решение пользователя для MVP:** один scalar allocation pool на WorkItem. Один WorkItem имеет одну общую распределяемую величину и одну единицу измерения/валюту в каждой версии Allocation. Разные независимо распределяемые компоненты одного deliverable оформляются отдельными WorkItem; родительская группировка WorkItem в рамках PD-12 не вводится.

Остаются открытыми для отдельного предметного и технического проектирования:
1. Физическое отображение уже выбранных полей AgreementContributionRule и точный каталог кодов единиц/валют; отдельная сущность allocation rule не вводится.
2. Случаи, когда общая величина меняется после принятия или часть результата отклонена.
3. Частичное распределение и перенос остатка между версиями/периодами.
4. Различие между распределением количества, договорной стоимости и денежным начислением — для выбора конкретной семантической группы величины, даже при одном scalar pool.
5. Точные команды, права, подтверждения сторон и конфликтные сценарии.
6. Физические ключи, ограничения, индексы, DECIMAL precision/scale и транзакционная сериализация.

Поддержка нескольких компонентов в одном WorkItem снята с MVP scope. Это не означает, что все остальные части PD-12 закрыты или реализованы. Ручное согласованное распределение остаётся базовым правилом; автоматическое определение долей не входит в MVP.

## 8. Связанные документы

- CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md — PD-12.
- CLM_DOMAIN_MODEL.md — Contribution, ContributionSource, AgreementContributionRule.
- CLM_ER_MODEL.md — логические связи и ограничения.
- CLM_SCENARIO_VALIDATION.md — сквозной сценарий нескольких участников и общего результата.


## 9. Scalar-pool boundary for MVP

- One WorkItem has at most one effective scalar allocation pool at a time.
- One Allocation version contains one positive `total_value` and one `unit_or_currency`; every AllocationLine uses the same unit/currency.
- Multiple Allocation versions for the same WorkItem are permitted for audited revision/supersession, but only one effective CONFIRMED version may cover the result at a time.
- Different components that need independent values, units/currencies or allocation decisions must be modelled as separate WorkItems. No parent WorkItem/group entity or component table is introduced by PD-12 MVP.
- A scalar pool may be allocated among multiple ContributionInputs/Participants. This does not merge their personal Contribution records.
- Partial allocation is governed by full_allocation_required. Remainder is derived and is not carried forward. Changes or partial rejection of the result and recognition timing remain separate open questions.


## 10. AgreementContributionRule binding

**Решение пользователя для MVP:** правило распределения хранится в существующей `AGREEMENT_CONTRIBUTION_RULE`, связанной с конкретной `AGREEMENT_VERSION` и `CONTRIBUTION_TYPE`. Отдельная сущность AllocationRule не вводится.

Нормализованные атрибуты правила:
- `shared_result_allocation_required` — требуется ли PD-12 allocation для результата этого типа;
- `allocation_unit_or_currency` — единственный допустимый код единицы/валюты scalar pool, обязателен при включённом allocation;
- `full_allocation_required` — обязана ли сумма AllocationLine равняться total_value; если FALSE, остаток допустим только как явно отражённый остаток.

Инварианты:
- при `shared_result_allocation_required=FALSE` Allocation по этому правилу не создаётся;
- при TRUE `allocation_unit_or_currency` обязателен и совпадает с Allocation.unit_or_currency и всеми AllocationLine.unit_or_currency;
- правило применяется только к ContributionInput/WorkItem соответствующего ContributionType и AgreementVersion;
- изменение правила оформляется новой AgreementVersion и новым AgreementContributionRule, использованные правила не переписываются;
- `rule_parameters` не используется как единственное хранилище этих трёх ключевых условий.

Пока не выбраны каталог/формат кодов единиц и валют, семантическая категория scalar value и DECIMAL precision/scale. Эти вопросы не решаются добавлением полей к AgreementContributionRule.


## 11. Семантика scalar value — анализ для MVP

Нельзя отождествлять четыре разных понятия:

1. ContributionInputValue — исходная величина факта, смысл которой задают unit, value_role и необязательная currency_code.
2. ContributionSource.allocated_value — признанная часть конкретной исходной величины; она ограничена значением ContributionInputValue.
3. ContributionValuation.amount — отдельная оценка уже признанного Contribution.
4. ContributionLedgerEntry.amount/quantity — учётные денежная и количественная составляющие, ограниченные balance_type и единицей/валютой.

Поэтому SHARED_RESULT_ALLOCATION.total_value не следует автоматически трактовать как ContributionValuation или Ledger amount. Это согласованная сторонами scalar basis распределения общего результата. Она может быть количественной, договорной стоимостной или денежной, но каждый конкретный Allocation должен иметь ровно одну семантику и одну совместимую единицу/валюту. Сам Allocation не создаёт ContributionValuation или LedgerEntry.

Текущего allocation_unit_or_currency недостаточно: поле не различает единицу количества и валюту, а также договорную стоимость и денежную сумму. Перед DDL нужен один явный семантический discriminator — отдельный закрытый код allocation value kind либо строгое повторное использование существующего каталога ContributionInputValue.value_role. Одновременно вводить оба механизма не следует.

Предварительная рекомендация: переиспользовать value_role, если его каталог уже покрывает нужные различия и допускает стабильную привязку к AgreementContributionRule. Иначе ввести отдельный закрытый код. AllocationLine должна либо ссылаться на конкретный ContributionInputValue, либо явно фиксировать независимую договорную основу; текущая ссылка только на ContributionInput не позволяет доказать совместимость роли/единицы и source cap на уровне FK.

Открытые вопросы для физической модели:
- обязательна ли ссылка AllocationLine на конкретный ContributionInputValue;
- может ли общая величина быть самостоятельной договорной базой, не совпадающей с одним из ContributionInputValue;
- как allocation_ratio согласуется с allocated_value без промежуточного округления;
- как хранить допустимый остаток и возможен ли его перенос;
- какая DECIMAL precision/scale family подходит каждому выбранному semantic kind.

Ни DECIMAL(p,s), ни новый enum/каталог, ни DDL этим анализом не утверждаются.


## 13. Решение пользователя: точное числовое основание AllocationLine

**Решение для MVP:** каждая AllocationLine обязательно ссылается на одну конкретную ContributionInputValue, принадлежащую её ContributionInput. Самостоятельная договорная величина без соответствующего числового ContributionInputValue в PD-12 MVP не допускается.

Семантический discriminator не дублируется новым enum: используется существующий ContributionInputValue.value_role. В AgreementContributionRule добавляется нормализованное поле allocation_value_role, обязательное при shared_result_allocation_required=TRUE. Каждое правило фиксирует одну роль и один допустимый код unit/currency; выбранный InputValue каждой AllocationLine должен совпадать с обоими параметрами правила.

Качественные ContributionInput без подходящего числового InputValue не включаются в AllocationLine. Для их распределения потребуется отдельное расширение.

Причина: точная привязка обеспечивает происхождение величины и совместимость роли/единицы, а также два независимых лимита признания — по AllocationLine.allocated_value и по исходному ContributionInputValue.value. Allocation при этом не становится ContributionValuation или LedgerEntry.

Это решение не утверждает DECIMAL(p,s) и не разрешает DDL.
undefined

## 14. WorkLogCorrection impact on an allocated numeric source

WorkLogCorrection does not update or recalculate ContributionInputValue, Allocation or AllocationLine. Correction of WorkLog evidence and amendment of the registered numeric InputValue are separate operations. A ContributionInputValue referenced by a CONFIRMED AllocationLine is immutable; replacement is recorded as a new InputValue while preserving the old value.

During correction review, the command discovers AllocationLines referencing InputValues of the affected ContributionInputs under the Project serialization anchor. The Reviewer records an explicit allocation-impact decision in correction audit context. If the exact InputValue remains valid, the Allocation is unchanged. If the correction invalidates the InputValue basis, correction review cannot close until every affected effective CONFIRMED Allocation is superseded or withdrawn. A replacement allocation uses valid InputValues and passes the three independent PD-12 caps. No automatic recalculation or carry-forward of line values is permitted.

This is not a seventh PT-03 stage and does not add Allocation/AllocationLine to the persistent typed whitelist. The Project anchor serializes discovery, impact decision, supersession/withdrawal and correction completion.


## PD-12 allocation-impact audit record

For each affected AllocationLine, the assigned Reviewer records one binary decision in the existing append-only AuditEvent: `object_type='SHARED_RESULT_ALLOCATION_LINE'`, `object_id=<line_id>`, `project_id`, `actor_user_id=<reviewer>`, `context_reference='WLC:<work_log_correction_id>'`, `result='SUCCESS'`, and action_code `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`. This is not a seventh ReviewItem stage. Correction close requires a decision for every discovered line; impact_detected requires the affected effective CONFIRMED Allocation to be superseded or withdrawn first. No new audit table or rationale field is added.


## PD-12 / WorkLogCorrection — stable affected set and close predicate

The affected set consists of effective CONFIRMED AllocationLines whose exact ContributionInputValue belongs to the full transitive WorkLogCorrection dependency closure (including sibling ContributionInputs reached through shared Contribution). Historical superseded/withdrawn Allocation versions and DRAFT allocations are not decision targets. The set is discovered after Project anchor and PT-03 closure locks at review-open, and recomputed under current reads at close.

The set remains stable because all allocation create/edit/confirm/revise commands must reject ContributionInputs held by an active WorkLogCorrection review lock, after taking Project anchor and existing PT-03 ContributionInput/InputValue locks. No Allocation/AllocationLine persistent typed lock is added.

For each affected line, exactly one append-only AuditEvent decision is required. Same-decision retry is idempotent; opposite decision is rejected. Close blocks on a missing decision or an impact_detected Allocation that remains effective CONFIRMED. Correction terminal status, close AuditEvent and lock release are atomic. Required MySQL 8.4 concurrency tests cover both command orderings, decision races, supersession/close race and rollback.


## PD-12 snapshot / remediation rule

Review-open persists one system-authored `work_log_correction.allocation_source.discovered` AuditEvent per effective CONFIRMED AllocationLine in the affected closure. These events form the immutable discovery snapshot; Reviewer decision events are separate. Close checks decisions against the snapshot.

Normal allocation writes against a ContributionInput in active correction review are blocked. The only exception is an explicit remediation command linked to the same correction and an existing `impact_detected` decision. It may supersede/withdraw the affected effective Allocation and create a replacement version, using Project anchor and existing PT-03 InputValue locks and producing its own audit event. Replacement lines do not enter the original snapshot. Close requires every snapshot line to have one decision and every impact-detected source Allocation to be superseded or withdrawn.


## 14. SQLite-stage closure proposals for remaining structural semantics

The following are design proposals for the SQLite stage, not user-approved business decisions. They are intended to remove avoidable ambiguity before adding the candidate tables.

### 14.1 Allocation series identity

**Proposal:** one Allocation series is identified by `(project_id, work_item_id)`. The WorkItem is the result-series anchor because MVP explicitly permits only one scalar pool per WorkItem and does not introduce a parent/component grouping. `allocation_version_no` is monotonically increasing within that pair; `supersedes_allocation_id` must point to the immediately preceding effective version in the same pair. At most one Allocation may have status CONFIRMED for a pair. A revision creates a new DRAFT version, then confirmation atomically changes the predecessor to SUPERSEDED and the new version to CONFIRMED. Withdrawal leaves no effective CONFIRMED version. No parallel allocation series for the same WorkItem.

This proposal makes the existing WorkItem key the series identity and avoids an extra series entity/table.

### 14.2 Allocation ratio

**Proposal:** remove `allocation_ratio` from the MVP physical model. `allocated_value` is the only canonical allocation magnitude. A percentage/ratio can be calculated for display as `allocated_value / total_value` using exact Decimal arithmetic; it is not separately stored and cannot diverge through rounding. If a contractual percentage is later needed independently of the absolute allocated value, it is a separate product extension with explicit rounding semantics.

### 14.3 Remainder

**Proposal:** do not persist a remainder column or create a carry-forward object in MVP. When `full_allocation_required=FALSE`, the remainder is the derived exact value `total_value - SUM(allocated_value)` for the confirmed Allocation version. It must be non-negative and may be displayed/reported, but it is not automatically transferred to another WorkItem or Allocation version. When `full_allocation_required=TRUE`, the derived remainder must equal zero at confirmation. A revision recomputes the remainder from its own total and lines; no carry-forward.

This satisfies explicit visibility without storing a second mutable amount that can disagree with the aggregate.

### 14.4 Unit/currency equality

**Proposal:** no conversion is performed inside PD-12 MVP. Every AllocationLine's exact source InputValue must match the AgreementContributionRule's selected `allocation_value_role` and `allocation_unit_or_currency` byte-for-byte. Currency values use the existing ISO 4217 three-letter `currency_code`; quantity/other units use the existing `unit` code. The rule's one scalar code must be interpreted according to its selected value_role. No implicit conversion, normalization alias or mixed unit/currency pool is allowed.

This proposal still depends on confirming the allowed `value_role` code domain and the unit-code inventory. The current source says the value_role catalogue needs clarification; no list of permitted codes is inferred here.

### 14.5 Numeric representation

SQLite stores `total_value`, `allocated_value`, and source `ContributionInputValue.value` as canonical decimal TEXT. Every comparison, sum, ratio display and remainder calculation in tests/commands uses Python `Decimal`; SQLite `REAL` is forbidden. Reject non-canonical strings, exponent notation, NaN/Infinity, excess fractional digits and unsupported magnitude in the application command predicate. Exact maximum magnitude/scale remain dependent on the approved semantic/unit domain; no p/s is invented.

### 14.6 Required user checkpoint

Before schema inclusion, confirm or change these proposals:
1. WorkItem is the sole Allocation series identity; no parallel series for the same WorkItem.
2. Remove stored allocation_ratio; derive display ratio from allocated_value/total_value.
3. Derive remainder; do not store or carry it forward.
4. Exact unit/currency code equality; no conversions in MVP.
5. Confirm the allowed value_role codes and unit catalogue before numeric bounds are fixed.


## 15. User confirmation — SQLite-stage structural rules

**USER CONFIRMED:** the five structural proposals in §14 are accepted for PD-12 MVP:

1. Allocation series identity is `(project_id, work_item_id)`; no parallel allocation series for one WorkItem.
2. Stored `allocation_ratio` is removed. Display ratio is derived exactly from `allocated_value / total_value`; it is not authoritative data.
3. Remainder is derived as `total_value - SUM(allocated_value)`; it is not stored and is not carried forward. If `full_allocation_required=TRUE`, the derived remainder must be zero at confirmation.
4. No unit/currency conversion or aliases are performed in MVP. The Allocation rule, pool, line and exact source InputValue must identify the same dimension by exact code.
5. SQLite stores decimal values as canonical TEXT; calculations use Python `Decimal`, never SQLite REAL. Numeric magnitude/scale limits remain open until value_role and unit/currency code domains are inventoried.

These decisions close the corresponding structural choices. They do not approve Allocation DDL or resolve the allowed value_role catalogue, unit catalogue, numeric bounds, or final audit code inventory.
