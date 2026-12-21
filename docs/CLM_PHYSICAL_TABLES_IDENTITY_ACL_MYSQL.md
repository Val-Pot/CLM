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
| scope_type | VARCHAR(16) ASCII | NO | CHECK: WORKSPACE, PROJECT или BOTH (только для permissions, явно действующих в обоих scope) |

Каталог permission_code — управляемая конфигурация. Добавление/изменение кодов требует миграции/seed и проверки совместимости серверных команд. Не хранить произвольные пользовательские permissions.

## 12. PROJECT_ROLE_PERMISSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_role_id | BINARY(16) | NO | PK part; FK → project_roles |
| permission_id | BINARY(16) | NO | PK part; FK → permissions |

Составной PK (project_role_id, permission_id). Для permission.scope_type должен быть PROJECT или BOTH. Межтабличное правило scope_type проверяется seed/конфигурационным валидатором либо триггером; не полагаться на простой CHECK.

## 13. WORKSPACE_ROLE_PERMISSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| workspace_role_id | BINARY(16) | NO | PK part; FK → workspace_roles |
| permission_id | BINARY(16) | NO | PK part; FK → permissions |

Составной PK (workspace_role_id, permission_id). Для permission.scope_type должен быть WORKSPACE или BOTH. Workspace Administrator не получает автоматического доступа к деловым данным Project.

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
6. Как seed-данные Permission и role mappings версионируются и изменяются без потери истории; сформировать исполняемую таблицу seed mapping по утверждённым границам ACL-AUD-11.
7. Политика хранения/архивации AuditEvent и допустимый объём индексов.
8. Codec implementation и golden test vectors для UUIDv7 ↔ BINARY(16).

Серверные транзакционные проверки перечислены в разделе 17; они не заменяются DDL-ограничениями.
## 17. Контроль соответствия логической модели и ACL

### 17.1. Состав permission-каталога

Физический seed-каталог permissions должен содержать коды из CLM_ACCESS_MODEL.md. Отсутствие permission в каталоге означает отказ по умолчанию.

**Workspace / Project**
- workspace.view
- workspace.manage
- project.create
- project.metadata.manage
- workspace.member.manage
- workspace.role.assign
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
- delegation.manage
- project.restore
- project.export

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
- contribution_input.assign_rule
- contribution_input.create_own
- contribution_input.create_for_other
- contribution_input.view_own
- contribution_input.view_project
- evidence.upload
- evidence.attach_own
- evidence.view
- measurement.evidence.attach
- measurement.create
- measurement.view
- contribution_input.verify
- acceptance.decide
- contribution.recognize
- valuation.create
- ledger.view_own
- ledger.view_project
- ledger.adjust
- audit.view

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



### 17.4. Утверждённые решения ACL-AUD-01…ACL-AUD-12

Пользователь принял пакет решений целиком. Следующие правила являются нормативными для MVP; неизвестное permission или отсутствие основания означает отказ.

#### Каталог новых permissions

Добавить в permission seed-каталог:

| Permission | Scope | Назначение |
|---|---|---|
| `delegation.manage` | PROJECT | Создание и отзыв Delegation в пределах передаваемых полномочий |
| `evidence.upload` | PROJECT | Загрузка нового Evidence |
| `measurement.evidence.attach` | PROJECT | Привязка Evidence к MeasurementRecord |
| `audit.view` | PROJECT / WORKSPACE | Просмотр журнала в соответствующем scope |
| `workspace.role.assign` | WORKSPACE | Назначение и отзыв WorkspaceRoleAssignment |
| `project.restore` | PROJECT | Восстановление архивного Project |
| `project.export` | PROJECT | Экспорт данных Project |

Существующие permissions сохраняются:
- `evidence.attach_own` — привязка собственного Evidence к собственному ContributionInput;
- `evidence.view` — чтение бинарного содержимого Evidence;
- `ledger.adjust` — создание пользовательской LedgerCorrection;
- `project.participant.manage`, `project.role.assign`, `project.archive` — без изменения базового назначения.

