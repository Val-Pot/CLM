# CLM — Матрица физической целостности MySQL

**Статус:** рабочая редакция 0.3  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB  
**Назначение:** междокументная сверка каталога и поколоночных спецификаций с логической ER-моделью. Это контрольный документ перед утверждением Physical ER; не DDL.

## 1. Принцип enforcement

Каждый инвариант должен иметь определённый механизм:
- PK / UNIQUE / FK / CHECK — локальные ограничения, которые MySQL может гарантировать непосредственно;
- составной FK — принадлежность дочернего и родительского объекта одному Project/Workspace;
- generated column + UNIQUE — условная уникальность активной строки;
- транзакционная команда — межстрочные суммы, непересечение интервалов, атомарные версии, проверка ACL и сложные цепочки;
- trigger / DB privileges — дополнительная защита append-only и запрета обхода командного слоя.

CHECK не может обращаться к другим таблицам. UNIQUE не запрещает произвольное пересечение временных интервалов. Полиморфная пара object_type/object_id не является обычным FK.

## 2. Полнота таблиц MVP

Каталог содержит 53 предметные таблицы MVP, supporting reference table balance_types и производное представление Balance (см. §10 физической спецификации Ledger; отдельная таблица/cache не создаётся):

| Группа | Таблицы |
|---|---|
| Identity / Workspace / Project | users, workspaces, workspace_members, workspace_roles, workspace_role_assignments, workspace_role_permissions, projects, project_participants, project_roles, project_role_assignments, project_role_permissions, permissions, delegations, audit_events |
| Project Decisions / Process Profiles | project_decisions, project_decision_participants, project_process_profile_versions, contribution_input_profile_assignments |
| Agreements / Rules | agreements, agreement_parties, agreement_versions, agreement_terms, contribution_types, agreement_contribution_rules |
| Inputs / Work / Evidence / Measurement | contribution_inputs, contribution_input_values, work_items, work_logs, work_log_revisions, work_log_corrections, work_log_correction_review_items, work_log_correction_reviewer_assignments, measurement_methods, method_versions, measurement_records, work_log_measurements, evidence, contribution_input_evidence, measurement_evidence |
| Verification / Acceptance / Recognition | verification_records, acceptances, contributions, contribution_sources, contribution_valuations |
| Ledger | balance_types (reference), contribution_ledger_entries, contribution_ledger_corrections |
| Governance | governance_policies, voting_weight_assignments, governance_decisions, governance_decision_rounds, governance_electorate_entries, governance_votes, governance_random_draws |

Balance не является первичной таблицей: в MVP только SQL VIEW; cache/snapshot не вводить без отдельного решения после измерений. Review lifecycle хранится в WorkLogCorrection; отдельной предметной таблицы WorkLogCorrectionReview логическая ER не содержит. Техническая lock registry допускается отдельно и не является бизнес-сущностью. ResourceProvision и IPProvision исключены из MVP решением P-10 и не входят в актуальный физический каталог.

Будущий контур SettlementPolicy, Settlement, Conversion и ProjectValuation в MVP не включается.

## 3. Карта FK и составной целостности

### 3.1. Workspace / Project / участники

| Дочерняя таблица | FK / связь | Дополнительный инвариант |
|---|---|---|
| workspace_members | workspace_id → workspaces; user_id → users | UNIQUE активной пары workspace_id + user_id; исторические периоды отдельными строками |
| workspace_role_assignments | workspace_member_id → workspace_members; workspace_role_id → workspace_roles; assigned_by_user_id → users | Интервалы назначений роли не пересекаются для одной пары member/role |
| projects | workspace_id → workspaces | Project принадлежит ровно одному Workspace; candidate UNIQUE(workspace_id, project_id) |
| project_participants | project_id → projects; user_id → users | Не зависит от workspace_members; UNIQUE активной пары project_id + user_id; candidate UNIQUE(project_id, project_participant_id) |
| project_role_assignments | project_participant_id → project_participants; project_role_id → project_roles; assigned_by_user_id → users | Интервалы одной роли одного участника не перекрываются, если не разрешено отдельным правилом |
| project_decisions | project_id → projects; recorded_by_user_id → users; composite self-FK supersedes_decision_id | UNIQUE(project_id, project_decision_id); линейная история в одном Project |
| project_decision_participants | (project_id, project_decision_id) → project_decisions; (project_id, project_participant_id) → project_participants | Supporting project_id + два composite FK гарантируют общий Project; UNIQUE(decision_id, participant_id) |
| project_process_profile_versions | project_id → projects; created_by_user_id → users | UNIQUE(project_id, version_no); опубликованная версия неизменяема |
| contribution_input_profile_assignments | (project_id, contribution_input_id) → contribution_inputs; (project_id, project_process_profile_version_id) → project_process_profile_versions; assigned_by_user_id → users | Supporting project_id + два composite FK гарантируют общий Project; один открытый интервал; отсутствие пересечений и атомарный перевод |

WorkspaceMember и ProjectParticipant — независимые сущности. Никакого FK ProjectParticipant → WorkspaceMember не создавать.

### 3.2. Agreements / rules / input

| Дочерняя таблица | FK / связь | Дополнительный инвариант |
|---|---|---|
| agreements | project_id → projects; created_by_user_id → users | UNIQUE(project_id, agreement_id) |
| agreement_parties | (project_id, agreement_id) → agreements; (project_id, project_participant_id) → project_participants | Supporting project_id + два composite FK гарантируют общий Project; UNIQUE(agreement_id, participant_id, party_role) |
| agreement_versions | agreement_id → agreements; created_by_user_id → users | UNIQUE(agreement_id, version_no); тексты и согласованные параметры неизменяемы |
| agreement_terms | agreement_version_id → agreement_versions | расчётно значимые term_type/value хранятся типизированно; физическое отображение определяется после каталога term_type; нельзя скрывать ключевые FK в JSON |
| contribution_types | справочник | UNIQUE(code) |
| agreement_contribution_rules | agreement_version_id → agreement_versions; contribution_type_id → contribution_types; method_version_id → method_versions nullable | UNIQUE(agreement_version_id, contribution_type_id); PD-12 controls: shared_result_allocation_required, allocation_unit_or_currency, full_allocation_required; совместимость с ProfileVersion и MethodVersion |
| contribution_inputs | project_id → projects; project_participant_id → project_participants; rule_id → agreement_contribution_rules nullable; contribution_type_id → contribution_types; submitted_by_user_id → users | Participant, AgreementVersion/Rule и Input одного Project; тип совпадает с Rule; NULL rule разрешён для сырого факта; профиль назначается атомарно |
| contribution_input_values | contribution_input_id → contribution_inputs | DECIMAL; unit/value_role обязательны; не агрегировать разные unit/value_role |

Если rule_id у ContributionInput NULL, Measurement, Verification, Acceptance и Contribution на основании этого факта запрещены. Нельзя автоматически ретроактивно признать сырой факт при появлении правила.

PD-12 candidate rule binding: `shared_result_allocations` carries both `agreement_version_id` and `agreement_contribution_rule_id`; a composite FK must prove that the rule belongs to that exact AgreementVersion. All AllocationLines in one allocation must refer to ContributionInputs whose `agreement_contribution_rule_id` is that same rule (and therefore whose ContributionType matches). A candidate composite FK or command validation must enforce this; do not rely only on matching a free-text type code. The rule must have `shared_result_allocation_required=TRUE`, and Allocation/Line unit must equal its `allocation_unit_or_currency`.

