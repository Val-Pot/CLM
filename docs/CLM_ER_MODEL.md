# CLM — Логическая ER-модель

**Статус:** проектная редакция  
**Основа:** [CLM_PLATFORM_TZ.md](CLM_PLATFORM_TZ.md), [CLM_DOMAIN_MODEL.md](CLM_DOMAIN_MODEL.md)  
**Назначение:** определить логические первичные ключи, внешние ключи, ограничения уникальности и кардинальности. Это логическая модель, не DDL и не привязка к конкретной СУБД.

---

## 1. Принципы построения

1. Каждая сущность имеет собственный PK.
2. Связи M:N реализуются самостоятельными сущностями-связками.
3. Проектный контекст должен быть проверяемым по FK, а не только по прикладному коду.
4. Исторические факты и версии не удаляются при изменении текущего состояния.
5. Текущие статусы и вычисляемые балансы не заменяют историю событий.
6. Для денежных и количественных величин всегда указываются единица измерения и, где применимо, валюта.
7. Технические типы данных, индексы и конкретный синтаксис ограничений определяются на этапе физической модели.

## 2. Идентичность и Workspace

### 2.1. USER

| Поле | Ключ | Обязательность | Назначение |
|---|---|---|---|
| user_id | PK | Да | Идентификатор пользователя |
| status | — | Да | Состояние учётной записи |
| created_at | — | Да | Дата создания |

Контактные данные, способы аутентификации и профильные атрибуты будут уточнены отдельно. Не следует использовать email или телефон как PK.

### 2.2. WORKSPACE

| Поле | Ключ | Обязательность | Назначение |
|---|---|---|---|
| workspace_id | PK | Да | Идентификатор пространства |
| name | — | Да | Название |
| status | — | Да | Состояние |
| created_at | — | Да | Дата создания |

### 2.3. WORKSPACE_MEMBER

| Поле | Ключ | Обязательность | Назначение |
|---|---|---|---|
| workspace_member_id | PK | Да | Идентификатор членства |
| workspace_id | FK → WORKSPACE | Да | Пространство |
| user_id | FK → USER | Да | Пользователь |
| status | — | Да | Состояние членства |
| joined_at | — | Да | Начало членства |
| left_at | — | Нет | Окончание членства |

Ограничения:
- Для одной пары User + Workspace допускаются несколько исторических периодов членства, но не более одной активной записи одновременно.
- Повторное вступление оформляется новой строкой WORKSPACE_MEMBER; завершённая историческая запись не реактивируется и не перезаписывается. Физически активная уникальность обеспечивается условным уникальным ограничением либо эквивалентным механизмом (см. ER-01).

## 3. Проекты и участие

### 3.1. PROJECT

| Поле | Ключ | Обязательность |
|---|---|---|
| project_id | PK | Да |
| workspace_id | FK → WORKSPACE | Да |
| name | — | Да |
| description | — | Нет |
| status | — | Да |
| created_at | — | Да |

Каждый Project относится ровно к одному Workspace.


#### 3.1.4. PROJECT_STATUS_TRANSITION

- project_status_transition_id — PK;
- project_id — FK → PROJECT;
- from_status — nullable только для начального перехода/инициализации;
- to_status — DRAFT, FORMING, ACTIVE, PAUSED, COMPLETED, CANCELLED или ARCHIVED;
- changed_by_user_id — FK → USER;
- changed_at;
- reason — обязательное основание перехода;
- project_decision_id — nullable FK → PROJECT_DECISION;
- governance_decision_id — nullable FK → GOVERNANCE_DECISION;
- transition_request_id — идентификатор идемпотентности команды, если используется.

Ограничения и правила:
- Запись неизменяема; Project.status отражает текущее состояние, а PROJECT_STATUS_TRANSITION — историю переходов.
- Допустимы только переходы, перечисленные в Domain Model; переходы из COMPLETED, CANCELLED и ARCHIVED обратно в ACTIVE запрещены.
- Для перехода в ARCHIVED применяется существующая команда/permission `project.archive`; restore — отдельная команда `project.restore` с проверкой целостности. Restore не переписывает исторические переходы.
- Для переходов в COMPLETED/CANCELLED требуется Founder authority либо предусмотренная GovernancePolicy процедура и ссылка на основание. Точная авторизация переходов ACTIVE/PAUSED/FORMING и соответствие остальных переходов permission codes требуют отдельного ACL решения.
- ProjectDecision/GovernanceDecision, если применимы, должны относиться к тому же Project. Причина обязательна и при наличии ссылки на решение.
- Смена Project.status и вставка PROJECT_STATUS_TRANSITION выполняются атомарно с проверкой ожидаемого from_status; конкурентный устаревший переход отклоняется.
- Отдельный business status CLOSED и команда project.close не вводятся. COMPLETED и CANCELLED — предметные состояния, ARCHIVED — состояние архивирования.


### 3.1.1. PROJECT_DECISION

- project_decision_id — PK;
- project_id — FK → PROJECT;
- title;
- decision_text;
- rationale;
- recorded_by_user_id — FK → USER;
- recorded_at;
- status — RECORDED или SUPERSEDED;
- supersedes_decision_id — FK → PROJECT_DECISION, nullable.

Запись фиксирует обычное решение проекта, а не процедуру Governance voting. После фиксации содержимое не редактируется; изменение/отмена оформляется новой записью с supersedes_decision_id. Если решение меняет условия Agreement, оно не заменяет новую AgreementVersion.

### 3.1.2. PROJECT_DECISION_PARTICIPANT

- project_decision_participant_id — PK;
- project_decision_id — FK → PROJECT_DECISION;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- participation_role — например, AUTHOR, DISCUSSANT, APPROVER или INFORMED;
- acknowledgement_status — NOT_REQUIRED, PENDING, ACKNOWLEDGED или DISAGREED;
- acknowledged_at, nullable;
- comment, nullable.

Ограничения:
- UNIQUE(project_decision_id, project_participant_id);
- ProjectDecision и ProjectParticipant должны относиться к одному Project;
- acknowledgement фиксирует ознакомление/подтверждение позиции, но не является голосом и не формирует результат по весам или кворуму.

### 3.1.3. PROJECT_PROCESS_PROFILE_VERSION

- project_process_profile_version_id — PK;
- project_id — FK → PROJECT;
- version_no — номер версии в пределах Project;
- profile_code — BASIC, EXTENDED или FULL;
- specification_revision — редакция CLM_PROCESS_DEPTH_SPEC;
- valid_from — дата/время вступления версии в силу;
- created_by_user_id — FK → USER;
- created_at;
- reason — основание создания/изменения.

Ограничения:
- UNIQUE(project_id, version_no);
- версии одного Project не должны иметь неоднозначные периоды действия;
- версия неизменяема после публикации;
- изменение уровня или параметров оформляется новой версией, а не UPDATE опубликованной строки.

### 3.2. PROJECT_PARTICIPANT

| Поле | Ключ | Обязательность |
|---|---|---|
| project_participant_id | PK | Да |
| project_id | FK → PROJECT | Да |
| user_id | FK → USER | Да |
| status | — | Да |
| joined_at | — | Да |
| left_at | — | Нет |

Ограничения: один пользователь имеет не более одной активной записи участия в одном Project. Повторное вступление оформляется новой строкой PROJECT_PARTICIPANT; завершённая историческая запись не реактивируется и не перезаписывается. Одновременно допускается не более одной активной записи для пары User + Project.

### 3.3. PROJECT_ROLE и PROJECT_ROLE_ASSIGNMENT

PROJECT_ROLE:
- project_role_id — PK;
- code — уникальный код роли;
- name;
- description.

PROJECT_ROLE_ASSIGNMENT:
- role_assignment_id — PK;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- project_role_id — FK → PROJECT_ROLE;
- valid_from;
- valid_to;
- assigned_by_user_id — FK → USER, если фиксируется автор назначения.

Одна роль может назначаться многим участникам; у участника может быть несколько ролей, в том числе в разные периоды. Назначения не должны перекрываться для одной и той же роли, если бизнес-правила не допускают параллельные дубли.

## 4. Договорённости и версии

### 4.1. AGREEMENT

- agreement_id — PK;
- project_id — FK → PROJECT;
- agreement_type;
- status;
- created_at;
- created_by_user_id — FK → USER.

Agreement всегда относится к одному Project.

### 4.2. AGREEMENT_PARTY

- agreement_party_id — PK;
- agreement_id — FK → AGREEMENT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- party_role.

Ограничения MVP:
- UNIQUE(agreement_id, project_participant_id, party_role), если одна сторона не может иметь несколько одинаковых ролей в одной договорённости.
- ProjectParticipant должен принадлежать тому же Project, что и Agreement.
- В MVP AgreementParty представляет физическое лицо через ProjectParticipant; отдельная сущность LegalEntity и стороны-организации не вводятся.
- Расширение на юридических лиц отложено. При его реализации потребуется обобщить представление стороны Agreement, не меняя исторические AgreementVersion и содержание уже заключённых договорённостей.

### 4.3. AGREEMENT_VERSION

- agreement_version_id — PK;
- agreement_id — FK → AGREEMENT;
- version_no;
- status;
- valid_from — явно согласованная дата начала действия;
- valid_to — явно согласованная дата окончания действия, nullable;
- raw_agreed_text — исходный текст договорённости до подстановки согласованных значений;
- parameterized_agreed_text — полный текст договорённости с подставленными согласованными значениями;
- raw_text_hash — необязательный контрольный хеш исходного текста;
- parameterized_text_hash — необязательный контрольный хеш текста с параметрами;
- created_at;
- created_by_user_id — FK → USER;
- change_reason.

Ограничения и правила:
- UNIQUE(agreement_id, version_no).
- valid_from и valid_to хранятся как явно согласованные сторонами значения. CLM не вычисляет период действия из текста или других данных; допустима только проверка заполнения и логической корректности дат.
- Оба текстовых поля обязательны для согласованной версии. Они сохраняются непосредственно в БД, а не только как внешние файлы.
- Структурированные AGREEMENT_TERM должны соответствовать значениям, подставленным в parameterized_agreed_text.
- Версия после вступления в силу не переписывается; изменение текста, параметров или периода оформляется новой версией.

### 4.4. AGREEMENT_TERM

- agreement_term_id — PK;
- agreement_version_id — FK → AGREEMENT_VERSION;
- term_type;
- value;
- unit;
- parameters;
- description.

AGREEMENT_TERM хранит структурированные условия редакции, в том числе экономические договорные константы и их область применения. Значения и единицы должны быть пригодны для машинного расчёта; текст договора остаётся самостоятельным полным представлением согласованных условий. Конкретный формат параметров зависит от типа условия. Не следует превращать произвольный JSON в единственный способ хранения всех важных условий: ключевые связи должны быть нормализованы.

### 4.5. AGREEMENT_CONTRIBUTION_RULE — уточнение модели

Добавляется как связующая сущность между версией договорённости, типом вклада и методикой.

- agreement_contribution_rule_id — PK;
- agreement_version_id — FK → AGREEMENT_VERSION;
- contribution_type_id — FK → CONTRIBUTION_TYPE;
- method_version_id — FK → METHOD_VERSION, допускает NULL, если методика не требуется;
- measurement_required — признак необходимости измерения;
- acceptance_required — признак необходимости приёмки;
- valuation_required — признак необходимости оценки;
- shared_result_allocation_required — признак того, что общий результат данного типа вклада подлежит распределению через PD-12;
- allocation_unit_or_currency — согласованный код единственной допустимой единицы/валюты scalar allocation pool; NULL, если распределение не требуется;
- allocation_value_role — единственная допустимая семантическая роль из ContributionInputValue.value_role; NULL, если распределение не требуется;
- full_allocation_required — признак обязательного полного распределения общей величины; при FALSE допускается явно зафиксированный остаток;
- rule_parameters — дополнительные параметры правила, не дублирующие нормализованные поля.

Ограничения:
- Правило принадлежит одной версии Agreement.
- В рамках одной версии можно задать разные правила для разных типов вкладов.
- MethodVersion должна соответствовать типу вклада и правилам Agreement.
- Неоднозначность нескольких правил для одной пары «версия договорённости + тип вклада» должна быть устранена ограничением уникальности либо явным механизмом выбора правила.

Это не универсальная формула расчёта. Сущность фиксирует, какие правила применяются к конкретной договорённости.

**PD-12 MVP:** правило распределения не выносится в отдельную сущность. Для соответствующей пары AgreementVersion + ContributionType оно задаёт, требуется ли scalar allocation, единственный допустимый код единицы/валюты и требуется ли распределить всю общую величину. Если shared_result_allocation_required=FALSE, Allocation для данного правила создавать нельзя. Если TRUE, allocation_unit_or_currency обязателен и должен совпадать с Allocation.unit_or_currency; full_allocation_required определяет, должна ли сумма AllocationLine равняться total_value; при FALSE остаток вычисляется как total_value минус сумма AllocationLine, не хранится и не переносится. Эти поля являются частью неизменяемой версии правила; изменение оформляется новой AgreementVersion/AgreementContributionRule, а не UPDATE действующего правила. Точная семантическая категория величины (quantity, contractual value или monetary accrual), каталог кодов и числовая точность остаются отдельными решениями PT-02.

## 5. Типы и методики

### 5.1. CONTRIBUTION_TYPE

- contribution_type_id — PK;
- code — уникальный код;
- name;
- description;
- status.

Справочник расширяемый. Список типов не фиксируется на уровне БД как закрытый enum.

### 5.2. MEASUREMENT_METHOD

- measurement_method_id — PK;
- code;
- name;
- description;
- status.

### 5.3. METHOD_VERSION

- method_version_id — PK;
- measurement_method_id — FK → MEASUREMENT_METHOD;
- version_no;
- status;
- definition;
- valid_from;
- valid_to;
- created_at;
- created_by_user_id — FK → USER.

Ограничение: UNIQUE(measurement_method_id, version_no). После использования версия должна оставаться доступной для воспроизведения результата.

## 6. Работы, измерения и подтверждения

### 6.1. WORK_ITEM

- work_item_id — PK;
- project_id — FK → PROJECT;
- title;
- description;
- status;
- created_at;
- created_by_user_id — FK → USER.


### 6.1.1. SHARED_RESULT_ALLOCATION

- shared_result_allocation_id — PK;
- project_id — FK → PROJECT;
- work_item_id — FK → WORK_ITEM;
- agreement_version_id — FK → AGREEMENT_VERSION;
- agreement_contribution_rule_id — FK → AGREEMENT_CONTRIBUTION_RULE; правило должно принадлежать указанной AgreementVersion;
- allocation_version_no — номер версии распределения в рамках общего результата;
- total_value — общая распределяемая величина;
- unit_or_currency — единица измерения или валюта;
- status — DRAFT, CONFIRMED, SUPERSEDED или WITHDRAWN;
- created_by_user_id — FK → USER;
- created_at;
- confirmed_at — nullable;
- reason — обязательное основание;
- supersedes_allocation_id — nullable FK → SHARED_RESULT_ALLOCATION.