Не добавлять в MVP отдельные `evidence.metadata.view`, `contribution.view`, `valuation.view`, отдельное permission для чтения WorkLogCorrection или LedgerCorrection. Чтение наследуется по правилам ниже.

Для `audit.view` создать два scope-варианта в каталоге/назначениях: WORKSPACE и PROJECT; реализация проверяет соответствующий scope. Если физическая модель требует уникального кода, использовать один permission code со scope assignment, а не дублировать код.

#### ACL-AUD-01 — Delegation lifecycle

- `delegation.manage` требуется для создания и отзыва Delegation.
- Делегировать можно только конкретные permissions, которые делегатор вправе передать; scope не может быть шире собственного.
- Обязательны Project, permission, object scope (если применим) и конечный срок действия.
- Самоделегирование, self-escalation и субделегирование запрещены.
- Отзыв немедленно прекращает использование Delegation; история сохраняется.
- Создание, отзыв и использование делегирования аудируются.

#### ACL-AUD-02 — Evidence metadata

- Метаданные Evidence доступны только через родительскую запись, к которой у пользователя уже есть право чтения, либо через явно разрешённую операцию управления Evidence.
- Самостоятельный общий каталог/поиск Evidence не открывается автоматически.
- Бинарное содержимое дополнительно требует `evidence.view`.
- Отдельный `evidence.metadata.view` не вводится.

#### ACL-AUD-03 — Evidence upload/link

- `evidence.upload` — загрузка нового объекта Evidence.
- `evidence.attach_own` — привязка собственного Evidence к собственному ContributionInput.
- `measurement.evidence.attach` — привязка Evidence к MeasurementRecord при наличии права на соответствующую MeasurementRecord.
- Для обеих связей обязательны owner/project checks; чужой Evidence нельзя присоединить только на основании знания его ID.
- Обычный пользователь не удаляет бинарный объект; отвязка/отзыв доступа — отдельная аудируемая операция по полномочию на родительский объект.
- Повторная привязка проверяется на допустимость и идемпотентность.

#### ACL-AUD-04 — AuditEvent

- `audit.view` разрешает чтение AuditEvent только в соответствующем Workspace/Project scope.
- Founder и Project Manager не получают это право автоматически только из названия роли.
- Platform Operator не получает деловой доступ к журналу автоматически.
- Просмотр и экспорт аудита сами аудируются.
- Секреты аутентификации и избыточное содержимое Evidence в журнал не включаются.

#### ACL-AUD-05 — WorkLog history

- Автор при активном ProjectParticipant видит собственные WorkLog и историю собственных corrections/revisions.
- `work_log.view_project` разрешает чтение WorkLog и correction history в пределах Project.
- Reviewer видит только объекты назначенного review и его dependency closure.
- Отдельное permission для чтения WorkLogCorrection/WorkLogRevision не вводится.
- После выхода из Project доступ прекращается по ACL-12.

#### ACL-AUD-06 — Ledger

- `ledger.view_own` — чтение собственного Ledger при активном ProjectParticipant.
- `ledger.view_project` — чтение Ledger проекта в разрешённом scope.
- `ledger.adjust` разрешает только LedgerCorrection: полное reversal и необязательный replacement; не даёт права произвольно создавать/изменять/удалять LedgerEntry.
- Первичная Ledger posting при recognition является системной частью `contribution.recognize`.
- Иные системные записи создаются только соответствующей доменной командой с доверенным system principal.
- Чтение LedgerCorrection и её причин наследуется от права чтения соответствующего Ledger.
- LedgerEntry остаётся append-only; корректировка создаёт новые записи, не переписывая исходную.

#### ACL-AUD-07 — Contribution/Valuation read

- Чтение Contribution и связанной Valuation наследуется от разрешённого Project access и доступа к связанной Contribution/Agreement/Review в рамках объектной видимости.
- Founder — в пределах Project access; PM и Reviewer — в рамках назначенных полномочий и dependency closure.
- Contributor — собственные Contribution и только явно открытые ему сведения.
- Valuation видна только субъектам, которым разрешено видеть соответствующую Contribution и экономические данные.
- Read permission не даёт права recognize, value или correct.
- Отдельные `contribution.view` и `valuation.view` не вводятся.