### 3.3. WorkLog / review / measurement / evidence

| Дочерняя таблица | FK / связь | Дополнительный инвариант |
|---|---|---|
| work_items | project_id → projects; created_by_user_id → users | Candidate UNIQUE(project_id, work_item_id) |
| work_logs | work_item_id → work_items nullable; project_participant_id → project_participants; contribution_input_id → contribution_inputs nullable; created_by_user_id → users | Все project/participant/input связи согласованы; автор совпадает с User участника; одна WorkLog — максимум один Input |
| work_log_revisions | work_log_id → work_logs; changed_by_user_id → users | Append-only; revision и изменение WorkLog атомарны; changed_by — автор WorkLog |
| work_log_corrections | (project_id, source_work_log_id) → work_logs; (project_id, replacement_work_log_id) → work_logs nullable; corrected_by_user_id → users; reviewed_by_user_id → users nullable | UNIQUE(project_id, work_log_correction_id), UNIQUE(source_work_log_id), UNIQUE(replacement_work_log_id); composite FK гарантируют same-Project source/replacement; REPLACE требует replacement, CANCEL запрещает |
| work_log_correction_review_items | work_log_correction_id → work_log_corrections; typed source/replacement FKs по стадиям; reviewer → users | Stage code строго соответствует source/replacement FK; шесть source UNIQUE keys и generated stage-level key исключают дубли; REVISED атомарен с replacement |
| work_log_correction_reviewer_assignments | (project_id, work_log_correction_id) → work_log_corrections; (project_id, reviewer/assigner/revoker participant_id) → project_participants | UNIQUE generated active_correction_id; composite FK гарантируют same Project; active role, Actor identity и CO-02 — command boundary; Project → Correction(s) → Participant/Role lock order; revoke/reassignment atomic, AuditEvent |
| work_log_measurements | work_log_id → work_logs; measurement_record_id → measurement_records | UNIQUE(work_log_id, measurement_record_id); один Project/Participant/Input; NULL означает полное включение только в одну MeasurementRecord; нужен conditional unique key для NULL + запрет соседних partial links; сумма included_quantity по WorkLog не выше quantity |
| measurement_methods | справочник | UNIQUE(code) |
| method_versions | measurement_method_id → measurement_methods; created_by_user_id → users | UNIQUE(method_id, version_no); использованная версия неизменяема |
| measurement_records | contribution_input_id → contribution_inputs; method_version_id → method_versions; created_by_user_id → users; supersedes_measurement_record_id → self | Один Input; ProfileAssignment этого Input и Rule разрешают измерение; predecessor тот же Input; UNIQUE(predecessor) |
| evidence | project_id → projects; owner_user_id → users | Метаданные и содержимое авторизуются отдельно; URI/key не является правом доступа |
| contribution_input_evidence | (project_id, contribution_input_id) → contribution_inputs; (project_id, evidence_id) → evidence | Supporting project_id + два composite FK гарантируют общий Project; UNIQUE(input_id, evidence_id) |
| measurement_evidence | (project_id, measurement_record_id) → measurement_records; (project_id, evidence_id) → evidence | Supporting project_id + два composite FK гарантируют общий Project; UNIQUE(measurement_id, evidence_id) |

WorkLogMeasurement — M:N, но одна строка на пару. Сумма partial included_quantity — межстрочный инвариант; NULL означает полное включение и несовместим с любыми другими связями этого WorkLog.

### 3.4. Verification / Acceptance / Recognition / Valuation

| Дочерняя таблица | FK / связь | Дополнительный инвариант |
|---|---|---|
| verification_records | contribution_input_id → contribution_inputs; verified_by_participant_id → project_participants; verified_by_user_id → users; supersedes_verification_id → self | Verifier того же Project и User; одна линейная история; не является Acceptance |
| acceptances | contribution_input_id → contribution_inputs; decided_by_participant_id → project_participants; decided_by_user_id → users; supersedes_acceptance_id → self | Тот же Project; запрет самоприёмки; делегирование приёмки запрещено |
| contributions | project_id → projects; project_participant_id → project_participants; contribution_type_id → contribution_types; supersedes_contribution_id → self | Один Project/Participant/Type; применимое правило и принятое основание; линейная история |
| contribution_sources | contribution_id → contributions; contribution_input_id → contribution_inputs; nullable composite FK (contribution_input_id, contribution_input_value_id) → contribution_input_values | Один Project/Participant/Type; quantitative allocation identifies exact source value; qualitative source has NULL value FK; sum allocated_value across ContributionSource whose parent Contribution.status=ACTIVE <= selected source value |
| contribution_valuations | contribution_id → contributions; agreement_version_id → agreement_versions nullable; created_by_user_id → users; supersedes_valuation_id → self | Только FULL для всех source inputs; valuation_required согласованно для всех источников; basis и currency/unit совпадают внутри supersedes-серии; ACTIVE не означает approval |

### 3.5. Ledger / Governance

| Дочерняя таблица | FK / связь | Дополнительный инвариант |
|---|---|---|
| balance_types | Справочник типов остатка | UNIQUE(code); используемые коды не переименовываются и не удаляются, устаревшие переводятся в RETIRED |
| contribution_ledger_entries | project_id → projects; project_participant_id → project_participants; contribution_id → contributions nullable; balance_type_id → balance_types; created_by_user_id → users | Append-only; participant/contribution одного Project; ровно одна пара quantity/unit XOR amount/currency; balance_type обязателен и не выводится из entry_type |
| contribution_ledger_corrections | project_id → projects; source_entry_id, reversal_entry_id, replacement_entry_id → contribution_ledger_entries; created_by_user_id → users | Обязательное сторно, замена optional; legs одного Project/Participant/balance type/unit/currency; source не переписывается |
| governance_policies | project_id → projects; created_by_user_id → users; composite FK (project_id, approved_by_decision_id) → governance_decisions nullable до одобрения | UNIQUE(project_id, version_no); при публикации approval decision обязателен, закрыт с положительным результатом и принадлежит тому же Project; использует ранее действовавшую Policy |
| voting_weight_assignments | project_participant_id → project_participants; assigned_by_user_id → users | Положительный вес; интервалы не пересекаются для участника |
| governance_decisions | project_id → projects; composite FK (project_id, governance_policy_id) → governance_policies; created_by/closed_by → users | Policy того же Project гарантируется FK; deadline; исходные options неизменяемы |
| governance_electorate_entries | (project_id, governance_decision_id) → governance_decisions; (project_id, project_participant_id) → project_participants | Supporting project_id + два composite FK гарантируют общий Project; UNIQUE(decision_id, participant_id); snapshot неизменяем; NOT_ELIGIBLE с applied_weight=0 исключается из числителя/знаменателя |
| governance_votes | decision_id → governance_decisions; participant_id → project_participants; created_by_user_id → users | Участник ELIGIBLE; applied_weight совпадает со snapshot; vote_value = option_id/key из сохранённого options либо ABSTAIN для ACTIVE; WITHDRAWN требует NULL; version intervals непрерывны; один current vote per decision/round/participant |
| governance_random_draws | governance_decision_id → governance_decisions | Неизменяемый протокол; candidates/algorithm/version/seed/selected candidate согласованы |

### 3.6. Составные candidate keys и границы FK-гарантий

Для составного FK в MySQL родительская комбинация должна иметь UNIQUE/PRIMARY KEY. В текущем наборе колонок непосредственно используются следующие candidate keys:

| Родитель | Candidate key | Дочерний FK / гарантия |
|---|---|---|
| projects | (workspace_id, project_id) | audit_events(workspace_id, project_id) подтверждает Workspace принадлежность Project, когда заданы оба ID |
| project_participants | (project_id, project_participant_id) | contribution_inputs, contributions, contribution_ledger_entries и delegations подтверждают принадлежность Participant к Project |
| contribution_inputs | (project_participant_id, contribution_input_id) | work_logs гарантируют, что связанный Input принадлежит тому же ProjectParticipant; NULL input оставляет standalone WorkLog вне этого FK |
| contributions | (project_id, contribution_id) | contribution_ledger_entries гарантируют, что ссылка на Contribution относится к тому же Project |
| governance_policies | (project_id, governance_policy_id) | governance_decisions фиксирует Policy того же Project |
| governance_decisions | (project_id, governance_decision_id) | governance_policies.approved_by_decision_id с project_id подтверждает одобрение Policy решением того же Project |
| project_decisions | (project_id, project_decision_id) | self-FK supersedes_decision_id гарантирует линейную историю в том же Project |
| verification_records | (contribution_input_id, verification_record_id) | supersedes_verification_id указывает на запись того же ContributionInput |
| acceptances | (contribution_input_id, acceptance_id) | supersedes_acceptance_id указывает на запись того же ContributionInput |
| measurement_records | (contribution_input_id, measurement_record_id) | supersedes_measurement_record_id указывает на запись того же ContributionInput |
| measurement_records | (project_id, measurement_record_id) | MeasurementEvidence может ссылаться на запись и Evidence одного Project |
| agreements | (project_id, agreement_id) | AgreementParty гарантирует принадлежность ProjectParticipant тому же Project |
| project_decisions | (project_id, project_decision_id) | ProjectDecisionParticipant гарантирует принадлежность ProjectParticipant тому же Project |
| project_process_profile_versions | (project_id, project_process_profile_version_id) | ContributionInputProfileAssignment связывает Input и ProfileVersion одного Project |
| contribution_inputs | (project_id, contribution_input_id) | Assignment и ContributionInputEvidence гарантируют project scope |
| evidence | (project_id, evidence_id) | Evidence links гарантируют общий Project |
| governance_decisions | (project_id, governance_decision_id) | GovernanceElectorateEntry гарантирует принадлежность ProjectParticipant тому же Project |
| contributions | (project_id, project_participant_id, contribution_type_id, contribution_id) | supersedes_contribution_id указывает на предыдущую версию того же Project/Participant/Type |
| contribution_input_values | (contribution_input_id, contribution_input_value_id) | ContributionSource ссылается на value, принадлежащую тому же ContributionInput |
| governance_electorate_entries | (governance_decision_id, project_participant_id) | governance_votes ссылается только на участника snapshot данного Decision |
| contribution_ledger_entries | (project_id, ledger_entry_id) | каждая source/reversal/replacement leg в contribution_ledger_corrections относится к тому же Project |

Согласованное решение пользователя: для простых association tables использовать supporting project_id + composite FK; сложные цепочки оставить транзакционным командам.

Supporting project_id добавляется только в физические таблицы:
- agreement_parties — от Agreement;
- project_decision_participants — от ProjectDecision;
- contribution_input_profile_assignments — от ContributionInput;
- contribution_input_evidence — от ContributionInput;
- measurement_evidence — от MeasurementRecord;
- governance_electorate_entries — от GovernanceDecision;
- measurement_records — дополнительный scope column, источник — ContributionInput, нужен для candidate key и FK из MeasurementEvidence.

Эти колонки являются физическими integrity columns, не добавляют новые бизнес-атрибуты в логическую ER. Значение копируется из указанного parent объекта внутри одной транзакционной команды; отдельное изменение project_id запрещено. Composite FK проверяет оба конца association на один Project. Родительские таблицы должны иметь указанные выше UNIQUE candidate keys.

Сложные цепочки остаются transactional domain command под Project serialization anchor:
- ContributionSource: Contribution, Input, Participant, ContributionType и optional InputValue должны быть согласованы;
- WorkLogMeasurement: WorkLog, MeasurementRecord, Participant и Input должны быть согласованы; запрет смешения full/partial inclusion;
- ContributionValuation: Contribution и AgreementVersion одного Project;
- VerificationRecord/Acceptance: Input и reviewer/accepting Participant одного Project;
- WorkItem/WorkLog: Project/Participant consistency;
- Ledger correction legs: один Project, Participant, BalanceType и unit/currency.

Особые прямые связи:
- ContributionInput(project_id, project_participant_id) → ProjectParticipant(project_id, project_participant_id).
- WorkLog(project_participant_id, contribution_input_id) → ContributionInput(project_participant_id, contribution_input_id).
- Delegation(project_id, delegator_participant_id) → ProjectParticipant(project_id, project_participant_id).
- AuditEvent(workspace_id, project_id) → Project(workspace_id, project_id), при отдельном FK project_id для случая workspace_id IS NULL.
- Contribution(project_id, project_participant_id) → ProjectParticipant(project_id, project_participant_id).
- LedgerEntry(project_id, project_participant_id) → ProjectParticipant(project_id, project_participant_id); LedgerEntry(project_id, contribution_id) → Contribution(project_id, contribution_id), если contribution_id задан.
- GovernanceDecision(project_id, governance_policy_id) → GovernancePolicy(project_id, governance_policy_id).
- GovernanceVote(governance_decision_id, project_participant_id) → GovernanceElectorateEntry(governance_decision_id, project_participant_id).
- ContributionLedgerCorrection(project_id, source_entry_id/reversal_entry_id/replacement_entry_id) → ContributionLedgerEntry(project_id, ledger_entry_id); nullable replacement FK пропускается, если replacement_entry_id IS NULL.
- Для WorkLogMeasurement общий ContributionInput проверяется command service, поскольку link table не дублирует contribution_input_id.

Supporting project_id и composite FK по PD-11 являются обязательной частью текущей физической спецификации для перечисленных association tables; новые аналогичные поля добавлять только после отдельного решения и определения источника истины.

### 3.6.1. Транзакционные инварианты сложных цепочек (PD-11)

Составные FK не добавляются путём дублирования project/participant/type в сложные дочерние цепочки без отдельного решения. Для них обязательны серверные domain commands со следующими инвариантами.

**Общий протокол сериализации**
1. Любая команда, меняющая один из перечисленных объектов или влияющие на его агрегат строки, сначала блокирует Project serialization anchor соответствующего Project (SELECT ... FOR UPDATE).
2. До получения anchor команда не выполняет обычных consistent reads, от которых зависит решение. После anchor проверки изменяемого состояния выполняются locking/current reads (FOR UPDATE) либо в режиме READ COMMITTED. Это исключает использование устаревшего снимка при конкурентных командах.
3. После anchor дочерние строки блокируются в фиксированном для команды порядке; несколько строк одного типа — по PK в canonical BINARY(16) порядке. Нельзя менять порядок блокировок между командами, пересекающимися по ресурсам.
4. Все проверки, записи и статусные переходы одной команды атомарны. Прямые записи в обход command service запрещены.
5. Уровень изоляции не фиксируется здесь как SERIALIZABLE: сериализация обеспечивается обязательным общим Project anchor и locking reads. READ COMMITTED допустим; при REPEATABLE READ нельзя полагаться на consistent snapshot, созданный до блокировки anchor.
6. Deadlock/lock timeout приводит к откату всей транзакции и ограниченному повтору команды с повторным получением anchor и повторной проверкой всех условий. Нельзя повторять только последнюю SQL-операцию.

