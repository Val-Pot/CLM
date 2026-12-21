# CLM — Каталог физической ER-модели MySQL

**Статус:** рабочая редакция 0.2  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB  
**Основание:** CLM_DOMAIN_MODEL.md, CLM_ER_MODEL.md, CLM_ACCESS_MODEL.md, CLM_SCENARIO_VALIDATION.md, CLM_MVP_SCOPE.md, CLM_PROCESS_DEPTH_SPEC.md.  
**Назначение:** полный инвентарный охват физической схемы и план её детализации. Документ не является DDL.

## 1. Правила чтения

- Наименование таблиц приводится в snake_case по логическим сущностям ER.
- PK/FK и бизнес-ограничения должны сохранять смысл логической ER-модели.
- Типы и nullable ниже задаются на следующем уровне детализации; этот каталог фиксирует полноту охвата.
- Сущности будущего контура (SettlementPolicy, Settlement, Conversion, ProjectValuation) в таблицы MVP не включаются.
- Balance — производное представление, не первичный журнал и не обязательная физическая таблица.
- ContributionInput без AgreementContributionRule разрешён как сырой факт.
- Любая физическая денормализация должна быть обоснована и не должна создавать второй источник истины.
- ResourceProvision и IPProvision исключены из MVP решением P-10 и не входят в каталог таблиц MVP.\n- ResourceProvision и IPProvision исключены из MVP (DEFERRED) и в каталог таблиц MVP не входят.

## 2. Полный каталог таблиц MVP

### 2.1. Идентичность, Workspace и Project

| Таблица | Логическая сущность | Основные ссылки / назначение |
|---|---|---|
| users | User | Глобальная учётная запись |
| workspaces | Workspace | Контур владения |
| workspace_members | WorkspaceMember | workspace_id, user_id; исторические периоды членства |
| workspace_roles | WorkspaceRole | Справочник ролей Workspace |
| workspace_role_assignments | WorkspaceRoleAssignment | workspace_member_id, workspace_role_id, assigned_by_user_id |
| workspace_role_permissions | WorkspaceRolePermission | Связь роли Workspace и Permission |
| projects | Project | workspace_id |
| project_participants | ProjectParticipant | project_id, user_id; независимо от WorkspaceMember |
| project_roles | ProjectRole | Справочник проектных ролей |
| project_role_assignments | ProjectRoleAssignment | project_participant_id, project_role_id; временные назначения |
| project_role_permissions | ProjectRolePermission | Связь проектной роли и Permission |
| permissions | Permission | Каталог permission_code и scope_type |
| delegations | Delegation | project_id, delegator, delegate_user, permission, optional object scope |
| audit_events | AuditEvent | События доступа и действий, actor и optional delegation |

### 2.2. Решения и версии профиля процесса

| Таблица | Логическая сущность | Основные ссылки / назначение |
|---|---|---|
| project_decisions | ProjectDecision | project_id, recorder, supersedes_decision_id |
| project_decision_participants | ProjectDecisionParticipant | project_decision_id, project_participant_id; acknowledgement, not voting |
| project_process_profile_versions | ProjectProcessProfileVersion | project_id, version_no, profile_code |
| contribution_input_profile_assignments | ContributionInputProfileAssignment | contribution_input_id, profile_version_id, assigning user; интервальная история |

### 2.3. Договорённости и правила вкладов

| Таблица | Логическая сущность | Основные ссылки / назначение |
|---|---|---|
| agreements | Agreement | project_id |
| agreement_parties | AgreementParty | agreement_id, project_participant_id |
| agreement_versions | AgreementVersion | agreement_id, version_no; неизменяемый снимок текста и сроков |
| agreement_terms | AgreementTerm | agreement_version_id; структурированные условия |
| contribution_types | ContributionType | Справочник типов вклада |
| agreement_contribution_rules | AgreementContributionRule | agreement_version_id, contribution_type_id, optional method_version_id |

### 2.4. Регистрация фактов, работа и доказательства

