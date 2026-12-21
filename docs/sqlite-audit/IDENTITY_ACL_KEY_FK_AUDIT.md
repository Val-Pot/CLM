# CLM — PK/FK и ACL audit: Identity, Workspace, Project

**Статус:** статический аудит спецификаций завершён для Identity/Workspace/Project/ACL; физическая ER не утверждена.  
**Ветка:** `physical/mysql-design`  
**Основа:** `CLM_ER_MODEL.md`, `CLM_ACCESS_MODEL.md`, `CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md`, `CLM_PHYSICAL_ER_CATALOG_MYSQL.md`.  
**Ограничение:** анализ документов, не проверка исполняемого DDL или runtime MySQL.

## 1. Объём

Проверены 15 физических таблиц первой группы:
`users`, `workspaces`, `workspace_members`, `workspace_roles`,
`workspace_role_assignments`, `projects`, `project_participants`,
`project_roles`, `project_role_assignments`, `permissions`,
`project_role_permissions`, `workspace_role_permissions`,
`delegations`, `audit_events`, а также их логические связи и ACL-правила.

## 2. Результат по ключам и связям

| Объект | PK / candidate key | FK и целостность | Статус |
|---|---|---|---|
| users, workspaces, workspace_roles, project_roles | Одиночный UUID PK; для role catalogs UNIQUE(code) | Прямые FK в зависимых таблицах | MODEL_ONLY: структура согласуется |
| workspace_members | UUID PK; candidate UNIQUE(workspace_member_id, workspace_id) заявлен для составных ссылок | FK workspace_id → workspaces, user_id → users | PARTIAL: активная уникальность пары Workspace+User не определена физически |
| workspace_role_assignments | UUID PK | FK на WorkspaceMember и WorkspaceRole; assigned_by_user_id → User | PARTIAL: интервальное непересечение только транзакционное; NULL семантика автора не закреплена |
| projects | UUID PK; UNIQUE(workspace_id, project_id) | workspace_id → workspaces | MODEL_ONLY: candidate key нужен для дочерних composite FK |
| project_participants | UUID PK; UNIQUE(project_id, project_participant_id) | project_id → projects, user_id → users | PARTIAL: active uniqueness пары Project+User не определена физически |
| project_role_assignments | UUID PK | FK на ProjectParticipant, ProjectRole и optional assigned_by_user_id → User | PARTIAL: интервальное непересечение транзакционное; проверять active participant и право назначающего |
| permissions | UUID PK; UNIQUE(code) | code — стабильный бизнес-ключ; scope_type закрытый код | MODEL_ONLY: межтабличный scope mapping требует seed/command validation |
| project_role_permissions | Composite PK(project_role_id, permission_id) | FK на ProjectRole и Permission | MODEL_ONLY: структура соответствует; scope PROJECT/BOTH проверяется не CHECK |
| workspace_role_permissions | Composite PK(workspace_role_id, permission_id) | FK на WorkspaceRole и Permission | MODEL_ONLY: структура соответствует; scope WORKSPACE/BOTH проверяется не CHECK |
| delegations | UUID PK | project_id → projects; composite FK(project_id, delegator_participant_id); delegate_user_id → users; permission_code → permissions(code) | PARTIAL: межобъектные и временные проверки остаются на command layer |
| audit_events | UUID PK | workspace_id/project_id, actor_user_id, delegation_id — отдельные FK; composite FK workspace/project описан | PARTIAL: provenance delegation требует дополнительных инвариантов |

## 3. Подтверждённые согласования

1. WorkspaceMember и ProjectParticipant — независимые отношения. FK ProjectParticipant на WorkspaceMember не добавлять. Это необходимо для внешнего участника Project без членства в Workspace.
2. Исторические периоды членства/участия хранятся отдельными строками; завершённую строку нельзя реактивировать.
3. ProjectParticipant имеет candidate key (project_id, project_participant_id), Delegation использует его в composite FK для привязки делегатора к тому же Project.
4. ProjectRoleAssignment ссылается на ProjectParticipant, что наследует project context через родителя; отдельный project_id в этой таблице не требуется для этой связи.
5. Role-permission associations используют корректные составные PK; повторная пара role/permission невозможна.
6. Permission.code — UNIQUE, поэтому FK Delegation.permission_code → permissions.code имеет допустимый уникальный родительский ключ.
7. Интервальные назначения используют полуоткрытые интервалы [valid_from, valid_to). Пересечение произвольных интервалов не обеспечивается обычным UNIQUE и должно проверяться транзакционно под стабильной anchor row.
8. AuditEvent имеет отдельные nullable workspace_id/project_id и composite FK для случая, когда оба заданы; отдельный FK project_id сохраняет ссылочную целостность для Project-only события.