#### ACL-AUD-08 — WorkspaceRoleAssignment

- `workspace.member.manage` управляет членством: invite/add/status/exit.
- `workspace.role.assign` управляет назначением и отзывом WorkspaceRoleAssignment.
- Запрещены self-escalation и назначение роли шире собственных полномочий.
- Все изменения аудируются.
- Workspace Administrator не получает автоматический доступ к Project data.

#### ACL-AUD-09 — ProjectParticipant/ProjectRoleAssignment

- `project.participant.manage` управляет приглашением/добавлением участника, статусом, выходом и lifecycle членства.
- `project.role.assign` управляет назначением/отзывом ProjectRoleAssignment.
- Изменение состава Founder выполняется только через существующую коллективную процедуру ProjectDecision; прямой обход запрещён.
- Self-escalation запрещён; история assignments сохраняется.
- Выход прекращает доступ, но не удаляет факты и историю.

#### ACL-AUD-10 — Archive/Restore/Export/Retention

- `project.archive` — архивирование.
- `project.restore` — восстановление после проверки целостности.
- `project.export` — экспорт.
- Retention выполняется отдельной административной процедурой с отдельным техническим principal/ролью и обязательным аудитом; это не обычное Project permission.
- Архивирование не удаляет исторические факты, UUID, связи, Evidence metadata или AuditEvent.
- Restore не возвращает автоматически прежние права участникам, которые вышли из Project.
- Platform Operator не получает автоматически право читать деловые данные.

#### ACL-AUD-11 — Role → permission seed mapping

Следующие наборы — минимальные стартовые границы seed mapping, а не вывод прав из имени роли. Seed validator обязан проверять scope и отсутствие запрещённых комбинаций. Назначение сверх указанных границ требует отдельного явного решения.

- **Founder:** базовые Project governance/manage permissions, необходимые для управления Project и участия в коллективных решениях; изменение состава Founder — только через ProjectDecision. Не выдавать автоматически `audit.view`, `ledger.adjust`, `delegation.manage`, `project.restore`.
- **Project Manager:** только явно делегированные/назначенные project-management permissions; не получает автоматически Founder governance powers, `audit.view`, `ledger.adjust`, `project.restore`.
- **Contributor:** own operations — `work_log.create_own`, `work_log.edit_own`, `work_log.cancel_own`, `work_log.correct_own`, `contribution_input.create_own`, `contribution_input.view_own`, `evidence.upload`, `evidence.attach_own`, `ledger.view_own` — с обязательными own/scope checks.
- **Reviewer:** `contribution.review.view`, `contribution.review.work`, `contribution.review.close` и только те stage-specific permissions, которые прямо нужны для назначенного review. Самоприёмка запрещена.
- **Observer:** read-only в пределах явно разрешённого Project scope; не получает write, governance-vote, ledger-adjust или delegation permissions.
- **Workspace Administrator:** только Workspace-scope permissions, включая управление членством/ролями в рамках назначенных полномочий; никаких Project permissions автоматически.
- **Platform Operator:** технические операции эксплуатации; никаких деловых Workspace/Project permissions по умолчанию.

Список выше задаёт минимальную модель, а не исчерпывающий grant каждого существующего кода. Не перечисленные permissions не выдаются автоматически; полный seed mapping должен быть оформлен отдельной таблицей и пройти проверку против реального каталога ролей и permissions.

#### ACL-AUD-12 — Own-read и выход из Project

- Пока ProjectParticipant активен, пользователь может читать собственные WorkLog, ContributionInput, статусы и разрешённые сведения Ledger по соответствующим own permissions.
- После выхода доступ прекращается, включая собственные исторические данные и correction history.
- Исторические данные сохраняются.
- Повторное вступление открывает доступ только в пределах текущих permissions и текущего участия.
- По истечении Delegation прекращается доступ, основанный только на этой Delegation.

