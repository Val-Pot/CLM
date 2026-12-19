# CLM — Поколоночная физическая спецификация: WorkLog и downstream review

**Статус:** рабочая редакция 0.2  
**СУБД:** MySQL 8.4 LTS / InnoDB  
**Основание:** CLM_ER_MODEL.md §§6.1–6.2.4 и ER-17–21; CLM_PROCESS_DEPTH_SPEC.md §6.1.  
**Граница:** WorkItem, WorkLog, Revision, Correction, ReviewItem, ReviewerAssignment и техническая блокировка dependency closure. DDL не создаётся.

## 1. Общие правила

- UUID PK/FK — UUIDv7 в BINARY(16), canonical RFC byte order, без time-part swapping (PT-01); до DDL зафиксировать codec и golden vectors. DATETIME(6) UTC, числовые величины — DECIMAL(p,s).
- WorkLog, WorkLogRevision, WorkLogCorrection и ReviewItem сохраняют историю; физическое удаление запрещено.
- WorkLog до downstream-блокировки изменяется только автором, атомарно с записью WorkLogRevision.
- После блокировки исходный WorkLog нельзя UPDATE/CANCEL напрямую; только WorkLogCorrection с обязательной причиной.
- WorkLogCorrection с contribution_input_id открывает обязательный review. Без ContributionInput review имеет NOT_APPLICABLE и не создаёт items.
- Время ручного рассмотрения не удерживает открытую SQL-транзакцию. Freeze хранится в постоянных lock rows.

## 2. WORK_ITEMS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| work_item_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| title | VARCHAR(200) | NO | Длина предварительная |
| description | TEXT | YES | |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| created_at | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |

Candidate key UNIQUE(project_id, work_item_id) для проверки принадлежности WorkLog тому же Project.

## 3. WORK_LOGS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| work_log_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects; дублирует scope ProjectParticipant для composite FK |
| work_item_id | BINARY(16) | YES | Composite FK (project_id, work_item_id) → work_items(project_id, work_item_id); nullable |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id) |
| contribution_input_id | BINARY(16) | YES | FK (project_participant_id, contribution_input_id) → contribution_inputs(project_participant_id, contribution_input_id); nullable для standalone WorkLog |
| created_by_user_id | BINARY(16) | NO | FK → users; равен User project_participant |
| started_at | DATETIME(6) | NO | UTC |
| ended_at | DATETIME(6) | YES | UTC; если задан, не раньше started_at |
| quantity | DECIMAL(p,s) | YES | Точность и обязательность уточнить |
| unit | VARCHAR(64) ASCII | YES | Обязательна при quantity |
| description | TEXT | YES | |
| created_at | DATETIME(6) | NO | UTC |
| status | VARCHAR(32) ASCII | NO | ACTIVE, CANCELLED, SUPERSEDED; каталог уточнить |

Обязательные ограничения:
- Если work_item_id задан, WorkItem и ProjectParticipant принадлежат одному Project.
- Если contribution_input_id задан, ContributionInput и ProjectParticipant принадлежат одному Project и одному ProjectParticipant.
- Один WorkLog связан максимум с одним ContributionInput.
- WorkLog без contribution_input_id допустим, но не может входить в WorkLogMeasurement.
- created_by_user_id совпадает с User указанного ProjectParticipant; делегированное создание WorkLog в MVP запрещено.
- WorkLog нельзя физически удалить.
- До блокировки UPDATE/CANCEL разрешён только автору и только с WorkLogRevision в одной транзакции.
- Блокировка наступает при первой связанной VerificationRecord, MeasurementRecord, Acceptance, Contribution, ContributionValuation или ContributionLedgerEntry; само создание ContributionInput блокировки не вызывает.
- При связывании WorkLog с ContributionInput, для которого downstream-результат уже существует, WorkLog сразу считается заблокированным.
- После блокировки изменения только через WorkLogCorrection.
- Candidate keys/FK: UNIQUE(project_id, work_log_id); composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id). Если work_item_id задан, same-Project WorkItem гарантируется composite FK (project_id, work_item_id) → work_items(project_id, work_item_id); WORK_ITEMS уже определяет соответствующий candidate key.

Индексы-кандидаты: (project_id, project_participant_id, started_at), (contribution_input_id), (work_item_id), (created_by_user_id, created_at), (status, created_at).

Физическая блокировка не должна зависеть от одного лишь статуса WorkLog: статус ACTIVE не означает, что запись ещё редактируема. Редактируемость вычисляется по наличию downstream-результатов и активного review.

## 3.1. WORK_LOG_MEASUREMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| work_log_measurement_id | BINARY(16) | NO | PK |
| work_log_id | BINARY(16) | NO | FK → work_logs |
| measurement_record_id | BINARY(16) | NO | FK → measurement_records |
| included_quantity | DECIMAL(p,s) | YES | Количество WorkLog, включённое в MeasurementRecord |

Ограничения:
- UNIQUE(work_log_id, measurement_record_id); одна строка хранит суммарное количество этой пары, дублирующие строки запрещены.
- WorkLog и MeasurementRecord относятся к одному Project и одному ProjectParticipant.
- WorkLog.contribution_input_id обязателен и совпадает с MeasurementRecord.contribution_input_id; Project и ProjectParticipant WorkLog должны совпадать с Project и Participant исходного Input/MeasurementRecord. Согласованность проверяется measurement-link command под Project serialization anchor, поскольку link table не дублирует supporting scope columns.
- included_quantity выражается в WorkLog.unit и описывает долю исходной WorkLog, включённую в MeasurementRecord. Это не measured_value, поэтому единица WorkLog не обязана совпадать с выходной единицей MeasurementRecord.
- Если included_quantity задан, значение положительно и выражено в WorkLog.unit.
- Сумма included_quantity по всем MeasurementRecord одного WorkLog не превышает WorkLog.quantity; межстрочная сумма проверяется транзакционной командой под Project serialization anchor и блокировкой WorkLog, с locking/current read.
- NULL означает полное включение WorkLog в одну MeasurementRecord; при такой связи любые другие WorkLogMeasurement для данного WorkLog (включая partial) запрещены. Generated UNIQUE может ограничить количество NULL-строк, но не обеспечивает запрет смешения NULL и partial; взаимное исключение проверяется командой под блокировкой WorkLog.
- После фиксации MeasurementRecord новые WorkLogMeasurement к ней не добавляются. При пересмотре MeasurementRecord создаётся новая запись и полный новый набор связей; старые связи сохраняются.
- BASIC запрещает эту связь, поскольку не допускает MeasurementRecord.

Индексы: UNIQUE(work_log_id, measurement_record_id), (measurement_record_id, work_log_id). Полный протокол блокировок и current reads — матрица §3.6.1.

## 4. WORK_LOG_REVISIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| work_log_revision_id | BINARY(16) | NO | PK |
| work_log_id | BINARY(16) | NO | FK → work_logs |
| previous_values | JSON | NO | Снимок значений изменяемых полей до изменения |
| changed_by_user_id | BINARY(16) | NO | FK → users; совпадает с автором WorkLog |
| changed_at | DATETIME(6) | NO | UTC |
| reason | TEXT | NO | Обязательная причина |
| change_type | VARCHAR(16) ASCII | NO | UPDATE или CANCEL |