**ContributionSource — recognition command**
- Contribution и каждый ContributionInput имеют одинаковые Project, ProjectParticipant и ContributionType.
- При наличии contribution_input_value_id выбранный InputValue принадлежит именно указанному ContributionInput (дополнительно гарантируется composite FK).
- Количественная/денежная строка имеет полный набор value fields; allocated_value и unit обязательны, unit/value_role/currency_code соответствуют выбранному InputValue. Для качественного основания value FK и allocation fields отсутствуют.
- Сумма allocated_value всех ContributionSource, чьи parent Contribution остаются ACTIVE, для одного InputValue не превышает исходный value. Команда блокирует Project anchor и соответствующие InputValue; смена Contribution status, создание/замена Contribution и изменение source allocations обязаны использовать тот же anchor. Сумма пересчитывается locking/current read после получения блокировок.
- Все источники одной Contribution проверяются на согласованность до фиксации; строки Contribution и ContributionSource создаются атомарно.

**WorkLogMeasurement — measurement-link command**
- WorkLog имеет contribution_input_id; он совпадает с MeasurementRecord.contribution_input_id. WorkLog Participant и MeasurementRecord/Input относятся к одному Project и одному Participant.
- WorkLog без ContributionInput не может быть связан. Проверяются профиль/правило и допустимость MeasurementRecord для данного Input.
- Команда блокирует Project anchor, затем WorkLog, затем MeasurementRecord (при нескольких — по PK); после блокировки WorkLog читает все существующие links как current/locking read.
- Полная связь (included_quantity IS NULL) допустима только при отсутствии любых других links этого WorkLog; если уже есть полная связь, частичные запрещены. Частичная связь допустима только при отсутствии полной; каждая величина положительна и выражена в WorkLog.unit.
- Для partial links сумма included_quantity по WorkLog не превышает WorkLog.quantity. Для такой связи quantity и unit должны быть заданы. Проверка суммы — в той же транзакции под блокировкой WorkLog; CHECK и generated UNIQUE сами по себе взаимное исключение full/partial не обеспечивают.
- После фиксации MeasurementRecord её набор WorkLogMeasurement закрывается; пересмотр создаёт новую MeasurementRecord и новый полный набор links, старые links остаются историческими.

**ContributionValuation — valuation command**
- Contribution и, если указан, AgreementVersion принадлежат одному Project.
- Contribution имеет источники; для каждого source ContributionInput проверяется историческая ProfileAssignment = FULL.
- Для всех source inputs определяется valuation_required из применимого AgreementContributionRule; значения должны совпадать. Конфликт блокирует создание/пересмотр оценки и завершение операции. Текущий Project profile не подменяет исторический ProfileAssignment.
- Проверяются basis, currency/unit и допустимая supersedes-цепочка: одна Contribution либо непосредственно связанная версия Contribution в пределах правил физической спецификации.
- Проверки и создание новой Valuation/перевод предыдущей в SUPERSEDED атомарны. Создание, supersede и withdrawal Contribution/его sources синхронизируются тем же Project anchor.

**LedgerCorrection — correction command**
- Source должен быть текущей эффективной LedgerEntry и ещё не иметь непосредственной LedgerCorrection; блокировка source и проверка отсутствия correction выполняются после Project anchor.
- Source, reversal и optional replacement принадлежат одному Project и одному Participant, имеют одинаковые balance_type и одну и ту же форму измерения: quantity+unit либо amount+currency. Unit/currency совпадают между legs.
- Source, reversal и replacement ID различны; обязательное сторно и optional replacement создаются вместе с LedgerCorrection в одной транзакции.
- Reversal sign/amount rule и допустимые entry_type combinations остаются отдельным открытым экономическим решением; до его утверждения нельзя считать конкретную формулу сторно установленной. Проверка утверждённой формулы должна выполняться command service.
- Повторное исправление возможно только для актуальной replacement leg как нового source; исходная запись не изменяется.

Эти правила задают требуемое поведение command service, но не подтверждены исполняемыми тестами: конкурентные сценарии и MySQL 8.4 DDL feasibility проверяются отдельно после утверждения Physical ER.

### 3.7. Локальные CHECK-кандидаты и транзакционные проверки

CHECK применяется только к значениям одной строки. Следующие выражения — смысловые кандидаты; точные SQL-выражения и MySQL 8.4 DDL-test обязательны до DDL.

| Таблица / группа | Локальный CHECK-кандидат |
|---|---|
| workspace_members, project_participants | left_at IS NULL OR left_at > joined_at; согласованность status/left_at остаётся отдельным решением |
| workspace_role_assignments, project_role_assignments, contribution_input_profile_assignments, voting_weight_assignments | valid_to IS NULL OR valid_to > valid_from |
| delegations | valid_to IS NULL OR valid_to > valid_from; revoked_at IS NULL OR revoked_at >= created_at; object_type/object_id либо оба NULL, либо оба NOT NULL |
| agreement_versions | valid_to IS NULL OR valid_to >= valid_from; DATE зафиксирован как календарный тип |
| method_versions | valid_to IS NULL OR valid_to >= valid_from; точный DATE/DATETIME тип определяется смыслом каждого поля |
| project_process_profile_versions | version_no > 0; profile_code IN (BASIC, EXTENDED, FULL) |
| project_decisions | supersedes_decision_id IS NULL OR supersedes_decision_id <> project_decision_id |
| project_decision_participants | ACKNOWLEDGED/DISAGREED требуют acknowledged_at; PENDING/NOT_REQUIRED не должны иметь timestamp, если так закрепит статусная семантика |
| contribution_input_profile_assignments | valid_to IS NULL OR valid_to > valid_from |
| contribution_inputs, acceptances | JSON_TYPE(parameters_json) = 'OBJECT' |
| work_logs | ended_at IS NULL OR ended_at >= started_at; quantity/unit должны быть либо оба NULL, либо оба NOT NULL (точное правило требуется зафиксировать) |
| work_log_revisions | JSON_TYPE(previous_values) = 'OBJECT' |
| work_log_corrections | correction_type=REPLACE требует replacement_work_log_id, отличающийся от source; CANCEL требует NULL; COMPLETED/NO_CHANGE_REQUIRED требуют reviewer/time; NOT_APPLICABLE требует NULL reviewer/time |
| work_log_correction_review_items | stage_code ↔ typed source/replacement FK matrix; rationale обязателен для NO_CHANGE_REQUIRED/NOT_APPLICABLE; reviewer/time при принятом decision |
| work_log_correction_reviewer_assignments | revoked_at/by/reason all NULL or all NOT NULL; revoked_at > assigned_at; generated active_correction_id = correction_id iff active; after revoke only revocation fields mutable |
| work_log_measurements | included_quantity IS NULL OR included_quantity > 0; generated unique key для не более одной NULL/full row на WorkLog; запрет partial rows вместе с full row и sum(included_quantity) <= WorkLog.quantity — транзакционные проверки |
| evidence | size_bytes IS NULL OR size_bytes >= 0; checksum — NULL либо 32-byte SHA-256 digest (BINARY(32)) |
| measurement_records, verification_records, acceptances, contributions, contribution_valuations | запрет self-supersedes; статусы ограничены каталогом; UNIQUE(predecessor) обеспечивает линейность |
| contribution_ledger_entries | ровно одна полная пара: (quantity + unit) XOR (amount + currency); CHECK запрещает обе заполненные формы и неполные пары (PD-02) |
| contribution_ledger_corrections | source_entry_id <> reversal_entry_id; replacement, если задан, отличается от source и reversal |
| governance_policies | valid_to IS NULL OR valid_to > valid_from; JSON_TYPE(decision_rules)='OBJECT'; approved_by_decision_id обязателен при публикации (transactional state rule) |
| governance_decisions | current_round_no >= 1; deadline > opened_at для открытого голосования; options/result schema validation |
| voting_weight_assignments | weight > 0 |
| governance_votes | round_no >= 1; version_no > 0; valid_to IS NULL OR valid_to > valid_from; ACTIVE требует option key/ABSTAIN, WITHDRAWN требует NULL |
| governance_random_draws | selected_candidate должен входить в candidates; JSON schema/algorithm compatibility проверяются командой |

