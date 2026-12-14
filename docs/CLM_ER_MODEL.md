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
- UNIQUE(workspace_id, user_id) для модели без повторного членства; повторное вступление отражается изменением истории членства либо отдельной исторической моделью.
- Вопрос повторного вступления после выхода нужно решить до физической схемы. Если требуется несколько периодов членства, уникальность должна действовать на активную запись, а не на всю историю.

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

### 3.2. PROJECT_PARTICIPANT

| Поле | Ключ | Обязательность |
|---|---|---|
| project_participant_id | PK | Да |
| project_id | FK → PROJECT | Да |
| user_id | FK → USER | Да |
| status | — | Да |
| joined_at | — | Да |
| left_at | — | Нет |

Ограничение: один пользователь имеет не более одного текущего участия в одном проекте. История повторных периодов участия требует отдельного решения. Не удалять завершённые записи.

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

Ограничения:
- UNIQUE(agreement_id, project_participant_id, party_role), если одна сторона не может иметь несколько одинаковых ролей в одной договорённости.
- ProjectParticipant должен принадлежать тому же Project, что и Agreement.
- У Agreement должна быть как минимум одна сторона; число и виды сторон не ограничиваются моделью.

### 4.3. AGREEMENT_VERSION

- agreement_version_id — PK;
- agreement_id — FK → AGREEMENT;
- version_no;
- status;
- valid_from;
- valid_to;
- created_at;
- created_by_user_id — FK → USER;
- change_reason.

Ограничение: UNIQUE(agreement_id, version_no). Версия после вступления в силу не переписывается; изменения оформляются новой версией.

### 4.4. AGREEMENT_TERM

- agreement_term_id — PK;
- agreement_version_id — FK → AGREEMENT_VERSION;
- term_type;
- value;
- unit;
- parameters;
- description.

AGREEMENT_TERM хранит структурированные условия редакции. Конкретный формат параметров зависит от типа условия. Не следует превращать произвольный JSON в единственный способ хранения всех важных условий: ключевые связи должны быть нормализованы.

### 4.5. AGREEMENT_CONTRIBUTION_RULE — уточнение модели

Добавляется как связующая сущность между версией договорённости, типом вклада и методикой.

- agreement_contribution_rule_id — PK;
- agreement_version_id — FK → AGREEMENT_VERSION;
- contribution_type_id — FK → CONTRIBUTION_TYPE;
- method_version_id — FK → METHOD_VERSION, допускает NULL, если методика не требуется;
- measurement_required — признак необходимости измерения;
- acceptance_required — признак необходимости приёмки;
- valuation_required — признак необходимости оценки;
- rule_parameters — дополнительные параметры правила.

Ограничения:
- Правило принадлежит одной версии Agreement.
- В рамках одной версии можно задать разные правила для разных типов вкладов.
- MethodVersion должна соответствовать типу вклада и правилам Agreement.
- Неоднозначность нескольких правил для одной пары «версия договорённости + тип вклада» должна быть устранена ограничением уникальности либо явным механизмом выбора правила.

Это не универсальная формула расчёта. Сущность фиксирует, какие правила применяются к конкретной договорённости.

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

### 6.2. WORK_LOG

- work_log_id — PK;
- work_item_id — FK → WORK_ITEM, допускает NULL, если запись не привязана к задаче;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- started_at;
- ended_at;
- quantity;
- unit;
- description;
- created_at.

ProjectParticipant должен относиться к тому же Project, что и WorkItem, если WorkItem указан.

### 6.3. CONTRIBUTION_INPUT

- contribution_input_id — PK;
- project_id — FK → PROJECT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- agreement_contribution_rule_id — FK → AGREEMENT_CONTRIBUTION_RULE, nullable только для явно разрешённого режима вне Agreement;
- contribution_type_id — FK → CONTRIBUTION_TYPE;
- input_kind;
- description;
- occurred_at;
- submitted_at;
- submitted_by_user_id — FK → USER;
- status.

ContributionInput — первичная регистрация факта/заявления о вкладе. project_participant_id указывает, кому относится факт; submitted_by_user_id — кто фактически выполнил регистрацию.