Каждое изменение WorkLog до блокировки создаёт WorkLogRevision в той же транзакции, что и UPDATE/отмена. previous_values должен содержать достаточно данных для восстановления состояния до изменения. JSON должен быть объектом. Запись revision append-only.

Формат следует логической ER: previous_values содержит значения только тех полей, которые изменяются, и должен быть достаточен для восстановления состояния до операции. Полный снимок всей WorkLog не требуется.

## 5. WORK_LOG_CORRECTIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| work_log_correction_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects; scope для same-Project composite FK |
| source_work_log_id | BINARY(16) | NO | Composite FK (project_id, source_work_log_id) → work_logs(project_id, work_log_id); исходная заблокированная запись |
| replacement_work_log_id | BINARY(16) | YES | Composite FK (project_id, replacement_work_log_id) → work_logs(project_id, work_log_id); обязателен только для REPLACE |
| correction_type | VARCHAR(16) ASCII | NO | REPLACE или CANCEL |
| reason | TEXT | NO | Обязательная причина |
| corrected_by_user_id | BINARY(16) | NO | FK → users; совпадает с автором source WorkLog |
| corrected_at | DATETIME(6) | NO | UTC |
| downstream_review_status | VARCHAR(32) ASCII | NO | NOT_APPLICABLE, PENDING, IN_PROGRESS, COMPLETED, NO_CHANGE_REQUIRED |
| reviewed_by_user_id | BINARY(16) | YES | FK → users; обязателен при закрытии review |
| reviewed_at | DATETIME(6) | YES | UTC; обязателен при закрытии review |

Ограничения:
- UNIQUE(source_work_log_id) — у исходной WorkLog не более одной непосредственной коррекции.
- UNIQUE(project_id, work_log_correction_id) — candidate key для composite FK дочерних reviewer assignment rows.
- project_id обязан совпадать с Project исходной и replacement WorkLog; source/replacement composite FK гарантируют это на уровне БД.
- UNIQUE(replacement_work_log_id) — одна WorkLog не имеет нескольких родителей-коррекций.
- REPLACE требует replacement_work_log_id; CANCEL требует NULL.
- Для REPLACE новая WorkLog имеет те же Project, ProjectParticipant и contribution_input_id, включая NULL; её created_by_user_id совпадает с автором исходной записи.
- Для CANCEL source WorkLog получает CANCELLED; для REPLACE — SUPERSEDED.
- CANCELLED и SUPERSEDED терминальны.
- Source WorkLog должна быть ACTIVE и уже заблокированной downstream-процессом.
- corrected_by_user_id совпадает с created_by_user_id исходной WorkLog.
- Если contribution_input_id не NULL, correction и review/items создаются атомарно. Если NULL, status = NOT_APPLICABLE, items отсутствуют, reviewer/time остаются NULL.
- Закрытие COMPLETED/NO_CHANGE_REQUIRED требует reviewed_by_user_id и reviewed_at.
- Сам факт correction не изменяет автоматически downstream records и WorkLogMeasurement.

Проверки REPLACE/CANCEL и совпадения Project/Participant/ContributionInput выполняются в одной транзакционной domain command; часть принадлежности можно продублировать составными FK.

## 6. WORK_LOG_CORRECTION_REVIEW_ITEMS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| work_log_correction_review_item_id | BINARY(16) | NO | PK |
| work_log_correction_id | BINARY(16) | NO | FK → work_log_corrections |
| stage_code | VARCHAR(24) ASCII | NO | MEASUREMENT, VERIFICATION, ACCEPTANCE, CONTRIBUTION, VALUATION, LEDGER |
| source_measurement_record_id | BINARY(16) | YES | FK → measurement_records |
| replacement_measurement_record_id | BINARY(16) | YES | FK → measurement_records |
| source_verification_record_id | BINARY(16) | YES | FK → verification_records |
| replacement_verification_record_id | BINARY(16) | YES | FK → verification_records |
| source_acceptance_id | BINARY(16) | YES | FK → acceptances |
| replacement_acceptance_id | BINARY(16) | YES | FK → acceptances |
| source_contribution_id | BINARY(16) | YES | FK → contributions |
| replacement_contribution_id | BINARY(16) | YES | FK → contributions |
| source_contribution_valuation_id | BINARY(16) | YES | FK → contribution_valuations |
| replacement_contribution_valuation_id | BINARY(16) | YES | FK → contribution_valuations |
| source_ledger_entry_id | BINARY(16) | YES | FK → contribution_ledger_entries |
| ledger_correction_id | BINARY(16) | YES | FK → contribution_ledger_corrections; replacement для LEDGER |
| decision | VARCHAR(24) ASCII | YES | NULL до решения; REVISED, NO_CHANGE_REQUIRED, NOT_APPLICABLE, NO_EXISTING_RESULT |
| rationale | TEXT | YES | Обязательно для NO_CHANGE_REQUIRED и NOT_APPLICABLE |
| reviewed_by_user_id | BINARY(16) | YES | FK → users; обязательно при decision != NULL |
| reviewed_at | DATETIME(6) | YES | UTC; обязательно при decision != NULL |

### 6.1. CHECK constraints

Нужен набор CHECK, который гарантирует:
1. stage_code соответствует ровно одной source-FK колонке;
2. для других стадий source-FK равны NULL;
3. replacement FK разрешён только для соответствующей стадии;
4. REVISED требует source + replacement;
5. NO_CHANGE_REQUIRED требует source, не допускает replacement и требует rationale;
6. NOT_APPLICABLE / NO_EXISTING_RESULT не имеют source/replacement;
7. stage-level item с decision NULL не имеет source/replacement;
8. reviewed_by_user_id и reviewed_at заданы тогда и только тогда, когда decision уже зафиксировано, если это соответствует окончательной команде workflow.

Для LEDGER replacement FK — ledger_correction_id; source_ledger_entry_id обязателен для REVISED/NO_CHANGE_REQUIRED. LedgerCorrection.source_entry_id должен совпадать с source_ledger_entry_id.

MySQL CHECK не может проверять значения из других таблиц. Соответствие supersedes FK, Project и исходной/замещающей сущности проверяется транзакционной командой/триггером.

### 6.2. Уникальность items

Логический source identity — (stage_code, PK исходной записи). Один source identity может иметь только один item в рамках correction. Один correction имеет не более одного stage-level item для каждой стадии.

MySQL не позволяет выразить единый UNIQUE по шести nullable source FK без дополнительной конструкции. Кандидаты:
- шесть отдельных UNIQUE индексов с correction_id и соответствующим source FK (NULL допускается);
- generated identity columns / generated hash, если выражение и коллизии приемлемы;
- отдельная нормализованная identity/lock таблица.