CHECK не заменяет:
- отсутствие пересечения интервалов;
- совпадение Project/Participant/ContributionType между разными таблицами;
- сумму allocations и included_quantity;
- supersedes identity/cycle checks;
- eligibility и snapshot weight equality;
- closure locks, права доступа и статусные переходы;
- JSON-ссылки на существующие варианты или внешние объекты.

Эти проверки относятся к транзакционным командам, составным FK, UNIQUE/generated keys или валидаторам JSON schema.

## 4. Условная уникальность и интервалы

| Инвариант | Физический механизм |
|---|---|
| Одна активная WorkspaceMember на (workspace_id, user_id) | Generated active key + UNIQUE либо current-membership table |
| Один активный ProjectParticipant на (project_id, user_id) | Generated active key + UNIQUE либо current-participation table |
| Одна текущая profile assignment на ContributionInput | Generated active key + UNIQUE |
| Одна текущая версия GovernanceVote на (decision, round, participant) | Generated active key + UNIQUE |
| Не более одного активного lock на resource identity | Generated active resource key + UNIQUE; resource identity дополнена typed FK в гибридной схеме |
| Нет пересечения периодов role/weight/profile/version | SELECT ... FOR UPDATE стабильной anchor row + interval check + insert/update в одной транзакции |
| Vote versions без разрывов и пересечений | Lock GovernanceDecision; закрыть предыдущую и создать следующую с одной границей |
| WorkLogMeasurement: не более одной full-inclusion строки на WorkLog | Generated nullable full-inclusion key + UNIQUE; command transaction запрещает сочетание с partial rows |
| Линейная supersedes-цепочка | UNIQUE(predecessor FK), CHECK self-reference, транзакционная проверка identity/cycles |

Нельзя полагаться только на предварительный SELECT без блокировки anchor row. Условная уникальность должна обеспечиваться индексом/ключом, а не только прикладным кодом.

## 5. Межстрочные инварианты и транзакции

| Операция | Проверка | Атомарная область |
|---|---|---|
| Создание ContributionInput | Rule/Project/type, profile version, ACL/delegation | Input + начальная ProfileAssignment + audit; совместимость Rule проверяется по назначенной версии профиля, не по текущему профилю Project |
| WorkLog revision | Автор, редактируемость, previous_values | Revision + WorkLog update |
| WorkLogCorrection open | Сначала общие anchor locks; closure строится до неподвижной точки, включая все WorkLog/downstream для каждого включённого ContributionInput, sibling inputs, общие Contribution/Valuation/Ledger и связанные correction legs; затем lock conflict check | Correction + review items + persistent lock rows |
| WorkLogCorrection REVISED | source current, replacement lineage, stage compatibility | replacement result/correction + ReviewItem decision |
| WorkLogCorrection close | Все шесть стадий, все items decided, reviewer/time | status/reviewer/time + release locks |
| WorkLogMeasurement allocation | Совпадение Project/Participant/Input/unit; sum(included_quantity) по WorkLog <= quantity; NULL означает полное включение только в одну MeasurementRecord | WorkLog anchor lock + FK/UNIQUE + транзакционная проверка межстрочной суммы и NULL exclusivity |
| Contribution recognition | Accepted source, Rule, same Project/Participant/Type, allocations | Contribution + ContributionSource rows |
| ContributionSource allocation | Exact ContributionInputValue reference; unit matches; currency inherited through source FK; sum allocated_value across ACTIVE Contributions <= selected source value | ContributionInputValue anchor lock + source rows |
| LedgerCorrection | Current source, signs, same balance dimensions | reversal + optional replacement + correction |
| GovernanceDecision open | Policy, eligibility, weights, deadline | Decision + complete electorate snapshot |
| GovernanceVote change | Eligibility, active options, deadline, version interval | Close old vote version + insert new version |
| GovernanceDecision close | Quorum, tally, draw/revote state | result + draw + next round or close |

Для review-open и всех downstream write commands обязателен общий протокол anchor locking: Project → ContributionInput → WorkLog → Contribution → прочие ресурсы. Любая команда, создающая downstream child или WorkLog для включённого ContributionInput, сначала блокирует соответствующий ContributionInput anchor; иначе невозможно гарантировать отсутствие phantom dependency при построении closure. После получения locks closure пересчитывается и проверяется lock registry.

Для каждой команды нужно определить idempotency key/поведение повторного запроса на уровне application API. Это не заменяет DB constraints.

## 6. Append-only и запрет удаления

Кандидаты на запрет UPDATE/DELETE после фиксации:
- agreement_versions после согласования;
- published project_process_profile_versions и governance_policies;
- project_decisions;
- work_log_revisions;
- work_log_corrections и review items после принятия решения;
- measurement_records, verification_records, acceptances;
- superseded/withdrawn Contribution и ContributionValuation;
- contribution_ledger_entries, contribution_ledger_corrections;
- governance_electorate_entries, governance_votes (версии), governance_random_draws;
- audit_events.

Статусные переходы, которые логическая модель разрешает (например, перевод предыдущей версии в SUPERSEDED или закрытие valid_to), должны быть перечислены как единственные разрешённые изменения. Нельзя вводить общий запрет UPDATE, который делает невозможным закрытие интервала/смену lifecycle. Предпочтительно отдельные DB procedures/command service и триггеры, запрещающие изменение immutable payload.

## 7. Открытые решения перед утверждением Physical ER