### 6.4. CONTRIBUTION_INPUT_VALUE

- contribution_input_value_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- value;
- unit;
- value_role;
- currency_code — nullable.

Один факт может иметь несколько величин. Значения с разными unit или value_role не агрегируются.

### 6.5. MEASUREMENT_RECORD

- measurement_record_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- method_version_id — FK → METHOD_VERSION;
- measured_value;
- unit;
- measured_at;
- recorded_at;
- status;
- created_by_user_id — FK → USER.

MeasurementRecord — необязательный результат применения методики. Он создаётся только если измерение требуется. Один ContributionInput может иметь 0..N MeasurementRecord; каждый результат сохраняет конкретную MethodVersion. Автоматическая перезапись результатов запрещена.

### 6.6. WORK_LOG_MEASUREMENT

Связь M:N между WORK_LOG и MEASUREMENT_RECORD:

- work_log_measurement_id — PK;
- work_log_id — FK → WORK_LOG;
- measurement_record_id — FK → MEASUREMENT_RECORD;
- included_quantity — количество, включённое в измерение, если требуется частичное включение.

Ограничение: UNIQUE(work_log_id, measurement_record_id), если одна пара не должна повторяться. При необходимости нескольких частей потребуется отдельная модель строк распределения.

### 6.7. EVIDENCE

- evidence_id — PK;
- project_id — FK → PROJECT;
- owner_user_id — FK → USER;
- evidence_type;
- uri;
- description;
- created_at;
- checksum — необязательный контроль целостности.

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

### 7.1. ACCEPTANCE

- acceptance_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- decision;
- decided_by_participant_id — FK → PROJECT_PARTICIPANT;
- decided_by_user_id — FK → USER;
- decided_at;
- comment;
- supersedes_acceptance_id — FK → ACCEPTANCE, nullable.

Решение относится к факту ContributionInput, а не к MeasurementRecord. История решений сохраняется. Самоприёмка запрещена: decided_by_participant_id не может совпадать с project_participant_id исходного ContributionInput. В MVP делегирование приёмки не поддерживается.

## 8. Признанный вклад и оценка

### 8.1. CONTRIBUTION

- contribution_id — PK;
- project_id — FK → PROJECT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- contribution_type_id — FK → CONTRIBUTION_TYPE;
- recognized_at;
- status;
- created_at.

Contribution представляет признанный вклад. Связь с исходным MeasurementRecord вынесена в таблицу-основание, поскольку один результат измерения может быть признан целиком, частично или в нескольких частях.

### 8.2. CONTRIBUTION_SOURCE

- contribution_source_id — PK;
- contribution_id — FK → CONTRIBUTION;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- allocated_value — nullable;
- unit — nullable;
- source_role.

Один ContributionInput может быть основанием нескольких Contribution при частичном признании; один Contribution может иметь несколько ContributionInput как основания. allocated_value отражает признанную долю/величину исходного факта, а не повторяет само исходное значение.

### 8.3. CONTRIBUTION_VALUATION

- contribution_valuation_id — PK;
- contribution_id — FK → CONTRIBUTION;
- amount;
- currency_or_unit;
- valuation_basis;
- valued_at;
- agreement_version_id — FK → AGREEMENT_VERSION, nullable;
- created_by_user_id — FK → USER;
- status.

Оценки исторические. Новая оценка не должна уничтожать предыдущую.

## 9. Исторический реестр

### 9.1. CONTRIBUTION_LEDGER_ENTRY

- ledger_entry_id — PK;
- project_id — FK → PROJECT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- contribution_id — FK → CONTRIBUTION, nullable для корректирующих записей, не привязанных напрямую к одному Contribution;
- entry_type;
- quantity;
- unit;
- amount;
- currency;
- occurred_at;
- recorded_at;
- source_reference;
- reason;
- created_by_user_id — FK → USER;
- reverses_entry_id — FK → CONTRIBUTION_LEDGER_ENTRY, nullable.