Правила:
- Allocation относится к одному WorkItem, Project и AgreementVersion одного Project.
- Allocation ссылается на конкретное AgreementContributionRule этой AgreementVersion; все ContributionInput в его AllocationLine должны иметь тип вклада, совпадающий с ContributionType правила. Все строки одной Allocation используют одно правило и один ContributionType.
- Если shared_result_allocation_required=FALSE, Allocation по правилу запрещена; если TRUE, Allocation.unit_or_currency совпадает с allocation_unit_or_currency правила.
- Общая величина и единица фиксируются явно; CLM не вычисляет их из WorkLog или участия ИИ.
- CONFIRMED означает, что распределение согласовано по правилам указанной AgreementVersion; оно не означает выплату.
- Новая версия создаётся отдельной записью; предыдущая получает SUPERSEDED. WITHDRAWN — отзыв без замены.
- Для одного WorkItem и одной действующей серии общей величины не допускается несколько параллельных CONFIRMED allocation sets, перекрывающих один и тот же результат.
- Уникальность версии и линейность supersedes-цепочки обеспечиваются ограничениями/транзакционной командой.
- Изменение общего результата или договорного правила требует новой версии распределения; история не переписывается.

### 6.1.2. SHARED_RESULT_ALLOCATION_LINE

- shared_result_allocation_line_id — PK;
- shared_result_allocation_id — FK → SHARED_RESULT_ALLOCATION;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- contribution_input_value_id — обязательный FK → CONTRIBUTION_INPUT_VALUE того же ContributionInput; точное числовое основание распределения;
- allocated_value — согласованная абсолютная величина;
- unit_or_currency — единица/валюта, совпадающая с общей величиной;
- rationale — основание индивидуального распределения.

Ограничения:
- ContributionInput и ProjectParticipant относятся к тому же Project, что и Allocation/WorkItem; ContributionInput принадлежит указанному ProjectParticipant.
- Для одной Allocation одна строка соответствует одному ContributionInput; уникальность пары Allocation + ContributionInput обязательна.
- Сумма allocated_value по строкам не превышает total_value. Если правило требует полного распределения, сумма должна быть равна total_value; иначе остаток явно допустим по Agreement.
- Доля для отображения вычисляется из allocated_value / total_value точной Decimal-арифметикой; отдельное значение allocation_ratio не хранится.
- Смешение единиц и валют в одном Allocation запрещено.
- Строки подтверждённого Allocation неизменяемы; исправление — новая версия Allocation.
- Персональные ContributionInput остаются отдельными. Allocation не объединяет авторство и не создаёт Contribution автоматически.


### 6.2. WORK_LOG

- work_log_id — PK;
- work_item_id — FK → WORK_ITEM, допускает NULL, если запись не привязана к задаче;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- contribution_input_id — FK → CONTRIBUTION_INPUT, nullable; один WorkLog связан не более чем с одним ContributionInput;
- created_by_user_id — FK → USER; совпадает с User указанного project_participant_id, делегированное создание WorkLog в MVP запрещено;
- started_at;
- ended_at;
- quantity;
- unit;
- description;
- created_at;
- status — ACTIVE, CANCELLED или SUPERSEDED.

ProjectParticipant определяет Project для WorkLog. Если work_item_id указан, ProjectParticipant должен относиться к тому же Project, что и WorkItem; NULL в work_item_id разрешён для записи работы без отдельной задачи. Если contribution_input_id указан, WorkLog и ContributionInput должны относиться к одному Project и одному ProjectParticipant. Один ContributionInput может быть связан с несколькими WorkLog. WorkLog без contribution_input_id допускается как самостоятельная операционная запись, но не может участвовать в WORK_LOG_MEASUREMENT. WorkLog нельзя физически удалять. До начала downstream-обработки связанного ContributionInput автор может изменять или отменять запись; до изменения в WORK_LOG_REVISION сохраняются прежние значения, автор, время и причина. Блокировка наступает при первой связанной VerificationRecord, MeasurementRecord, Acceptance, Contribution, ContributionValuation или ContributionLedgerEntry; само создание ContributionInput блокировки не вызывает. При попытке связать WorkLog с ContributionInput, для которого любая такая запись уже существует, WorkLog сразу считается заблокированным. created_by_user_id фиксирует пользователя-автора и должен соответствовать пользователю ProjectParticipant. После блокировки UPDATE/отмена напрямую запрещены: требуется WORK_LOG_CORRECTION с обязательной причиной. REPLACE создаёт новую WorkLog того же Project и ProjectParticipant и помечает исходную SUPERSEDED; CANCEL без замены помечает её CANCELLED. Одна исходная WorkLog имеет не более одной непосредственной коррекции, а цепочка строится через новые записи. Никакие downstream-результаты или WorkLogMeasurement не переписываются автоматически.

### 6.2.1. WORK_LOG_REVISION

История изменений WorkLog до блокировки:

- work_log_revision_id — PK;
- work_log_id — FK → WORK_LOG;
- previous_values — снимок значений WorkLog до изменения;
- changed_by_user_id — FK → USER;
- changed_at;
- reason — обязательная причина;
- change_type — UPDATE или CANCEL.

Каждое изменение до блокировки создаёт запись WorkLogRevision в той же транзакции, что и изменение WorkLog. Для CANCEL WorkLog переводится в статус CANCELLED; физическое удаление запрещено. Снимок содержит значения полей, которые изменяются, и достаточен для восстановления состояния до операции.

### 6.2.2. WORK_LOG_CORRECTION

Отдельная операция исправления WorkLog после блокировки:

- work_log_correction_id — PK;
- source_work_log_id — FK → WORK_LOG, исходная заблокированная запись;
- replacement_work_log_id — FK → WORK_LOG, nullable только для отмены без замены;
- correction_type — REPLACE или CANCEL;
- reason — обязательная причина;
- corrected_by_user_id — FK → USER;
- corrected_at;
- downstream_review_status — NOT_APPLICABLE, PENDING, IN_PROGRESS, COMPLETED или NO_CHANGE_REQUIRED;
- reviewed_by_user_id — FK → USER, nullable до закрытия review;
- reviewed_at — nullable до закрытия review.

Для REPLACE создаётся новая WorkLog с теми же Project, ProjectParticipant и contribution_input_id (включая NULL); created_by_user_id новой записи совпадает с автором исходной. Исходная запись получает статус SUPERSEDED. Для CANCEL без замены исходная запись получает статус CANCELLED. На одну исходную WorkLog допускается не более одной непосредственной WorkLogCorrection; replacement_work_log_id также уникален, чтобы одна WorkLog не имела нескольких исходных записей-родителей. Цепочка дальнейших исправлений строится от новой записи. Записи со статусами CANCELLED и SUPERSEDED терминальны и не редактируются повторно. Если contribution_input_id не NULL, создание WorkLogCorrection атомарно открывает downstream review со статусом PENDING и в той же сериализуемой транзакции создаёт начальные WORK_LOG_CORRECTION_REVIEW_ITEM: по одному для каждой текущей эффективной downstream-записи и по одному stage-level item для каждой стадии без текущих эффективных записей. Эти items изначально имеют decision=NULL и ожидают рассмотрения; review нельзя закрыть до фиксации исхода каждого item и полного покрытия всех шести стадий. Для WorkLog без ContributionInput устанавливается NOT_APPLICABLE; review items не создаются, reviewed_by_user_id и reviewed_at остаются NULL. Review может перейти PENDING → IN_PROGRESS → COMPLETED или NO_CHANGE_REQUIRED; NO_CHANGE_REQUIRED допустим только если ни один item не получил REVISED и все решения имеют обоснование. Для каждого текущего эффективного downstream-результата создаётся отдельный WORK_LOG_CORRECTION_REVIEW_ITEM с типизированной ссылкой на исходную запись. Создание новой версии/корректирующей операции и фиксация REVISED с replacement FK выполняются одной транзакцией; при ошибке операции item остаётся без принятого решения. Для стадии без текущего эффективного результата создаётся один stage-level item: NOT_APPLICABLE, если стадия не предусмотрена профилем/AgreementContributionRule; NO_EXISTING_RESULT, если стадия применима, но на момент открытия review не имеет текущего эффективного результата. Для существующей записи допустимы REVISED или NO_CHANGE_REQUIRED; последнее требует rationale. Сводка review строится из review items и не хранится отдельным свободным полем. Пока review открыт, связанные downstream-результаты сохраняются, но получают вычисляемую пометку review_pending и не отображаются как окончательно подтверждённые; для Contribution, объединяющего несколько ContributionInput, пометка действует, если затронут хотя бы один источник. Открытие review фиксирует транзитивный dependency closure: исходный ContributionInput и его WorkLog, все downstream-записи, все затронутые Contribution/ContributionSource, все их ContributionValuation и LedgerEntry, а также все другие ContributionInput, входящие в затронутые Contribution. Обычные downstream-операции блокируются для всего этого набора, включая операции через sibling ContributionInput и операции над общими Contribution, Valuation и Ledger; разрешены только действия в рамках данного review. Один источник или зависимый downstream-объект не может одновременно входить в два открытых review: пересекающаяся WorkLogCorrection отклоняется до закрытия предыдущего review. reviewed_by_user_id и reviewed_at обязательны при закрытии COMPLETED или NO_CHANGE_REQUIRED; для NOT_APPLICABLE они остаются NULL.

Само исправление не изменяет автоматически MeasurementRecord, VerificationRecord, Acceptance, Contribution, ContributionValuation или ContributionLedgerEntry. Если требуется пересчёт, создаётся новая MeasurementRecord, supersedes_measurement_record_id которой указывает на прежний результат. Для неё заново создаётся полный набор WORK_LOG_MEASUREMENT: замещающая WorkLog и все неизменённые WorkLog, продолжающие участвовать в измерении, получают новые связи; старые связи остаются неизменными и не переносятся. Добавлять новые WORK_LOG_MEASUREMENT к уже существующей MeasurementRecord после её фиксации запрещено. Проверка и приёмка пересматриваются новыми записями с supersedes-ссылками; Contribution и ContributionValuation — новыми версиями с lineage-ссылками; Ledger — только через CONTRIBUTION_LEDGER_CORRECTION с обязательным сторно и необязательной заменой. Все прежние записи и связи сохраняются.

#### 6.2.3. WORK_LOG_CORRECTION_REVIEW_ITEM

Нормализованная фиксация результата проверки одной downstream-стадии в рамках WorkLogCorrection:

- work_log_correction_review_item_id — PK;
- work_log_correction_id — FK → WORK_LOG_CORRECTION;
- stage_code — MEASUREMENT, VERIFICATION, ACCEPTANCE, CONTRIBUTION, VALUATION или LEDGER;
- source_measurement_record_id — FK → MEASUREMENT_RECORD, nullable;
- replacement_measurement_record_id — FK → MEASUREMENT_RECORD, nullable;
- source_verification_record_id — FK → VERIFICATION_RECORD, nullable;
- replacement_verification_record_id — FK → VERIFICATION_RECORD, nullable;
- source_acceptance_id — FK → ACCEPTANCE, nullable;
- replacement_acceptance_id — FK → ACCEPTANCE, nullable;
- source_contribution_id — FK → CONTRIBUTION, nullable;
- replacement_contribution_id — FK → CONTRIBUTION, nullable;
- source_contribution_valuation_id — FK → CONTRIBUTION_VALUATION, nullable;
- replacement_contribution_valuation_id — FK → CONTRIBUTION_VALUATION, nullable;
- source_ledger_entry_id — FK → CONTRIBUTION_LEDGER_ENTRY, nullable;
- ledger_correction_id — FK → CONTRIBUTION_LEDGER_CORRECTION, nullable;
- decision — NULL до рассмотрения; REVISED, NO_CHANGE_REQUIRED, NOT_APPLICABLE или NO_EXISTING_RESULT;
- rationale — nullable; обязательно для NO_CHANGE_REQUIRED и NOT_APPLICABLE;
- reviewed_by_user_id — FK → USER, nullable до принятия решения по item;
- reviewed_at — nullable до принятия решения по item.

При decision=NULL item ссылается либо ровно на одну исходную запись соответствующего stage_code без replacement FK, либо является stage-level item без source/replacement FK. Для REVISED и NO_CHANGE_REQUIRED item ссылается ровно на одну текущую эффективную исходную запись соответствующего stage_code; для REVISED дополнительно обязателен ровно один соответствующий replacement FK (для LEDGER — ledger_correction_id). Replacement MeasurementRecord, VerificationRecord, Acceptance, Contribution и ContributionValuation обязаны иметь supersedes-FK на исходную запись; LedgerCorrection.source_entry_id обязан совпадать с source_ledger_entry_id. Для NO_CHANGE_REQUIRED replacement FK отсутствует и rationale обязателен. Для NOT_APPLICABLE и NO_EXISTING_RESULT все source/replacement FK отсутствуют; rationale обязателен для NOT_APPLICABLE. Для каждой стадии создаётся item на каждую текущую эффективную исходную запись; исторические superseded/withdrawn версии и уже сторнированные LedgerEntry не включаются повторно. Если текущих эффективных записей нет, создаётся ровно один stage-level item, который ожидает решения NOT_APPLICABLE или NO_EXISTING_RESULT. reviewed_by_user_id и reviewed_at обязательны при decision != NULL. Решение item неизменяемо после фиксации.


#### 6.2.4. WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT

История назначения независимого Reviewer на конкретную WorkLogCorrection. Это отдельная сущность назначения, а не отдельная сущность review lifecycle: статус review и ReviewItem остаются в WorkLogCorrection и WORK_LOG_CORRECTION_REVIEW_ITEM.

- work_log_correction_reviewer_assignment_id — PK;
- work_log_correction_id — FK → WORK_LOG_CORRECTION;
- reviewer_project_participant_id — FK → PROJECT_PARTICIPANT, назначенный Reviewer;
- assigned_by_project_participant_id — FK → PROJECT_PARTICIPANT, назначивший Founder/PM;
- assigned_at — время назначения;
- assignment_reason — обязательное основание назначения;
- revoked_at — nullable; время отзыва/замены;
- revoked_by_project_participant_id — FK → PROJECT_PARTICIPANT, nullable до отзыва;
- revocation_reason — nullable; обязательно при отзыве/замене.