1. UUIDv7 и canonical RFC byte order согласованы; до DDL зафиксировать codec implementation и golden test vectors.
2. DECIMAL(p,s), диапазоны, знак и округление для WorkLog quantity/included_quantity, ContributionInputValue, MeasurementRecord, allocations, valuation, Ledger и voting weight.
3. Полные каталоги статусов, результатов, типов вкладов, term_type, input_kind, entry_type, balance_type, source_role, evidence_type/storage_provider, role/permission mappings и governance decision codes.
4. PD-04: физическое отображение AgreementTerm.value. Текущий каталог содержит ставку за нормо-час и коэффициент риска; типизированный вариант rate_amount + currency_code либо risk_coefficient предложен, но требует подтверждения.
5. JSON schemas/version, root types, required keys и backwards compatibility для parameters_json, AgreementTerm.parameters, decision_rules, options/result, MethodVersion.definition и WorkLogRevision.previous_values.
6. Active membership/participant semantics, generated active keys и разрешённость пересечений role/weight/profile assignments.
7. AgreementVersion и GovernancePolicy: правила открытых/пересекающихся периодов и scheduled future publication; для AgreementVersion тип DATE уже согласован.
8. MethodVersion.valid_from/valid_to: DATE или DATETIME(6) по смыслу; MethodVersion.definition: JSON object или документированный текст/DSL.
9. WorkLogCorrection lock registry: гибрид Project serialization anchor + typed FK утверждён; whitelist typed resource columns и полный deterministic lock order ещё определить.
10. DDL-тесты MySQL 8.4 для generated columns, nullable unique keys, CHECK, self/composite FKs, cyclic FK ordering, lock registry и ReviewItem stage-level uniqueness.
11. Межпроектная целостность для association tables без project_id: выбрать единый подход supporting project_id + composite FK либо command-level transaction/trigger; включает ProjectDecisionParticipant, ContributionInputProfileAssignment, AgreementParty, ContributionInputEvidence, MeasurementEvidence, GovernanceElectorateEntry и другие cross-project pairs.
12. WorkLogMeasurement: механизм, который запрещает NULL full-inclusion вместе с любыми другими links того же WorkLog; точная пара quantity/unit и допустимость NULL quantity.
13. AgreementVersion text hashes: algorithm/storage format; максимальный размер raw/parameterized text.
14. Evidence: MIME allowlist, max size, storage URI/key normalization; SHA-256 и BINARY(32) digest согласованы.
15. Append-only retention, AuditEvent retention period, archive policy and DB principal/trigger privileges.
16. Deployment topology, backup/PITR, migration runner and operational migration policy; ранние SQLite prototypes не означают approval MySQL DDL.
17. Ledger: знаки и правила reversal по entry_type, source_reference format, exact correction leg consistency and source-role uniqueness.
18. WorkLog review: transaction isolation, deadlock/retry policy, concurrent review-open/downstream-write/review-close tests.

## 8. Контрольные расхождения и исправления, внесённые при сверке

1. Актуальный предметный MVP-каталог содержит 52 таблицы; ResourceProvision и IPProvision исключены. Supporting BalanceType не увеличивает число предметных таблиц; lock registry — техническая таблица.
2. Balance — только SQL VIEW в MVP; отдельная таблица/cache/snapshot не создаётся.
3. GovernancePolicy получил approved_by_decision_id; логическая ER, физическая спецификация и матрица синхронизированы.
4. LedgerEntry получил balance_type_id с FK на BalanceType; логическая ER, каталог, физическая спецификация и матрица синхронизированы.
5. PD-02: quantity/unit и amount/currency взаимоисключающие пары, реализуемые единым CHECK; одновременное заполнение запрещено.
6. PD-03: NOT_ELIGIBLE без активного VotingWeightAssignment остаётся в snapshot с applied_weight=0; не входит в числитель/знаменатель.
7. PD-09: ContributionValuation допускается только если все source inputs имеют FULL; valuation_required должно быть согласовано между правилами всех источников, конфликт блокирует операцию.
8. PD-10/P-12: vote_status ACTIVE/WITHDRAWN отделён от vote_value option key/ABSTAIN; withdraw требует NULL vote_value.
9. UUIDv7 / BINARY(16) / canonical RFC byte order отражён в пяти поколоночных спецификациях; codec tests остаются до DDL.
10. Identity/ACL спецификация сверена с ACL-01…ACL-11; полный список permission codes синхронизирован, фактические command/API tests ещё не выполнены.
11. GovernanceDecision → GovernancePolicy и ProjectDecision supersedes используют составные ключи там, где project_id уже присутствует в обеих таблицах.
12. Evidence checksum отображён как BINARY(32) raw SHA-256 digest.
13. WorkLog review lock architecture приведена к согласованному гибриду Project anchor + persistent typed FK; whitelist typed resources остаётся открытым.
14. PD-11: простые association tables используют supporting project_id + composite FK; сложные цепочки остаются transactional domain commands под Project anchor.
15. PD-11 не меняет логическую ER: supporting project_id — физические integrity columns, не новые бизнес-атрибуты.
16. PD-11 добавляет project_id в agreement_parties, project_decision_participants, contribution_input_profile_assignments, contribution_input_evidence, measurement_evidence, governance_electorate_entries и measurement_records как supporting integrity columns.
17. В открытых списках удалены уже согласованные вопросы: UUID version/byte order, Balance implementation, applied_weight for NOT_ELIGIBLE, quantity/amount XOR, GovernancePolicy approval provenance, Resource/IP provisioning scope и mixed-source valuation.

## 9. Следующий шаг

Провести независимую проверку всех 53 предметных таблиц и supporting reference/technical tables на:
- полноту колонок относительно ER;
- правильность PK/FK и candidate keys;
- nullable/default semantics;
- уникальность и интервалы;
- CHECK и generated columns feasibility в MySQL 8.4;
- project/participant/Agreement/Method/Profile consistency;
- immutable history и разрешённые status transitions;
- полноту dependency closure и lock registry;
- отсутствие предметных таблиц, не предусмотренных логической ER.

Только после закрытия замечаний и явного утверждения Physical ER переходить к DDL. Не генерировать миграции автоматически из непроверенной рабочей редакции.


## 7.1. Дополнительные согласованные правила

- **PD-04:** AgreementTerm mapping согласован: HOURLY_RATE → rate_amount + currency_code; RISK_COEFFICIENT → risk_coefficient; CHECK исключает смешанное заполнение. p/s и диапазоны открыты до DDL.
- **PD-05:** MethodVersion validity — DATE, полуоткрытый календарный интервал; версия неизменяема после использования.
- **PD-08:** GovernancePolicy допускает scheduled future version без overlap; одобрение выполняется по ранее действующей Policy.
- **PT-02:** отдельные DECIMAL semantic groups, без промежуточного округления; конкретные p/s/ranges открыты.
- **PT-03:** whitelist и глобальный lock order утверждены; требуется проверить полный dependency closure и DDL-feasibility.
- **PT-04:** JSON object + schema_version, backward-compatible readers, no automatic rewrite of historical JSON.
- **PT-05:** VARCHAR+CHECK для малых закрытых кодов, lookup tables для расширяемых каталогов; полный inventory открыт.
- **PT-07:** начальный лимит Evidence 25 MiB; PDF/JPEG/PNG/WebP; server-side MIME sniffing; SHA-256.
- **PT-08:** context-bound seed commitment и безопасное раскрытие после завершения.
- **PT-09:** архивирование без удаления исторических фактов; retention period открыт.
- **PT-10:** versioned forward-only migrations, history/checksum, backup, clean-install/upgrade/restore checks.

LedgerCorrection использует full reversal; entry_type/sign compatibility остаётся обязательным условием до DDL.


## 8. Reviewer assignment — same-Project referential integrity

### 8.1. Referential constraints

| Инвариант | Механизм | Статус |
|---|---|---|
| WorkLog belongs to ProjectParticipant's Project | FK (project_id, project_participant_id) | Candidate |
| Correction source/replacement WorkLogs belong to Correction Project | Composite FK (project_id, work_log_id) | Candidate |
| Reviewer assignment belongs to Correction Project | Composite FK (project_id, correction_id) | Candidate |
| Reviewer/assigner/revoker belong to same Project | Composite FK (project_id, participant_id) | Candidate |
| At most one active assignment per Correction | STORED generated active_correction_id + UNIQUE | Candidate; MySQL 8.4 DDL test pending |
| Reviewer has active REVIEWER role; assigner has active FOUNDER/PM role | Transactional command under Project anchor | Runtime enforcement pending |
| CO-02; Actor identity; review still open; NOT_APPLICABLE prohibition | Transactional command under Project anchor and Correction lock | Runtime enforcement pending |

