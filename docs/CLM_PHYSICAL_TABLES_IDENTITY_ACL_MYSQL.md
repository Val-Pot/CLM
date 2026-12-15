# CLM — Поколоночная физическая спецификация: Identity, Workspace, Project и ACL

**Статус:** рабочая редакция 0.2  
**СУБД:** MySQL 8.4 LTS / InnoDB  
**Зависимость:** CLM_PHYSICAL_MODEL_MYSQL.md, CLM_PHYSICAL_ER_CATALOG_MYSQL.md  
**Граница:** первая группа таблиц; DDL не создаётся.

## 1. Общие физические соглашения

| Логический атрибут | Физический кандидат | Правило |
|---|---|---|
| Все UUID PK/FK | BINARY(16) | UUIDv7; canonical RFC byte order; без time-part swapping; один codec во всех сервисах и миграциях |
| Моменты времени | DATETIME(6) | Хранить нормализованное UTC; DATETIME не выполняет timezone conversion; session time_zone = '+00:00' для session-dependent функций |
| Код статуса | VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin | Допустимые значения должны быть перечислены по сущности до DDL |
| Бизнес-код | VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin | Уникальность регистрозависимая; длина уточняется |
| Название | VARCHAR(200) | Предварительный лимит, подтвердить продуктом |
| Описание | TEXT | NULL согласно логической обязательности |
| Флаг | BOOLEAN | Не использовать NULL, если логика не задаёт третье состояние |

Все длины VARCHAR в этой редакции — кандидаты, а не утверждённые продуктовые лимиты. UUIDv7 и canonical RFC byte order согласованы; до DDL требуется зафиксировать codec implementation и тестовые векторы для преобразования UUID ↔ BINARY(16).

## 2. USERS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| user_id | BINARY(16) | NO | PK |
| status | VARCHAR(32) ASCII | NO | Набор статусов открыт; CHECK после согласования каталога |
| created_at | DATETIME(6) | NO | UTC; default задаётся приложением или единым DB convention |

Контактные данные, аутентификация и профильные атрибуты не добавляются без отдельного требования. Email/телефон не являются PK.

## 3. WORKSPACES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| workspace_id | BINARY(16) | NO | PK |
| name | VARCHAR(200) | NO | Длина предварительная |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| created_at | DATETIME(6) | NO | UTC |

## 4. WORKSPACE_MEMBERS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| workspace_member_id | BINARY(16) | NO | PK |
| workspace_id | BINARY(16) | NO | FK → workspaces |
| user_id | BINARY(16) | NO | FK → users |
| status | VARCHAR(32) ASCII | NO | Набор статусов уточнить |
| joined_at | DATETIME(6) | NO | UTC |
| left_at | DATETIME(6) | YES | UTC; если задано, позже joined_at |

Ограничения:
- FK (workspace_id, user_id) — только если в родительском контуре появляется подходящий candidate key; прямые FK на workspace и user обязательны независимо от этого.
- Несколько исторических периодов одной пары разрешены.
- Одновременно допускается не более одной активной записи пары (workspace_id, user_id).
- Нельзя реактивировать историческую строку; повторное вступление — новая строка.
- Механизм активной уникальности: generated active key + UNIQUE либо отдельная таблица текущего членства. До DDL согласовать точное определение ACTIVE и согласованность status/left_at.
- Проверка left_at > joined_at — CHECK, если бизнес допускает только положительный интервал.

Индексы-кандидаты: UNIQUE(workspace_member_id, workspace_id) для составных ссылок при необходимости; INDEX(user_id, workspace_id); UNIQUE для активной пары после выбора механизма.

## 5. WORKSPACE_ROLES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| workspace_role_id | BINARY(16) | NO | PK |
| code | VARCHAR(64) ASCII | NO | UNIQUE |
| name | VARCHAR(200) | NO | |
| description | TEXT | YES | |

Роли — справочник. Удаление используемой роли запрещать; изменение назначения роли не переписывает историю assignment.

## 6. WORKSPACE_ROLE_ASSIGNMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| workspace_role_assignment_id | BINARY(16) | NO | PK |
| workspace_member_id | BINARY(16) | NO | FK → workspace_members |
| workspace_role_id | BINARY(16) | NO | FK → workspace_roles |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC; > valid_from |
| assigned_by_user_id | BINARY(16) | NO | FK → users |

Назначение роли имеет временной интервал. Если параллельные одинаковые назначения не допускаются, блокировать anchor workspace_member, проверять пересечение интервалов и вставлять запись в одной транзакции. Простого UNIQUE недостаточно для произвольных интервалов.

Индексы-кандидаты: (workspace_member_id, valid_from), (workspace_role_id, valid_from), assigned_by_user_id.