Ограничения:
1. На одну WorkLogCorrection допускается не более одного активного назначения; исторические закрытые назначения сохраняются.
2. Reviewer должен быть active ProjectParticipant того же Project и иметь действующий ProjectRole REVIEWER на момент назначения и при каждом действии в review.
3. Назначающий должен быть active ProjectParticipant с ролью FOUNDER или PROJECT_MANAGER, иметь contribution.review.work и пройти command action guard ASSIGN_REVIEWER. Allowlist target role не заменяет permission check.
4. Reviewer не может быть автором WorkLogCorrection или владельцем исходной WorkLog (CO-02).
5. Каждый ReviewItem decision выполняется только назначенным reviewer_project_participant_id; reviewed_by_user_id должен соответствовать его User. CO-02 проверяется повторно при каждом решении, а не только при назначении.
6. При отзыве назначения, потере Reviewer role или завершении ProjectParticipant доступ прекращается. Закрытие assignment и изменение role/membership выполняются атомарно, чтобы не оставлять блокирующее active назначение.
7. Замена Reviewer атомарно закрывает прежнее назначение и создаёт новое. Назначение Reviewer вне Founder/PM assigner allowlist запрещено.
8. WorkLogCorrection с downstream_review_status=NOT_APPLICABLE не может иметь Reviewer assignment.
9. При закрытии review reviewed_by_user_id должен соответствовать User назначенного Reviewer, который выполнил закрытие; assignment должен быть активен в момент решения/закрытия.
10. Каждое назначение, отзыв и замена создают AuditEvent. Исторические assignment rows не удаляются и не переписываются, кроме закрытия active interval; после отзыва изменяются только revoked_at, revoked_by_project_participant_id и revocation_reason. Ранее принятые ReviewItem decisions сохраняются при замене Reviewer.

## 6.3. CONTRIBUTION_INPUT

- contribution_input_id — PK;
- project_id — FK → PROJECT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- agreement_contribution_rule_id — FK → AGREEMENT_CONTRIBUTION_RULE, nullable для регистрации исходного факта без применимого правила;
- contribution_type_id — FK → CONTRIBUTION_TYPE;
- input_kind;
- description;
- occurred_at;
- submitted_at;
- submitted_by_user_id — FK → USER;
- status;
- parameters_json — JSON object, дополнительные параметры факта/вклада.

ContributionInput — первичная регистрация факта/заявления о вкладе. project_participant_id указывает, кому относится факт; submitted_by_user_id — кто фактически выполнил регистрацию. Регистрация без AGREEMENT_CONTRIBUTION_RULE разрешена как фиксация сырого факта и не означает признания вклада. Пока правило не определено, запрещены MeasurementRecord, Acceptance и создание CONTRIBUTION на основании такого факта. После появления применимого правила последующие операции должны явно ссылаться на него; автоматическое ретроактивное признание не выполняется.


### 6.3.3. CONTRIBUTION_INPUT_RULE_ASSIGNMENT

- contribution_input_rule_assignment_id — PK;
- project_id — FK → PROJECT;
- contribution_input_id — FK → CONTRIBUTION_INPUT, в том же Project;
- agreement_contribution_rule_id — FK → AGREEMENT_CONTRIBUTION_RULE;
- supersedes_assignment_id — nullable self-FK → CONTRIBUTION_INPUT_RULE_ASSIGNMENT;
- assigned_by_user_id — FK → USER;
- assigned_at;
- reason — обязательное основание назначения или замены.

Правила:
- CONTRIBUTION_INPUT остаётся неизменяемым первичным фактом и может существовать без договорного правила.
- Назначение правила — отдельная Project-scoped операция с permission `contribution_input.assign_rule`; Agreement и Input должны относиться к одному Project, ContributionType должен совпадать.
- Agreement и AgreementVersion должны быть ACTIVE, а AgreementVersion — действовать на момент назначения. Применимость также проверяется относительно исторического ProjectProcessProfileAssignment.
- Записи назначения append-only. Первичное назначение имеет NULL supersedes_assignment_id; замена явно ссылается на текущее назначение, сохраняет его и требует новой причины.
- На одну запись назначения допускается не более одного successor; текущим считается назначение без successor.
- Замена запрещена после начала downstream-обработки (MeasurementRecord, VerificationRecord, Acceptance или ContributionSource).
- Любое назначение и AuditEvent фиксируются атомарно. Изменение/удаление исторической записи запрещено.
- Review, Recognition, Valuation и Ledger Posting используют текущее назначение, не переписывая agreement_contribution_rule_id в исходном CONTRIBUTION_INPUT.


### 6.3.2. CONTRIBUTION_INPUT_PROFILE_ASSIGNMENT

- contribution_input_profile_assignment_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- project_process_profile_version_id — FK → PROJECT_PROCESS_PROFILE_VERSION;
- valid_from;
- valid_to, nullable;
- assigned_by_user_id — FK → USER;
- reason — обязательное основание назначения или перевода.

Правила:
- PROJECT может существовать без PROJECT_PROCESS_PROFILE_VERSION. До создания первого CONTRIBUTION_INPUT для Project должна быть опубликована хотя бы одна версия профиля.
- При создании CONTRIBUTION_INPUT создаётся начальная запись назначения действующей на этот момент PROJECT_PROCESS_PROFILE_VERSION.
- Для одного CONTRIBUTION_INPUT допускается не более одной текущей записи с valid_to IS NULL.
- Исторические интервалы одной привязки не пересекаются; при переводе предыдущая запись закрывается и новая создаётся в одной серверной транзакции с общей временной границей.
- Перевод незавершённого процесса на другую версию — отдельная явная операция с обязательными автором и причиной. Автоматический перевод при изменении профиля Project запрещён.
- PROJECT_PROCESS_PROFILE_VERSION и CONTRIBUTION_INPUT должны относиться к одному Project.
- Профиль задаёт глубину процесса, но не подменяет AGREEMENT_CONTRIBUTION_RULE и не расширяет права доступа. BASIC не допускает MEASUREMENT_RECORD; EXTENDED и FULL допускают его при требовании правила. CONTRIBUTION_VALUATION допускается только в FULL. При публикации AGREEMENT_CONTRIBUTION_RULE сервер должен проверять, что обязательные этапы совместимы с профилем Project; правило, требующее недоступный этап, не публикуется/не применяется до согласованного изменения профиля или правила.
- Уже созданные MeasurementRecord, VerificationRecord, Acceptance, Contribution, Valuation и LedgerEntry не редактируются при переводе профиля; совместимость уже выполненных этапов должна проверяться серверной логикой до перевода.

### 6.3.1. JSON-параметры ContributionInput и Acceptance

Для расширяемых параметров используются логические поля `parameters_json` с типом JSON object:
- значение должно быть синтаксически корректным JSON;
- корневой элемент должен быть объектом;
- если параметры не заданы, используется пустой объект `{}`.
Физический тип хранения и механизм проверки структуры определяются на этапе физического проектирования; эта логическая модель не предполагает конкретную СУБД.

В `CONTRIBUTION_INPUT.parameters_json` хранятся параметры конкретного зарегистрированного факта: код/набор пакетов результата, атрибуция и используемые инструменты, параметры измерения, оценки или денежного вклада, стадия гарантийного финансирования и другие данные, меняющиеся в зависимости от вида вклада.

В `ACCEPTANCE.parameters_json` хранятся параметры процедуры приёмки, в том числе идентификатор согласованной группы и перечень рассматриваемых пакетов. Согласованная группировка не меняет исходные ContributionInput и не отменяет отдельные решения по ним. Если в дальнейшем потребуется полноценная самостоятельная сущность группы с собственным жизненным циклом и участниками, она проектируется отдельно.

JSON не заменяет PK/FK, проектные связи, статус, даты и ограничения целостности. Не следует дублировать в JSON значения, которые уже являются обязательными реляционными атрибутами. Денежные суммы в JSON рекомендуется передавать строками десятичного представления, чтобы не зависеть от двоичной точности чисел JSON.

### 6.4. CONTRIBUTION_INPUT_VALUE

- contribution_input_value_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- value;
- unit — nullable for currency-denominated roles;
- value_role — FK/domain code from the closed ValueRole catalogue;
- currency_code — nullable.

The approved MVP ValueRole catalogue and canonical shape are specified in `docs/sqlite-audit/PD12_VALUE_ROLE_UNIT_CATALOG_SPEC.md`:
- EFFORT → TIME: unit MIN/HOUR required; currency_code NULL.
- QUANTITY → QUANTITY: unit UNIT required; currency_code NULL.
- CONTRACTUAL_VALUE → CURRENCY: unit NULL; currency_code MAD/EUR/USD/RUB required.
- MONETARY_AMOUNT → CURRENCY: unit NULL; currency_code MAD/EUR/USD/RUB required.

The initial UnitCode catalogue is MIN, HOUR, UNIT, MAD, EUR, USD and RUB. Unit and currency_code are mutually exclusive. The canonical dimension is unit for TIME/QUANTITY and currency_code for CURRENCY. Exact code matching only; no conversion or aliases. ValueRole and UnitCode reference tables plus compatibility enforcement are part of the SQLite admission design.

One ContributionInput may have several values with different roles/dimensions. Unlike values are never aggregated. Decimal values remain canonical decimal text in SQLite; arithmetic uses Python Decimal. Numeric precision, scale, magnitude and rounding remain PT-02 decisions.

### 6.5. MEASUREMENT_RECORD

- measurement_record_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- method_version_id — FK → METHOD_VERSION;
- measured_value;
- unit;
- measured_at;
- recorded_at;
- status — включает ACTIVE и SUPERSEDED;
- created_by_user_id — FK → USER;
- supersedes_measurement_record_id — nullable self-FK → MEASUREMENT_RECORD.

MeasurementRecord — необязательный результат применения методики. Он создаётся только если измерение требуется. Один ContributionInput может иметь 0..N MeasurementRecord; каждый результат сохраняет конкретную MethodVersion. Автоматическая перезапись результатов запрещена. При пересмотре ранее созданного результата создаётся новая MeasurementRecord с supersedes_measurement_record_id на предыдущую; обе записи относятся к одному ContributionInput, прежняя получает статус SUPERSEDED, новая становится актуальной. Для одной MeasurementRecord допускается не более одного непосредственного преемника; UNIQUE(supersedes_measurement_record_id) предотвращает разветвление цепочки.

### 6.6. WORK_LOG_MEASUREMENT

Связь M:N между WORK_LOG и MEASUREMENT_RECORD:

- work_log_measurement_id — PK;
- work_log_id — FK → WORK_LOG;
- measurement_record_id — FK → MEASUREMENT_RECORD;
- included_quantity — количество, включённое в измерение, если требуется частичное включение.

Ограничение: UNIQUE(work_log_id, measurement_record_id). Одна строка связи представляет суммарное количество этой записи работы, включённое в конкретное измерение; частичное включение задаётся included_quantity. Несколько частей одной пары агрегируются в это значение, отдельные дублирующие строки не создаются.

### 6.7. EVIDENCE

- evidence_id — PK;
- project_id — FK → PROJECT;
- owner_user_id — FK → USER;
- evidence_type;
- storage_provider — источник/провайдер хранения;
- uri_or_storage_key — защищённый URI внешнего объекта в MVP либо ключ объекта собственного хранилища в будущем;
- filename;
- mime_type;
- size_bytes;
- description;
- created_at;
- checksum — необязательный контроль целостности.

В MVP бинарные файлы находятся во внешнем защищённом хранилище; CLM хранит метаданные и ссылку. Логическая модель допускает собственное хранилище позднее. Авторизация проверяется отдельно при выдаче метаданных и при получении содержимого; URI/ключ не является разрешением на чтение.

### 6.8. CONTRIBUTION_INPUT_EVIDENCE

- contribution_input_evidence_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- evidence_id — FK → EVIDENCE;
- relation_description.

Связь M:N. Project у Evidence и ContributionInput должен совпадать.

### 6.9. MEASUREMENT_EVIDENCE

Связь M:N между MEASUREMENT_RECORD и EVIDENCE:
- measurement_evidence_id — PK;
- measurement_record_id — FK → MEASUREMENT_RECORD;
- evidence_id — FK → EVIDENCE;
- relation_description.

Используется, когда Evidence подтверждает именно измерение, а не исходный факт.

## 7. Приёмка

### 7.1. VERIFICATION_RECORD

- verification_record_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- result — VERIFIED, NOT_VERIFIED или NEEDS_CLARIFICATION;
- record_status — CURRENT или SUPERSEDED;
- verified_by_participant_id — FK → PROJECT_PARTICIPANT;
- verified_by_user_id — FK → USER;
- verified_at;
- comment;
- supersedes_verification_id — FK → VERIFICATION_RECORD, nullable.

VerificationRecord фиксирует результат проверки исходного факта и представленных Evidence. Он не является решением о принятии, не создаёт Contribution и не заменяет Acceptance. История проверок неизменяема; повторная проверка или пересмотр после WorkLogCorrection оформляется новой записью с supersedes_verification_id. Обе записи относятся к одному ContributionInput; предыдущая получает статус SUPERSEDED. UNIQUE(supersedes_verification_id) исключает разветвление последовательной истории. verified_by_participant_id должен относиться к тому же Project, что и ContributionInput. Самопроверка запрещена: verified_by_participant_id не может совпадать с project_participant_id исходного ContributionInput. Проверка выполняется сервером по ProjectParticipant identity независимо от совмещения ролей.

### 7.2. ACCEPTANCE

### 7.3. SELF_ATTESTATION (предварительное самоудостоверение самопилота)

- self_attestation_id — PK;
- project_id — FK → PROJECT;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- attested_by_user_id — FK → USER;
- status — PENDING_AUDIT, AUDIT_CONFIRMED или AUDIT_REJECTED;
- statement — обязательное заявление участника;
- created_at;
- audited_by_user_id — nullable FK → USER;
- audited_at — nullable;
- audit_reason — nullable, обязателен при AUDIT_CONFIRMED/AUDIT_REJECTED.

Ограничения:
- ContributionInput и ProjectParticipant должны относиться к одному Project; attested_by_user_id должен соответствовать участнику, чьё участие удостоверяется.
- SELF_ATTESTATION — отдельная предварительная запись, не VerificationRecord и не Acceptance. Она не создаёт Contribution или LedgerEntry.
- Evidence прикрепляется к ContributionInput обычными связями ContributionInputEvidence; самоудостоверение не вводит отдельного обходного доступа к Evidence.
- AUDIT_CONFIRMED/AUDIT_REJECTED устанавливает только независимый Reviewer, не являющийся тем же ProjectParticipant; CO-01 и CO-02 продолжают действовать.
- Включение режима самопилота и точные команды/permissions должны быть определены отдельной ACL-командной спецификацией. До её реализации запись является проектным требованием, не действующей функцией приложения.
- История аудита неизменяема; изменение результата аудита оформляется новой записью/событием, а не перезаписью исходного самоудостоверения.



- acceptance_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- decision;
- record_status — CURRENT или SUPERSEDED;
- decided_by_participant_id — FK → PROJECT_PARTICIPANT;
- decided_by_user_id — FK → USER;
- decided_at;
- comment;
- supersedes_acceptance_id — FK → ACCEPTANCE, nullable;
- parameters_json — JSON object, параметры процедуры приёмки, включая согласованную группировку нескольких пакетов результата.

Решение относится к факту ContributionInput, а не к MeasurementRecord. История решений сохраняется. Пересмотр Acceptance после WorkLogCorrection оформляется новой записью с supersedes_acceptance_id; обе записи относятся к одному ContributionInput, предыдущая получает статус SUPERSEDED. UNIQUE(supersedes_acceptance_id) исключает разветвление последовательной истории. Самоприёмка запрещена: decided_by_participant_id не может совпадать с project_participant_id исходного ContributionInput. В MVP делегирование приёмки не поддерживается.

## 8. Признанный вклад и оценка