The repeated project_id is a scope key used to make the relationship declarative. It is not independently editable business data: composite FK chains force it to agree with the parent Project.

### 8.2. Required transaction/concurrency scenarios (specification only)

1. Two concurrent assignments to the same Correction: both serialize on Project anchor and Correction; at most one active row commits. The unique active key is the final database guard.
2. Concurrent assignment and role removal: both serialize on the same Project anchor. If removal wins, assignment observes inactive role and fails; if assignment wins, removal subsequently closes the assignment atomically.
3. Concurrent assignment and participant termination: same serialization rule; termination closes all active assignments before ending participation.
4. Concurrent Reviewer replacement attempts: one replacement commits; the other re-reads the active assignment and either applies a later explicit replacement or fails its expected-current-assignment check. No lost revocation.
5. ReviewItem decision racing with role removal: same Project anchor; the decision either commits while role is active before removal, or sees the closed assignment/inactive role and fails.
6. Cross-Project Reviewer or assigner supplied for a Correction: composite FK rejects the row even if command validation is bypassed.
7. Correction source/replacement WorkLog from another Project: composite FK rejects it.
8. NOT_APPLICABLE Correction: command rejects assignment; this remains a state-dependent rule and cannot be expressed by the composite FK.
9. CO-02 changes between assignment and decision: every decision re-evaluates CO-02; prior assignment alone grants no enduring right.
10. Duplicate active assignment inserted outside the command: UNIQUE(active_correction_id) rejects the second row, provided MySQL 8.4 accepts the generated-column index as designed.

### 8.3. Lock-order refinement

Unified lock order is now fixed in `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md` §7.6 and mirrored in the ACL manifest: Project anchor → PT-03 typed resources in canonical order → WorkLogCorrection → ReviewerAssignment → ReviewItem → ReviewLockRegistry → ProjectParticipant → ProjectRoleAssignment. Commands may skip unused classes but may never acquire an earlier class after a later one.

Reviewer role/membership termination first discovers affected Correction IDs using current reads after the Project anchor, then locks Correction and assignment rows in PK order before Participant/Role rows. If downstream resources are also changed, their PT-03 locks precede Correction. Cross-Project transactions acquire all Project anchors in ascending binary project_id order before child locks. This closes the prior combined-order question at specification level; implementation deadlock/retry tests remain pending.

No runtime concurrency test has been executed. These are acceptance scenarios for the future MySQL integration suite.


## 10. Актуализация статусов после согласования PT-03 и Reviewer lifecycle

Этот раздел имеет приоритет над более ранними промежуточными списками открытых решений выше.

- PT-03 architecture is **USER APPROVED**: краткоживущий Project serialization anchor + persistent lock records with typed resource whitelist. Whitelist: CONTRIBUTION_INPUT, WORK_LOG, MEASUREMENT_RECORD, VERIFICATION_RECORD, ACCEPTANCE, CONTRIBUTION, CONTRIBUTION_VALUATION, LEDGER_ENTRY. Evidence is not a separate lock resource.
- PT-03 global lock order is **USER APPROVED**: Project anchor → ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry; within each type, ascending BINARY(16) PK.
- Reviewer lifecycle and PT-03 order have been reconciled at specification level. Reviewer Assignment operations use Project → Correction(s) → Participant/Role order, with PT-03 downstream locks acquired before Correction where applicable. Multi-Project commands lock Project anchors in ascending binary project_id order.
- The remaining PT-03 work is dependency-closure completeness validation against every downstream write command and later MySQL runtime concurrency/deadlock/retry tests. The architecture and global order are not open design choices.
- PT-11 remains a candidate physical design: generated active key + UNIQUE, nullable composite FK/CHECK feasibility, cross-Project negative tests and reviewer lifecycle race tests are still pending.
- No MySQL production DDL or runtime tests have been created/executed.



## 11. Новые логические сущности, ожидающие физического отображения

Текущая логическая ER содержит четыре сущности, которые ещё не представлены в этой матрице и каталоге физических таблиц:

| Logical Entity | Physical candidate | Required integrity analysis | Status |
|---|---|---|---|
| PROJECT_STATUS_TRANSITION | project_status_transitions | Same-Project FK; from_status/to_status domain; actor identity and authorization; atomic compare-and-set against Project.status; append-only transition history | OPEN |
| SELF_ATTESTATION | self_attestations | Same-Project/participant ownership; actor and target identity; allowed lifecycle; no Contribution/VerificationRecord/Acceptance/LedgerEntry side effects | OPEN |
| SHARED_RESULT_ALLOCATION | shared_result_allocations | Project and agreement/rule context; allocation lifecycle; parent result identity; aggregate allocation invariants | OPEN |
| SHARED_RESULT_ALLOCATION_LINE | shared_result_allocation_lines | Same-Project FK to allocation and ContributionInput/Value or agreed target; unit/currency compatibility; sum/partial/remaining allocation rules; duplicate line prevention | OPEN |

Эти записи не считаются физически спроектированными. До DDL необходимо получить актуальные полные атрибуты из ER, уточнить MVP inclusion и определить declarative constraints versus transactional command checks. Для PD-12 не предполагать равное распределение, автоматическое распределение или полное исчерпание исходной величины без отдельного подтверждённого правила.

`governance_decision_rounds` уже имеет поколоночную кандидатную спецификацию в `CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md` §11.1. Следующий шаг — сверить её с логической ER и дополнить этой таблицей конкретные строки матрицы FK/UNIQUE/CHECK/transaction enforcement; наличие column spec не означает, что MySQL DDL или тесты выполнены.


## 12. GOVERNANCE_DECISION_ROUNDS — integrity review

Кандидатная спецификация находится в governance physical spec §11.1. Матрица должна проверять:

| Инвариант | Кандидат enforcement | Статус |
|---|---|---|
| Раунд принадлежит одному GovernanceDecision | PK(decision_id, round_no) + FK decision_id | SPECIFIED |
| round_no в диапазоне 1–10 | CHECK | DDL TEST PENDING |
| voting_deadline > opened_at | CHECK | DDL TEST PENDING |
| closed_at NULL для OPEN; обязателен для CLOSED и >= opened_at | CHECK + controlled command | DDL/COMMAND TEST PENDING |
| Не более одного OPEN раунда на Decision | STORED generated active key + UNIQUE либо проверенный эквивалент | DDL TEST PENDING |
| OPEN Decision имеет ровно один OPEN round с round_no=current_round_no | Transactional command under Decision anchor | RUNTIME TEST PENDING |
| CLOSED Decision не имеет OPEN rounds | Transactional close command under Decision anchor | RUNTIME TEST PENDING |
| Переход OPEN→CLOSED однократный; даты неизменяемы | Command/trigger/privileges | DDL/COMMAND TEST PENDING |

Важно: MySQL не поддерживает partial UNIQUE в форме `UNIQUE ... WHERE round_status='OPEN'`. До DDL заменить её на проверенную MySQL 8.4 конструкцию — например, nullable STORED generated key с UNIQUE — и подтвердить исполняемым smoke test. Не переносить SQLite partial-index syntax.


## 13. PD-12 scalar allocation integrity — candidate requirements

The MVP scope is one scalar allocation pool per WorkItem. The following requirements apply to the candidate Allocation/AllocationLine mapping; these candidate entities are not yet included in the approved 53-table catalog.

