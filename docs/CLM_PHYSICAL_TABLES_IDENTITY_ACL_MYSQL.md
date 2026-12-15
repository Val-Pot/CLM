# CLM — Поколоночная физическая спецификация: Identity, Workspace, Project и ACL

**Статус:** рабочая редакция 0.1  
**СУБД:** MySQL 8.4 LTS / InnoDB  
**Зависимость:** CLM_PHYSICAL_MODEL_MYSQL.md, CLM_PHYSICAL_ER_CATALOG_MYSQL.md  
**Граница:** первая группа таблиц; DDL не создаётся.

## 1. Общие физические соглашения

| Логический атрибут | Физический кандидат | Правило |
|---|---|---|
| Все UUID PK/FK | BINARY(16) | Одна функция преобразования и один byte order во всём приложении |
| Моменты времени | DATETIME(6) | Хранить нормализованное UTC; DATETIME не выполняет timezone conversion; session time_zone = '+00:00' для session-dependent функций |
| Код статуса | VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin | Допустимые значения должны быть перечислены по сущности до DDL |
| Бизнес-код | VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin | Уникальность регистрозависимая; длина уточняется |
| Название | VARCHAR(200) | Предварительный лимит, подтвердить продуктом |
| Описание | TEXT | NULL согласно логической обязательности |
| Флаг | BOOLEAN | Не использовать NULL, если логика не задаёт третье состояние |

Все длины VARCHAR в этой редакции — кандидаты, а не утверждённые продуктовые лимиты. UUIDv4/v7 и окончательный byte order ещё должны быть выбраны. До этого DDL не выпускать.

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

## 16. Открытые решения этой группы

1. UUIDv4 или UUIDv7 и единый BINARY(16) byte order.
2. Точные длины name, code, object_type, context_reference и свободного текста.
3. Полные каталоги статусов для User, Workspace, WorkspaceMember, Project, ProjectParticipant и Delegation.
4. Единое определение активного членства/участия: статус, left_at или строго согласованная комбинация.
5. Разрешены ли перекрывающиеся назначения одинаковой роли в исключительных случаях.
6. Нужно ли ограничивать Delegation уникальностью для совпадающего делегатора/делегата/permission/object scope/периода.
7. Как seed-данные Permission и role mappings версионируются и изменяются без потери истории.
8. Политика хранения/архивации AuditEvent и допустимый объём индексов.
9. Должен ли object_id в Delegation/AuditEvent быть BINARY(16) универсально или поддерживать иные форматы идентификаторов.

## 17. Контроль соответствия логической модели

- WorkspaceMember и ProjectParticipant независимы.
- Несколько Founder допускаются; единственный владелец Project не вводится.
- Workspace Administrator не получает автоматического доступа к Project.
- Delegation не передаёт полномочия приёмки/признания/оценки/Ledger.
- AuditEvent хранит фактического пользователя и delegation provenance.
- Все временные назначения сохраняют историю; пересечения проверяются транзакционно.
- В этой редакции нет DDL, миграций и изменений логической модели.