### 8.1. CONTRIBUTION

- contribution_id — PK;
- project_id — FK → PROJECT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- contribution_type_id — FK → CONTRIBUTION_TYPE;
- recognized_at;
- status — ACTIVE, SUPERSEDED или WITHDRAWN;
- created_at;
- supersedes_contribution_id — FK → CONTRIBUTION, nullable.

Contribution представляет признанный вклад. Связь с исходным MeasurementRecord вынесена в таблицу-основание, поскольку один результат измерения может быть признан целиком, частично или в нескольких частях. При пересмотре создаётся новая версия Contribution, ссылающаяся на одну предыдущую версию; обе записи относятся к тому же Project, ProjectParticipant и ContributionType. Предыдущая версия получает статус SUPERSEDED. UNIQUE(supersedes_contribution_id) задаёт линейную историю без разветвления. Отзыв без замены оформляется статусом WITHDRAWN только отдельным решением с аудируемым основанием.

### 8.2. CONTRIBUTION_SOURCE

- contribution_source_id — PK;
- contribution_id — FK → CONTRIBUTION;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- contribution_input_value_id — nullable FK → CONTRIBUTION_INPUT_VALUE;
- allocated_value — nullable;
- unit — nullable;
- source_role;
- shared_result_allocation_line_id — nullable FK → SHARED_RESULT_ALLOCATION_LINE.

Если ContributionSource возникает из распределённого общего результата, он ссылается на соответствующую SHARED_RESULT_ALLOCATION_LINE; ссылка обязательна для такого основания и NULL для обычного самостоятельного основания. AllocationLine и ContributionSource должны относиться к одному ContributionInput и одному ProjectParticipant. Один ContributionInput может быть основанием нескольких Contribution при частичном признании; один Contribution может иметь несколько ContributionInput как основания. Если основанием распределения является конкретная количественная/денежная величина, contribution_input_value_id обязателен и указывает именно на неё. Для качественного/нечислового основания он равен NULL. allocated_value отражает признанную долю выбранной исходной величины, а не повторяет само исходное значение. При наличии contribution_input_value_id единица и валюта распределения должны соответствовать выбранному ContributionInputValue; суммарное распределение по всем ContributionSource не может превышать исходное значение. Проверка суммарного распределения выполняется транзакционной командой с блокировкой исходной ContributionInputValue.

Физическая реализация сохраняет contribution_input_id как явную связь с фактом и использует составной FK (contribution_input_id, contribution_input_value_id) → CONTRIBUTION_INPUT_VALUE(contribution_input_id, contribution_input_value_id), чтобы выбранная величина обязательно принадлежала тому же ContributionInput. Для этого в ContributionInputValue требуется candidate key UNIQUE(contribution_input_id, contribution_input_value_id).

### 8.3. CONTRIBUTION_VALUATION

- contribution_valuation_id — PK;
- contribution_id — FK → CONTRIBUTION;
- amount;
- currency_or_unit;
- valuation_basis;
- valued_at;
- agreement_version_id — FK → AGREEMENT_VERSION, nullable;
- created_by_user_id — FK → USER;
- status;
- supersedes_valuation_id — FK → CONTRIBUTION_VALUATION, nullable.

Оценки исторические и неизменяемые по содержанию. status имеет значения ACTIVE, SUPERSEDED, WITHDRAWN: новая запись создаётся ACTIVE; при пересмотре новая оценка и перевод предыдущей в SUPERSEDED выполняются атомарно; WITHDRAWN означает отзыв без замены. Смена статуса аудируется, а причина отзыва фиксируется в AuditEvent. ACTIVE означает текущую зафиксированную оценку, но не её утверждение или приёмку. Универсальный workflow утверждения оценки в MVP отсутствует; если AgreementContributionRule требует отдельного утверждения, его порядок должен быть прямо задан договорённостью и не выводится из статуса ContributionValuation. При supersedes_valuation_id обе оценки должны относиться к одному Contribution либо к непосредственно связанным версиям Contribution (новая Contribution supersedes прежнюю), иметь одинаковую currency_or_unit и одинаковый valuation_basis. Изменение valuation_basis или currency_or_unit создаёт отдельную серию оценки без supersedes-связи. UNIQUE(supersedes_valuation_id) исключает разветвление одной серии оценки.
Для Contribution с несколькими ContributionSource оценка допускается только если каждый исходный ContributionInput имеет историческую ProfileAssignment со значением FULL. Обязательность оценки определяется по AgreementContributionRule каждого source input: все правила должны согласованно задавать одно значение valuation_required. Если значения конфликтуют, создание ContributionValuation и завершение соответствующей операции блокируются до устранения конфликта. Проверяется ProfileAssignment каждого источника, действовавший для соответствующего процесса; текущий Project profile не используется для ретроспективной оценки.

## 9. Исторический реестр

### 9.1. CONTRIBUTION_LEDGER_ENTRY

- ledger_entry_id — PK;
- project_id — FK → PROJECT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- contribution_id — FK → CONTRIBUTION, nullable для корректирующих записей, не привязанных напрямую к одному Contribution;
- entry_type;
- balance_type_id — обязательный FK → BALANCE_TYPE; не выводится автоматически из entry_type;
- quantity;
- unit;
- amount;
- currency;
- occurred_at;
- recorded_at;
- source_reference;
- reason;
- created_by_user_id — FK → USER;

Правила:
- Запись после проведения не редактируется и не удаляется обычными операциями.
- Исправление оформляется отдельной операцией CONTRIBUTION_LEDGER_CORRECTION.
- Операция содержит ссылку на исходную запись, обязательную причину, автора и время, ссылку на сторнирующую запись и необязательную ссылку на заменяющую запись.
- Сторнирующая запись компенсирует исходную. Если правильный результат отличается от исходного, создаётся отдельная заменяющая запись.
- Все записи операции неизменяемы; исходная запись не перезаписывается. Произвольные ручные проводки без допустимого основания в MVP запрещены.
- Для каждой записи известны автор, дата регистрации, основание и тип операции.
- Количественная форма `(quantity, unit)` и денежная форма `(amount, currency)` взаимоисключающие; ровно одна пара заполнена в каждой LedgerEntry.
- Нельзя суммировать разные единицы измерения или валюты без отдельного правила пересчёта.

### 9.1.1. BALANCE_TYPE — справочник

- balance_type_id — PK;
- code — уникальный стабильный код типа остатка;
- name;
- description — nullable;
- status.

Справочник является нормализованным источником допустимых типов остатка для LedgerEntry. Код не выводится из entry_type. Добавление и вывод из обращения кодов не меняет смысл уже записанных LedgerEntry; исторические записи сохраняют ссылку на тот же BalanceType.

### 9.2. BALANCE

Balance — производное представление, не обязательная самостоятельная первичная сущность. Может быть представлено запросом, материализованным представлением или кешем.

Логический ключ: project_id + project_participant_id + balance_type + unit либо currency. balance_type — обязательное измерение вида учитываемого остатка; конкретный закрытый перечень кодов в логической модели пока не фиксируется. Автоматическое объединение разных balance_type, unit или currency запрещено.

Баланс должен быть восстанавливаем из Ledger; он не является независимым источником учётных данных.

### 9.3. CONTRIBUTION_LEDGER_CORRECTION

- ledger_correction_id — PK;
- project_id — FK → PROJECT;
- source_entry_id — FK → CONTRIBUTION_LEDGER_ENTRY, исходная ошибочная запись;
- reversal_entry_id — FK → CONTRIBUTION_LEDGER_ENTRY, обязательная сторнирующая запись;
- replacement_entry_id — FK → CONTRIBUTION_LEDGER_ENTRY, nullable, заменяющая запись при необходимости;
- reason — обязательное объяснение исправления;
- created_by_user_id — FK → USER;
- created_at.

Одна операция исправления относится к одной исходной записи. Сторно и, если требуется, замена создаются как отдельные CONTRIBUTION_LEDGER_ENTRY и связываются с операцией. Удаление или изменение исходной записи запрещено. Повторное исправление уже исправленной записи оформляется новой операцией со ссылкой на запись, которую требуется исправить; история цепочки сохраняется.

## 10. Управление проектом и голосование

### 10.1. GOVERNANCE_POLICY
- governance_policy_id — PK;
- project_id — FK → PROJECT;
- version_no;
- status;
- valid_from;
- valid_to — nullable;
- decision_rules — правила категорий решений, допуска участников, вариантов голосования, кворума/порогов и определения результата;
- created_at;
- created_by_user_id — FK → USER;
- approved_by_decision_id — nullable FK → GOVERNANCE_DECISION; обязательна для публикации одобренной версии.

UNIQUE(project_id, version_no). Политика относится к одному Project. Статусы: DRAFT, APPROVED, PUBLISHED, REJECTED, WITHDRAWN. DRAFT допускает NULL valid_from; для APPROVED и PUBLISHED valid_from обязателен. Проект новой версии подготавливает уполномоченный участник с permission `governance.policy.manage`. Новая версия подлежит одобрению участниками Project в рамках общей модели голосования; решение об одобрении проводится по действующей версии политики. Одобрение фиксируется ссылкой approved_by_decision_id на закрытое GovernanceDecision с положительным результатом; решение и Policy принадлежат одному Project, а само решение должно использовать ранее действовавшую Policy, не ту версию, которую утверждает. До одобрения ссылка NULL; публикация без подтверждённого одобрения запрещена. Переходы: DRAFT → APPROVED → PUBLISHED; DRAFT → REJECTED или WITHDRAWN. APPROVED/PUBLISHED/REJECTED/WITHDRAWN — терминальные по содержанию; единственное разрешённое изменение PUBLISHED — однократное закрытие valid_to при публикации следующей версии. Для APPROVED/PUBLISHED содержание неизменяемо. Дата valid_from — дата вступления в силу, не timestamp одобрения/публикации; фактические время и автор одобрения/публикации фиксируются в AuditEvent, отдельные approved_at/published_at/published_by поля не дублируются. Интервалы действующих и запланированных опубликованных версий полуоткрытые `[valid_from, valid_to)` и не пересекаются. Кворум не обязателен для каждого решения и задаётся отдельно по правилам конкретной категории. Независимо от применения кворума победителем считается вариант с наибольшей суммой базового веса среди предложенных вариантов (относительное большинство); требование более 50% всего веса электората не устанавливается. При равенстве максимальных сумм у двух вариантов победитель выбирается случайно. Если вариантов более двух и максимальную сумму делят несколько вариантов, один из этих вариантов случайно снимается с голосования, после чего проводится переголосование. Случайный выбор выполняется протоколируемым способом внутри CLM; сохраняются список кандидатов, алгоритм, seed, выбранный результат и timestamp, достаточные для независимого повторного вычисления.

### 10.2. VOTING_WEIGHT_ASSIGNMENT
- voting_weight_assignment_id — PK;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- weight — положительное числовое значение;
- valid_from;
- valid_to — nullable;
- assigned_by_user_id — FK → USER;
- reason;
- created_at.

Назначение относится к одному участнику и периоду. Для участника не должно быть неоднозначных одновременно действующих назначений веса в одном Project. При изменении веса прежнее назначение закрывается, новое создаётся отдельной записью. Вес не выводится автоматически из вкладов, акций или роли. Назначение и отзыв требуют отдельного permission и аудита.

### 10.3. GOVERNANCE_DECISION
- governance_decision_id — PK;
- project_id — FK → PROJECT;
- governance_policy_id — FK → GOVERNANCE_POLICY;
- decision_type;
- subject;
- description;
- options — исходный полный набор вариантов решения; JSON object `schema_version=1`, `options` — непустой массив объектов с уникальными стабильными `key` и непустым `label`;
- current_round_no — текущий номер раунда, начиная с 1; максимум 10;
- status — `DRAFT` / `OPEN` / `CLOSED`;
- opened_at;
- voting_deadline — deadline текущего раунда, обязателен для открытого голосования;
- overall_voting_deadline — общий предельный срок всей процедуры, фиксируется при открытии;
- closed_at — nullable;
- result — nullable до закрытия; при `CLOSED` обязателен versioned object `schema_version=1` с `outcome=WINNER` и `option_key`, либо `outcome=NO_WINNER` без `option_key`;
- close_reason — nullable;
- created_by_user_id — FK → USER;
- closed_by_user_id — FK → USER, nullable (NULL для автоматического закрытия системой).

Жизненный цикл: `DRAFT → OPEN → CLOSED`; отмена отдельным статусом в MVP не предусмотрена. `DRAFT` не имеет `opened_at`/`closed_at`; `OPEN` требует `opened_at` и `voting_deadline > opened_at`, но не имеет `closed_at`/`result`; `CLOSED` требует `closed_at` и структурированный `result`. `opened_at` и `voting_deadline` фиксируются при открытии; закрытое решение терминально. Жизненный цикл: `DRAFT → OPEN → CLOSED`; отмена отдельным статусом в MVP не предусмотрена. `DRAFT` не имеет `opened_at`/`closed_at`; `OPEN` требует `opened_at` и `voting_deadline > opened_at`, но не имеет `closed_at`/`result`; `CLOSED` требует `closed_at` и структурированный `result`. `opened_at` и `voting_deadline` фиксируются при открытии; закрытое решение терминально. Решение фиксирует тип вопроса и версию политики, по которой проводится голосование. Допуск участников определяется типом решения и зафиксированной версией политики; наличие участия или веса само по себе не даёт права голосовать по любому вопросу.

### 10.3.1. GOVERNANCE_DECISION_ROUND

- governance_decision_id — FK → GOVERNANCE_DECISION;
- round_no — номер раунда, 1–10;
- opened_at — начало окна раунда;
- voting_deadline — конец окна раунда;
- closed_at — timestamp завершения раунда;
- round_status — OPEN или CLOSED.

PK: (governance_decision_id, round_no). Даты раунда неизменяемы; закрытие меняет только round_status и closed_at. У открытого GovernanceDecision ровно один OPEN round, номер которого совпадает с current_round_no. У CLOSED Decision все созданные раунды CLOSED. История не удаляется.

### 10.4. GOVERNANCE_ELECTORATE_ENTRY
- governance_electorate_entry_id — PK;
- governance_decision_id — FK → GOVERNANCE_DECISION;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- applied_weight — вес участника, зафиксированный при открытии решения;
- eligibility_status — `ELIGIBLE` или `NOT_ELIGIBLE`;
- eligibility_reason — основание включения или исключения;
- captured_at.

Снимок создаётся при открытии решения и после открытия не изменяется. Он фиксирует состав электората и базовые веса для воспроизводимого подсчёта по вариантам и, если применимо, кворума. Для кворума знаменатель — сумма applied_weight всех записей со статусом ELIGIBLE; числитель — сумма applied_weight участников со статусом ELIGIBLE, чья последняя действующая версия в текущем раунде непосредственно перед закрытием решения имеет `vote_status = ACTIVE` и `vote_value` равен option_id/key либо `ABSTAIN`. Отсутствие голоса оставляет вес в знаменателе, но не добавляет его в числитель. ABSTAIN добавляет вес в числитель участия, но не в сумму веса вариантов. Записи со статусом не ELIGIBLE не входят ни в числитель, ни в знаменатель. Если участник включён в snapshot со статусом NOT_ELIGIBLE и на момент открытия у него нет действующего VotingWeightAssignment, applied_weight сохраняется как 0; запись остаётся в snapshot и не участвует в подсчёте. Уникальность: один участник на одно решение.