Предпочтительный вариант для MySQL 8.4:
- по одному UNIQUE(work_log_correction_id, source_<stage>_id) для каждой из шести source FK колонок; NULL в остальных пяти колонках допускает разные стадии;
- generated column `stage_level_stage_code = CASE WHEN все шесть source FK равны NULL THEN stage_code ELSE NULL END`;
- UNIQUE(work_log_correction_id, stage_level_stage_code), чтобы в одной correction была максимум одна stage-level item на каждую стадию; для обычных source items generated value NULL и не мешает индексу.

CHECK constraints должны гарантировать, что ровно одна source FK задана и соответствует stage_code, либо все source FK равны NULL для stage-level item. Replacement FK допускается только для своей стадии; REVISED требует ровно один replacement. Поведение generated nullable column и UNIQUE следует подтвердить DDL-тестом на целевой версии MySQL 8.4 до утверждения схемы.


## 6.3. WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| work_log_correction_reviewer_assignment_id | BINARY(16) | NO | PK; UUIDv7 |
| project_id | BINARY(16) | NO | FK → projects; scope всех composite FK |
| work_log_correction_id | BINARY(16) | NO | Composite FK (project_id, work_log_correction_id) → work_log_corrections(project_id, work_log_correction_id) |
| reviewer_project_participant_id | BINARY(16) | NO | Composite FK (project_id, reviewer_project_participant_id) → project_participants(project_id, project_participant_id); назначенный Reviewer |
| assigned_by_project_participant_id | BINARY(16) | NO | Composite FK (project_id, assigned_by_project_participant_id) → project_participants(project_id, project_participant_id); Founder/PM, выполнивший назначение |
| assigned_at | DATETIME(6) | NO | UTC; время назначения |
| assignment_reason | TEXT | NO | Обязательное основание назначения |
| revoked_at | DATETIME(6) | YES | UTC; NULL означает активное назначение |
| revoked_by_project_participant_id | BINARY(16) | YES | Composite FK (project_id, revoked_by_project_participant_id) → project_participants(project_id, project_participant_id); обязателен при отзыве |
| revocation_reason | TEXT | YES | Обязателен при отзыве/замене |
| active_correction_id | BINARY(16) | GENERATED | STORED generated column: correction_id при revoked_at IS NULL, иначе NULL; UNIQUE |

### 6.3.1. Уникальность и ограничения

- UNIQUE(active_correction_id) обеспечивает не более одного активного назначения на одну Correction; несколько исторических NULL допустимы в MySQL UNIQUE index.
- CHECK: revoked_at, revoked_by_project_participant_id и revocation_reason либо все NULL, либо все NOT NULL.
- CHECK: revoked_at > assigned_at, если revoked_at задан.
- Same-Project для Correction, reviewer, assigner и revoker гарантируется составными FK через project_id; этот инвариант больше не оставляется только command-level проверкой.
- project_id в assignment должен совпадать с project_id Correction и обоих ProjectParticipant; несовпадение отвергается FK.
- Reviewer должен иметь active ProjectParticipant и active ProjectRole REVIEWER на момент назначения и при каждом review command.
- Назначающий должен быть active ProjectParticipant с ролью FOUNDER или PROJECT_MANAGER и иметь contribution.review.work; отдельный action guard ASSIGN_REVIEWER ограничивает это permission только командами назначения/отзыва/замены.
- CO-02 исключает автора Correction и владельца source WorkLog. Проверка выполняется при назначении и повторно при каждом ReviewItem decision.
- При отзыве ProjectRole REVIEWER или завершении ProjectParticipant соответствующие активные назначения закрываются в той же транзакции.
- Замена Reviewer закрывает прежнее назначение и создаёт новое в одной транзакции с блокировкой WorkLogCorrection.
- Correction со статусом NOT_APPLICABLE не допускает assignment.
- При закрытии Correction.reviewed_by_user_id должен совпадать с User назначенного Reviewer; assignment active на момент закрытия.
- Все lifecycle transitions создают AuditEvent; история не удаляется.

### 6.3.2. Индексы-кандидаты

- UNIQUE(project_id, work_log_correction_reviewer_assignment_id) при необходимости дочерних FK; UNIQUE(active_correction_id);
- (reviewer_project_participant_id, revoked_at, assigned_at);
- (assigned_by_project_participant_id, assigned_at);
- (work_log_correction_id, assigned_at).

### 6.3.3. Транзакционный алгоритм назначения/замены

1. START TRANSACTION; lock Project serialization anchor (SELECT projects ... FOR UPDATE). If the command touches downstream closure resources, lock every required typed resource anchor first in the PT-03 order. Then lock WorkLogCorrection FOR UPDATE, followed as needed by ReviewerAssignment/ReviewItem/ReviewLockRegistry rows, ProjectParticipant and ProjectRoleAssignment. Commands skip resource classes they do not touch but never acquire an earlier class after a later one.
2. Проверить, что downstream_review_status не NOT_APPLICABLE и review ещё открыт.
3. Проверить Actor: active ProjectParticipant, активная роль FOUNDER/PROJECT_MANAGER, contribution.review.work и ASSIGN_REVIEWER guard.
4. Проверить target: active ProjectParticipant того же Project, active ProjectRole REVIEWER, отсутствие CO-02.
5. Для замены закрыть текущее назначение (revoked_at/by/reason); затем создать новое назначение.
6. Создать AuditEvent с Actor, Correction, старым/новым Reviewer, action, reason и correlation id.
7. COMMIT. Уникальный active_correction_id — окончательный конкурентный guard; конфликт уникальности означает отказ/повтор чтения, не разрешение второго активного назначения.

Каждый ReviewItem decision и закрытие review повторно проверяют активное назначение, membership, role и CO-02. Actor должен совпадать с reviewer_project_participant_id активного assignment; reviewed_by_user_id — с User этого ProjectParticipant. Не полагаться только на проверку при создании assignment.

### 6.3.4. Role/membership termination и история

- Команда потери ProjectRole REVIEWER или завершения ProjectParticipant начинает с Project serialization anchor.
- После anchor выполняется current read списка затрагиваемых Correction IDs (не блокирующее чтение только для построения lock set); затем блокируются соответствующие WorkLogCorrection rows в порядке work_log_correction_id (BINARY(16) ascending), связанные ReviewerAssignment rows, ProjectParticipant, затем ProjectRoleAssignment/membership rows.
- Если одна транзакция одновременно меняет downstream closure resources и Reviewer lifecycle, она сначала блокирует все необходимые PT-03 typed resource rows в глобальном порядке, затем Correction/ReviewerAssignment/ReviewItem/ReviewLockRegistry, затем Participant и RoleAssignment. Запрещено сначала блокировать Correction/Participant/Role и позднее брать PT-03 resource lock.
- В той же транзакции закрывает все активные assignment rows (revoked_at/by/reason) и выполняет изменение роли/участия. При конфликте транзакция откатывается целиком.
- Назначение/отзыв/замена не переписывают reviewer, assigning actor, assigned_at или assignment_reason. После закрытия разрешено заполнить только revoked_at, revoked_by_project_participant_id и revocation_reason.
- Ранее принятые ReviewItem decisions остаются immutable и сохраняются; новый Reviewer продолжает только undecided items. Если replacement не назначен, review остаётся открытым.
- Все команды соблюдают lock order из manifest: PROJECT → WORK_LOG_CORRECTION → PROJECT_PARTICIPANT_ROLE.