#### Общие правила

- Отсутствие или неоднозначность permission/scope/membership/delegation/object relationship означает отказ.
- Любая команда проверяет субъект, объект, scope, активность членства, self/conflict constraints и delegation до изменения данных.
- Значимые успехи и отказы аудируются; события аудита неизменяемы.
- Новые permissions должны быть добавлены в seed-каталог с точным scope и проверены на отсутствие конфликтов.
- Утверждение этих правил не заменяет пооперационный реестр команд по 51 MVP-таблице и не означает готовность Physical ER к утверждению.


**Уточнение к scope:** `BOTH` — техническая классификация permission, разрешённая только для явно cross-scope прав (в текущем MVP — `audit.view`). Она не означает глобальный доступ: каждый вызов всё равно обязан назвать и проверить конкретный Workspace или Project scope. Seed validator запрещает использовать `BOTH` как обход tenant/project isolation.


#### Поправка к базовому описанию scope в разделах 11–13 и 17.1

Для целей утверждённого ACL-AUD-04 предыдущие формулировки о строго одном scope у RolePermission уточняются следующим образом:
- `permissions.scope_type` допускает `WORKSPACE`, `PROJECT` и `BOTH`.
- `project_role_permissions` допускает `PROJECT` и `BOTH`; `workspace_role_permissions` допускает `WORKSPACE` и `BOTH`.
- Единственное permission с `BOTH` в текущем MVP — `audit.view`.
- `BOTH` не означает глобальный доступ: каждый вызов `audit.view` обязан указать конкретный Workspace или Project scope и пройти обычные проверки membership/role/object visibility.
- Seed validator обязан отклонять `BOTH` для любого permission, кроме явно разрешённых cross-scope кодов.
Эта поправка имеет приоритет над более ранними формулировками в разделах 11–13 и 17.1.


## 17.5. Дополнение после утверждения ACL open decisions

Пользователь утвердил весь пакет `CLM_ACL_OPEN_DECISIONS.md`. Этот раздел дополняет и уточняет каталог permission, role codes и lifecycle правила разделов 17.1–17.4.

### Новые permissions

| permission_code | scope_type | Назначение |
|---|---|---|
| `workspace.manage` | WORKSPACE | Изменение Workspace metadata/settings; не включает membership или role assignment |
| `project.create` | WORKSPACE | Создание Project внутри доступного Workspace |
| `project.metadata.manage` | PROJECT | Изменение Project metadata; не включает WorkItem lifecycle |

### Нормативные role codes

- WorkspaceRole: `WORKSPACE_ADMINISTRATOR`.
- ProjectRole: `FOUNDER`, `PROJECT_MANAGER`, `CONTRIBUTOR`, `REVIEWER`, `OBSERVER`, `CONSULTANT`.
- Project Owner — display alias для `FOUNDER`, отдельного code нет.
- Platform Operator — technical principal, не WorkspaceRole/ProjectRole.

Старые SQLite prototype codes не являются MySQL seed source. В MySQL seed использовать только утверждённый каталог выше.

### Scope и seed validation

- `project.create` имеет WORKSPACE scope и может назначаться только WorkspaceRolePermission.
- `workspace.manage` имеет WORKSPACE scope и может назначаться только WorkspaceRolePermission.
- `project.metadata.manage` имеет PROJECT scope и может назначаться только ProjectRolePermission.
- Workspace Administrator не получает Project permissions; Project roles не дают Workspace permissions.
- `BOTH` остаётся разрешённым только для `audit.view`.
- Platform Operator business grants не получает по умолчанию.

### Catalog lifecycle

ContributionType, MeasurementMethod, MethodVersion и BalanceType — versioned deployment/seed-managed catalogs; пользовательского CRUD нет. Использованные codes не переименовываются/не удаляются, только retire. MethodVersion immutable после использования; retired version сохраняется для истории и не назначается в новые AgreementContributionRule.

### Immutable facts and lifecycle