Правила:
- Запись после проведения не редактируется и не удаляется обычными операциями.
- Ошибка исправляется новой записью с явной ссылкой на исходную.
- Для каждой записи известны автор, дата регистрации, основание и тип операции.
- Количественные и денежные значения не смешиваются.
- Нельзя суммировать разные единицы измерения или валюты без отдельного правила пересчёта.

### 9.2. BALANCE

Balance — производное представление, не обязательная самостоятельная первичная сущность. Может быть представлено запросом, материализованным представлением или кешем.

Логический ключ: project_id + project_participant_id + единица измерения/валюта + вид учитываемого остатка.

Баланс должен быть восстанавливаем из Ledger.

## 10. Обобщённая ER-связность

~~~mermaid
erDiagram
    USER ||--o{ WORKSPACE_MEMBER : joins
    WORKSPACE ||--o{ WORKSPACE_MEMBER : contains
    WORKSPACE ||--o{ PROJECT : owns
    PROJECT ||--o{ PROJECT_PARTICIPANT : has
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
    WORK_ITEM o|--o{ WORK_LOG : records
    PROJECT_PARTICIPANT ||--o{ WORK_LOG : performs
    PROJECT ||--o{ CONTRIBUTION_INPUT : records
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
    CONTRIBUTION_INPUT ||--o{ ACCEPTANCE : reviewed
    PROJECT ||--o{ CONTRIBUTION : recognizes
    PROJECT_PARTICIPANT ||--o{ CONTRIBUTION : receives
    CONTRIBUTION ||--o{ CONTRIBUTION_SOURCE : based_on
    CONTRIBUTION_INPUT ||--o{ CONTRIBUTION_SOURCE : source
    CONTRIBUTION_TYPE ||--o{ CONTRIBUTION : classifies
    CONTRIBUTION ||--o{ CONTRIBUTION_VALUATION : valued
    CONTRIBUTION ||--o{ CONTRIBUTION_LEDGER_ENTRY : posted
~~~

Диаграмма показывает основные связи; дополнительные проверки принадлежности одного Project и Workspace выполняются составными FK или иными ограничениями целостности.

## 11. Контроль мультитенантной целостности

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

Изоляция Workspace должна обеспечиваться не только фильтрами интерфейса, но и обязательной проверкой контекста при чтении и изменении данных.

## 12. Решения, которые остаются открытыми

| Код | Вопрос | Почему нельзя зафиксировать без сценария |
|---|---|---|
| ER-01 | Повторное вступление User в Workspace или Project создаёт новую запись периода или реактивирует старую? | Влияет на уникальность и историю членства. |
| ER-02 | Может ли Agreement иметь стороны, не являющиеся ProjectParticipant? | Текущая модель допускает только участников проекта. |
| ER-03 | Может ли одна версия Agreement иметь несколько правил одного ContributionType? | Нужен критерий выбора правила. |
| ER-04 | Может ли MeasurementRecord регистрироваться без Agreement? | В модели допускается nullable rule, но требуется определить допустимые сценарии. |
| ER-05 | Частичное признание: допустимо ли деление одного MeasurementRecord? | Определяет правила CONTRIBUTION_SOURCE и контроль сумм. |
| ER-06 | Может ли один Contribution собирать основания разных типов? | Влияет на проверку совместимости единиц и типов. |
| ER-07 | Должны ли оценки иметь статусы «предварительная/утверждённая/отменённая»? | Влияет на расчёт учитываемой стоимости. |
| ER-08 | Может ли LedgerEntry быть без Contribution? | Нужно для отдельных корректировок и событий; основания должны быть определены. |
| ER-09 | Как учитывать вклад в неденежных единицах и несколько валют? | Нельзя агрегировать несопоставимые значения. |
| ER-10 | Нужно ли хранить вложения внутри CLM или достаточно внешнего URI? | Влияет на хранение, доступ и срок жизни Evidence. |

## 13. Следующий этап

1. Проверить модель на сквозных сценариях: труд по часам, учёт по иной методике, денежный вклад, передача ресурса или результата ИС.
2. На этих сценариях закрыть ER-01—ER-10 только там, где решение действительно влияет на структуру.
3. Подготовить матрицу доступа и границы ответственности ролей.
4. После этого подготовить физическую схему таблиц и ограничений.


---

## 14. Уточнение модели по результатам сценарной проверки

Этот раздел имеет приоритет над противоречащими ему предварительными формулировками выше.

### 14.1. Разделить регистрацию факта и измерение

Проверка четырёх сценариев выявила, что MeasurementRecord не должен одновременно играть роль:
- первичной регистрации факта внесения денег, предоставления ресурса или результата ИС;
- результата применения измерительной методики;
- основания признанного вклада.

Вводится сущность **CONTRIBUTION_INPUT** — зарегистрированный участником факт или заявление о вкладе.

CONTRIBUTION_INPUT:
- contribution_input_id — PK;
- project_id — FK → PROJECT;
- project_participant_id — FK → PROJECT_PARTICIPANT;
- agreement_contribution_rule_id — FK → AGREEMENT_CONTRIBUTION_RULE, nullable только для явно разрешённого режима вне Agreement;
- contribution_type_id — FK → CONTRIBUTION_TYPE;
- input_kind — тип факта/заявления;
- description;
- occurred_at — дата факта;
- submitted_at — дата регистрации;
- submitted_by_user_id — FK → USER;
- status.

Величина исходного факта хранится отдельной строкой:

**CONTRIBUTION_INPUT_VALUE**
- contribution_input_value_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- value;
- unit;
- value_role — например, исходное количество, денежная сумма, срок предоставления;
- currency_code — nullable, если единица не денежная.

Один CONTRIBUTION_INPUT может иметь несколько величин, если это требуется для описания одного факта (например, количество единиц и срок предоставления). Нельзя складывать значения с разными unit или value_role.

### 14.2. MeasurementRecord становится необязательным результатом измерения

MEASUREMENT_RECORD:
- measurement_record_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- method_version_id — FK → METHOD_VERSION;
- measured_value;
- unit;
- measured_at;
- recorded_at;
- status;
- created_by_user_id — FK → USER.

MeasurementRecord создаётся, когда применима методика измерения. Для денежного поступления, передачи ресурса или результата ИС без методики ContributionInput может существовать без MeasurementRecord.

Один ContributionInput может иметь 0..N MeasurementRecord, если выполняются разные измерения или пересчёты по разным версиям правил. Каждая запись сохраняет конкретную MethodVersion. Автоматическое перезаписывание результата запрещено.

### 14.3. Типизированные сведения о факте

Для фактов, которым недостаточно общей величины и описания, допускаются расширяющие сущности:

**RESOURCE_PROVISION**
- resource_provision_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT, UNIQUE;
- resource_description;
- provision_mode — согласованный вид предоставления;
- valid_from;
- valid_to;
- return_expected;
- terms_reference.

**IP_PROVISION**
- ip_provision_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT, UNIQUE;
- result_name;
- result_version;
- result_description;
- rights_mode — согласованный режим предоставления прав;
- rights_scope;
- rights_start_date;
- rights_end_date;
- rights_terms_reference.

Эти таблицы не устанавливают юридическую квалификацию. Они фиксируют сведения, согласованные сторонами. В частности, нельзя автоматически трактовать предоставление ресурса как передачу собственности, а передачу результата ИС — как отчуждение исключительного права.

Денежный вклад регистрируется через CONTRIBUTION_INPUT_VALUE с unit/currency и Evidence, содержащим подтверждение поступления или внешний идентификатор документа/операции. CLM не становится платёжным процессором.

### 14.4. Связь подтверждений

EVIDENCE остаётся самостоятельным объектом. Связь с фактом регистрации оформляется таблицей:

**CONTRIBUTION_INPUT_EVIDENCE**
- contribution_input_evidence_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- evidence_id — FK → EVIDENCE;
- relation_description.

Evidence может подтверждать несколько фактов; факт может иметь несколько Evidence.

Существующую MEASUREMENT_EVIDENCE следует трактовать как связь Evidence непосредственно с результатом измерения только в случаях, когда подтверждается именно расчёт/измерение. Основное подтверждение самого факта относится к ContributionInput.

### 14.5. Приёмка и признание

ACCEPTANCE должна ссылаться на CONTRIBUTION_INPUT, а не только на MeasurementRecord:
- acceptance_id — PK;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- decision;
- decided_by_participant_id — FK → PROJECT_PARTICIPANT;
- decided_at;
- comment;
- supersedes_acceptance_id — FK → ACCEPTANCE, nullable.

Если договорённость требует отдельной проверки измерения, такая проверка может быть представлена самостоятельным MeasurementReview в последующей детализации. Не смешивать её с признанием факта вклада.

CONTRIBUTION_SOURCE теперь связывает признанный вклад с CONTRIBUTION_INPUT:
- contribution_source_id — PK;
- contribution_id — FK → CONTRIBUTION;
- contribution_input_id — FK → CONTRIBUTION_INPUT;
- allocated_value — nullable, если источник не имеет скалярного объёма;
- unit — nullable при отсутствии количественной величины;
- source_role.

Таким образом:
- один ContributionInput может быть основанием нескольких Contribution при частичном признании;
- один Contribution может иметь несколько ContributionInput как основания;
- исходные величины и распределённые признанные величины остаются различимыми.

### 14.6. Разделение фактической величины и оценки

- Фактическая величина хранится в CONTRIBUTION_INPUT_VALUE.
- Результат измерения хранится в MEASUREMENT_RECORD.
- Признанный вклад представлен CONTRIBUTION и CONTRIBUTION_SOURCE.
- Денежная или иная оценка хранится в CONTRIBUTION_VALUATION.
- Учётное отражение хранится в CONTRIBUTION_LEDGER_ENTRY.

ContributionValuation не дублирует исходную сумму денежного вклада. Для денежного вклада исходная сумма и валюта являются фактом; отдельная оценка создаётся только при наличии самостоятельного основания для неё.

CONTRIBUTION_LEDGER_ENTRY должен ссылаться на Contribution и хранить отражаемую величину в конкретной единице/валюте. Проводка не заменяет исходный ContributionInput.

### 14.7. Обновлённая логическая последовательность

1. ContributionInput — участник регистрирует факт/заявление о вкладе.
2. ContributionInputValue и/или типизированные сведения — фиксируются величины и характеристики факта.
3. Evidence — прикладываются подтверждения.
4. MeasurementRecord — при необходимости применяется методика.
5. Acceptance — фиксируется решение о признании факта.
6. Contribution — создаётся признанный вклад.
7. ContributionSource — связывает признанный вклад с одним или несколькими исходными фактами.
8. ContributionValuation — при необходимости создаётся отдельная оценка.
9. ContributionLedgerEntry — отражает учётное событие.

Эта последовательность допускает пропуск измерения и/или оценки в соответствии с AgreementContributionRule.



---

## 13. Уточнение ER-модели для минимального ACL

Этот раздел дополняет предыдущие разделы и имеет приоритет в вопросах доступа, делегирования и авторства. Он не является физической схемой.

### 13.1. Независимость WorkspaceMember и ProjectParticipant
- WORKSPACE_MEMBER отражает членство User в Workspace.
- PROJECT_PARTICIPANT отражает участие User в конкретном Project.
- PROJECT_PARTICIPANT не имеет обязательного FK на WORKSPACE_MEMBER.
- Допускается ProjectParticipant для User без WorkspaceMember.
- Доступ внешнего участника ограничен его Project и назначенными полномочиями.

### 13.2. Несколько Founder
Несколько ProjectParticipant могут одновременно иметь роль Founder через PROJECT_ROLE_ASSIGNMENT. Единственный owner_user_id в PROJECT не вводится. Модель не закрепляет право одного Founder единолично менять назначение другого. До утверждения процедуры коллективного управления такое действие не разрешается одним лишь фактом наличия роли Founder.

### 13.3. DELEGATION
Вводится сущность **DELEGATION**:
- delegation_id — PK;
- project_id — FK → PROJECT;
- delegator_participant_id — FK → PROJECT_PARTICIPANT;
- delegate_user_id — FK → USER;
- permission_code — разрешённое действие;
- object_type — необязательное ограничение типа объекта;
- object_id — необязательное ограничение конкретным объектом;
- valid_from;
- valid_to;
- status;
- created_at;
- revoked_at — nullable;
- reason;
- created_by_user_id — FK → USER.

Правила:
- Делегирующий участник принадлежит указанному Project.
- Делегирование ограничено действием, объектом и сроком.
- Делегирование отзывное; отзыв не удаляет историю.
- Субделегирование в MVP запрещено.
- Делегирование регистрации не предоставляет права приёмки, признания или корректировки Ledger.
- Для делегированной операции AuditEvent содержит delegation_id.

### 13.4. Авторство CONTRIBUTION_INPUT
В CONTRIBUTION_INPUT сохраняются:
- project_participant_id — участник, которому относится факт;
- submitted_by_user_id — User, фактически выполнивший регистрацию.

Если User автора не совпадает с User участника, требуется действующая Delegation с permission contribution_input.create_for_other. Автор действия не подменяет владельца факта.

### 13.5. ACCEPTANCE и конфликт интересов
К ACCEPTANCE добавляются:
- decided_by_user_id — FK → USER, фактический исполнитель решения;
- delegation_id — FK → DELEGATION, nullable; в MVP делегирование приёмки не поддерживается, поле можно отложить до появления такого сценария.

Самоприёмка запрещена по идентичности ProjectParticipant, которому принадлежит ContributionInput. Совмещение Contributor и Reviewer разрешено для приёмки записей других участников.

### 13.6. WORKSPACE_ROLE_ASSIGNMENT
Добавляются:
**WORKSPACE_ROLE**
- workspace_role_id — PK;
- code — уникальный код;
- name;
- description.

**WORKSPACE_ROLE_ASSIGNMENT**
- workspace_role_assignment_id — PK;
- workspace_member_id — FK → WORKSPACE_MEMBER;
- workspace_role_id — FK → WORKSPACE_ROLE;
- valid_from;
- valid_to;
- assigned_by_user_id — FK → USER.

Workspace Administrator не получает автоматически права просмотра Agreement, ContributionInput или Evidence проектов.

### 13.7. Разрешения
Для нормализованного варианта:
**PERMISSION**
- permission_id — PK;
- code — уникальный код;
- description;
- scope_type — WORKSPACE или PROJECT.

**PROJECT_ROLE_PERMISSION**
- project_role_id — FK → PROJECT_ROLE;
- permission_id — FK → PERMISSION;
- составной PK (project_role_id, permission_id).

**WORKSPACE_ROLE_PERMISSION**
- workspace_role_id — FK → WORKSPACE_ROLE;
- permission_id — FK → PERMISSION;
- составной PK (workspace_role_id, permission_id).

Для MVP допустим фиксированный конфигурационный mapping role code → permission code, если он централизован, версионируется и покрыт тестами. Динамический policy engine не вводится.

### 13.8. AUDIT_EVENT
Вводится сущность **AUDIT_EVENT**:
- audit_event_id — PK;
- workspace_id — FK → WORKSPACE, nullable;
- project_id — FK → PROJECT, nullable;
- actor_user_id — FK → USER;
- action_code;
- object_type;
- object_id;
- occurred_at;
- result;
- denial_reason — nullable;
- delegation_id — FK → DELEGATION, nullable;
- context_reference — nullable.

Для делегированной регистрации actor_user_id — фактический исполнитель; ContributionInput отдельно хранит project_participant_id и submitted_by_user_id.

### 13.9. Ограничения
1. ProjectParticipant должен принадлежать project_id всех связанных проектных объектов.
2. Delegation.delegator_participant_id должен принадлежать Delegation.project_id.
3. ContributionInput.project_participant_id должен принадлежать ContributionInput.project_id.
4. При несовпадении submitted_by_user_id и User участника требуется действующая Delegation.
5. Acceptance.decided_by_participant_id должен принадлежать тому же Project, что и ContributionInput.
6. Самоприёмка проверяется по ProjectParticipant, а не только по User.
7. Evidence и его содержимое проверяются раздельно.
8. Изменение/отзыв ролей и Delegation создаёт AuditEvent.
9. Истёкшее, отозванное или неоднозначное основание доступа трактуется как отсутствие разрешения.