## 7. REVIEW LOCK REGISTRY — техническая таблица

Логическая модель требует сериализовать пересекающиеся review и фиксировать полный dependency closure, но не определяет техническую сущность блокировки. Поэтому lock registry — техническая таблица, не бизнес-сущность и не самостоятельный предметный объект.

### 7.1. Кандидатная структура

| Колонка | Тип-кандидат | NULL | Назначение |
|---|---|---:|---|
| review_lock_id | BINARY(16) | NO | PK |
| work_log_correction_id | BINARY(16) | NO | FK → work_log_corrections; lifecycle review хранится в WorkLogCorrection |
| resource_type | VARCHAR(48) ASCII | NO | Тип из утверждённого whitelist |
| resource_id | BINARY(16) | NO | Канонический UUID ресурса; равен typed FK |
| contribution_input_id | BINARY(16) | YES | Typed FK → contribution_inputs |
| work_log_id | BINARY(16) | YES | Typed FK → work_logs |
| measurement_record_id | BINARY(16) | YES | Typed FK → measurement_records |
| verification_record_id | BINARY(16) | YES | Typed FK → verification_records |
| acceptance_id | BINARY(16) | YES | Typed FK → acceptances |
| contribution_id | BINARY(16) | YES | Typed FK → contributions |
| contribution_valuation_id | BINARY(16) | YES | Typed FK → contribution_valuations |
| ledger_entry_id | BINARY(16) | YES | Typed FK → contribution_ledger_entries |
| acquired_at | DATETIME(6) | NO | UTC |
| released_at | DATETIME(6) | YES | NULL означает активную блокировку |

Кандидатная активная уникальность:
- generated active_resource_type = CASE WHEN released_at IS NULL THEN resource_type ELSE NULL END;
- generated active_resource_id = CASE WHEN released_at IS NULL THEN resource_id ELSE NULL END;
- UNIQUE(active_resource_type, active_resource_id).

Это позволяет хранить историю снятых блокировок и гарантировать не более одной активной блокировки на ресурс. Технически проверить поддержку generated columns и индексируемых выражений в выбранном MySQL 8.4 patch до DDL.

Ограничение: resource_type/resource_id — полиморфная ссылка без обычного FK и не является окончательной реализацией. По PT-03 утверждён гибрид: общий краткоживущий Project serialization anchor плюс persistent resource locks с typed FK. Whitelist и typed FK columns согласованы пользователем (PT-03): CONTRIBUTION_INPUT, WORK_LOG, MEASUREMENT_RECORD, VERIFICATION_RECORD, ACCEPTANCE, CONTRIBUTION, CONTRIBUTION_VALUATION, LEDGER_ENTRY. CHECK гарантирует ровно один typed FK на lock row и соответствие resource_type; resource_id равен ID typed FK. Evidence не является отдельным lock resource. Общие active resource keys должны исключать две активные блокировки одного объекта.

### 7.2. Открытие review — транзакционный алгоритм

1. START TRANSACTION.
2. Заблокировать строку Project, которому принадлежит source WorkLog, через SELECT ... FOR UPDATE. Это общий короткоживущий serialization anchor для всех команд, способных изменить dependency graph данного Project.
3. После получения Project anchor построить полный транзитивный dependency closure: исходный ContributionInput и все его WorkLog; все downstream records этого Input; все затронутые Contribution и все их ContributionSource; все sibling ContributionInput из этих источников; для каждого включённого ContributionInput — все его WorkLog и downstream records; для каждого включённого Contribution — все ContributionValuation и LedgerEntry. Повторять обход ContributionSource → ContributionInput и ContributionInput → WorkLog/downstream до неподвижной точки. Включить соответствующие WorkLogMeasurement links и LedgerCorrection/legs, если они связывают текущие LedgerEntry.
4. Собрать все anchor IDs closure и заблокировать их в детерминированном порядке: ContributionInput, WorkLog, Contribution, затем остальные типы; внутри типа — по бинарному UUID. Project anchor уже удерживается.
5. Повторно прочитать closure под удерживаемым Project anchor и проверить, что набор не изменился; если изменился, пересобрать набор и получить недостающие anchor locks в том же порядке до стабильной неподвижной точки.
6. Отсортировать ресурсы closure по resource_type/resource_id.
7. Создать WorkLogCorrection и начальные ReviewItems; WorkLogCorrection содержит lifecycle review.
8. Вставить lock rows для каждого ресурса с FK на созданную WorkLogCorrection. UNIQUE активного resource key сериализует конкурирующие открытия; конфликт приводит к rollback.
9. COMMIT.

Создание correction, проверка пересечения, lock closure и initial items — одна атомарная транзакция. Нельзя сначала создать correction, а review/locks добавлять позже.

### 7.3. Все downstream-команды

Единый протокол сериализации обязателен для review-open и для любой команды, способной изменить dependency graph или содержимое ресурса closure:
1. В начале транзакции команда блокирует Project anchor через SELECT ... FOR UPDATE. Для всех таких команд это обязательный первый anchor lock; Project-scoped write без него запрещён.
2. Команда блокирует остальные необходимые anchor rows в порядке ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry; внутри типа — PK BINARY(16) по возрастанию.
3. После получения locks команда проверяет active lock rows для всех ресурсов, которые собирается изменить или создать.
4. Обычная команда отказывает при наличии lock чужого review. Команда с review context допускается только если correction совпадает с владельцем всех relevant locks и review открыт.
5. Выполнить запись и audit в той же транзакции; commit освобождает краткоживущие InnoDB row locks, но не persistent review locks.

Обязательный Project anchor сериализует краткоживущие изменения dependency graph в пределах одного Project. Это намеренно консервативный MVP-механизм: он снижает параллелизм записи внутри Project, зато позволяет надёжно построить полный closure без phantom dependencies. После измерения нагрузки можно заменить его более узким протоколом блокировок, не меняя логические правила. Все пути записи должны проходить через общий domain command service либо DB-level guard.

### 7.4. Закрытие review

1. START TRANSACTION; lock Project serialization anchor первым.
2. Прочитать typed resource IDs из lock registry для данной Correction; если закрытие сопровождается записью/пересмотром downstream resources, заблокировать их в PT-03 порядке. При чистом закрытии без изменения ресурсов typed resource locks не требуются.
3. SELECT WorkLogCorrection FOR UPDATE, затем active ReviewerAssignment, ReviewItems и lock registry rows.
4. Проверить, что каждый item получил допустимое решение и обязательное rationale.
5. Проверить полный охват всех шести стадий.
6. Проверить reviewer и reviewed_at.
7. Установить released_at для всех lock rows данной WorkLogCorrection.
8. Перевести downstream_review_status в COMPLETED или NO_CHANGE_REQUIRED.
9. COMMIT.

Снятие блокировок и закрытие review атомарны. Повторное закрытие должно быть идемпотентно либо возвращать однозначный конфликт статуса.

## 8. Индексы-кандидаты