## 7. PROJECTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_id | BINARY(16) | NO | PK |
| workspace_id | BINARY(16) | NO | FK → workspaces |
| name | VARCHAR(200) | NO | |
| description | TEXT | YES | |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| created_at | DATETIME(6) | NO | UTC |

Каждый Project относится ровно к одному Workspace. Добавить UNIQUE(workspace_id, project_id) как candidate key для составных FK из project-scoped таблиц.

## 8. PROJECT_PARTICIPANTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_participant_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| user_id | BINARY(16) | NO | FK → users |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| joined_at | DATETIME(6) | NO | UTC |
| left_at | DATETIME(6) | YES | UTC; если задано, позже joined_at |

Правила:
- workspace_members и project_participants независимы; FK на workspace_member не добавлять.
- Исторические периоды участия сохраняются отдельными строками.
- Одна активная строка на (project_id, user_id).
- Повторное вступление создаёт новую строку.
- Добавить UNIQUE(project_id, project_participant_id) как candidate key для project-scoped FK.
- Определение ACTIVE и физический механизм conditional uniqueness согласовать до DDL.

Индексы-кандидаты: (user_id, project_id), UNIQUE(project_id, project_participant_id), active pair unique mechanism.

## 9. PROJECT_ROLES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_role_id | BINARY(16) | NO | PK |
| code | VARCHAR(64) ASCII | NO | UNIQUE |
| name | VARCHAR(200) | NO | |
| description | TEXT | YES | |

Несколько участников могут одновременно иметь Founder. Не добавлять единственный owner_user_id в projects.

## 10. PROJECT_ROLE_ASSIGNMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| role_assignment_id | BINARY(16) | NO | PK |
| project_participant_id | BINARY(16) | NO | FK → project_participants |
| project_role_id | BINARY(16) | NO | FK → project_roles |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC; > valid_from |
| assigned_by_user_id | BINARY(16) | YES | FK → users; nullable по ER |

Не перекрывать интервалы одной и той же роли для одного участника, если бизнес-правила не допускают дубли. Ограничение реализуется транзакционной блокировкой participant anchor + проверкой интервалов + insert/update в одной транзакции. Нельзя использовать один UNIQUE для защиты от произвольного пересечения.

## 11. PERMISSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| permission_id | BINARY(16) | NO | PK |
| code | VARCHAR(96) ASCII | NO | UNIQUE |
| description | TEXT | YES | |
| scope_type | VARCHAR(16) ASCII | NO | CHECK: WORKSPACE или PROJECT |

Каталог permission_code — управляемая конфигурация. Добавление/изменение кодов требует миграции/seed и проверки совместимости серверных команд. Не хранить произвольные пользовательские permissions.

## 12. PROJECT_ROLE_PERMISSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_role_id | BINARY(16) | NO | PK part; FK → project_roles |
| permission_id | BINARY(16) | NO | PK part; FK → permissions |

Составной PK (project_role_id, permission_id). Для permission.scope_type должен быть PROJECT. Межтабличное правило scope_type проверяется seed/конфигурационным валидатором либо триггером; не полагаться на простой CHECK.

## 13. WORKSPACE_ROLE_PERMISSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| workspace_role_id | BINARY(16) | NO | PK part; FK → workspace_roles |
| permission_id | BINARY(16) | NO | PK part; FK → permissions |

Составной PK (workspace_role_id, permission_id). Для permission.scope_type должен быть WORKSPACE. Workspace Administrator не получает автоматического доступа к деловым данным Project.

## 14. DELEGATIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| delegation_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| delegator_participant_id | BINARY(16) | NO | Composite FK (project_id, delegator_participant_id) → project_participants(project_id, project_participant_id) |
| delegate_user_id | BINARY(16) | NO | FK → users |
| permission_code | VARCHAR(96) ASCII | NO | FK → permissions(code); дополнительно scope_type должен быть PROJECT |
| object_type | VARCHAR(64) ASCII | YES | Ограничение области делегирования |
| object_id | BINARY(16) | YES | Nullable; полиморфная ссылка без обычного FK |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC; > valid_from |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| created_at | DATETIME(6) | NO | UTC |
| revoked_at | DATETIME(6) | YES | UTC |
| reason | TEXT | NO | Основание |
| created_by_user_id | BINARY(16) | NO | FK → users |

Делегирование ограничено действием, объектом и сроком; может быть отозвано; субделегирование в MVP запрещено. Регистрационное делегирование не даёт права приёмки, признания, оценки или изменения Ledger.