## 4. Найденные gaps / уточнения

### IDA-01 — AuditEvent ↔ Delegation provenance
**Статус:** NOT FULLY SPECIFIED; требуется явный command invariant.

Сейчас AuditEvent содержит независимые FK на project_id и delegation_id. Эти FK не доказывают, что:
- Delegation принадлежит тому же Project, что и AuditEvent;
- actor_user_id равен delegate_user_id указанной Delegation;
- action_code соответствует permission_code Delegation;
- occurred_at находится в действующем полуоткрытом интервале Delegation и до её отзыва;
- object_type/object_id не выходят за object scope Delegation.

Для делегированного события дополнительно зафиксировать обязательность project_id и delegation_id; если delegation_id задан, project_id не может быть NULL. Проверки времени, actor, action и object scope должны выполняться в одной транзакции/command service. Простые одиночные FK этого не обеспечивают.

### IDA-02 — Active membership / participation conditional uniqueness
**Статус:** OPEN DESIGN DECISION, уже обозначено в исходной спецификации.

Для WorkspaceMember и ProjectParticipant определены бизнес-правила «не более одной активной строки на пару», но не согласовано единое определение ACTIVE между status и left_at и не выбран механизм MySQL conditional uniqueness. До DDL нужно выбрать согласованное правило и доказать generated active key + UNIQUE либо альтернативу. Не считать этот пункт дефектом логической модели.

### IDA-03 — Role assignment interval and lifecycle guards
**Статус:** TRANSACTIONAL REQUIREMENT; runtime NOT VERIFIED.

Для WorkspaceRoleAssignment и ProjectRoleAssignment нужно атомарно:
- блокировать WorkspaceMember / ProjectParticipant anchor;
- проверять active membership/participation;
- проверять полномочие назначающего и запрет self-escalation;
- проверять отсутствие запрещённого пересечения интервалов той же роли;
- вставлять, закрывать или отзывать assignment.

При выходе участника или прекращении членства зависимые активные назначения должны быть закрыты согласованно. Это следует из Access Model; одной FK и CHECK по valid_to недостаточно.

### IDA-04 — Delegation lifecycle and scope
**Статус:** TRANSACTIONAL REQUIREMENT; runtime NOT VERIFIED.

Физическая модель фиксирует Project, delegator participant, delegate user, permission, optional object scope, interval и status. Command validation дополнительно обязана проверять:
- delegator — active ProjectParticipant и имеет право делегировать именно этот permission;
- delegate не получает полномочие шире передаваемого;
- self-delegation, self-escalation и subdelegation запрещены;
- permission имеет PROJECT scope;
- object_type/object_id либо оба NULL, либо оба заданы и принадлежат тому же Project;
- valid_to > valid_from; revoked_at согласован с created_at и прекращает полномочие немедленно;
- при каждой делегированной операции повторно проверяются срок, отзыв, Project, action и object scope.

Уникальность одинаковых делегаций по субъектам/permission/object/периоду остаётся открытым бизнес/физическим решением; не вводить её предположительно.

### IDA-05 — WorkspaceRoleAssignment.assigned_by_user_id nullability
**Статус:** SOURCE SEMANTICS NOT EXPLICIT.

Access Model описывает assigned_by_user_id как атрибут, но не фиксирует обязательность. Physical specification задаёт NOT NULL. В отличие от ProjectRoleAssignment, где NULL прямо указан как допустимый по ER, явного подтверждения обязательности автора WorkspaceRoleAssignment в логическом источнике не найдено. До DDL согласовать или документировать правило системного/инициирующего субъекта; не менять NULLability без решения.

### IDA-06 — AuditEvent scope shape
**Статус:** PARTIAL.

Нужно закрепить допустимые формы:
- Workspace event: workspace_id задан, project_id NULL;
- Project event: project_id задан; workspace_id может быть NULL для Project-only контекста либо задан и тогда обязан совпадать с Workspace Project;
- global event: оба NULL — разрешён ли он в MVP, источник однозначно не устанавливает.