- work_logs: (project_participant_id, started_at), (contribution_input_id), (work_item_id), (created_by_user_id, created_at), (status, created_at).
- work_log_revisions: (work_log_id, changed_at), (changed_by_user_id, changed_at).
- work_log_corrections: UNIQUE(source_work_log_id), UNIQUE(replacement_work_log_id), (downstream_review_status, corrected_at).
- review items: (work_log_correction_id, stage_code, decision), шесть source unique indexes, stage-level unique indexes.
- lock registry: UNIQUE(active_resource_type, active_resource_id), (work_log_correction_id, released_at), (resource_type, resource_id, acquired_at).

## 9. Критические открытые решения

Решение по отдельной таблице WorkLogCorrectionReview закрыто: отдельная бизнес-таблица не создаётся; lifecycle и reviewer fields хранятся в WorkLogCorrection, а ReviewItem — в work_log_correction_review_items. Чтение downstream результатов во время review разрешено; результат помечается вычисляемым review_pending и не показывается как окончательно подтверждённый.

1. Полный whitelist ресурсов dependency closure и typed FK columns для гибридного lock registry; определить точный состав блокируемых link/correction records.
2. Выбранный transaction isolation level и DDL-тесты поведения SELECT ... FOR UPDATE/generated unique keys в MySQL 8.4.
3. Точность quantity/included_quantity и допустимость NULL quantity.
4. Состав CHECK для ReviewItem, ограничения уникальности и проверка поведения nullable generated columns в MySQL 8.4.

## 10. Проверка логических инвариантов

- WorkLog без ContributionInput допускается и не создаёт downstream review при correction.
- WorkLog с ContributionInput после downstream-блокировки исправляется только через Correction.
- Correction не переписывает Measurement, Verification, Acceptance, Contribution, Valuation или Ledger.
- Для связанного ContributionInput review покрывает все шесть стадий.
- Каждая текущая эффективная downstream-запись имеет свой item; при отсутствии текущей записи создаётся stage-level item.
- NOT_APPLICABLE и NO_EXISTING_RESULT не смешиваются.
- Открытый review блокирует полный транзитивный dependency closure, включая sibling ContributionInput.
- Пересекающиеся review не могут быть открыты одновременно.
- REVISED и создание replacement/correction атомарны.
- Закрытие review и освобождение lock rows атомарны.
- Все старые факты и связи сохраняются.


## 7.5. Согласованные PT-03 whitelist и lock order

Пользователь утвердил persistent lock whitelist: `CONTRIBUTION_INPUT`, `WORK_LOG`, `MEASUREMENT_RECORD`, `VERIFICATION_RECORD`, `ACCEPTANCE`, `CONTRIBUTION`, `CONTRIBUTION_VALUATION`, `LEDGER_ENTRY`. Evidence не блокируется как самостоятельный lock resource; его неизменяемость и доступ регулируются ACL и Evidence-командами.

Для lock row используется ровно один typed FK из whitelist; `resource_type` соответствует заполненной typed FK, а `resource_id` равен её ID. CHECK гарантирует exactly-one semantics; typed FK ссылается на соответствующую предметную таблицу.

Глобальный порядок: Project serialization anchor → ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry. Внутри типа — PK BINARY(16) по возрастанию. Этот порядок применяется review-open и всеми downstream write commands. Полнота dependency closure, включая link/correction records, остаётся обязательной проверкой до DDL.


### 6.3.5. Composite-key scope design (обязательная физическая связность)

Чтобы MySQL гарантировал принадлежность Reviewer assignment к тому же Project, используются следующие candidate keys и FK:

1. `work_logs`: UNIQUE(project_id, work_log_id); FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id).
2. `work_log_corrections`: UNIQUE(project_id, work_log_correction_id); source и replacement WorkLog ссылаются через (project_id, work_log_id). Это одновременно гарантирует, что Correction и обе WorkLog находятся в одном Project.
3. `work_log_correction_reviewer_assignments`: FK (project_id, work_log_correction_id) → work_log_corrections(project_id, work_log_correction_id); FK (project_id, reviewer_project_participant_id), (project_id, assigned_by_project_participant_id) и nullable (project_id, revoked_by_project_participant_id) → project_participants(project_id, project_participant_id).

`project_id` — намеренно повторяемый scope key, а не независимый источник истины. Он функционально определяется родительской связью и защищён composite FK. Удаление/изменение project_id после создания запрещается; строки исторических сущностей не удаляются. Внешний FK на projects добавляется для явной целостности scope. Все FK используют RESTRICT/NO ACTION, не CASCADE.

Поскольку MySQL пропускает проверку составного FK, если хотя бы одна дочерняя колонка NULL, nullable revoked_by_participant допустим только вместе с NULL revocation metadata; CHECK на полный набор revoked fields остаётся обязательным. project_id при этом NOT NULL.

### 6.3.6. MySQL 8.4 feasibility and DDL gates

- InnoDB требует индексируемый referenced key; все referenced pairs выше должны быть объявлены как явные UNIQUE candidate keys, даже если PK уже содержит entity_id.
- Типы, длина, signedness и collation для всех пар должны совпадать; здесь все scope/id — BINARY(16).
- Порядок создания: projects → project_participants → work_logs → work_log_corrections → reviewer_assignments; обратные зависимости не вводить.
- Для nullable revoked_by composite FK корректен при NOT NULL project_id и nullable participant_id; CHECK согласует NULLability с revoked_at/reason.
- Focused clean-install DDL smoke для Project/Participant/WorkLog/WorkLogCorrection/ReviewerAssignment выполнен на MySQL 8.4.13: generated STORED active key, UNIQUE active assignment, CHECK enforcement, revocation metadata/time and cross-Project FK assertions passed. Отдельный двухсессионный race test подтвердил, что конкурентная вторая активная assignment блокируется UNIQUE key (одна транзакция commit, вторая получает 1062). Дополнительно проверен rollback: после revoke текущей assignment намеренно невалидная вставка replacement вызывает CHECK error; транзакция откатывается, старая assignment остаётся active. Это подтверждает только данный six-table subset, unique-key race и локальную атомарность rollback. Полный production DDL, ReviewItem/lock registry и транзакционные команды ещё не прошли MySQL engine tests; поэтому вся physical model и transactional design остаются candidate до полного DDL/concurrency gate. Evidence: `docs/mysql84/REVIEWER_SCHEMA_SMOKE.md`.


### 6.3.7. MySQL 8.4 documentation review