Проверки:
- delegator_participant_id относится к тому же project_id;
- permission_code ссылается на permissions.code и имеет scope PROJECT;
- object_type и object_id либо оба NULL, либо оба заданы;
- valid_to > valid_from, если задан;
- revoked_at не раньше created_at;
- пользователь-делегат не получает больше полномочий, чем делегирующий участник может передать; это проверяется серверной ACL-командой.
Полиморфный object_id не FK; проверка типа/принадлежности объекта — в command service.

## 15. AUDIT_EVENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| audit_event_id | BINARY(16) | NO | PK |
| workspace_id | BINARY(16) | YES | FK → workspaces |
| project_id | BINARY(16) | YES | FK → projects |
| actor_user_id | BINARY(16) | NO | FK → users |
| action_code | VARCHAR(96) ASCII | NO | Стабильный код события |
| object_type | VARCHAR(64) ASCII | NO | Тип объекта |
| object_id | BINARY(16) | NO | Полиморфный идентификатор; FK невозможен |
| occurred_at | DATETIME(6) | NO | UTC |
| result | VARCHAR(24) ASCII | NO | Каталог результата уточнить |
| denial_reason | TEXT | YES | Причина отказа |
| delegation_id | BINARY(16) | YES | FK → delegations |
| context_reference | VARCHAR(255) | YES | Внешняя/внутренняя корреляционная ссылка |

Если одновременно заданы workspace_id и project_id, дополнительно применить composite FK (workspace_id, project_id) → projects(workspace_id, project_id); отдельный project_id FK сохраняется для случая, когда workspace_id NULL. AUDIT_EVENTS append-only. Изменение и удаление записей запрещено приложению; дополнительная защита — BEFORE UPDATE/DELETE triggers и отдельный DB principal без прав UPDATE/DELETE, если это совместимо с миграциями и retention policy.

Для делегированной операции фиксируются фактический actor_user_id и delegation_id. AuditEvent не заменяет журнал бизнес-версий.

Индексы-кандидаты:
- (project_id, occurred_at);
- (workspace_id, occurred_at);
- (actor_user_id, occurred_at);
- (object_type, object_id, occurred_at);
- (delegation_id, occurred_at).

## 16. Оставшиеся параметры до DDL

Согласованные технические решения не считаются открытыми повторно:
- UUIDv7 в BINARY(16), canonical RFC byte order, без time-part swapping (PT-01).
- MySQL ENUM не использовать; закрытые коды — VARCHAR + CHECK, расширяемые каталоги — справочники (PT-05).
- Все абсолютные моменты — DATETIME(6) UTC; календарные даты не заменять timestamp.

До DDL остаётся определить:
1. Точные длины name, code, object_type, context_reference и свободного текста.
2. Полные каталоги статусов User, Workspace, WorkspaceMember, Project, ProjectParticipant и Delegation; также result/action_code для AuditEvent.
3. Единое определение активного членства/участия: статус, left_at или строго согласованная комбинация; соответствующие CHECK и active-key механизм.
4. Разрешены ли перекрывающиеся назначения одинаковой роли в исключительных случаях.
5. Нужна ли уникальность Delegation для одинаковых delegator/delegate/permission/object scope/period.
6. Как seed-данные Permission и role mappings версионируются и изменяются без потери истории; утвердить конкретный mapping ролей на permissions.
7. Политика хранения/архивации AuditEvent и допустимый объём индексов.
8. Codec implementation и golden test vectors для UUIDv7 ↔ BINARY(16).

Серверные транзакционные проверки перечислены в разделе 17; они не заменяются DDL-ограничениями.
## 17. Контроль соответствия логической модели и ACL

### 17.1. Состав permission-каталога

Физический seed-каталог permissions должен содержать коды из CLM_ACCESS_MODEL.md. Отсутствие permission в каталоге означает отказ по умолчанию.

**Workspace / Project**
- workspace.view
- workspace.member.manage
- project.view
- project.manage
- project.process_profile.view
- project.process_profile.manage
- project.decision.create
- project.decision.view
- project.decision.acknowledge
- project.participant.manage
- project.role.assign
- project.archive

**WorkLog / review**
- work_log.create_own
- work_log.edit_own
- work_log.cancel_own
- work_log.correct_own
- work_log.view_project
- contribution.review.view
- contribution.review.work
- contribution.review.close

**Agreement / Contribution / Evidence**
- agreement.create
- agreement.edit_draft
- agreement.publish_version
- agreement.confirm_party
- contribution_input.create_own
- contribution_input.create_for_other
- contribution_input.view_own
- contribution_input.view_project
- evidence.attach_own
- evidence.view
- measurement.create
- measurement.view
- contribution_input.verify
- acceptance.decide
- contribution.recognize
- valuation.create
- ledger.view_own
- ledger.view_project
- ledger.adjust