### 10.5. GOVERNANCE_VOTE
- governance_vote_id — PK;
- governance_decision_id — FK → GOVERNANCE_DECISION;
- round_no — номер раунда переголосования;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- version_no — порядковый номер версии внутри логического голоса;
- valid_from — начало действия версии;
- valid_to — конец действия версии, nullable для текущей версии;
- vote_status — ACTIVE или WITHDRAWN;
- vote_value — стабильный option_id/key из сохранённого GovernanceDecision.options либо ABSTAIN; nullable только для WITHDRAWN;
- applied_weight — вес, зафиксированный в этой версии;
- comment — nullable;
- created_by_user_id — FK → USER;
- created_at.

Каждая строка — отдельная неизменяемая версия; `governance_vote_id` является PK версии. Отдельный ID логического голоса не вводится: логическая запись определяется сочетанием `governance_decision_id + round_no + project_participant_id`. Ограничение: UNIQUE(governance_decision_id, round_no, project_participant_id, version_no). Для одной логической записи допускается не более одной версии с `valid_to IS NULL`. Интервалы полуоткрытые `[valid_from, valid_to)`, не пересекаются и образуют непрерывную последовательность: `valid_to > valid_from`, а `valid_from` каждой следующей версии равен `valid_to` предыдущей. Предыдущая версия закрывается, новая создаётся в одной серверной транзакции с общей временной границей; время задаёт сервер. Содержимое прежних версий не изменяется. `ACTIVE` требует `vote_value`, содержащий option_id/key из сохранённого набора options либо `ABSTAIN`; `WITHDRAWN` требует `vote_value IS NULL`. `ACTIVE` не является значением `vote_value`. Option key должен быть доступен в текущем раунде с учётом завершённых GovernanceRandomDraw. `applied_weight` каждой версии должен совпадать с весом соответствующей GovernanceElectorateEntry; вес из текущего VotingWeightAssignment повторно не берётся. Голосующий должен иметь `eligibility_status = ELIGIBLE` в неизменяемом снимке. Создание версии допускается только до voting_deadline и закрытия решения. Ограничения отсутствия пересечений и непрерывности должны обеспечиваться серверной транзакционной логикой; одной обычной UNIQUE-ограниченности недостаточно.

### 10.6. GOVERNANCE_RANDOM_DRAW

- governance_random_draw_id — PK;
- governance_decision_id — FK → GOVERNANCE_DECISION;
- round_no — раунд, по итогам которого выполняется жеребьёвка;
- draw_purpose — назначение выбора (выбор победителя при равенстве двух вариантов или снятие одного из связанных по максимальному весу вариантов);
- candidates — канонический упорядоченный список кандидатов, участвующих в конкретной жеребьёвке;
- algorithm_id;
- algorithm_version;
- seed_commitment — криптографическое обязательство, вычисленное по seed и контексту жеребьёвки до раскрытия;
- revealed_seed — исходное значение генератора, раскрываемое только после завершения жеребьёвки, если это безопасно;
- selected_candidate — выбранный победитель или снимаемый вариант;
- drawn_at — timestamp UTC.

Каждая жеребьёвка создаёт отдельную неизменяемую запись. Порядок кандидатов, алгоритм и его версия фиксируются для воспроизводимости. До завершения жеребьёвки хранится seed_commitment; revealed_seed заполняется после завершения в соответствии с PT-08, если раскрытие безопасно. После раскрытия повторное вычисление должно давать тот же результат и подтверждать seed_commitment с учётом зафиксированного контекста. Сам seed не раскрывается участникам до завершения жеребьёвки. Запись связана с GovernanceDecision и доступна для аудиторской проверки с учётом ACL.

**Правило раундов переголосования (G16, GD-05).** Первый раунд имеет `round_no = 1`. Для каждого раунда существует отдельная запись GovernanceDecisionRound с неизменяемыми `opened_at` и `voting_deadline`; история сроков не перезаписывается. `GovernanceDecision.voting_deadline` зеркалирует срок текущего раунда, а `overall_voting_deadline` ограничивает всю процедуру. MVP допускает максимум 10 раундов. Общий предельный срок рассчитывается при открытии как `opened_at + 10 × duration(first round)`; каждый следующий раунд получает длительность первого раунда, но не выходит за общий предел. Если более двух вариантов делят максимальную сумму веса, GovernanceRandomDraw снимает один вариант, текущий раунд закрывается, а следующий открывается атомарно. На 10-м раунде многовариантная ничья разрешается финальным TIE_WINNER draw без создания 11-го раунда. Исходный набор `options` не переписывается; доступные варианты определяются вычитанием снятых вариантов. Каждый ELIGIBLE участник может подать новый голос в пределах срока текущего раунда. Голоса прошлых раундов остаются историей и не учитываются в новом. Снимок GovernanceElectorateEntry и знаменатель кворума остаются прежними; числитель и суммы вариантов рассчитываются только по голосам текущего раунда. При недостижении кворума к deadline текущего раунда Decision закрывается без победителя.

### 10.7. Временной контур и закрытие решения
- opened_at фиксируется при открытии первого раунда;
- voting_deadline относится к текущему раунду; overall_voting_deadline ограничивает всю процедуру;
- каждый раунд имеет собственное окно, сроки истории неизменяемы;
- временные значения хранятся как абсолютные timestamps UTC;
- при now >= deadline текущего раунда сервер запрещает голосование, изменение и отзыв голоса;
- автоматическое закрытие выполняется системным действием; closed_at фиксируется один раз;
- досрочное закрытие требует permission governance.decision.close и причины;
- продление до дедлайна требует governance.decision.extend, нового срока и причины; продление после истечения или закрытия запрещено;
- операции голосования и закрытия должны быть атомарно согласованы на сервере.

### 10.8. Разделение голосования и приёмки
GovernanceVote не заменяет Acceptance. Голосующий консультант не получает право принимать ContributionInput автоматически; Reviewer не получает вес голоса автоматически. Для проверки действует отдельный permission contribution_input.verify. Для приёмки действует отдельный permission acceptance.decide и запрет самоприёмки. Для голосования действует отдельный допуск к конкретному типу GovernanceDecision.



## 11. Обобщённая ER-связность