Официальная документация MySQL 8.4 подтверждает:
- InnoDB requires an index for FK columns and referenced columns; referencing a non-UNIQUE parent key is deprecated. Поэтому все referenced pairs `(project_id, entity_id)` должны быть явными UNIQUE candidate keys, а не полагаться на неуникальный индекс. См. [FOREIGN KEY Constraints](https://dev.mysql.com/doc/refman/8.4/en/create-table-foreign-keys.html).
- Composite FK uses MATCH SIMPLE semantics: if any child component is NULL, the row can pass without a matching parent. Для nullable revoked_by_participant_id это ожидаемо; CHECK должен связывать его NULLability с revoked_at/revocation_reason. См. [CREATE TABLE Statement](https://dev.mysql.com/doc/refman/8.4/en/create-table.html).
- STORED generated columns can be indexed; generated-column restrictions apply. The exact `active_correction_id` STORED generated column plus UNIQUE key was executed and verified in the focused MySQL 8.4.13 Reviewer smoke fixture; this evidence is limited to that subset. См. [Generated Columns](https://dev.mysql.com/doc/refman/8.4/en/create-table-generated-columns.html) and `docs/mysql84/REVIEWER_SCHEMA_SMOKE.md`.
- CHECK may reference columns of the same row, including generated columns, but cannot use subqueries or columns from other tables. Therefore same-Project constraints belong in composite FK, while role status/CO-02 remain command-level checks. См. [CHECK Constraints](https://dev.mysql.com/doc/refman/8.4/en/create-table-check-constraints.html).

Документация подтверждает допустимость выбранных механизмов в общем виде; она не доказывает успешность конкретного CREATE TABLE набора. DDL smoke test на MySQL 8.4 LTS остаётся обязательным gate.


## 7.6. Единый глобальный порядок блокировок PT-03 + Reviewer lifecycle

Для всех команд, работающих внутри одного Project, Project serialization anchor является первой блокировкой. После него применяется единый полный порядок ниже. Команда берёт только те классы строк, которые ей нужны, но не вправе переходить к более раннему классу после захвата более позднего.

1. `PROJECT` — serialization anchor.
2. PT-03 typed resources в следующем порядке, внутри каждого типа PK BINARY(16) ascending: `CONTRIBUTION_INPUT` → `CONTRIBUTION_INPUT_VALUE` → `WORK_LOG` → `MEASUREMENT_RECORD` → `VERIFICATION_RECORD` → `ACCEPTANCE` → `CONTRIBUTION` → `CONTRIBUTION_VALUATION` → `LEDGER_ENTRY`.
3. `WORK_LOG_CORRECTION` — correction rows, внутри типа PK ascending.
4. `WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT` — assignment history rows.
5. `WORK_LOG_CORRECTION_REVIEW_ITEM` — item rows.
6. `REVIEW_LOCK_REGISTRY` — persistent lock rows.
7. `PROJECT_PARTICIPANT`.
8. `PROJECT_ROLE_ASSIGNMENT` (и membership/role rows, если они меняются; внутри типа — PK ascending).

Правила применения:
- Review-open: Project → полный PT-03 closure → создание Correction/ReviewItems/lock rows; новые строки ещё не требуют row lock до вставки.
- Reviewer assign/reassign и ReviewItem metadata decision: Project → Correction → ReviewerAssignment → ReviewItem (если меняется) → AuditEvent.
- ReviewItem decision, создающий/изменяющий downstream typed resource: Project → все затрагиваемые typed resources в PT-03 порядке → Correction → ReviewerAssignment → ReviewItem → lock registry.
- Review close: Project → при необходимости PT-03 resources (только если они изменяются) → Correction → ReviewerAssignment → ReviewItems → ReviewLockRegistry.
- Reviewer role/membership loss: Project → список Correction IDs получить current read → Correction rows sorted → ReviewerAssignment rows → ProjectParticipant → ProjectRoleAssignment/membership. Если команда также меняет downstream typed resources, их блокировки должны предшествовать Correction.
- До получения Project anchor нельзя выполнять обычные consistent reads, влияющие на решение. После anchor использовать locking/current reads. Deadlock/timeout означает rollback всей транзакции и ограниченный retry с повторным получением anchor и повторной проверкой.
- Project anchor сериализует все согласованные Project-scoped commands; обход command service/anchor запрещён. Межпроектные команды должны брать несколько Project anchors в порядке project_id BINARY(16) ascending до любых дочерних locks.

Этот порядок заменяет прежнюю неполную формулу `PROJECT → WORK_LOG_CORRECTION → PROJECT_PARTICIPANT_ROLE`. Он не меняет PT-03 whitelist; он добавляет Reviewer lifecycle после PT-03 resource classes.


## MySQL 8.4 isolated Reviewer DDL verification

An isolated six-table fixture derived from the candidate WorkLog/Correction/ReviewerAssignment design passed on MySQL **8.4.13** in GitHub Actions workflow run **#7** (run ID **49890710235**, commit `695c00b7bc76bbbc6c8f800aab97acd7baf82442`). Verified: same-Project composite FKs, enforced CHECKs, STORED generated active-correction key, UNIQUE active assignment, revocation all-or-none/order checks, duplicate active assignment rejection, and two-session concurrency serialization by the unique key. A forced failure after revoking the old assignment also proved transaction rollback restored the old active assignment and did not leave a replacement.

This is bounded engine evidence for the isolated DDL only. It does not prove full-schema DDL compatibility, runtime ACL/Reviewer authority, active membership/role checks, CO-02, or complete review-command atomicity. Production DDL remains pending.


## 7.7. SQLite relational dependency-closure probe — evidence and boundary

A relational smoke test now executes the actual `db/sqlite/schema.sql` and derives closure edges directly from the subject tables, rather than from a hand-authored edge list. Test: `tests/sqlite_review_closure_relational_smoke.py`.

The tested fixed-point traversal covers:
- ContributionInput → WorkLog, MeasurementRecord, VerificationRecord and Acceptance;
- ContributionInput → Contribution through ContributionSource;
- Contribution → every ContributionSource sibling ContributionInput, recursively;
- Contribution → ContributionValuation and ContributionLedgerEntry;
- WorkLog ↔ MeasurementRecord through WorkLogMeasurement;
- any reached LedgerEntry → all source/reversal/replacement legs in its LedgerCorrection;
- ContributionInputValue IDs for reached inputs in the transient PT-03 anchor set (not persistent typed lock rows).

The fixture contains 26 persistent typed resources across three ContributionInputs, two Contributions, WorkLogs, downstream records, valuations and ledger legs. It verifies exact expected closure, insertion into the real typed `review_lock_registry`, and rejection of an overlapping active lock by the actual partial unique index.

GitHub Actions SQLite run **#206**, run ID **50005532426**, commit `34f13ef4b5e765d18f28fed06eb9dfadce333382` — **SUCCESS**. The preceding relational test without the explicit ContributionInputValue anchor assertion passed in run #205 (run ID `50005466401`).

**Boundary:** this is a SQLite derivative test. It validates the edge extraction query over actual table names/relationships and the typed lock registry constraints. It does not prove the Project serialization anchor, InnoDB locking/current-read behavior, deadlock retry, race freedom, or atomic production command service. The command algorithm in §7.2 still requires MySQL 8.4 integration tests before DDL/production approval.


## 7.8. SQLite business-process coverage for WorkLogCorrection review

SQLite is used here to exercise the business meaning of the review process, not to emulate the production command transaction.

The relational review fixture now also verifies:
- a linked WorkLog correction covers all six downstream stages: MEASUREMENT, VERIFICATION, ACCEPTANCE, CONTRIBUTION, VALUATION and LEDGER;
- each existing current/effective downstream result is represented by its record-level ReviewItem;
- when a linked ContributionInput has no downstream result, the process uses six stage-level `NO_EXISTING_RESULT` items;
- `NO_EXISTING_RESULT` is distinct from `NOT_APPLICABLE`;
- a WorkLog without ContributionInput has `NOT_APPLICABLE` review status and creates neither downstream ReviewItems nor downstream resource locks.

The test uses the actual SQLite derivative schema and representative fixture rows. It validates stage coverage and classification semantics only. It does not test SQL transaction rollback, atomicity, lock contention, concurrent execution, load behavior or MySQL/InnoDB-specific behavior. Those belong to a separate production-engine test phase and are not acceptance criteria for the SQLite business-logic suite.


## 7.9. SQLite review completion predicate

The actual-schema SQLite review fixture now checks the business completion gate for a linked WorkLogCorrection:

- all six required stages must be represented;
- every ReviewItem must have a recorded decision;
- a linked ContributionInput with no existing downstream results can complete after six explicit `NO_EXISTING_RESULT` decisions;
- removing any required stage blocks completion;
- leaving even one ReviewItem undecided blocks completion.

This is a command-predicate/business-logic test over SQLite fixture rows. It does not implement a production command handler, prove atomic close-and-release behavior, or test concurrency/locking. Those remain outside the SQLite acceptance boundary.


## 7.10. SQLite REVISED MeasurementRecord lineage predicate

The SQLite business-logic fixture now checks one cross-table rule for a `REVISED` Measurement stage item: the replacement must be the direct successor of the declared source (`replacement.supersedes_measurement_record_id = source.measurement_record_id`) and both records must belong to the same Project and ContributionInput.

A positive direct-successor fixture passes. A replacement row that exists and satisfies its own FKs but does not supersede the declared source is rejected by the command predicate. This demonstrates why the ReviewItem FKs and CHECKs alone are insufficient.

Scope is deliberately limited to MeasurementRecord lineage. Equivalent command predicates for VerificationRecord, Acceptance, Contribution, ContributionValuation and LedgerCorrection remain to be covered. No SQLite trigger or MySQL behavior is inferred from this probe.


## 7.11. SQLite REVISED lineage predicates for the remaining five stages

The actual-schema SQLite review fixture now covers the other five REVISED stages:

- VerificationRecord: replacement directly supersedes the declared source and belongs to the same ContributionInput.
- Acceptance: replacement directly supersedes the declared source and belongs to the same ContributionInput.
- Contribution: replacement directly supersedes the declared source and preserves Project, ProjectParticipant and ContributionType.
- ContributionValuation: replacement directly supersedes the declared source and belongs to the same Contribution.
- Ledger: the referenced LedgerCorrection must name the ReviewItem's source entry as source_entry_id and provide a replacement entry in the same Project. The ReviewItem references the correction, not the replacement entry directly.

For every stage, a valid direct successor is accepted by the predicate and an existing but unrelated replacement is rejected. The fixtures satisfy the individual foreign keys; the additional command predicates establish cross-table identity/lineage not proven by those FKs alone.

These are SQLite business-predicate checks against representative rows in the derivative schema. They do not implement the production command or prove atomicity, lock behavior, or MySQL/InnoDB concurrency. Ledger dimension compatibility and reversal arithmetic remain separate command rules and are not claimed as covered by this lineage test.


## 11. PD-12 lock integration — no whitelist expansion

The PD-12 source-binding decision does not add SHARED_RESULT_ALLOCATION or SHARED_RESULT_ALLOCATION_LINE to the persistent PT-03 typed lock whitelist. These are not persistent review-lock resource types. All PD-12 mutations and Contribution recognition commands must acquire the Project serialization anchor first. They then acquire the exact CONTRIBUTION_INPUT_VALUE lock (and any other existing typed resources) in the approved order: Project → ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry; within each type, BINARY(16) ascending.

Allocation/AllocationLine are protected by the mandatory Project anchor and command boundary. CONFIRMED Allocation and its lines are immutable; changes create a new Allocation version. DRAFT changes, confirmation, and recognition all serialize through the same Project anchor. After locking the exact InputValue, commands perform current/locking reads for AllocationLine and aggregate totals. The three caps remain independent: Allocation line sum ≤ total_value; active recognition per AllocationLine ≤ allocated_value; active recognition per ContributionInputValue ≤ source value. The latter two are checked together in the same recognition transaction.

This protocol avoids acquiring a new lock class outside PT-03. It does not settle WorkLogCorrection dependency semantics where a correction changes or supersedes the source basis referenced by an AllocationLine; that remains an explicit open closure question. No direct writes may bypass the command service.


## 12. WorkLogCorrection impact on PD-12 Allocation — decision

**Decision:** WorkLogCorrection never directly updates, replaces or recalculates a ContributionInputValue, Allocation or AllocationLine. A WorkLog correction and a correction of the registered numeric input value are separate domain operations. ContributionInputValue is treated as an immutable registered fact once referenced by a CONFIRMED AllocationLine; direct UPDATE/DELETE is prohibited.

At correction review-open, after the Project anchor and the existing PT-03 closure locks are acquired, the command discovers AllocationLines that reference ContributionInputValues belonging to the affected ContributionInputs. This is a current read under the Project anchor; Allocation/AllocationLine are not added to the persistent typed lock whitelist or review_lock_registry. The command records the discovered impact set in the correction audit context (IDs and decision basis), not as typed persistent locks.

At review completion, the responsible Reviewer must explicitly determine whether the correction changes the evidential basis or validity of any referenced ContributionInputValue. If no, record NO_ALLOCATION_IMPACT with rationale; the confirmed Allocation remains valid and unchanged. If yes, the correction review cannot complete until each affected effective CONFIRMED Allocation has been superseded or withdrawn through the PD-12 allocation command. The replacement Allocation must use valid current ContributionInputValue references and satisfy all three aggregate caps. A new numeric value is registered as a new immutable ContributionInputValue; the old value and historical Allocation version remain preserved. No automatic transfer or recalculation of allocated_value is allowed.

All discovery, impact decision, supersession/withdrawal and correction completion commands start with the same Project serialization anchor. Allocation commands additionally lock referenced InputValues in the existing PT-03 order. This closes the allocation impact gate without adding SHARED_RESULT_ALLOCATION or SHARED_RESULT_ALLOCATION_LINE to the typed whitelist. WorkLogCorrection review remains responsible for its existing six stages; allocation impact is an explicit correction-level audit decision, not a seventh PT-03 resource stage.


## 12. PD-12 allocation impact audit

Use the existing append-only `audit_events` to record allocation impact; do not add a new entity and do not add a seventh `WORK_LOG_CORRECTION_REVIEW_ITEM.stage_code`. Write one event per affected AllocationLine with `object_type='SHARED_RESULT_ALLOCATION_LINE'`, `object_id=<line_id>`, `project_id`, `actor_user_id=<reviewer>`, `context_reference='WLC:<work_log_correction_id>'`, `result='SUCCESS'`, and one of two stable action codes: `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`.

The append-only AuditEvent is authoritative for the reviewer's binary source-validity decision. Correction close must ensure every discovered line has one decision; if impact is detected, the affected effective CONFIRMED Allocation must first be superseded or withdrawn. Allocation revision is separately audited. No rationale column or new table is added; existing WorkLogCorrection.reason and ReviewItem rationale retain their existing semantics.


## 13. PD-12 correction impact — transactional command algorithm

### 13.1 Stable affected-line set

The affected set is derived from the correction's immutable source WorkLog and its `contribution_input_id`. If NULL, allocation impact is not applicable. Otherwise, use the affected ContributionInput plus every sibling ContributionInput in the already-computed transitive WorkLogCorrection dependency closure (reached through shared Contribution). Deduplicate ContributionInput IDs and their ContributionInputValue IDs. An AllocationLine is in scope only when its mandatory `(contribution_input_id, contribution_input_value_id)` binding points to one of those exact inputs/values and its parent Allocation is the currently effective CONFIRMED version for that WorkItem/result series. Historical superseded/withdrawn Allocation versions and unconfirmed DRAFT versions are not decision targets.

### 13.2 Review-open

1. Begin transaction; acquire Project serialization anchor first.
2. Compute and lock the complete existing PT-03 closure in canonical order, including all reached ContributionInput and transient ContributionInputValue anchor IDs. Reject if any resource is already in an incompatible open review.
3. Resolve affected InputValue IDs from locked ContributionInputs using current reads. Discover effective CONFIRMED AllocationLines by those exact InputValue IDs using a current read. Deduplicate by AllocationLine PK (BINARY(16) ascending).
4. Open WorkLogCorrection, create its six-stage ReviewItems and persistent review locks atomically, as in the existing command. No Allocation/AllocationLine lock row is created. The Project anchor and existing ContributionInput review lock prevent later allocation commands from mutating/confirming a line against an input in the open closure.
5. Commit. Any failure rolls back Correction, items and locks together.

All allocation commands that create/edit/confirm/revise an Allocation or AllocationLine must acquire Project anchor, then relevant ContributionInput and ContributionInputValue locks in PT-03 order, and reject if the relevant ContributionInput is in an active WorkLogCorrection review lock closure. This gate applies even to DRAFT operations. Thus the affected-line set cannot change while review is open. A concurrent allocation command is serialized by Project anchor: it either commits before review-open and is included in discovery, or runs after review-open and is rejected by the active review lock.

### 13.3 Reviewer decision

For each discovered effective AllocationLine, the assigned active Reviewer, under `contribution.review.work` and CO-02, emits exactly one append-only AuditEvent using the defined action codes. The decision command acquires Project anchor → PT-03 resources needed for the line source (ContributionInput then InputValue) → Correction → active ReviewerAssignment → relevant ReviewItems if any. It checks that the line belongs to the stable affected set and is still effective CONFIRMED. It then performs a current read for an existing AuditEvent with the same Project, `object_type`, `object_id` and `context_reference`.

If no event exists, append the selected decision. If the same decision already exists, return idempotent success without inserting a duplicate. If the opposite decision exists, reject; decisions are immutable. Project anchor serializes competing decisions because AuditEvent's polymorphic object reference cannot provide a declarative unique key for this correlation tuple. No rationale field is required for this binary source-validity decision; Correction.reason and existing ReviewItem rationale retain their own meanings.

### 13.4 Review close

1. Begin transaction; acquire Project anchor.
2. Acquire full PT-03 closure locks in canonical order, then Correction, active ReviewerAssignment, ReviewItems in PK order, and existing ReviewLockRegistry rows, following §7.6. Use current/locking reads only after Project anchor.
3. Recompute affected-line set using locked closure and current effective Allocation version. It must match the stable review closure; mismatch is an integrity error and blocks close.
4. For every affected line, require exactly one allocation-impact AuditEvent for this Correction/line pair. `no_impact` satisfies the gate. `impact_detected` satisfies it only if its Allocation is no longer effective CONFIRMED (superseded or withdrawn through PD-12 command). Missing or duplicate events, or unresolved impact, block close.
5. Independently enforce the existing six-stage ReviewItem completion predicate, active Reviewer/CO-02 and all existing close guards.
6. Set Correction terminal review status and reviewed_by/reviewed_at; release persistent review locks in the same transaction; append close AuditEvent; commit.

If no AllocationLine is in scope, no allocation-impact decisions are required. Affected-set membership and decision completeness are command-level invariants, not CHECK constraints or new typed lock resources.

### 13.5 Required MySQL 8.4 concurrency tests

- Allocation confirmation commits before review-open: new effective lines are included in discovery.
- Review-open commits first: concurrent allocation create/edit/confirm/revise against any locked ContributionInput is rejected.
- Two concurrent Reviewer decisions for one Correction/AllocationLine: one event is stored; same-value retry is idempotent; opposite decision is rejected.
- Allocation supersession races review close: Project anchor serializes them; close either sees supersession and succeeds or sees unresolved impact and fails.
- Missing decision, duplicate decision, changed affected set, or unresolved impact_detected Allocation: close rolls back and leaves Correction open and locks intact.
- Failure after terminal status but before lock release/audit append: rollback preserves open Correction and all locks.
- No affected AllocationLine: existing six-stage close works without synthetic allocation events.

SQLite may test set derivation and close predicates, but cannot establish Project-anchor serialization, InnoDB current-read behavior, rollback atomicity or race freedom. Those require two-session MySQL 8.4 tests.


### 13.6 Clarification: durable discovery set and remediation exception

The affected-line set is durably snapshotted at review-open by one system-authored append-only AuditEvent per discovered effective CONFIRMED AllocationLine, using `action_code='work_log_correction.allocation_source.discovered'`, `object_type='SHARED_RESULT_ALLOCATION_LINE'`, exact line `object_id`, Project and `context_reference='WLC:<correction_id>'`. These discovery events are not Reviewer decisions. The two Reviewer decision action codes remain separate. The discovered events are the authoritative immutable snapshot, so review-close validates decisions against this set and does not re-derive membership from whichever Allocation version happens to be effective later.

Normal allocation create/edit/confirm/revise operations against a ContributionInput in an active correction closure are rejected. The only exception is an explicit PD-12 remediation command carrying the same correction_id, after an `impact_detected` decision exists for an affected discovered line. This command may supersede or withdraw the affected effective Allocation and, if required, create a replacement version using valid InputValues; it must acquire Project anchor and the relevant PT-03 InputValue locks, verify active correction ownership and impact event, and audit the allocation revision. No other allocation mutation is permitted during the review. Replacement lines are remediation output and are not added to the original discovery snapshot. Correction close checks each discovered line's decision and verifies that every impact-detected source Allocation is no longer effective CONFIRMED.


### 13.7 Discovery-event actor identity

`AUDIT_EVENT.actor_user_id` is NOT NULL and there is no system-user exception in the current model. Therefore the system-generated discovery event records the authenticated WorkLogCorrection initiator: `actor_user_id = work_log_corrections.corrected_by_user_id`. The action is emitted by the command as part of that user's successful review-open transaction; it must not invent a synthetic system identity. Reviewer decision events use the assigned Reviewer's User ID. Remediation events use the authenticated remediation command actor.