- ContributionInput и ContributionInputValue immutable после регистрации. Нет update/withdraw/delete commands в MVP.
- MeasurementRecord revision — новая superseding запись через `measurement.create`; старые MeasurementRecord и WorkLogMeasurement links immutable.
- Evidence metadata immutable после upload; ошибка исправляется новой Evidence record.
- ContributionInputEvidence link immutable после создания; detach отсутствует.
- MeasurementEvidence link set immutable после фиксации MeasurementRecord; новая MeasurementRecord получает новый полный link set.
- Agreement и AgreementVersion не имеют early-close/termination command в MVP; изменения требуют новой версии и согласия сторон.
- GovernancePolicy не имеет early-termination command; изменение публикуется новой одобренной версией.
- Workspace archive/close и отдельный Project CLOSED status не входят в MVP. `project.archive` остаётся единственным Project archive transition.

### Conflict-of-interest guards

- Self-verification запрещена: `verifier_project_participant_id` не может совпадать с ProjectParticipant, которому принадлежит ContributionInput.
- Автор WorkLogCorrection и владелец исходного WorkLog не могут принимать решения по review items этой correction. Требуется независимый Reviewer; при его отсутствии review остаётся открытым.
- Проверки выполняются сервером по immutable participant identity, а не по display name или User alias.


## 17.6. Нормативная role → permission seed matrix

Проектное предложение матрицы 57 permission codes × 7 нормативных role codes (плюс отдельный технический principal Platform Operator) находится в `docs/CLM_ROLE_PERMISSION_SEED_MATRIX.md`. Точные AUTO/OWN grants по ролям требуют отдельного согласования; до него матрица не является исполняемым seed.

Seed semantics:
- AUTO и OWN — базовые role grants; OWN требует обязательного object/participant self-scope check.
- EXPLICIT — не попадает в role seed; только отдельное назначение/Delegation.
- `—` — grant отсутствует, deny by default.
- Platform Operator не получает business grants.
- `audit.view`, `ledger.adjust`, `delegation.manage`, `project.restore`, `project.export` не имеют базовых role grants.

Формат SQL/JSON seed, validator и runtime tests ещё не созданы. Этот документ фиксирует проектную матрицу, а не исполняемую миграцию.


## 17.7. Seed validation и authorization tests

Алгоритм генерации seed, scope constraints и обязательные 40 authorization test cases определены в `docs/CLM_ACL_SEED_VALIDATION_AND_TESTS.md`. До реализации validator и runtime tests permission assignment считается design-only; DDL/seed migration не создавались.


## 17.8. Статический validator artifact

Статический валидатор документационной матрицы: `tools/acl/validate_seed_matrix.py`; unit tests: `tests/acl/test_seed_matrix.py`. Они проверяют полноту каталога/матрицы, scope compatibility, ограничения PM/Founder/Consultant/Platform Operator, elevated permissions и нумерацию 40 тестовых сценариев. Это не runtime authorization и не MySQL seed validation.


## 18. WorkLogCorrection / PD-12 allocation impact audit events

The allocation-impact decision is recorded using the existing append-only `audit_events`; no new audit table and no seventh `WORK_LOG_CORRECTION_REVIEW_ITEM.stage_code` are introduced. Emit exactly one event for each affected AllocationLine discovered by following the corrected WorkLog's ContributionInput to its ContributionInputValues and AllocationLines. `object_type='SHARED_RESULT_ALLOCATION_LINE'`, `object_id=<allocation_line_id>`, `project_id=<project_id>`, `actor_user_id=<reviewer_user_id>`, `context_reference='WLC:<work_log_correction_id>'`. Use stable action codes `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`; `result='SUCCESS'`. The event is append-only and is the authoritative record of the Reviewer's allocation-impact decision. The event's object identifies the exact line and the context_reference correlates it to the correction. No rationale is required for this binary dependency decision; the WorkLogCorrection.reason and existing downstream ReviewItem rationales continue to serve their original purposes.