~~~mermaid
erDiagram
    USER ||--o{ WORKSPACE_MEMBER : joins
    WORKSPACE ||--o{ WORKSPACE_MEMBER : contains
    WORKSPACE ||--o{ PROJECT : owns
    PROJECT ||--o{ PROJECT_PARTICIPANT : has
    PROJECT ||--o{ PROJECT_STATUS_TRANSITION : transitions
    USER ||--o{ PROJECT_STATUS_TRANSITION : changes
    PROJECT_DECISION o|--o{ PROJECT_STATUS_TRANSITION : grounds
    GOVERNANCE_DECISION o|--o{ PROJECT_STATUS_TRANSITION : authorizes
    PROJECT ||--o{ PROJECT_DECISION : records
    PROJECT_DECISION ||--o{ PROJECT_DECISION_PARTICIPANT : includes
    PROJECT_PARTICIPANT ||--o{ PROJECT_DECISION_PARTICIPANT : acknowledges
    PROJECT ||--o{ PROJECT_PROCESS_PROFILE_VERSION : configures
    USER ||--o{ PROJECT_PARTICIPANT : participates
    PROJECT_PARTICIPANT ||--o{ PROJECT_ROLE_ASSIGNMENT : assigned
    PROJECT_ROLE ||--o{ PROJECT_ROLE_ASSIGNMENT : defines
    PROJECT ||--o{ AGREEMENT : has
    AGREEMENT ||--|{ AGREEMENT_PARTY : includes
    PROJECT_PARTICIPANT ||--o{ AGREEMENT_PARTY : signs
    AGREEMENT ||--|{ AGREEMENT_VERSION : versions
    AGREEMENT_VERSION ||--o{ AGREEMENT_TERM : defines
    AGREEMENT_VERSION ||--o{ AGREEMENT_CONTRIBUTION_RULE : configures
    CONTRIBUTION_TYPE ||--o{ AGREEMENT_CONTRIBUTION_RULE : classifies
    METHOD_VERSION o|--o{ AGREEMENT_CONTRIBUTION_RULE : selects
    MEASUREMENT_METHOD ||--|{ METHOD_VERSION : versions
    PROJECT ||--o{ WORK_ITEM : contains
    WORK_ITEM ||--o{ SHARED_RESULT_ALLOCATION : allocates
    AGREEMENT_VERSION ||--o{ SHARED_RESULT_ALLOCATION : governs
    SHARED_RESULT_ALLOCATION ||--|{ SHARED_RESULT_ALLOCATION_LINE : distributes
    PROJECT_PARTICIPANT ||--o{ SHARED_RESULT_ALLOCATION_LINE : receives
    CONTRIBUTION_INPUT ||--o{ SHARED_RESULT_ALLOCATION_LINE : basis
    WORK_ITEM o|--o{ WORK_LOG : records
    PROJECT_PARTICIPANT ||--o{ WORK_LOG : performs
    USER ||--o{ WORK_LOG : creates
    WORK_LOG ||--o{ WORK_LOG_REVISION : revision_history
    WORK_LOG ||--o| WORK_LOG_CORRECTION : source
    WORK_LOG_CORRECTION ||--o{ WORK_LOG_CORRECTION_REVIEW_ITEM : reviews
    WORK_LOG_CORRECTION ||--o{ WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT : reviewer_history
    PROJECT_PARTICIPANT ||--o{ WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT : assigned_reviewer
    PROJECT_PARTICIPANT ||--o{ WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT : assigned_by
    WORK_LOG o|--o| WORK_LOG_CORRECTION : replacement
    MEASUREMENT_RECORD o|--o| MEASUREMENT_RECORD : supersedes
    PROJECT ||--o{ CONTRIBUTION_INPUT : records
    CONTRIBUTION_INPUT ||--|{ CONTRIBUTION_INPUT_PROFILE_ASSIGNMENT : profile_history
    PROJECT_PROCESS_PROFILE_VERSION ||--o{ CONTRIBUTION_INPUT_PROFILE_ASSIGNMENT : assigned_to
    PROJECT_PARTICIPANT ||--o{ CONTRIBUTION_INPUT : belongs_to
    AGREEMENT_CONTRIBUTION_RULE o|--o{ CONTRIBUTION_INPUT : governs
    CONTRIBUTION_INPUT ||--o{ CONTRIBUTION_INPUT_VALUE : quantifies
    CONTRIBUTION_INPUT ||--o{ MEASUREMENT_RECORD : measured_as
    METHOD_VERSION ||--o{ MEASUREMENT_RECORD : applied
    WORK_LOG ||--o{ WORK_LOG_MEASUREMENT : allocated
    MEASUREMENT_RECORD ||--o{ WORK_LOG_MEASUREMENT : uses
    CONTRIBUTION_INPUT ||--o{ CONTRIBUTION_INPUT_EVIDENCE : supported
    EVIDENCE ||--o{ CONTRIBUTION_INPUT_EVIDENCE : attached
    MEASUREMENT_RECORD ||--o{ MEASUREMENT_EVIDENCE : supported
    EVIDENCE ||--o{ MEASUREMENT_EVIDENCE : attached
    CONTRIBUTION_INPUT ||--o{ SELF_ATTESTATION : self_attested
    PROJECT_PARTICIPANT ||--o{ SELF_ATTESTATION : attests
    USER ||--o{ SELF_ATTESTATION : submits
    CONTRIBUTION_INPUT ||--o{ VERIFICATION_RECORD : verified
    CONTRIBUTION_INPUT ||--o{ ACCEPTANCE : accepted
    PROJECT ||--o{ GOVERNANCE_POLICY : configures
    PROJECT_PARTICIPANT ||--o{ VOTING_WEIGHT_ASSIGNMENT : receives
    GOVERNANCE_POLICY ||--o{ GOVERNANCE_DECISION : governs
    PROJECT ||--o{ GOVERNANCE_DECISION : considers
    GOVERNANCE_DECISION ||--|{ GOVERNANCE_ELECTORATE_ENTRY : snapshots
    PROJECT_PARTICIPANT ||--o{ GOVERNANCE_ELECTORATE_ENTRY : evaluated_for
    GOVERNANCE_DECISION ||--o{ GOVERNANCE_VOTE : versions
    GOVERNANCE_DECISION ||--o{ GOVERNANCE_RANDOM_DRAW : records
    PROJECT_PARTICIPANT ||--o{ GOVERNANCE_VOTE : casts
    PROJECT ||--o{ CONTRIBUTION : recognizes
    PROJECT_PARTICIPANT ||--o{ CONTRIBUTION : receives
    CONTRIBUTION ||--o{ CONTRIBUTION_SOURCE : based_on
    CONTRIBUTION_INPUT ||--o{ CONTRIBUTION_SOURCE : source
    SHARED_RESULT_ALLOCATION_LINE o|--o{ CONTRIBUTION_SOURCE : allocation_basis
    CONTRIBUTION_INPUT_VALUE o|--o{ CONTRIBUTION_SOURCE : allocated_from
    CONTRIBUTION_TYPE ||--o{ CONTRIBUTION : classifies
    CONTRIBUTION ||--o{ CONTRIBUTION_VALUATION : valued
    CONTRIBUTION o|--o{ CONTRIBUTION_LEDGER_ENTRY : posted
    CONTRIBUTION_INPUT ||--o| RESOURCE_PROVISION : describes
    CONTRIBUTION_INPUT ||--o| IP_PROVISION : describes
    PROJECT ||--o{ DELEGATION : scopes
    PROJECT_PARTICIPANT ||--o{ DELEGATION : delegates
    USER ||--o{ DELEGATION : receives
    USER ||--o{ AUDIT_EVENT : acts
    DELEGATION o|--o{ AUDIT_EVENT : authorizes
    WORKSPACE ||--o{ WORKSPACE_ROLE_ASSIGNMENT : grants
    WORKSPACE_MEMBER ||--o{ WORKSPACE_ROLE_ASSIGNMENT : receives
    WORKSPACE_ROLE ||--o{ WORKSPACE_ROLE_ASSIGNMENT : assigned
    PROJECT_ROLE ||--o{ PROJECT_ROLE_PERMISSION : maps
    PERMISSION ||--o{ PROJECT_ROLE_PERMISSION : grants
    WORKSPACE_ROLE ||--o{ WORKSPACE_ROLE_PERMISSION : maps
    PERMISSION ||--o{ WORKSPACE_ROLE_PERMISSION : grants
~~~

Диаграмма показывает основные связи; дополнительные проверки принадлежности одного Project и Workspace выполняются составными FK или иными ограничениями целостности.

## 12. Контроль мультитенантной целостности

Одних одиночных FK недостаточно для защиты от ошибочной связи сущностей разных проектов.

Требование: связи между проектными сущностями должны проверять совпадение project_id. В физической модели это может быть реализовано:
- составными уникальными ключами и составными FK, включающими project_id;
- либо эквивалентными ограничениями БД и транзакционными проверками.

Проверять как минимум:
1. AgreementParty → ProjectParticipant;
2. AgreementVersion → Agreement;
3. AgreementContributionRule → AgreementVersion;
4. ContributionInput → ProjectParticipant, AgreementContributionRule и ContributionType;
5. ContributionInputValue → ContributionInput;
6. MeasurementRecord → ContributionInput и MethodVersion;
7. WorkLog → WorkItem и ProjectParticipant;
8. Evidence → ContributionInput / MeasurementRecord в соответствующей таблице-связи;
9. Acceptance → ContributionInput и принимающий ProjectParticipant;
10. ContributionSource → Contribution и ContributionInput;
11. ContributionValuation → Contribution и AgreementVersion;
12. LedgerEntry → Project, ProjectParticipant и Contribution;
13. Delegation → Project и delegating ProjectParticipant;
14. AuditEvent → соответствующий Workspace/Project и Delegation, если применимо.
15. WORK_LOG_MEASUREMENT → WorkLog и MeasurementRecord одного Project и одного ProjectParticipant; ProjectParticipant у MeasurementRecord определяется через его ContributionInput.
16. Если WorkLog участвует в WORK_LOG_MEASUREMENT, его contribution_input_id обязателен и должен совпадать с MeasurementRecord.contribution_input_id. WorkLog и ContributionInput должны иметь одинаковые Project и ProjectParticipant; ContributionInput и MeasurementRecord должны совпадать по FK.
17. included_quantity в WORK_LOG_MEASUREMENT выражается в WorkLog.unit. При частичном распределении сумма included_quantity по одному WorkLog не превышает WorkLog.quantity. NULL означает полное включение WorkLog в одну MeasurementRecord; при наличии такой строки другие WORK_LOG_MEASUREMENT для этого WorkLog запрещены.
18. MEASUREMENT_EVIDENCE → MeasurementRecord и Evidence одного Project; Project определяется через ContributionInput измерения. supersedes_measurement_record_id, если указан, ведёт к MeasurementRecord того же ContributionInput; UNIQUE(supersedes_measurement_record_id) исключает разветвление истории измерений.
19. WORK_LOG.created_by_user_id должен совпадать с User его ProjectParticipant; в MVP делегированное создание WorkLog не допускается. WORK_LOG_REVISION → WorkLog и фактический USER-автор изменения; changed_by_user_id для UPDATE/CANCEL до блокировки совпадает с created_by_user_id; снимок previous_values должен позволять восстановить прежние значения до изменения.
20. WORK_LOG_CORRECTION → исходная WorkLog и, для REPLACE, новая WorkLog того же Project и ProjectParticipant. replacement_work_log_id допускает NULL только для CANCEL; исходная запись не удаляется. corrected_by_user_id совпадает с created_by_user_id исходной WorkLog; source_work_log_id должен ссылаться на заблокированную ACTIVE запись. UNIQUE(source_work_log_id) и UNIQUE(replacement_work_log_id) исключают разветвление цепочки.
21. PROJECT_STATUS_TRANSITION → Project, actor и optional ProjectDecision/GovernanceDecision одного Project; from_status/to_status должны соответствовать разрешённому переходу.
22. SELF_ATTESTATION → ContributionInput и ProjectParticipant одного Project; attested_by_user_id должен соответствовать пользователю ProjectParticipant; audited_by_user_id не должен соответствовать тому же ProjectParticipant.
23. SHARED_RESULT_ALLOCATION → WorkItem, AgreementVersion и Project одного Project; allocation lines → ContributionInput/ProjectParticipant того же Project.
24. CONTRIBUTION_SOURCE с allocation_line_id → AllocationLine и Contribution одного Project и того же ProjectParticipant/ContributionInput.

Изоляция Workspace должна обеспечиваться не только фильтрами интерфейса, но и обязательной проверкой контекста при чтении и изменении данных.

## 13. Решения по ER-01—ER-22

Ниже зафиксированы решения логического уровня. Они не заменяют последующее уточнение бизнес-правил и физической реализации.

| Код | Решение | Статус и основание |
|---|---|---|
| ER-01 | Повторное вступление в Workspace или Project должно сохранять отдельные периоды членства/участия. Исторические строки не реактивируются и не перезаписываются. Одновременно допускается не более одной активной записи для пары User + Workspace или User + Project. | Зафиксировано для логической модели; физически потребуется условная уникальность активной строки либо эквивалентный механизм. |
| ER-02 | AgreementParty в текущем контуре ссылается на ProjectParticipant. Стороны, не являющиеся участниками Project, не вводятся без конкретного сценария. | Ограничение MVP; при необходимости сторон-организаций или внешних контрагентов модель сторон расширяется отдельно. |
| ER-03 | Для одной пары AgreementVersion + ContributionType действует не более одного AgreementContributionRule. | Зафиксировано. Добавить UNIQUE(agreement_version_id, contribution_type_id). Несколько методик внутри одного правила должны быть представлены параметрами/этапами самого правила, а не неоднозначными дублями. |
| ER-04 | ContributionInput без AgreementContributionRule разрешён как регистрация сырого факта. До появления применимого правила запрещены MeasurementRecord, VerificationRecord, Acceptance и создание Contribution на основании этого факта. | Зафиксировано: регистрация факта не означает измерения, принятия или признания; отдельная настройка Project для разрешения сырого факта не требуется. |
| ER-05 | Частичное признание исходного факта допускается. | Зафиксировано. ContributionSource хранит allocated_value и unit; сумма распределений по одному ContributionInput не должна превышать признанную исходную величину в той же единице. Для неколичественных фактов допускается NULL. |
| ER-06 | Один Contribution не объединяет основания разных ContributionType или разных ProjectParticipant. | Зафиксировано как ограничение целостности. Несколько ContributionInput одного типа и одного участника могут быть источниками одного Contribution, если единицы и смысл совместимы по правилу. |
| ER-07 | История ContributionValuation сохраняется; статус не должен смешивать жизненный цикл записи с её утверждением. | Зафиксировано: ACTIVE/SUPERSEDED/WITHDRAWN описывают жизненный цикл неизменяемой оценки. ACTIVE не означает утверждение. Универсальный workflow утверждения не входит в MVP; если он требуется, его условия прямо задаются AgreementContributionRule. Пересмотр допускает supersedes только при совпадающих valuation_basis и currency_or_unit. |
| ER-08 | Исправление Ledger выполняется только отдельной LedgerCorrection: обязательное сторно исходной записи и необязательная заменяющая запись. Произвольные ручные LedgerEntry без допустимого основания в MVP запрещены. | Зафиксировано: исходная запись не редактируется; корректировка обязательна к аудиту и связывает исходную, сторнирующую и, при наличии, заменяющую записи. |
| ER-09 | Балансы разделяются по ProjectParticipant, виду остатка, unit и currency. Автоматическое суммирование разных единиц и валют запрещено. | Зафиксировано. Пересчёт возможен только по отдельному согласованному правилу с сохранением исходной величины и использованного курса/методики. |
| ER-10 | Evidence хранит метаданные и ссылку/указатель на содержимое; бинарные файлы не хранятся непосредственно в строке Evidence. | Зафиксирована гибридная модель: в MVP — защищённый внешний URI/ключ; модель допускает будущее собственное хранилище. Метаданные включают provider, URI/key, filename, MIME, size и checksum. Доступ к метаданным и содержимому проверяется отдельно; сам URI не предоставляет доступ. |
| ER-11 | WorkLogMeasurement связывает WorkLog и MeasurementRecord отношением M:N; included_quantity задаёт включённое в измерение количество работы. | Зафиксировано. Для пары work_log_id + measurement_record_id действует UNIQUE; частичные части одной пары агрегируются в included_quantity. |
| ER-12 | MeasurementEvidence связывает MeasurementRecord и Evidence отношением M:N. | Зафиксировано. Связь относится к доказательству результата измерения и не заменяет ContributionInputEvidence. |
| ER-13 | VerificationRecord хранит полный набор атрибутов и неизменяемую историю проверок. | Зафиксировано. Повторная проверка — новая запись с supersedes_verification_id; Verification не подменяет Acceptance. |
| ER-14 | ProjectProcessProfileVersion необязателен при создании Project, но обязателен до первого ContributionInput. | Зафиксировано. При создании ContributionInput фиксируется действующая версия профиля; перевод процесса остаётся явной аудируемой операцией. |
| ER-15 | Для сторно используется только CONTRIBUTION_LEDGER_CORRECTION; reverses_entry_id в CONTRIBUTION_LEDGER_ENTRY не используется. | Зафиксировано. Correction связывает исходную, обязательную сторнирующую и необязательную заменяющую записи. |
| ER-16 | Balance разделяется по balance_type, unit/currency, Project и ProjectParticipant и восстанавливается из Ledger. | Зафиксировано. Перечень кодов balance_type не закрывается на логическом уровне; автоматическое объединение разных типов/единиц/валют запрещено. |
| ER-17 | WORK_LOG получает nullable FK на CONTRIBUTION_INPUT; если WORK_LOG участвует в WORK_LOG_MEASUREMENT, прямая связь обязательна и должна вести к тому же CONTRIBUTION_INPUT, что и MEASUREMENT_RECORD. | Зафиксировано. Один WorkLog связан максимум с одним ContributionInput; один ContributionInput может объединять несколько WorkLog. Для WorkLog без прямой связи WORK_LOG_MEASUREMENT запрещён. |
| ER-18 | Исправление WORK_LOG использует историю WORK_LOG_REVISION до блокировки и отдельную WORK_LOG_CORRECTION после блокировки. | Зафиксировано: до первой downstream-записи автор может исправлять/отменять WorkLog с аудитом; после блокировки — только REPLACE/CANCEL с обязательной причиной. Физическое удаление и автоматическое переписывание связанных результатов запрещены. |
| ER-19 | WorkLogCorrection запускает обязательный пересмотр всех затронутых downstream-результатов, а не только измерения. | Зафиксировано: новые VerificationRecord, MeasurementRecord, Acceptance, Contribution и ContributionValuation связываются с предыдущими версиями; учётное влияние исправляется через LedgerCorrection. Для каждой применимой стадии фиксируется изменение либо обоснованное отсутствие изменения; review обязателен к закрытию. |
| ER-20 | Результат downstream review нормализован по каждой стадии; пересекающиеся review сериализуются. | Зафиксировано: WORK_LOG_CORRECTION_REVIEW_ITEM фиксирует каждую текущую эффективную исходную запись, решение, обоснование и замену; исторические superseded/withdrawn записи и уже сторнированные LedgerEntry не создают повторных items. Для стадий без текущих эффективных записей используется NOT_APPLICABLE или NO_EXISTING_RESULT. Один ContributionInput и любой зависимый downstream-объект не могут одновременно входить в два открытых review. |
| ER-21 | GovernancePolicy задаёт проектные категории и допуск; ядро не вводит автоматическое исключение по конфликту интересов. | Зафиксировано: универсального каталога категорий нет; любые специальные ограничения должны быть явно заданы в policy decision_rules и отражены в GovernanceElectorateEntry. |
| ER-22 | ContributionValuation имеет отдельный lifecycle, не смешанный с утверждением оценки. | Зафиксировано: ACTIVE/SUPERSEDED/WITHDRAWN; ACTIVE означает текущую зафиксированную оценку, но не approval. Универсальный approval workflow вне MVP; supersedes допускается только при совпадении basis и unit/currency. |

### 13.1. Уточнения к ограничениям сущностей

1. WORKSPACE_MEMBER: допускаются несколько исторических периодов для одного User в одном Workspace; не более одного активного периода.
2. PROJECT_PARTICIPANT: допускаются несколько исторических периодов для одного User в одном Project; не более одного активного периода.
3. AGREEMENT_CONTRIBUTION_RULE: UNIQUE(agreement_version_id, contribution_type_id).
4. CONTRIBUTION_INPUT: project_id должен совпадать с Project его ProjectParticipant и AgreementContributionRule, если правило указано; contribution_type_id должен совпадать с типом правила. Отсутствие правила допускает только регистрацию сырого факта; последующие стадии блокируются до появления применимого правила.
5. MEASUREMENT_RECORD: всегда относится к одному CONTRIBUTION_INPUT и одной METHOD_VERSION. При пересмотре создаётся новая запись с nullable supersedes_measurement_record_id; обе записи относятся к одному CONTRIBUTION_INPUT, прежняя получает статус SUPERSEDED, а UNIQUE(supersedes_measurement_record_id) запрещает разветвление цепочки.
6. VERIFICATION_RECORD: verified_by_participant_id относится к тому же Project, что и ContributionInput.
7. ACCEPTANCE: decided_by_participant_id относится к тому же Project; участник не может принимать собственный ContributionInput.
8. CONTRIBUTION_SOURCE: Contribution и ContributionInput должны иметь одинаковые Project, ProjectParticipant и ContributionType. Для количественного/денежного распределения contribution_input_value_id указывает на конкретный ContributionInputValue того же ContributionInput; для качественного основания он NULL. Unit/currency должны совпадать с выбранным исходным значением; суммарное распределение не превышает исходное значение. Контроль выполняется транзакционно с блокировкой ContributionInputValue. Для одного ContributionInput допускаются несколько строк распределения.
9. WORK_LOG: nullable contribution_input_id, если указан, должен ссылаться на ContributionInput того же Project и ProjectParticipant. Если существует WORK_LOG_MEASUREMENT, contribution_input_id обязателен и равен contribution_input_id связанного MeasurementRecord; иначе связь с измерением запрещена. created_by_user_id совпадает с User его ProjectParticipant; делегированное создание в MVP запрещено. Физическое удаление запрещено. До блокировки UPDATE/CANCEL разрешён только автору с записью WORK_LOG_REVISION; после блокировки требуется WORK_LOG_CORRECTION.
10. WORK_LOG_REVISION: changed_by_user_id совпадает с created_by_user_id исходной WORK_LOG; previous_values позволяет восстановить значения до изменения. Каждое изменение выполняется атомарно с записью ревизии.
11. WORK_LOG_CORRECTION: source_work_log_id ссылается на заблокированную ACTIVE WORK_LOG; corrected_by_user_id совпадает с created_by_user_id исходной записи. Для REPLACE replacement_work_log_id обязателен и указывает на новую WORK_LOG того же Project, ProjectParticipant и contribution_input_id; created_by_user_id новой записи совпадает с автором исходной. Для CANCEL replacement_work_log_id равен NULL. UNIQUE(source_work_log_id) и UNIQUE(replacement_work_log_id) исключают разветвление цепочки. CANCELLED и SUPERSEDED терминальны; блокировка — вычисляемое условие, не отдельный статус. Downstream-сущности и WORK_LOG_MEASUREMENT не изменяются автоматически.
12. CONTRIBUTION_VALUATION: AgreementVersion, если указана, должна относиться к тому же Project, что и Contribution.
13. CONTRIBUTION_LEDGER_ENTRY: ProjectParticipant и Contribution, если он указан, должны принадлежать указанному Project. contribution_id допускает NULL для корректирующей записи; при отсутствии Contribution обязательны reason и source_reference. Связь сторно/замены хранится только в CONTRIBUTION_LEDGER_CORRECTION.
14. EVIDENCE и строки связей с ContributionInput/MeasurementRecord должны иметь совпадающий Project.
15. VERIFICATION_RECORD.supersedes_verification_id и ACCEPTANCE.supersedes_acceptance_id, если указаны, должны ссылаться на запись того же ContributionInput; UNIQUE по каждому supersedes-FK исключает разветвление истории.
16. CONTRIBUTION.supersedes_contribution_id, если указан, должен ссылаться на Contribution того же Project, ProjectParticipant и ContributionType; UNIQUE(supersedes_contribution_id) исключает разветвление. Предыдущая версия получает SUPERSEDED.
17. CONTRIBUTION_VALUATION.status ∈ {ACTIVE, SUPERSEDED, WITHDRAWN}. Содержание оценки неизменяемо. Новая оценка и перевод предыдущей в SUPERSEDED выполняются атомарно; WITHDRAWN — аудируемый отзыв без замены. ACTIVE не означает утверждение. CONTRIBUTION_VALUATION.supersedes_valuation_id, если указан, должен ссылаться на оценку того же Contribution либо непосредственно предыдущей версии Contribution; currency_or_unit и valuation_basis должны совпадать. При изменении basis или currency/unit создаётся отдельная серия без supersedes. UNIQUE(supersedes_valuation_id) исключает разветвление серии оценок.
18. WORK_LOG_CORRECTION с ненулевым contribution_input_id открывает обязательный downstream review; каждый текущий эффективный downstream-результат и каждая из шести стадий покрываются WORK_LOG_CORRECTION_REVIEW_ITEM. Исторические superseded/withdrawn записи и уже сторнированные LedgerEntry остаются в истории, но не создают повторных review items. Для стадии без текущих эффективных записей используется один item NOT_APPLICABLE или NO_EXISTING_RESULT. Review закрывается только после фиксации решений по всем items. Пока review открыт, затронутые downstream-результаты отображаются как review_pending, а обычные downstream-операции блокируются по полному dependency closure. WorkLogCorrection без ContributionInput имеет downstream_review_status=NOT_APPLICABLE, без review items и без reviewed_by_user_id/reviewed_at. Для закрытого review обязательны reviewed_by_user_id и reviewed_at.
19. WORK_LOG_CORRECTION_REVIEW_ITEM: source FK должен указывать на текущую эффективную запись стадии; superseded/withdrawn источники и уже сторнированные LedgerEntry недопустимы. Для Ledger текущими эффективными считаются исходные или заменяющие LedgerEntry, чьё влияние остаётся в текущем net balance; исходная запись, компенсированная LedgerCorrection, и её reversal leg не рассматриваются повторно, replacement leg остаётся текущим до следующей коррекции. stage_code соответствует ровно одной typed source/replacement паре. При decision=NULL item либо ссылается на одну исходную запись без replacement FK, либо является stage-level item без source/replacement FK. Для REVISED обязателен source и replacement соответствующего типа; replacement должен ссылаться на source через supersedes-FK, а для LEDGER — LedgerCorrection.source_entry_id должен совпадать с source_ledger_entry_id. Для NO_CHANGE_REQUIRED обязателен source, replacement отсутствует, rationale обязателен. Для NOT_APPLICABLE и NO_EXISTING_RESULT все source/replacement FK отсутствуют; rationale обязателен для NOT_APPLICABLE. Каждая текущая эффективная downstream source record включается в один item review; исторические superseded/withdrawn версии и уже сторнированные LedgerEntry не включаются повторно. Если текущих эффективных записей по стадии нет, создаётся один stage-level item. reviewed_by_user_id и reviewed_at обязательны при decision != NULL. Решение item после фиксации неизменно.
20. Открытие review атомарно фиксирует полный транзитивный dependency closure: исходный ContributionInput и его WorkLog, все downstream-записи, затронутые Contribution/ContributionSource, их ContributionValuation и LedgerEntry, а также все sibling ContributionInput, входящие в затронутые Contribution. Обычные downstream-записи и операции блокируются по всему closure, включая действия через sibling ContributionInput и изменения общих Contribution/Valuation/Ledger. Один ContributionInput и любой зависимый source downstream-объект могут входить не более чем в один открытый review. Создание WorkLogCorrection с пересекающейся областью блокируется до закрытия существующего review; проверка пересечения, фиксация closure и создание review выполняются в одной сериализуемой транзакции.
21. Для WORK_LOG_CORRECTION_REVIEW_ITEM ровно одна source-FK пары stage_code должна быть заполнена для решений REVISED/NO_CHANGE_REQUIRED; соответствие stage_code и FK: MEASUREMENT → measurement_record, VERIFICATION → verification_record, ACCEPTANCE → acceptance, CONTRIBUTION → contribution, VALUATION → contribution_valuation, LEDGER → ledger_entry. Все source-FK других стадий NULL. Для REVISED заполнена ровно одна replacement-FK той же стадии (для LEDGER — ledger_correction_id), остальные replacement-FK NULL. Для decision=NULL допустим либо один source-FK и нулевые replacement-FK, либо нулевые source/replacement FK для stage-level item. Для NOT_APPLICABLE/NO_EXISTING_RESULT все source/replacement FK NULL. Логический source_record_identity — пара (stage_code, PK исходной записи), а не отдельное хранимое поле; он уникален в пределах WorkLogCorrection. Для каждой стадии допускается не более одного stage-level item без source FK. Глобальная блокировка source_record_identity и dependency closure между открытыми review обеспечивается сериализуемой серверной транзакцией.
### 13.2. Дополнительные проектные уточнения ER-23—ER-25

| Код | Уточнение | Статус |
|---|---|---|
| ER-23 | История статусов Project выделяется в PROJECT_STATUS_TRANSITION; текущий Project.status остаётся оперативным состоянием. | Проектное решение логического уровня; ACL для переходов ACTIVE/PAUSED/FORMING и полный набор guard conditions открыты. |
| ER-24 | Предварительное самоудостоверение самопилота хранится отдельно от VerificationRecord и Acceptance и не создаёт Contribution/Ledger. | Проектное решение логического уровня; точная команда, permission и runtime-реализация не утверждены. |
| ER-25 | Ручное распределение общей ценности результата моделируется через SHARED_RESULT_ALLOCATION и SHARED_RESULT_ALLOCATION_LINE; ContributionSource может ссылаться на строку распределения. | Предложение логической структуры; физические ограничения, транзакционная команда и окончательное место договорного правила остаются открытыми. |

## 14. Минимальный ACL — сущности и ограничения

### 14.1. Независимые отношения участия

WORKSPACE_MEMBER и PROJECT_PARTICIPANT независимы. ProjectParticipant не обязан ссылаться на WorkspaceMember. Для каждой сущности допускается история периодов членства/участия; активная запись для одной пары User + Workspace/Project может быть только одна.

### 14.2. Несколько Founder

Несколько ProjectParticipant могут одновременно иметь роль Founder через PROJECT_ROLE_ASSIGNMENT. Единственный owner_user_id в PROJECT не вводится. Ни один Founder не может единолично назначить или снять другого Founder. Изменение состава Founder проводится по коллективной процедуре, заданной GovernancePolicy; решение ACL-01 закрыто в CLM_ACCESS_MODEL.md.

### 14.3. DELEGATION

- delegation_id — PK;
- project_id — FK → PROJECT;
- delegator_participant_id — FK → PROJECT_PARTICIPANT;
- delegate_user_id — FK → USER;
- permission_code — конкретное разрешённое действие;
- object_type, object_id — необязательное ограничение типа/экземпляра объекта;
- valid_from, valid_to;
- status, created_at, revoked_at;
- reason;
- created_by_user_id — FK → USER.

Делегирование ограничено действием, объектом и сроком, может быть отозвано и не допускает субделегирования в MVP. Делегирование регистрации не передаёт право приёмки, признания, оценки или изменения Ledger.

### 14.4. Авторство ContributionInput

ContributionInput хранит project_participant_id — участника, которому относится факт, и submitted_by_user_id — фактического автора регистрации. Если User автора не совпадает с User участника, требуется действующая Delegation с permission contribution_input.create_for_other.

### 14.5. Приёмка и конфликт интересов

VERIFICATION_RECORD хранит verified_by_participant_id и verified_by_user_id; проверка не равна приёмке и не создаёт Contribution. ACCEPTANCE хранит decided_by_participant_id и decided_by_user_id. Самоприёмка запрещена по ProjectParticipant. Совмещение Contributor и Reviewer допускается для приёмки вкладов других участников. Делегирование приёмки в MVP не поддерживается.

### 14.6. Роли Workspace и разрешения

WORKSPACE_ROLE:
- workspace_role_id — PK;
- code — уникальный код;
- name;
- description.

WORKSPACE_ROLE_ASSIGNMENT:
- workspace_role_assignment_id — PK;
- workspace_member_id — FK → WORKSPACE_MEMBER;
- workspace_role_id — FK → WORKSPACE_ROLE;
- valid_from, valid_to;
- assigned_by_user_id — FK → USER.

PERMISSION:
- permission_id — PK;
- code — уникальный код;
- description;
- scope_type — WORKSPACE, PROJECT или BOTH; BOTH допустим только для явно cross-scope permissions, в текущем MVP — audit.view.

PROJECT_ROLE_PERMISSION связывает PROJECT_ROLE и PERMISSION; WORKSPACE_ROLE_PERMISSION связывает WORKSPACE_ROLE и PERMISSION. Обе таблицы имеют составной PK из двух FK. Для MVP допустим централизованный, версионируемый конфигурационный mapping role code → permission code; произвольный policy engine не требуется.

Workspace Administrator не получает автоматического доступа к деловым данным Project.

### 14.7. AUDIT_EVENT

- audit_event_id — PK;
- workspace_id — FK → WORKSPACE, nullable;
- project_id — FK → PROJECT, nullable;
- actor_user_id — FK → USER;
- action_code;
- object_type, object_id;
- occurred_at;
- result;
- denial_reason — nullable;
- delegation_id — FK → DELEGATION, nullable;
- context_reference — nullable.

Для делегированной операции фиксируется фактический actor_user_id и delegation_id. Изменение/отзыв ролей и Delegation аудируется. Неизвестное или истёкшее основание доступа трактуется как отсутствие разрешения.

### 14.8. Серверные ограничения доступа

1. WorkspaceMember не даёт автоматического доступа ко всем Project Workspace.
2. ProjectParticipant даёт только базовую связь с конкретным Project; бизнес-операции требуют permission.
3. Agreement-доступ проверяется по AgreementParty либо явно разрешённому проектному доступу.
4. Создание ContributionInput от имени другого участника требует Delegation.
5. Проверка факта требует contribution_input.verify. Приёмка проверяет acceptance.decide и запрет самоприёмки.
6. Доступ к Evidence проверяется отдельно для метаданных и содержимого.
7. Platform Operator не получает автоматических деловых полномочий.

### 14.9. Ограничения обычных решений проекта

1. PROJECT_DECISION и PROJECT_DECISION_PARTICIPANT относятся к одному Project.
2. Зафиксированное решение неизменяемо; изменение оформляется новой записью с ссылкой на предыдущее решение.
3. Подтверждение участника фиксирует ознакомление/позицию, но не является голосом и не заменяет GovernanceDecision.
4. Решение, меняющее Agreement, требует отдельной AgreementVersion.

## 14.10. Ограничения профилей глубины

1. PROJECT_PROCESS_PROFILE_VERSION относится ровно к одному Project; profile_code ограничен BASIC, EXTENDED, FULL.
2. При создании ContributionInput фиксируется действующая версия профиля через CONTRIBUTION_INPUT_PROFILE_ASSIGNMENT.
3. Исторические назначения одного ContributionInput не пересекаются; одновременно действует не более одного назначения.
4. Перевод процесса на новую версию — явная аудируемая операция; изменение текущей версии Project не меняет начатые процессы.
5. BASIC запрещает MEASUREMENT_RECORD; EXTENDED и FULL допускают его только при требовании применимого правила и наличии MethodVersion.
6. CONTRIBUTION_VALUATION допускается только если все source ContributionInput имеют историческую ProfileAssignment FULL и есть договорное основание.
7. Для Contribution с несколькими источниками valuation_required должен совпадать во всех применимых AgreementContributionRule; конфликт блокирует оценку и завершение операции.
8. Для каждого источника проверяется его историческая ProfileAssignment, а не текущий Project profile.
9. AGREEMENT_CONTRIBUTION_RULE не может требовать этап, недоступный текущему профилю.
10. Профиль не заменяет AgreementContributionRule и не создаёт прав доступа.

## 14.11. Ограничения Governance

1. GOVERNANCE_POLICY, GOVERNANCE_DECISION и VOTING_WEIGHT_ASSIGNMENT должны относиться к одному и тому же Project через проверяемые связи.
2. GovernanceDecision фиксирует конкретную версию GovernancePolicy; результат нельзя пересчитать по более поздней версии.
3. GovernanceVote и GovernanceDecision должны относиться к одному Project.
4. При открытии решения система проверяет действующее на этот момент VotingWeightAssignment и допуск участника к типу решения; они фиксируются в GovernanceElectorateEntry. При подаче или изменении голоса сервер проверяет только неизменяемый снимок со статусом ELIGIBLE и берёт вес из него, не перечитывая текущее назначение.
5. applied_weight фиксируется в GovernanceVote и не обновляется при изменении назначения веса.
6. Назначение веса, изменение политики и действия с голосованием фиксируются в AuditEvent.
7. Вес голоса не выводится из Contribution, ContributionValuation, Ledger, акций или иных финансовых сущностей автоматически.
8. GovernanceVote не заменяет Acceptance и не отменяет запрет самоприёмки.
9. Раунды голосования различаются round_no; голоса предыдущего раунда не переносятся в новый и не участвуют в его подсчёте.
10. Все раунды одного GovernanceDecision используют один снимок GovernanceElectorateEntry и один общий voting_deadline.

## 15. Итог логической проверки перед физическим проектированием

Ранее выделенные вопросы закрыты для текущей логической модели:

1. **Факт без правила:** ContributionInput разрешён как сырой факт. До появления применимого AgreementContributionRule запрещены измерение, Acceptance и создание Contribution; ретроактивное признание не выполняется.
2. **Корректировка Ledger:** отдельная неизменяемая LedgerCorrection обязательно создаёт сторно исходной записи и при необходимости заменяющую запись. Произвольные ручные проводки в MVP запрещены.
3. **Хранение Evidence:** гибридная модель; MVP использует защищённый внешний URI/ключ, метаданные включают provider, URI/key, filename, MIME, size и checksum; доступ к метаданным и содержимому проверяется отдельно. Архитектура допускает собственное хранилище в будущем.
4. **Стороны Agreement:** в MVP — физические лица через ProjectParticipant. LegalEntity и стороны-организации отложены; предусмотрена возможность расширения.
5. **G16 — переголосование:** каждый раунд имеет round_no; голоса предыдущих раундов сохраняются, но не переносятся и не учитываются в новом. Все ELIGIBLE участники могут голосовать заново. Снимок электората и общий исходный voting_deadline остаются неизменными; подсчёт ведётся по текущему раунду. При недостижении кворума к общему дедлайну решение закрывается без победителя.
6. **ACL-01 — изменение состава Founder:** один Founder не может единолично назначить или снять другого; изменение состава требует коллективной процедуры по GovernancePolicy. ACL-01…ACL-11 закрыты в Access Model.
7. **Downstream review после WorkLogCorrection:** для связанного ContributionInput обязателен пересмотр каждой текущей эффективной downstream-записи и явное покрытие всех шести стадий; исторические версии и уже сторнированные LedgerEntry не создают повторных items. Новые результаты версионируются через supersedes-связи, Ledger исправляется через LedgerCorrection, а закрытие review требует полного stage-by-stage итога.
8. **Границы расчётного контура:** Ledger и Balance сохраняют внутреннюю историю и производное представление остатков. Платежи, банковские операции, выплаты, погашения, конвертации и реинвестирование не входят в MVP; SettlementPolicy, Settlement, Conversion и ProjectValuation остаются будущими концепциями.
9. **Логические типы данных:** JSON-поля определены как логические JSON object; конкретный физический тип и механизм валидации не привязаны к SQLite или иной СУБД.

Сквозная проверка Domain Model, ER Model, Scenario Validation, Access Model, MVP Scope и Process Depth Spec завершена. Известных противоречий, блокирующих логическое закрытие текущего MVP, не осталось. Намеренно открытыми остаются перечень balance_type, будущий экономический контур, возможное отдельное утверждение оценки по договорённости и расширение на юридические лица. Эти вопросы не блокируют текущую логическую модель и не считаются решениями о физической реализации.

Физическая модель, DDL и миграции не входят в эту редакцию. Переход к ним требует отдельного решения.


### 14.12. Утверждённые дополнения к логической ACL-модели

Пользователь принял ACL-AUD-01…ACL-AUD-12 целиком. В логическую модель включаются следующие дополнительные permissions:
- `delegation.manage` (PROJECT);
- `evidence.upload` (PROJECT);
- `measurement.evidence.attach` (PROJECT);
- `audit.view` (WORKSPACE и PROJECT; scope конкретного запроса обязателен);
- `workspace.role.assign` (WORKSPACE);
- `project.restore` (PROJECT);
- `project.export` (PROJECT).

Сохраняются без изменения назначения `evidence.attach_own`, `evidence.view`, `ledger.adjust`, `project.participant.manage`, `project.role.assign`, `project.archive`. Отдельные `evidence.metadata.view`, `contribution.view`, `valuation.view`, WorkLogCorrection read и LedgerCorrection read permissions не вводятся.

Правила:
1. Delegation создаётся/отзывается только при `delegation.manage`; делегируются только передаваемые полномочия в собственном Project/object/time scope; self-delegation, self-escalation и субделегирование запрещены.
2. Evidence metadata читается через разрешённый parent object или операцию управления Evidence; бинарное содержимое требует `evidence.view`. Upload и две операции attach разделены: `evidence.upload`, `evidence.attach_own`, `measurement.evidence.attach`.
3. `audit.view` ограничен конкретным Workspace или Project. Чтение и экспорт журнала аудируются; Platform Operator не получает деловой доступ автоматически.
4. WorkLog history и LedgerCorrection read наследуются от разрешённого чтения родительского объекта; после выхода из Project own history недоступна, факты сохраняются.
5. Системная Ledger posting при recognition является частью `contribution.recognize`; пользовательский `ledger.adjust` разрешает только LedgerCorrection, не произвольный CRUD LedgerEntry.
6. Workspace membership и Project participation независимы. Назначение WorkspaceRole требует `workspace.role.assign`; ProjectRole — `project.role.assign`; членство/участие управляется отдельными permissions.
7. Archive/restore/export разделены: `project.archive`, `project.restore`, `project.export`. Retention — отдельная административная процедура, не обычный пользовательский permission.
8. Role seed mapping следует утверждённым границам ACL-AUD-11; отсутствующие фактические role.code и полный список grants должны быть подтверждены отдельно. Consultant не получает автоматических grants.
9. Неизвестное основание, permission или scope означает отказ. Изменения ролей, Delegation, audit read/export и lifecycle actions аудируются.
10. Создание Workspace/Project и изменение их метаданных не получают permission автоматически: исходный каталог таких полномочий не содержит; команды остаются закрыты до отдельного решения.

Добавлена предметная сущность WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT для назначения и истории Reviewer. Каталог предметных таблиц увеличивается с 51 до 52; permission codes не меняются.


## 22. Уточнения ER после утверждения ACL open decisions

- VerificationRecord: self-verification запрещена. `verified_by_participant_id` не может совпадать с `ContributionInput.project_participant_id`; проверка по идентификаторам ProjectParticipant выполняется в domain command.
- WorkLogCorrection: существующая модель фиксирует `corrected_by_user_id` как User автора исходной WorkLog. Этот Actor и владелец исходной WorkLog не могут быть назначенным Reviewer, `reviewed_by_user_id` или Actor решения review item.
- WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT хранит назначение, отзыв и замену Reviewer на конкретной Correction. Review lifecycle и items остаются в существующих сущностях; новые permission codes не добавляются.


#### PD-12 MVP scope clarification — one scalar pool per WorkItem

For the MVP, one WorkItem represents at most one scalar shared-result allocation pool at a time. A pool has exactly one agreed `total_value` and one `unit_or_currency`; every AllocationLine in that allocation version uses that same unit/currency. A WorkItem must not contain multiple independently allocated components, mixed units/currencies or separate value roles within one Allocation.

If a deliverable contains distinct components that require independent allocation (including components with different units/currencies or different value semantics), each component is represented by a separate WorkItem and receives its own Allocation/version series. A parent/grouping relation between such WorkItems is not introduced by this PD-12 decision and remains outside this MVP scope.

Allocation versioning remains allowed: the scalar-pool restriction is not a one-row-ever restriction. A revised allocation for the same WorkItem is a new version in the same series; only one effective CONFIRMED allocation set may cover that WorkItem/result at a time. Historical versions remain immutable. This rule does not decide the still-open handling of partial recognition/carry-forward or the exact storage of the Agreement allocation rule.


## PD-12 MVP decision — scalar value source binding

**USER DECISION:** every SHARED_RESULT_ALLOCATION_LINE must reference one exact CONTRIBUTION_INPUT_VALUE belonging to its CONTRIBUTION_INPUT. Add mandatory contribution_input_value_id to AllocationLine and enforce ownership with a scoped composite FK/candidate key.

Reuse the existing CONTRIBUTION_INPUT_VALUE.value_role as the semantic discriminator. Add normalized allocation_value_role to AGREEMENT_CONTRIBUTION_RULE; when shared_result_allocation_required=TRUE it is mandatory. Each rule fixes exactly one allocation_value_role and one allocation_unit_or_currency. Every AllocationLine's referenced InputValue must match both. Do not introduce a parallel allocation-value-kind enum.

Qualitative-only ContributionInputs, and independent contractual allocation bases without a matching numeric ContributionInputValue, are outside PD-12 MVP. They may be supported only through a separately designed extension.

This binding allows recognition to retain the exact source and enforce both independent caps: active ContributionSource recognition cannot exceed AllocationLine.allocated_value or the referenced ContributionInputValue.value. It does not make Allocation a ContributionValuation or Ledger posting. DECIMAL precision/scale and DDL remain unapproved.


## PD-12 physical source and PT-03 binding decision

AGREEMENT_CONTRIBUTION_RULE gains normalized allocation_value_role (VARCHAR(64) ASCII, nullable when shared_result_allocation_required=FALSE; mandatory when TRUE). It reuses the existing CONTRIBUTION_INPUT_VALUE.value_role domain; no parallel enum is introduced. When allocation is enabled, the rule fixes one allocation_value_role and one allocation_unit_or_currency. Both are immutable with the AgreementVersion.

SHARED_RESULT_ALLOCATION_LINE gains mandatory contribution_input_value_id. Add candidate key UNIQUE(contribution_input_id, contribution_input_value_id) to CONTRIBUTION_INPUT_VALUES (the existing global PK remains). AllocationLine carries both contribution_input_id and contribution_input_value_id and uses composite FK (contribution_input_id, contribution_input_value_id) → contribution_input_values(contribution_input_id, contribution_input_value_id). This proves the exact numeric source belongs to the line's ContributionInput. Its value_role must equal the rule's allocation_value_role; its unit/currency must match the allocation pool. These cross-table semantic checks are command-level, not CHECK constraints.

PT-03 is not expanded. The existing Project serialization anchor is the first lock for every Allocation/AllocationLine/ContributionSource write. Then lock the referenced CONTRIBUTION_INPUT_VALUE using its already-approved typed resource, in the existing order Project → ContributionInput → ContributionInputValue → … . Allocation and AllocationLine are not added to the persistent typed lock whitelist. DRAFT edits and CONFIRM/revision commands are serialized by Project anchor; after CONFIRMED, Allocation and its lines are immutable and revisions create a new Allocation version. Contribution recognition locks the exact InputValue in the existing order and reads AllocationLine and active ContributionSource aggregates as current/locking reads under the same Project anchor. Direct writes bypassing these commands are prohibited.

The same Project anchor protects the separate aggregates: sum of lines ≤ Allocation.total_value; active recognition from a line ≤ line.allocated_value; active recognition from the referenced InputValue ≤ InputValue.value. The last two caps are independent. No new typed lock resource is needed for AllocationLine because it is immutable after confirmation and all mutations/recognition commands serialize on the Project anchor; its row is read after the anchor and InputValue locks.

This does not by itself close WorkLogCorrection dependency semantics for AllocationLine. If a WorkLogCorrection changes a downstream Measurement/ContributionInputValue basis used by an AllocationLine, correction handling must explicitly decide whether the Allocation is unaffected, requires review, or must be superseded. Until that semantic dependency is resolved, do not claim full PT-03 dependency closure for PD-12.


## PD-12 correction dependency — resolved

A WorkLogCorrection does not directly modify ContributionInputValue or Allocation/AllocationLine. WorkLog evidence correction and numeric InputValue amendment are separate operations. A numeric InputValue referenced by a CONFIRMED AllocationLine is immutable; a corrected value is a new InputValue and the old row remains historical.

Correction review discovers all AllocationLines referencing InputValues belonging to affected ContributionInputs. The Reviewer explicitly records whether the referenced InputValue remains valid. If valid, the Allocation remains unchanged. If invalidated, review cannot close until all affected effective CONFIRMED Allocations are superseded or withdrawn. Replacement Allocation versions must use valid InputValues and satisfy all three PD-12 caps. No automatic reallocation occurs. This decision is recorded as correction-level audit metadata, not a seventh review stage or a new PT-03 lock resource. All commands use the Project serialization anchor.


#### PD-12 allocation impact audit decision

The Reviewer allocation-impact decision is recorded in the existing append-only AUDIT_EVENT, not as a seventh ReviewItem stage and not in a new table. Emit one event per affected AllocationLine: `object_type='SHARED_RESULT_ALLOCATION_LINE'`, `object_id=<line_id>`, `project_id`, `actor_user_id=<reviewer>`, `context_reference='WLC:<work_log_correction_id>'`, `result='SUCCESS'`. `action_code` is exactly one of `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`. This event is the authoritative binary decision for that line. It is append-only; no rationale field is added because this decision records dependency validity, while existing correction reason and ReviewItem rationale remain unchanged.

Correction close is blocked if any discovered affected AllocationLine lacks a decision event, or if an `impact_detected` event exists and the affected effective CONFIRMED Allocation has not been superseded or withdrawn. Replacement/revision is performed through the PD-12 allocation command and audited separately. `context_reference` is a correlation key only, not a serialized payload.


## PD-12 WorkLogCorrection impact closure — transactional semantics

The affected AllocationLine set consists of effective CONFIRMED lines whose exact ContributionInputValue belongs to the full transitive WorkLogCorrection dependency closure, including sibling ContributionInputs reached through shared Contribution. Historical superseded/withdrawn Allocation versions and DRAFT allocations are excluded. Discovery occurs after Project anchor and PT-03 closure locks; close recomputes the set under current reads.

The existing persistent review lock on ContributionInput freezes the affected set: allocation create/edit/confirm/revise commands must reject ContributionInputs held by an active WorkLogCorrection review after taking Project anchor and existing PT-03 ContributionInput/InputValue locks. No Allocation/AllocationLine typed lock is added.

One append-only AuditEvent decision per Correction/AllocationLine pair is required. Same-decision retries are idempotent; opposite decisions are rejected. Missing decisions or an impact_detected event whose Allocation remains effective CONFIRMED block close. Close status, close AuditEvent and review-lock release are atomic. MySQL 8.4 two-session tests are required for allocation-before-review, review-before-allocation, decision race, supersession/close race and rollback.


## PD-12 correction-impact snapshot and remediation exception

The exact affected-line set is snapshotted at review-open through one system-authored append-only AuditEvent per discovered effective CONFIRMED AllocationLine, action_code `work_log_correction.allocation_source.discovered`. Reviewer decisions are separate events. The close command validates decision coverage against this immutable snapshot, not a recomputed current effective-allocation set.

Normal allocation create/edit/confirm/revise commands against a ContributionInput in an active correction closure are blocked. A narrowly scoped correction-remediation command is allowed only with the same correction_id and a prior `impact_detected` Reviewer decision for a discovered line. It may supersede/withdraw the affected effective Allocation and create a replacement version using valid InputValues. It acquires Project anchor and relevant PT-03 InputValue locks, verifies the correction and decision, and emits a separate allocation audit event. Replacement lines are not added to the original snapshot. Close requires every discovered line to have exactly one Reviewer decision and every impact-detected source Allocation to be no longer effective CONFIRMED.


## 18. PD-12 MVP — confirmed structural refinements

The following structural refinements are USER CONFIRMED for the MVP:
- Allocation series is identified by `(project_id, work_item_id)`; at most one effective CONFIRMED Allocation per WorkItem.
- `allocation_ratio` is not stored; a display ratio is derived from `allocated_value / total_value`.
- Remainder is not stored or carried forward; it is derived as `total_value - SUM(allocated_value)`. If full allocation is required, the remainder must be zero at confirmation.
- No unit/currency conversion or aliases are performed; rule, pool, line and exact source InputValue must match by exact code.
- SQLite stores exact decimal values as canonical TEXT and arithmetic is performed with Python Decimal, never SQLite REAL.

The permitted `value_role` codes, unit/currency catalogue and numeric magnitude/scale boundaries remain open. These decisions do not imply that the Allocation tables have been admitted to the current SQLite schema.