| Таблица | Логическая сущность | Основные ссылки / назначение |
|---|---|---|
| contribution_inputs | ContributionInput | project_id, project_participant_id, nullable rule_id, contribution_type_id, submitted_by_user_id |
| contribution_input_values | ContributionInputValue | contribution_input_id; исходные величины с unit/value_role/currency |
| work_items | WorkItem | project_id |
| work_logs | WorkLog | nullable work_item_id и contribution_input_id; project_participant_id |
| work_log_revisions | WorkLogRevision | work_log_id; неизменяемые снимки изменений до блокировки |
| work_log_corrections | WorkLogCorrection | source_work_log_id, optional replacement_work_log_id |
| work_log_correction_review_items | WorkLogCorrectionReviewItem | correction_id; typed source/replacement FK по стадиям |
| work_log_correction_reviewer_assignments | WorkLogCorrectionReviewerAssignment | correction_id, reviewer_project_participant_id, assigned_by_project_participant_id; assignment/revocation history |
| evidence | Evidence | project_id, owner_user_id; метаданные и URI/key внешнего содержимого |
| contribution_input_evidence | ContributionInputEvidence | contribution_input_id, evidence_id |
| measurement_methods | MeasurementMethod | Каталог методик |
| method_versions | MethodVersion | measurement_method_id, version_no; воспроизводимая версия методики |
| measurement_records | MeasurementRecord | contribution_input_id, method_version_id, nullable supersedes_measurement_record_id |
| work_log_measurements | WorkLogMeasurement | M:N work_log_id ↔ measurement_record_id; included_quantity |
| measurement_evidence | MeasurementEvidence | M:N measurement_record_id ↔ evidence_id |

### 2.5. Проверка, приёмка, признание и оценка

| Таблица | Логическая сущность | Основные ссылки / назначение |
|---|---|---|
| verification_records | VerificationRecord | contribution_input_id, verifier participant/user, nullable supersedes_verification_id |
| acceptances | Acceptance | contribution_input_id, decider participant/user, nullable supersedes_acceptance_id |
| contributions | Contribution | project_id, project_participant_id, contribution_type_id, nullable supersedes_contribution_id |
| contribution_sources | ContributionSource | contribution_id, contribution_input_id, nullable contribution_input_value_id; allocated_value |
| contribution_valuations | ContributionValuation | contribution_id, agreement_version_id, nullable supersedes_valuation_id |

### 2.6. Исторический Ledger

| Таблица | Логическая сущность | Основные ссылки / назначение |
|---|---|---|
| balance_types | BalanceType | Нормализованный справочник типов остатка; supporting reference table, не предметная таблица из набора 53 |
| contribution_ledger_entries | ContributionLedgerEntry | project_id, project_participant_id, nullable contribution_id, balance_type_id |
| contribution_ledger_corrections | ContributionLedgerCorrection | source_entry_id, reversal_entry_id, nullable replacement_entry_id |
| balances (VIEW or optional cache) | Balance | Derived from Ledger; not a primary business table or independent source of truth |

### 2.7. Governance и голосование

| Таблица | Логическая сущность | Основные ссылки / назначение |
|---|---|---|
| governance_policies | GovernancePolicy | project_id, version_no |
| voting_weight_assignments | VotingWeightAssignment | project_participant_id; временное назначение веса |
| governance_decisions | GovernanceDecision | project_id, policy_id; один снимок электората, deadline активного раунда и общий hard deadline |
| governance_decision_rounds | GovernanceDecisionRound | governance_decision_id, round_no; отдельные opened_at/deadline/status для каждого раунда |
| governance_electorate_entries | GovernanceElectorateEntry | governance_decision_id, project_participant_id; неизменяемый снимок допуска/веса |
| governance_votes | GovernanceVote | decision_id, round_no, participant_id, version_no; интервальная история версий голоса |
| governance_random_draws | GovernanceRandomDraw | decision_id, round_no; воспроизводимый протокол жеребьёвки |

## 3. Правила физической реализации ключевых отношений

### 3.1. Независимые отношения участия

workspace_members и project_participants — независимые отношения. Не добавлять FK project_participants.workspace_member_id: логическая модель прямо допускает участие в Project без членства в Workspace.

Для workspace_members действует уникальность одной активной строки на пару (workspace_id, user_id). Для project_participants — одной активной строки на пару (project_id, user_id). Исторические периоды сохраняются отдельными строками; реактивация старой строки не заменяет новую.