**Governance**
- governance.policy.manage
- governance.weight.assign
- governance.decision.create
- governance.decision.view
- governance.vote.view_individual
- governance.vote.cast
- governance.decision.close
- governance.decision.extend

Точное назначение кодов ролям не выводится из названия роли и не должно быть реализовано как безусловный доступ. project_role_permissions содержит только permission со scope_type=PROJECT; workspace_role_permissions — только scope_type=WORKSPACE. Согласованность scope проверяется seed validator/command service; обычный CHECK не может проверить значение из другой таблицы. Пустое или неизвестное назначение не даёт права.

### 17.2. Обязательные серверные ACL-инварианты

1. **Изоляция Project (ACL-02/07).** WorkspaceMember или Workspace Administrator сами по себе не дают доступ к данным Project. Для Project-команды обязательны активный ProjectParticipant либо другое явно разрешённое основание и соответствующий permission. Все связанные объекты проверяются на совпадение project_id.
2. **Коллективное управление Founder (ACL-01).** Ни один Founder не может единолично назначить или снять другого Founder. Команда изменения состава Founder проверяет ProjectDecision/коллективное подтверждение по применимой процедуре; при неопределённом составе или пороге операция блокируется. Прямое изменение role assignment в обход команды запрещено.
3. **Delegation (ACL-03).** Делегированное действие требует действующей Delegation на тот же Project, permission, object scope и временной интервал. Делегат не может получить полномочие шире передаваемого делегатором. Субделегирование запрещено. Фактический actor и delegation_id записываются в AuditEvent.
4. **Разделение Reviewer/Contributor (ACL-04).** Совмещение ролей допустимо, но принимающий ProjectParticipant не может принять собственный ContributionInput. Проверка выполняется по идентификаторам ProjectParticipant, не только по User.
5. **Выход участника (ACL-05).** С даты left_at/неактивного статуса доступ участника к Project и его историческим данным прекращается; записи и история сохраняются. Исторический доступ не предоставляется автоматически даже к собственным записям.
6. **Agreement (ACL-06).** AgreementParty или явно предоставленный проектный доступ — основание чтения/действия в Agreement; само членство Workspace не является основанием. Отдельная AgreementPermissionAssignment в MVP не обязательна.
7. **Конфиденциальность голосования (ACL-08).** governance.decision.view предоставляет карточку и агрегированный результат, но не чужие голоса. Чужие индивидуальные голоса доступны только с governance.vote.view_individual; собственный голос доступен его автору при доступе к Project.
8. **WorkItem/WorkLog (ACL-09).** project.manage покрывает WorkItem. work_log.create_own разрешает создание только для собственного ProjectParticipant; work_log.view_project даёт чтение в Project, но не изменение.
9. **WorkLog correction (ACL-10).** До downstream-блокировки edit/cancel допускаются только с соответствующими own-permissions. После блокировки изменение только через WorkLogCorrection с причиной, автором и временем; физическое удаление запрещено.
10. **Downstream review (ACL-11).** contribution.review.view/work/close разделены. Закрытие возможно после фиксации исходов всех применимых review items. Для изменения/создания Measurement, Verification, Acceptance, Contribution, Valuation и Ledger сохраняются отдельные stage-specific permissions. Пока review открыт, обычные downstream-команды блокируются по полному dependency closure независимо от наличия stage-specific permissions; исключение — операции внутри этого review.
11. **Evidence.** Право видеть строку ContributionInput/MeasurementRecord не даёт автоматического права читать бинарное содержимое Evidence. Метаданные и содержимое проверяются отдельно; для содержимого требуется evidence.view.
12. **Audit.** Значимые операции, отказы, изменения ролей и Delegation аудируются. Для делегированной операции фиксируются actor_user_id и delegation_id. AuditEvent append-only; секреты аутентификации и избыточные копии Evidence не сохраняются.

### 17.3. Ограничения реализации

- permissions.code — UNIQUE; коды seed-каталога стабильны и не переименовываются после использования.
- Составные PK: (project_role_id, permission_id) и (workspace_role_id, permission_id).
- Scope mismatch блокируется при seed/deployment и при каждой изменяющей mapping команде.
- Временные роли и Delegation проверяются по полуоткрытым интервалам [valid_from, valid_to); отсутствие или неоднозначность основания означает отказ.
- Для операций с периодическими назначениями проверка пересечения выполняется в транзакции под блокировкой соответствующего WorkspaceMember/ProjectParticipant anchor.
- Полиморфные object_type/object_id в Delegation и AuditEvent не являются обычными FK; принадлежность и тип проверяются command service.
- ACL не должен реализовываться как произвольный policy engine в MVP; используется централизованная проверка permission + scope + membership/party/delegation + object/project consistency.