If impact_detected is recorded, the correction close command must verify that every affected effective CONFIRMED Allocation has subsequently been superseded or withdrawn. A replacement action is separately audited by the existing allocation command. Missing impact decisions or unresolved affected allocations block correction close. `context_reference` is used only as a correlation key, not as a payload. These events do not replace WorkLogCorrectionReviewItems or business-version lineage.


## 19. PD-12 correction-impact event and close semantics

The allocation-impact decision is governed by `contribution.review.work`, the active assigned Reviewer and CO-02. The affected set consists of effective CONFIRMED AllocationLines whose exact ContributionInputValue belongs to the correction's full transitive WorkLogCorrection dependency closure, including sibling ContributionInputs reached through shared Contribution. Historical superseded/withdrawn Allocation versions and DRAFT allocations are excluded.

Allocation create/edit/confirm/revise commands must reject any affected ContributionInput held by an active WorkLogCorrection review lock. They take Project anchor and PT-03 ContributionInput/InputValue locks first. This stabilizes the affected-line set without adding Allocation or AllocationLine to the typed lock whitelist.

For each affected line, one append-only AuditEvent is permitted per Correction/line pair. Same-decision retry is idempotent; an opposite second decision is rejected. Project anchor serializes decision writes. Review close recomputes the set under current reads, requires one decision per line, and blocks on every `impact_detected` line whose Allocation remains effective CONFIRMED. Review close and review-lock release are atomic.

Required MySQL 8.4 concurrency cases: allocation committed before review-open is discovered; allocation attempted after review-open is blocked; concurrent same/opposite decisions; allocation supersession racing close; missing decision and unresolved impact; rollback during close; empty affected set.


## 20. Discovery snapshot and correction-only allocation remediation

Review-open writes one system-authored append-only AuditEvent per discovered effective CONFIRMED AllocationLine using action_code `work_log_correction.allocation_source.discovered` and the same object/context tuple as the Reviewer decision events. This is the durable snapshot of the affected-line set. Reviewer decision events are separate and must match each discovered event exactly once.

Normal Allocation mutations against an input held by an active WorkLogCorrection review are rejected. A single narrow remediation path is allowed only with the same correction_id and a prior `impact_detected` decision for a discovered line. It may supersede or withdraw the affected effective Allocation and create a replacement version using valid InputValues. It must use the Project anchor, existing PT-03 InputValue locks and separate audit. Replacement lines are not added to the original discovery snapshot. Close checks the discovery snapshot, decision coverage and that every impact-detected source Allocation is no longer effective CONFIRMED.


### 18.1. WorkLogCorrection allocation-impact action codes

The following stable `audit_events.action_code` values are required by the PD-12 correction workflow and must be included in the closed runtime action-code catalog before DDL/seed approval:

- `work_log_correction.allocation_source.discovered` — system records one discovered effective CONFIRMED AllocationLine at review-open;
- `work_log_correction.allocation_source.no_impact` — assigned Reviewer confirms the exact source InputValue remains valid;
- `work_log_correction.allocation_source.impact_detected` — assigned Reviewer confirms the correction invalidates the source basis;
- `work_log_correction.allocation.remediated` — successful correction-linked Allocation supersession/withdrawal and optional replacement version.

All events use `result='SUCCESS'`, `object_type='SHARED_RESULT_ALLOCATION_LINE'` for discovery/decision events, and the exact `WLC:<work_log_correction_id>` context reference. The remediation event identifies the affected Allocation as its object and uses the same correction correlation reference. These codes are additions to the still-to-be-finalized action-code catalog; their presence here does not claim that the runtime catalog or seed has been implemented.


### 18.2. Discovery-event actor

For `work_log_correction.allocation_source.discovered`, `actor_user_id` is the authenticated Correction initiator (`work_log_corrections.corrected_by_user_id`), because `audit_events.actor_user_id` is mandatory and the model has no synthetic system actor. The event is system-generated by the successful review-open command but attributed to the initiating user. Reviewer decision events identify the assigned Reviewer; remediation events identify the authenticated remediation actor.