Физический механизм активной уникальности: generated active key + UNIQUE либо иной проверенный механизм MySQL. Обычный UNIQUE по status не подходит.

### 3.2. Мультитенантные FK

Для зависимых project-объектов, где project_id входит в смысловой контекст, предусмотреть составные candidate keys вида UNIQUE(project_id, entity_id) и составные FK из дочерней таблицы. Это особенно важно для:
- ProjectParticipant и User;
- Agreement и Project;
- ContributionInput, ProjectParticipant и ContributionType;
- Evidence и Project;
- WorkItem и Project;
- Contribution, ProjectParticipant и ContributionType;
- GovernanceDecision, GovernancePolicy и Project.

Точный перечень составных FK определяется по каждому relationship в ER, чтобы не дублировать контекст без причины. Там, где составной FK технически неуместен, соответствие Project проверяется в одной транзакционной domain command.

### 3.3. Периодические назначения и интервалы

Для ProjectRoleAssignment, WorkspaceRoleAssignment, ContributionInputProfileAssignment, VotingWeightAssignment, AgreementVersion validity и GovernanceVote version intervals требуется проверка:
- valid_to > valid_from, если обе границы заданы;
- интервалы полуоткрытые [valid_from, valid_to);
- отсутствие пересечения там, где логическая модель допускает только одно активное назначение;
- закрытие предыдущего интервала и создание следующего выполняются атомарно;
- серверное время используется для системных границ, если это предусмотрено логикой.

MySQL UNIQUE не запрещает произвольное пересечение интервалов. Нужна транзакционная блокировка стабильной anchor row + проверка интервалов + вставка/закрытие в одной транзакции.

### 3.4. Исторические цепочки

Для supersedes-сущностей:
- MeasurementRecord;
- VerificationRecord;
- Acceptance;
- Contribution;
- ContributionValuation;
- ProjectDecision;

физическая схема должна обеспечить связь с предыдущей версией, запрет самоссылки и соответствие той же логической сущности/Project. Если цепочка линейная, UNIQUE на predecessor ограничивает одного непосредственного successor. Проверка циклов и корректности identity выполняется серверной транзакцией или триггером.

WorkLogRevision, WorkLogCorrectionReviewItem, GovernanceVote и LedgerCorrection — отдельные исторические записи, не UPDATE-переписывание старых фактов.

### 3.5. WorkLogCorrectionReviewItem

Одна review item должна иметь ровно один stage_code и типизированную ссылку на source result для соответствующей стадии либо обозначать stage-level outcome без source result. Не применять единственный polymorphic FK как замену типизированным FK.

Шесть стадий:
1. MEASUREMENT;
2. VERIFICATION;
3. ACCEPTANCE;
4. CONTRIBUTION;
5. VALUATION;
6. LEDGER.

Для каждой стадии отдельно определить nullable source FK и nullable replacement FK; для LEDGER replacement-ссылкой является LedgerCorrection. CHECK-ограничения связывают stage_code с разрешённой комбинацией FK. Для одного correction и одного логического source result допускается один item.

Начальные состояния NO_EXISTING_RESULT и NOT_APPLICABLE различаются: первое означает применимую стадию без текущего эффективного результата; второе — стадию, не предусмотренную профилем или правилом.

### 3.6. Ledger

contribution_ledger_entries — append-only журнал. Не добавлять поле reverses_entry_id как альтернативу LedgerCorrection: сторно создаётся только через отдельную операцию ledger_corrections.

Для одного LedgerCorrection:
- один source_entry_id;
- ровно один reversal_entry_id;
- ноль или один replacement_entry_id;
- source, reversal и replacement должны относиться к согласованному Project/participant и совместимому типу остатка/unit/currency;
- повторная коррекция создаёт новую операцию относительно текущей эффективной записи.

Balance нельзя считать самостоятельным журналом. Если таблица balances используется для производительности, её значение восстанавливается из Ledger и должно иметь явно определённую стратегию пересчёта/сверки.

### 3.7. Governance