| Object / invariant | Candidate enforcement |
|---|---|
| Allocation ↔ WorkItem ↔ AgreementVersion | Supporting `project_id` and composite FKs/candidate keys enforce same-Project ownership. |
| AllocationLine ↔ Allocation / ContributionInput / ProjectParticipant | Supporting `project_id` and composite FKs enforce same-Project ownership; candidate ContributionInput key includes its owner Participant so the line's participant must match the Input owner. |
| One scalar pool per WorkItem | Allocation version series is scoped by `(project_id, work_item_id)`; multiple historical versions allowed, but at most one effective CONFIRMED allocation set for the WorkItem/result. MySQL active uniqueness mechanism and transactional confirmation remain to be specified/tested. |
| One unit/currency per pool | Every line's unit/currency equals the parent Allocation's `unit_or_currency`; no mixed units/currencies or value roles in one pool. |
| Allocation line sum | Sum of line `allocated_value` <= parent `total_value`; equality only where the applicable Agreement rule requires full allocation. Transactional aggregate check, not CHECK. |
| ContributionSource from AllocationLine | Same AllocationLine, ContributionInput, ProjectParticipant and Contribution Project consistency; source unit/value semantics match the allocation line. |
| Recognition caps | Active recognized amount sourced from a line <= that line's `allocated_value`; active recognition sourced from a ContributionInputValue <= that InputValue's value. Both are independent transactional aggregate checks. |

Distinct independently allocated components must be separate WorkItems; no component table or parent grouping is introduced by this MVP decision. Exact numeric semantic family/p/s, rule storage, partial allocation/carry-forward and PT-03 lock order remain open. Do not create DDL or claim runtime enforcement until those gates are closed.


## PD-12 transactional integrity and PT-03 mapping

For every PD-12 command, lock the Project serialization anchor first. Do not add SHARED_RESULT_ALLOCATION or SHARED_RESULT_ALLOCATION_LINE to the persistent PT-03 typed lock whitelist. Allocation rows are project-scoped and protected by the mandatory Project anchor; confirmed Allocation/AllocationLine are immutable. For AllocationLine creation/confirmation and Contribution recognition, lock the referenced CONTRIBUTION_INPUT_VALUE after the Project anchor in the existing PT-03 order. Read the relevant Allocation/AllocationLine and aggregate totals using current/locking reads after acquiring the required locks.

The transaction must enforce three separate caps: (1) sum of AllocationLine.allocated_value ≤ Allocation.total_value (equality only when full_allocation_required); (2) active ContributionSource recognition linked to one AllocationLine ≤ that line's allocated_value; (3) active ContributionSource recognition for one ContributionInputValue ≤ that InputValue.value. Caps (2) and (3) are independent and checked in the same recognition command. Confirmed Allocation/lines cannot be edited; revision creates a new Allocation version. The WorkLogCorrection impact on an AllocationLine's source basis remains a separate dependency-closure question.


## PD-12 / PT-03 correction dependency — decision

WorkLogCorrection does not mutate ContributionInputValue or Allocation/AllocationLine. A WorkLog correction and amendment of a registered numeric InputValue are separate commands. InputValues referenced by confirmed AllocationLines are immutable; correction/revision is append-only, with the old InputValue retained.

Correction review discovers affected AllocationLines by following affected ContributionInputs to their referenced InputValues and AllocationLines, using current reads under the Project serialization anchor. Allocation/AllocationLine are not inserted into persistent review_lock_registry. Reviewer records an explicit correction-level allocation-impact decision: NO_ALLOCATION_IMPACT if the referenced InputValue remains valid, or IMPACTS_ALLOCATION if the correction invalidates its evidential basis. In the latter case, review cannot close until every affected effective CONFIRMED Allocation is superseded or withdrawn through a PD-12 command; any replacement uses valid InputValues and is checked against the independent line-total, line-recognition and InputValue-recognition caps. No automatic reallocation or in-place rewrite is permitted.

This decision closes the semantic dependency without expanding the PT-03 typed whitelist. Allocation impact is correction-level audit metadata, not a seventh review stage or persistent typed lock resource. Project anchor remains the first lock for all commands.


## 14. PD-12 allocation impact — AuditEvent enforcement

Allocation-impact decisions use the existing append-only `audit_events`; no new table and no seventh ReviewItem stage are introduced. One event per affected AllocationLine records `object_type='SHARED_RESULT_ALLOCATION_LINE'`, `object_id=<line_id>`, `project_id`, `actor_user_id=<assigned Reviewer>`, `context_reference='WLC:<work_log_correction_id>'`, `result='SUCCESS'`, and action_code `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`.

Correction close requires a decision for every discovered affected line. An impact_detected decision blocks close until its affected effective CONFIRMED Allocation is superseded or withdrawn. AuditEvent is append-only and authoritative for this binary decision. No new rationale field is introduced; existing correction reason and ReviewItem rationale remain as defined. The correlation reference is not a payload.


## 15. PD-12 / WorkLogCorrection transactional integrity requirements

1. Derive affected AllocationLines from the correction source WorkLog's ContributionInput and the full transitive WorkLogCorrection dependency closure, including sibling ContributionInputs reached through shared Contribution. Deduplicate ContributionInput/InputValue IDs and process AllocationLine PKs in BINARY(16) ascending order.
2. Only AllocationLines in the currently effective CONFIRMED Allocation version are decision targets. Historical superseded/withdrawn Allocation versions and DRAFT versions are excluded.
3. Every allocation mutation/confirmation command checks the existing active WorkLogCorrection review lock on the relevant ContributionInput after acquiring Project anchor and PT-03 InputValue locks. This prevents the effective affected-line set from changing during review; no new persistent typed lock is introduced.
4. Exactly one immutable AuditEvent decision exists per `(project_id, work_log_correction_id, allocation_line_id)`. Same-decision retries are idempotent; opposite decisions are rejected. Project anchor is the concurrency guard because AuditEvent's polymorphic object reference cannot provide a conventional FK/unique key for this tuple.
5. Correction close requires a decision for every affected line and requires each `impact_detected` Allocation to be superseded or withdrawn. The affected set is recomputed under current reads and must match the stable review closure; mismatch blocks close.
6. Close, terminal status, audit append and review-lock release are one transaction. Any failure rolls back all of them.

Acceptance tests: allocation-before-review included; review-before-allocation blocks allocation mutation; duplicate/same/opposite decisions; missing decision; unresolved impact; supersession racing close; no-line case; rollback after attempted close. MySQL 8.4 two-session tests are required for race/atomicity claims.


### 15.1 Discovery snapshot and narrowly scoped remediation exception

At review-open, persist the exact affected AllocationLine set using one system-authored append-only AuditEvent per discovered effective CONFIRMED line, action_code `work_log_correction.allocation_source.discovered`, object_type `SHARED_RESULT_ALLOCATION_LINE`, object_id the line ID and context_reference `WLC:<correction_id>`. Reviewer decisions are separate events. Close validates decisions against discovery events rather than re-deriving the set from current Allocation versions.

Normal allocation mutations against ContributionInputs in an active correction closure are blocked. A narrowly scoped remediation command is allowed only when it carries the same correction_id and an `impact_detected` decision exists for a discovered line. It may supersede/withdraw the affected effective Allocation and create a replacement version using valid InputValues; it takes the same Project anchor and PT-03 InputValue locks and is separately audited. Replacement lines are not added to the discovery snapshot. No other allocation write bypasses the active review lock.