Если global event не предусмотрен, CHECK должен запрещать оба NULL. Если предусмотрен, определить отдельный тип/правило. Для Project event с обоими полями заданными composite FK уже указан. Также нужно проверить, что AuditEvent с delegation_id всегда Project-scoped.

### IDA-07 — Permission scope and role mapping
**Статус:** SEED/CONFIG VALIDATION REQUIRED.

Связи role-permission корректно защищены составными PK и FK, но CHECK не может проверить scope_type в Permission. Нужен deployment/seed validator и guard каждой изменяющей mapping команды:
- ProjectRolePermission: только PROJECT или BOTH;
- WorkspaceRolePermission: только WORKSPACE или BOTH;
- BOTH не означает глобальный grant; конкретный scope проверяется на каждой команде.
Фактический полный role → permission seed mapping остаётся неготовым к миграции и не должен выводиться из названия роли.

## 5. Индексы

Физическая спецификация перечисляет индексы как кандидаты, а не как утверждённый индексный план. Минимум для дальнейшей проверки:
- WorkspaceMember: (user_id, workspace_id), активная пара;
- WorkspaceRoleAssignment: (workspace_member_id, valid_from), (workspace_role_id, valid_from), assigned_by_user_id;
- ProjectParticipant: (user_id, project_id), активная пара;
- ProjectRoleAssignment: (project_participant_id, valid_from), (project_role_id, valid_from), assigned_by_user_id;
- Delegation: индексы для поиска по Project, delegator, delegate, permission, status/interval и object scope;
- AuditEvent: (project_id, occurred_at), (workspace_id, occurred_at), (actor_user_id, occurred_at), (object_type, object_id, occurred_at), (delegation_id, occurred_at).

Полный выбор индексов требует проверки реальных запросов и кардинальностей; данный список не является DDL-решением.

## 6. Итог статического аудита

- 15 таблиц Identity/Workspace/Project/ACL рассмотрены на уровне PK, candidate keys, FK, UNIQUE, CHECK, NULL semantics, индексов и транзакционных правил.
- Явных противоречий PK/FK между рассмотренными physical sections и логическими связями не обнаружено.
- 7 grouped ACL/supporting entities дополнительно сопоставлены с Access Model: WorkspaceRole, WorkspaceRoleAssignment, Permission, ProjectRolePermission, WorkspaceRolePermission, Delegation, AuditEvent.
- Выявлены 7 уточнений/контролей IDA-01…IDA-07; это не означает, что все они требуют изменения бизнес-модели.
- MySQL DDL не создан; runtime MySQL 8.4 tests не запускались; Physical ER не утверждена; checkpoint A не представлен.

## 7. Следующий этап

Продолжить тем же способом для группы Agreement, ContributionInput, Measurement и их project-scoped composite FK chains. Отдельно проверить все связи, в которых project_id добавлен как физическая integrity column по PD-11.


## 8. Дополнение: SQLite row-level implementation checkpoint (2026-12-16)

После исходного статического аудита производная SQLite schema получила дополнительные row-level ограничения: интервалы role assignments; Permission.scope_type catalog; Delegation object pair/date/revocation checks; Project (workspace_id, project_id) candidate key и AuditEvent composite FK; GovernancePolicy version/date/approval uniqueness; GovernanceDecision round/deadline checks; ElectorateEntry candidate/unique keys; GovernanceVote version/current uniqueness, electorate composite FK, status/value and interval checks; GovernanceRandomDraw unique round, purpose, JSON array and seed binary-size checks.

Проверки: GitHub Actions run 49878021519 SUCCESS (AuditEvent workspace/project and GovernanceVote electorate composite FK); run 49878123764 SUCCESS (row-level permission/delegation/role/governance boundary tests). DDL execution PASS, 54 tables, integrity_check=ok, foreign_key_check=PASS.

Эти результаты не закрывают IDA-01…IDA-07 полностью. Открыты межтабличные ACL/provenance checks, membership active uniqueness, interval overlap/lifecycle, role assignment authority, delegation permission transfer/object ownership, AuditEvent actor/action/time provenance, seed mapping/scope validation и global AuditEvent policy. MySQL 8.4 DDL/runtime не проверялись.