- GovernancePolicy version_no уникален в пределах Project.
- GovernanceDecision фиксирует конкретную версию policy.
- GovernanceElectorateEntry — неизменяемый снимок для всех раундов одного decision.
- GovernanceVote хранит версии одного логического голоса по интервалам; одна активная версия на (decision, round_no, participant).
- Новая версия голоса закрывает предыдущую в одной транзакции; пересечения и разрывы интервалов запрещены.
- Все раунды одного decision используют один electorate snapshot и один voting_deadline.
- GovernanceRandomDraw сохраняет кандидатов, алгоритм и версию, seed и выбранный результат для повторного вычисления.

## 4. Первичная карта физических типов

| Логический тип | MySQL-кандидат | Уточнение |
|---|---|---|
| UUID PK/FK | BINARY(16) | Единая версия UUID и byte-order обязательны до DDL |
| Короткие коды enum | VARCHAR с CHECK или справочник | Решение по каждому домену; не использовать MySQL ENUM автоматически |
| Свободный текст | TEXT / MEDIUMTEXT | Длина определяется ограничением продукта |
| Имена/заголовки | VARCHAR(n) | n устанавливается по каждому полю |
| Описание/текст договора | LONGTEXT | Проверить реальные максимумы и индексируемость |
| JSON object | JSON | Не использовать вместо нормализованных связей |
| Момент времени | DATETIME(6) UTC | Согласованная семантика времени |
| Календарная дата | DATE | Только если поле означает дату, не момент |
| Денежная сумма | DECIMAL(p,s) | Точность и масштаб задаются отдельно по валютному/денежному контексту |
| Количество/доля/вес | DECIMAL(p,s) | Раздельная точность по смыслу и единице |
| Флаг | BOOLEAN/TINYINT(1) | CHECK при необходимости; семантика NULL явная |
| Хеш | BINARY(n) или CHAR(n) ASCII | Выбор зависит от алгоритма/формата |
| URI/storage key | VARCHAR(n) или TEXT | Ограничение длины и схема URI требуют уточнения |
| MIME/код валюты | VARCHAR с CHECK | Валюта — CHAR(3), если подтверждён ISO 4217 |

Эта таблица — типовая карта, а не разрешение проставить одинаковые типы всем колонкам.

## 5. Таблицы, которым нужна особая физическая проработка

1. work_log_correction_review_items — typed FK по шести стадиям и строгие CHECK.
2. work_log_correction_reviewer_assignments — единственное active assignment на Correction, история отзыва/замены, same-Project и CO-02 guards.
2. review resource locks — отдельный механизм блокировки транзитивного dependency closure; сущность отсутствует в логической бизнес-модели и должна быть представлена технической таблицей только после согласования.
3. governance_votes — интервальная версия голоса с отсутствием пересечений и непрерывностью.
4. workspace_members / project_participants — условная уникальность активного членства.
5. project_role_assignments / workspace_role_assignments / voting_weight_assignments / contribution_input_profile_assignments — интервальные назначения.
6. contribution_sources — composite FK к точному ContributionInputValue, проверка совпадения unit/currency и сумма allocated_value не выше выбранной исходной величины; простого CHECK между строками недостаточно.
7. ledger_corrections — согласованность source/reversal/replacement и запрет изменения исходного журнала.
8. balances — производный характер и стратегия пересчёта.
9. agreement_versions / agreement_terms — сохранение неизменяемого снимка согласованного текста, параметров и дат.
10. evidence — отдельная проверка прав на метаданные и содержимое; URI/key сам по себе не является разрешением.
11. audit_events — append-only, actor/delegation provenance и индексы по Project/actor/time.

## 6. Технические таблицы, не являющиеся предметными сущностями

Техническая таблица lock registry может быть добавлена для реализации freeze на период WorkLogCorrection review. Она не должна превращаться в публичную бизнес-сущность и не меняет Domain Model.

До её добавления требуется определить:
- какие типы ресурсов входят в dependency closure;
- можно ли представить каждый ресурс typed FK;
- как гарантировать одну активную блокировку ресурса;
- как атомарно закрывать review и освобождать locks;
- как обеспечить отсутствие обхода блокировки обычными командами.

Также потребуется таблица учёта миграций, если выбранный migration runner не предоставляет её сам. Она является инфраструктурной, а не предметной таблицей.

## 7. Проверка полноты

RESOURCE_PROVISION и IP_PROVISION исключены из MVP решением P-10. Их атрибуты не входят в активный физический каталог и не должны попадать в MySQL DDL; возврат к ним требует отдельного пересмотра MVP.

Каталог охватывает все предметные группы логической модели:
- identity/workspace/project;
- project decisions and process profiles;
- agreements and rules;
- contribution input and typed source values (ResourceProvision/IPProvision deferred);
- work log and corrections;
- methods, measurements and evidence;
- verification and acceptance;
- contribution recognition and valuation;
- ledger and balances;
- governance and voting;
- ACL, delegation and audit.

Будущие SettlementPolicy, Settlement, Conversion и ProjectValuation исключены из MVP.

## 8. Следующий шаг

Каталог содержит 53 предметные строки текущего физического перечня, включая governance_decision_rounds. Для всех 53 таблиц теперь зафиксированы точные section anchors в `CLM_PHYSICAL_ENTITY_SPEC_COVERAGE_MATRIX_MYSQL.md`; это закрывает mapping gap, но не означает завершения поатрибутной сверки. `governance_decision_rounds` имеет отдельную кандидатную поколоночную спецификацию в `CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md` §11.1 и должен проходить ту же проверку колонок, типов, NULLability и ограничений, что и остальные таблицы. Supporting balance_types учитывается отдельно. Первый inventory mapping всех 53 предметных таблиц к пяти основным column-spec documents зафиксирован в `docs/CLM_PHYSICAL_ENTITY_SPEC_COVERAGE_MATRIX_MYSQL.md`. Это mapping, а не завершённая поатрибутная сверка. Следующий этап — пройти каждую строку с точными section anchors, проверить колонки/FK/UNIQUE/CHECK/indexes по ER и Integrity Matrix, закрыть межпроектные FK/command guarantees, AgreementTerm.value, MethodVersion temporal semantics, DECIMAL precision, code catalogs, JSON schemas и полноту dependency closure относительно утверждённого WorkLog review lock whitelist.

Supporting reference table balance_types и техническая Review Lock Registry не увеличивают число предметных таблиц. Balance в MVP реализуется SQL VIEW. DDL не создавать, пока Physical ER и матрица ограничений не пройдут полную сверку и не будут явно утверждены.


## 2.8. Новые логические сущности — физическое отображение открыто

После предыдущей редакции логическая ER дополнена следующими сущностями. Они присутствуют в логической модели, отсутствуют в основном каталоге предметных таблиц и имеют отдельную кандидатную поколоночную спецификацию. Кандидатная спецификация не означает утверждение Physical ER или автоматическое включение в MVP. Их нельзя считать реализованными физически или автоматически включёнными в утверждённый MVP table count:

| Логическая сущность | Предлагаемое физическое имя | Физический статус |
|---|---|---|
| ProjectStatusTransition | project_status_transitions | CANDIDATE COLUMN SPEC AVAILABLE; PHYSICAL APPROVAL OPEN |
| SelfAttestation | self_attestations | CANDIDATE COLUMN SPEC AVAILABLE; LIFECYCLE/ACL OPEN |
| SharedResultAllocation | shared_result_allocations | CANDIDATE COLUMN SPEC AVAILABLE; PD-12 DETAILS OPEN |
| SharedResultAllocationLine | shared_result_allocation_lines | CANDIDATE COLUMN SPEC AVAILABLE; PT-03 CLOSURE OPEN |

До утверждения Physical ER требуется определить атрибуты, PK/FK, project-scoped candidate keys, статусы, уникальность, индексы, транзакционные инварианты и соответствие MVP scope. Для Allocation дополнительно определить ограничения сумм/единиц и связь с ContributionSource. Для SelfAttestation подтвердить, что запись не создаёт Contribution/LedgerEntry и не заменяет Verification/Acceptance.


## 2.9. Candidate column specifications for newly mapped logical entities

Candidate physical mapping for ProjectStatusTransition, SelfAttestation, SharedResultAllocation and SharedResultAllocationLine is documented separately in `docs/CLM_PHYSICAL_TABLES_LIFECYCLE_SELFATTEST_ALLOCATION_MYSQL.md`. These four entities are not yet approved as part of the MVP physical table count. Their inclusion, unresolved semantics and physical constraints must be decided before DDL and before building the SQLite audit fixture.
