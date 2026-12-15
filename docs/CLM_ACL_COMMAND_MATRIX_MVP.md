# CLM — Реестр ACL-команд MVP

**Статус:** рабочая редакция 0.1; первый проход Identity / Workspace / Project  
**Ветка:** `physical/mysql-design`  
**Основание:** `CLM_ACCESS_MODEL.md`, `CLM_ER_MODEL.md`, `CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md`, принятые ACL-AUD-01…12.  
**Граница:** этот документ не является DDL, не вводит неутверждённые permissions и не утверждает Physical ER.

## 1. Правила реестра

Каждая команда должна проверять:
1. активность User;
2. объект и точный Workspace/Project scope;
3. активное членство/участие, когда оно требуется;
4. permission и действующий role assignment;
5. срок действия permission/assignment/Delegation;
6. состояние объекта и допустимость перехода;
7. self/conflict rules;
8. соответствие всех связанных объектов одному scope;
9. запись результата и основания в AuditEvent.

Неизвестный permission, неоднозначный scope, отсутствие членства/делегирования или конфликт полномочий означает отказ. Проверки выполняются сервером. Скрытие UI не является контролем доступа.

Термины:
- **Actor** — User, инициирующий команду.
- **Subject** — User или ProjectParticipant, к которому относится изменяемое право/факт.
- **Owner scope** — Workspace либо Project, которому принадлежит объект.
- **System** — доверенная системная команда, а не Platform Operator с пользовательской сессией.
- **GAP** — модель не определяет достаточное permission/правило; реализация не должна угадывать.

## 2. Инвентарь Identity / Workspace / Project

Охват: 14 таблиц — users, workspaces, workspace_members, workspace_roles, workspace_role_assignments, workspace_role_permissions, projects, project_participants, project_roles, project_role_assignments, project_role_permissions, permissions, delegations, audit_events.

### 2.1. USERS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание User при регистрации/провижининге | Вне бизнес ACL; доверенный Auth/Identity provisioning | Auth system → новый User | Platform | Нельзя создавать User от имени другого действующего User через бизнес-команду | Системное событие безопасности |
| Просмотр собственного минимального профиля/статуса | Собственная идентичность; отдельный permission не определён | User → тот же User | Platform | Только собственная запись | Не раскрывать существование чужих User |
| Просмотр User как участника Workspace/Project | Только в контексте разрешённого Workspace/Project объекта и операции; общего user-directory permission нет | Actor → связанный User | Workspace/Project | Возвращать только минимальные поля, необходимые для управления участием/показа объекта | Аудировать чувствительные административные просмотры по принятой политике |
| Изменение статуса/блокировка User | Доверенный Auth/security lifecycle; бизнес permission отсутствует | Auth/security system → User | Platform | Workspace Admin и Project roles не получают право блокировки глобальной учётной записи | Системное событие безопасности |
| Удаление User | Не допускается обычной бизнес-командой; сохранение ссылочной и исторической целостности | System/legal retention procedure | Platform | Физическое удаление не является штатной ACL-командой | Отдельная административная процедура, если будет определена |

**GAP U-01:** политика просмотра минимальных полей User, деактивации/восстановления учётной записи, удаления/анонимизации и соответствующий trusted principal должны быть описаны в Identity/Auth контуре. Не добавлять пользовательский CRUD к бизнес ACL без решения.

### 2.2. WORKSPACES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Workspace | **GAP W-01:** permission отсутствует | Инициатор → новый Workspace | Platform | Нельзя выводить из workspace.member.manage | Аудировать provisioning |
| Просмотр Workspace | workspace.view | Активный WorkspaceMember с подходящим WorkspaceRoleAssignment → Workspace | Workspace | Само Project membership не открывает Workspace | Успехи/отказы по значимым объектам |
| Изменение name/description/status Workspace | **GAP W-02:** workspace.view и workspace.member.manage не дают явно права менять настройки/статус | Уполномоченный Workspace actor → Workspace | Workspace | Нельзя приравнивать управление членством к настройкам Workspace | Аудировать после определения команды |
| Архивирование/закрытие Workspace | **GAP W-03:** отдельное правило отсутствует | Уполномоченный Workspace actor → Workspace | Workspace | Не удалять Project и исторические факты каскадно | Отдельная политика lifecycle нужна до реализации |

### 2.3. WORKSPACE_MEMBERS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Приглашение/добавление участника | workspace.member.manage | Workspace Administrator с действующим WorkspaceRoleAssignment → User | Workspace | Нельзя получить Project access только через Workspace membership | Аудировать actor, target User и результат |
| Просмотр списка членов | workspace.view; для административного списка — workspace.member.manage | Workspace actor → WorkspaceMember | Workspace | Минимизация персональных полей; не раскрывать другие Workspace | Аудировать административный доступ |
| Изменение статуса/приостановка членства | workspace.member.manage | Workspace Administrator → WorkspaceMember | Workspace | Не менять ProjectParticipant и его историю автоматически | Аудировать |
| Выход участника по собственной инициативе | Собственное членство; отдельный permission не определён | User → собственный WorkspaceMember | Workspace | Только собственная активная строка; не менять ProjectParticipant | Аудировать |
| Повторное вступление | workspace.member.manage | Workspace Administrator → новая WorkspaceMember | Workspace | Новая строка; историческую не реактивировать | Аудировать |
| Физическое удаление/перезапись истории | Запрещено | — | — | Исторические периоды сохраняются | Не допускается |

### 2.4. WORKSPACE_ROLES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение справочника ролей | workspace.view в пределах доступного Workspace либо системный каталог | Actor → WorkspaceRole | Workspace/config | Справочник общий; чтение не даёт назначения | По необходимости |
| Создание/изменение/удаление role definition | Только versioned deployment/seed principal; бизнес permission отсутствует | Deployment → role catalog | Platform/config | Используемые коды не переименовывать и не удалять; retirement вместо удаления | Deployment audit |

Физическая таблица workspace_roles не содержит workspace_id; следовательно, это общий каталог, а не набор ролей, создаваемый каждым Workspace Admin.

### 2.5. WORKSPACE_ROLE_ASSIGNMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Назначение роли | workspace.role.assign | Workspace actor → WorkspaceMember/WorkspaceRole | Workspace | Actor не может повысить собственные права; назначаемые права не шире полномочий Actor | Обязательный AuditEvent |
| Отзыв/закрытие назначения | workspace.role.assign | Workspace actor → WorkspaceRoleAssignment | Workspace | История сохраняется; закрытие интервала, не DELETE | Обязательный AuditEvent |
| Просмотр собственных назначений | Собственная WorkspaceMember; workspace.view | User → собственные assignments | Workspace | Не раскрывает чужие назначения | Необязательно аудировать обычное чтение |
| Просмотр/листинг всех назначений | workspace.role.assign или workspace.member.manage для административного управления | Workspace actor → assignments | Workspace | Минимальные поля и только текущий Workspace | Аудировать административный листинг |
| Прямое изменение истории assignment | Запрещено; только закрытие старого и создание нового интервала | — | — | Перекрытия интервалов запрещены, если не разрешены отдельным правилом | Аудировать переход |

### 2.6. WORKSPACE_ROLE_PERMISSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение role→permission mapping | Deployment/config read; не деловая операция Workspace Admin | Config operator → mapping | Platform/config | Scope validator обязателен | Deployment audit |
| Изменение mapping | Только versioned deployment/seed principal | Deployment → mapping | Platform/config | Только permissions scope WORKSPACE или BOTH; неизвестные коды отклоняются; не выдавать Project data access через Workspace role | Deployment audit; запрет пользовательского CRUD |

### 2.7. PROJECTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Project | **GAP P-01:** project creation permission отсутствует; project.manage в ACL явно покрывает WorkItem, а не создание Project | Workspace actor → новый Project | Workspace → Project | Workspace Admin/Founder/PM в старой матрице указаны как условно/да, но исполняемое permission не определено | Аудировать provisioning |
| Просмотр Project | project.view + активный ProjectParticipant либо другое явно разрешённое основание | Actor → Project | Project | WorkspaceMember сам по себе не даёт доступ | Аудировать чувствительные чтения по политике |
| Изменение name/description Project | **GAP P-02:** project.manage определён для WorkItem; распространение на Project metadata не подтверждено | Actor → Project | Project | Не расширять семантику project.manage без решения | Аудировать после определения |
| Изменение Project status / закрытие | **GAP P-03:** не смешивать с project.archive без явного status transition map | Actor → Project | Project | Только определённые lifecycle переходы | Аудировать |
| Архивирование Project | project.archive | Founder/иной явно назначенный Project actor с permission | Project | Не удалять исторические факты, связи, Evidence metadata, AuditEvent; проверить prerequisites закрытия | Обязательный AuditEvent |
| Восстановление Project | project.restore | Явно уполномоченный Project actor | Project | Проверка целостности; не восстанавливать прежние роли/доступ автоматически | Обязательный AuditEvent |
| Экспорт Project | project.export | Явно уполномоченный Project actor | Project | Экспорт только разрешённых объектов/полей; проверять каждый включённый scope; не обходить Evidence.view и audit.view | Обязательный AuditEvent |
| Физическое удаление Project | Запрещено обычной бизнес-командой | — | — | Retention — отдельная административная процедура | Audit/retention trail |

### 2.8. PROJECT_PARTICIPANTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Добавление/приглашение участника | project.participant.manage | Project actor → User / новый ProjectParticipant | Project | User может быть участником без WorkspaceMember; проверка User status | Обязательный AuditEvent |
| Просмотр списка участников | project.view; для административного управления — project.participant.manage | Project actor → ProjectParticipant | Project | Нельзя выводить участников других Project | Аудировать административный листинг |
| Изменение статуса/приостановка участия | project.participant.manage | Project actor → ProjectParticipant | Project | Сохранить исторические факты; выход прекращает доступ, включая own history | Обязательный AuditEvent |
| Собственный выход | Собственный ProjectParticipant; отдельный permission не определён | User → собственное участие | Project | Нельзя выходом удалить историю или изменить WorkspaceMember | Обязательный AuditEvent |
| Повторное вступление | project.participant.manage | Project actor → новая ProjectParticipant | Project | Новая строка; старую не реактивировать; после вступления действуют только текущие permissions | Обязательный AuditEvent |
| Физическое удаление/перезапись истории | Запрещено | — | — | Исторические периоды сохраняются | Не допускается |

### 2.9. PROJECT_ROLES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение справочника ролей | project.view в пределах Project либо системный каталог | Actor → ProjectRole | Project/config | Чтение роли не даёт права назначать её | По необходимости |
| Создание/изменение/удаление role definition | Только versioned deployment/seed principal; бизнес permission отсутствует | Deployment → role catalog | Platform/config | Используемые коды не переименовывать/не удалять; несколько Founder допустимы | Deployment audit |

Физическая таблица project_roles не содержит project_id; это общий справочник ролей, а не набор ролей, независимо создаваемый Project Founder.

### 2.10. PROJECT_ROLE_ASSIGNMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Назначение ProjectRole | project.role.assign | Project actor → активный ProjectParticipant/ProjectRole | Project | Нельзя повышать собственные права; назначаемые permissions не шире собственных полномочий Actor | Обязательный AuditEvent |
| Отзыв/закрытие ProjectRole | project.role.assign | Project actor → ProjectRoleAssignment | Project | Founder assignment нельзя назначить/снять единолично; требуется коллективная ProjectDecision procedure | Обязательный AuditEvent |
| Просмотр собственных ролей | project.view + собственный ProjectParticipant | User → собственные assignments | Project | Только активное участие | По необходимости |
| Просмотр/листинг всех назначений | project.role.assign либо project.participant.manage для управления составом | Project actor → assignments | Project | Не раскрывать назначения другого Project | Аудировать административный листинг |
| Прямое редактирование/удаление истории | Запрещено; закрыть интервал и создать новое назначение | — | — | Проверять непересечение интервалов и коллективное правило Founder | Обязательный AuditEvent |

### 2.11. PERMISSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение каталога | Deployment/config read; при runtime — только внутренний ACL evaluator | Config operator / ACL service → Permission | Platform/config | Пользователь не может выбирать произвольный permission code | Deployment audit |
| Добавление нового permission / изменение scope | Только versioned deployment/seed principal | Deployment → Permission | Platform/config | Стабильные коды; неизвестный permission — deny; изменение scope требует миграции и validator | Deployment audit |
| Удаление/переименование используемого permission | Запрещено | — | — | Используемый код можно только вывести из обращения (retire), не переиспользовать | Deployment audit |

### 2.12. PROJECT_ROLE_PERMISSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение mapping | Deployment/config read | Config operator → ProjectRolePermission | Platform/config | ACL evaluator использует только актуальную версионируемую конфигурацию | Deployment audit |
| Изменение mapping | Только versioned deployment/seed principal | Deployment → ProjectRolePermission | Platform/config | Разрешены только PROJECT или явно BOTH permissions; seed validator запрещает некорректные scope и запрещённые grants | Deployment audit |
| Пользовательское назначение permission роли | Не допускается | — | — | Изменение только через конфигурационный контур, не через ProjectRoleAssignment | — |

### 2.13. DELEGATIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Delegation | delegation.manage | Delegator ProjectParticipant → User delegate | Project | Только собственные передаваемые полномочия; конкретный permission, Project/object scope, обязательный срок; self-delegation и self-escalation запрещены | Обязательный AuditEvent |
| Отзыв Delegation | delegation.manage у delegator либо отдельный доверенный lifecycle principal | Delegator → Delegation | Project | Отзыв немедленно прекращает действие; запись не удаляется | Обязательный AuditEvent |
| Использование Delegation | Permission, указанный в Delegation, + действующая Delegation | Delegate User → действие от имени Subject | Project/object | Срок, permission, Project и object scope должны совпасть; субделегирование запрещено; делегирование не передаёт review/acceptance/recognition/valuation/ledger rights автоматически | AuditEvent фиксирует фактического actor и delegation_id |
| Просмотр/листинг Delegation | delegation.manage для управления в пределах Project; делегатор/делегат видит только относящиеся к нему записи — требуется закрепить на уровне query policy | Actor → Delegation | Project | Не раскрывать чужие Delegation | Аудировать административный листинг |
| Изменение permission/scope/срока существующей Delegation | Не UPDATE; отзыв старой и создание новой Delegation через delegation.manage | Delegator → новая Delegation | Project | Сохранять историю; новый grant повторно проходит проверки | Обязательный AuditEvent |
| Физическое удаление Delegation | Запрещено | — | — | История нужна для provenance | Не допускается |

**GAP D-01:** явное правило чтения/листинга Delegation (делегатор, делегат, Project Manager, Founder, auditor) требует окончательной фиксации. До этого выдавать только минимальные записи субъектам, непосредственно участвующим в Delegation, и пользователям с delegation.manage; общий список не открывать.

### 2.14. AUDIT_EVENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание события | Внутренний trusted audit writer; не пользовательский permission | System → AuditEvent | Workspace/Project/Platform | Нельзя принимать actor_user_id из непроверенного клиентского payload; actor устанавливает сервер | Append-only |
| Просмотр журнала Workspace | audit.view + Workspace scope и действующее основание доступа | Actor → AuditEvent | Workspace | Только соответствующий Workspace; Platform Operator не получает деловой доступ автоматически | Сам просмотр аудируется |
| Просмотр журнала Project | audit.view + Project scope и действующее основание доступа | Actor → AuditEvent | Project | Только соответствующий Project; не выводить журнал соседнего Project | Сам просмотр аудируется |
| Экспорт журнала | audit.view + соответствующий scope; project.export не заменяет audit.view | Actor → AuditEvent set | Workspace/Project | Фильтры и поля ограничены scope; экспорт аудируется отдельным AuditEvent | Обязательный AuditEvent |
| Изменение/удаление события | Запрещено приложению и обычным пользователям | — | — | Append-only; retention не равен пользовательскому delete | Только отдельная retention procedure с контролем целостности |

## 3. Ролевые профили и seed mapping — границы первого прохода

Ролевые наименования из логической модели:
- Workspace Administrator;
- Project Founder / Project Owner;
- Project Manager;
- Contributor;
- Reviewer / Acceptor;
- Observer;
- Consultant;
- Platform Operator.

Утверждённые границы:
- Workspace Administrator: только Workspace-scope permissions; управление Workspace membership и ролями в пределах назначенных полномочий; нет автоматического Project access.
- Founder: базовые Project management/governance permissions; изменение состава Founder — только коллективно. Не выдавать автоматически audit.view, ledger.adjust, delegation.manage, project.restore.
- Project Manager: только явно назначенные project-management permissions; не получает автоматически Founder governance powers, audit.view, ledger.adjust, project.restore.
- Contributor: own WorkLog/Input operations и собственные разрешённые сведения; own checks обязательны.
- Reviewer: review permissions и только необходимые stage-specific permissions по назначению; самоприёмка запрещена.
- Observer: read-only в явно разрешённом Project scope; без write, vote, ledger.adjust и delegation.
- Platform Operator: техническая эксплуатация; никаких деловых Workspace/Project permissions по умолчанию.
- Consultant: роль присутствует в базовой модели, но принятый ACL-AUD-11 не задаёт для неё отдельный seed grant. До отдельного назначения — нет автоматических permissions; голосование только при отдельном допуске и назначенном весе.

**GAP R-01:** в документах есть логические названия ролей, но не найден нормативный перечень фактических `role.code` для workspace_roles и project_roles. До seed migration нельзя придумывать коды или считать display name устойчивым ключом.

**GAP R-02:** ACL-AUD-11 утверждает минимальные границы профилей, но не перечисляет полный кодовый grant каждого role. Полная таблица seed mapping должна быть построена только после сверки фактических role codes и каталога permissions. Неперечисленные права не выдаются автоматически.

## 4. Обнаруженные блокеры и вопросы

| ID | Область | Проблема | Требуемое решение |
|---|---|---|---|
| W-01 | Workspace | Нет workspace.create | Установить trusted onboarding/system basis или отдельный permission |
| W-02 | Workspace | Не определено изменение настроек Workspace | Определить command и permission; не расширять workspace.member.manage |
| W-03 | Workspace | Нет lifecycle/архивирования Workspace | Определить, существует ли операция в MVP |
| P-01 | Project | Нет permission на создание Project | Установить точное основание создания в Workspace |
| P-02 | Project | project.manage явно покрывает WorkItem, но не metadata Project | Определить отдельную семантику metadata update |
| P-03 | Project | Status/close и archive не разведены | Зафиксировать допустимые Project status transitions |
| U-01 | User | Не определены read/profile/security/deactivation semantics | Синхронизировать с Auth/Identity контуром |
| D-01 | Delegation | Не полностью определены read/list visibility | Зафиксировать читателей Delegation |
| R-01 | Role catalog | Нет устойчивого списка role.code | Утвердить коды без выдумывания |
| R-02 | Role mapping | Нет полной исполняемой role→permission таблицы | После R-01 построить seed matrix и validator |

## 5. Контрольные инварианты для реализации

1. WorkspaceMember и ProjectParticipant независимы; одно не создаёт другое.
2. WorkspaceRoleAssignment не даёт Project access.
3. ProjectRoleAssignment действует только в одном Project и только в своём временном интервале.
4. Выход из Workspace не должен автоматически удалять ProjectParticipant; выход из Project прекращает Project access, включая own history.
5. Создание/отзыв role assignment не меняет исторические строки задним числом.
6. Founder role assignment меняется только по коллективной ProjectDecision procedure.
7. Делегат не может делегировать дальше и не может получить полномочие шире делегатора.
8. AuditEvent пишет доверенный серверный actor; update/delete запрещены.
9. Project export не обходит отдельные Evidence/Audit permissions.
10. Все операции с полиморфными object references проверяют object_type, object_id и Project ownership на сервере.

## 6. Статус

- Первый проход по 14 Identity / Workspace / Project таблицам составлен.
- Реестр фиксирует как разрешённые команды, так и пробелы, которые нельзя безопасно заполнить предположениями.
- Role seed mapping не считается готовым: отсутствуют подтверждённые role codes и полный grant list.
- Логическая модель доступа требует синхронизации с принятыми ACL-AUD-01…12.
- Следующий этап: разрешить W-01…W-03, P-01…P-03, U-01, D-01, R-01/R-02; затем продолжить ACL-матрицу для ProjectDecision/Profile, Agreements и ContributionInput.
- MySQL DDL не создаётся до отдельного утверждения Physical ER.


## 2.15. PROJECT_DECISIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание обычного ProjectDecision | project.decision.create | ProjectParticipant с действующим permission → ProjectDecision | Project | Не является GovernanceDecision; при изменении Agreement не заменяет AgreementVersion | Обязательный AuditEvent |
| Просмотр одного решения/списка | project.decision.view | Project actor → ProjectDecision | Project | Только разрешённый Project; не открывает Agreement или Governance data сверх отдельных permissions | Аудировать значимые просмотры по политике |
| Исправление/замена решения | project.decision.create — новая запись с supersedes_decision_id | Project actor → новая ProjectDecision | Project | Старое решение неизменно; self-supersedes запрещён; один predecessor не получает двух successor, если линейность подтверждена | Обязательный AuditEvent |
| Изменение текста/основания существующей записи | Запрещено | — | — | Изменение только новой superseding записью | — |
| Формирование списка ProjectDecisionParticipant | Системная часть команды project.decision.create | System → snapshot участников решения | Project | Связанные ProjectParticipant должны быть из того же Project | Аудировать вместе с созданием решения |
| Физическое удаление | Запрещено | — | — | Сохранять историю решений и supersedes chain | — |

## 2.16. PROJECT_DECISION_PARTICIPANTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Просмотр списка участников и acknowledgement status | project.decision.view | Project actor → participants конкретного ProjectDecision | Project | Список доступен только при доступе к решению; не раскрывает данные других Project | По политике чтения |
| Фиксация собственного acknowledgement / disagreement | project.decision.acknowledge | User → собственная строка ProjectDecisionParticipant | Project | Только собственная запись; не голос, не меняет decision_text и не изменяет чужие статусы | Обязательный AuditEvent |
| Создание/изменение состава участников после фиксации | Не определено отдельной командой; в MVP считать частью создания ProjectDecision и не разрешать произвольное изменение | — | Project | Для изменения состава — новая запись/процедура, если отдельно определена | Audit |
| Изменение participation_role / acknowledgement чужого участника | Запрещено обычному участнику | — | Project | Субъект не может ACK за другого | Отказ аудируется |
| Физическое удаление | Запрещено | — | — | Сохранять подтверждения и историю | — |

## 2.17. PROJECT_PROCESS_PROFILE_VERSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Просмотр текущей/исторической версии профиля | project.process_profile.view | Project actor → ProfileVersion | Project | Только соответствующий Project; Contributor видит профиль в объёме, необходимом для разрешённого собственного процесса | По политике чтения |
| Создание/публикация новой версии | project.process_profile.manage | Уполномоченный Project actor → новая ProfileVersion | Project | version_no уникален; версия неизменяема после публикации; обязательны author/time/reason; совместимость правил и стадий проверяется до публикации | Обязательный AuditEvent |
| Изменение опубликованной версии | Запрещено | — | — | Только новая версия; нельзя UPDATE исторического profile definition | — |
| Удаление версии | Запрещено, если версия опубликована или использована | — | — | История сохраняется | — |
| Автоматическое переключение всех ContributionInput на новую версию | Запрещено | — | — | Изменение Project profile не переводит уже начатые процессы | — |

## 2.18. CONTRIBUTION_INPUT_PROFILE_ASSIGNMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Начальное назначение профиля при создании ContributionInput | Системная часть contribution_input.create_own / contribution_input.create_for_other | System → новый ContributionInput | Project | Используется версия, действующая на момент создания; Input и ProfileVersion должны принадлежать одному Project; assignment создаётся атомарно | Audit в составе создания Input |
| Просмотр assignment/history | Наследуется от project.process_profile.view либо от разрешённого чтения parent ContributionInput (`contribution_input.view_own` / `contribution_input.view_project`) в объёме parent visibility | Actor → assignment | Project | Не открывать чужой Input или профиль другого Project | По политике чтения |
| Явный перевод незавершённого ContributionInput на другую версию | project.process_profile.manage | Уполномоченный Project actor → новая assignment | Project | Обязательны reason/actor/time; закрыть прежний интервал и создать новый атомарно; проверять уже выполненные этапы, review locks и совместимость с AgreementContributionRule; один Project | Обязательный AuditEvent |
| Изменение/удаление исторического assignment | Запрещено | — | — | Только закрытие текущего интервала и добавление новой строки; прошлые периоды неизменяемы | — |
| Автоматический перевод при публикации нового Project profile | Запрещено | — | — | Новая версия действует для новых Input; существующие переводятся только явно | — |

## 3. Обновлённое состояние первого прохода

Первый сегмент Identity / Workspace / Project: 14 таблиц. Второй сегмент Project Decisions / Process Profiles: 4 таблицы. Итого первый пооперационный проход охватывает 18 из 51 предметной таблицы MVP.

Операции с командами `project.decision.create/view/acknowledge` и `project.process_profile.view/manage` уже имеют permission-коды в существующем каталоге. Новые permission-коды для этих четырёх таблиц не вводились.

Открытый вопрос для ProjectDecisionParticipant: кто и по какому правилу может менять состав адресатов после создания решения. До отдельного решения список участников считается снимком, создаваемым атомарно с ProjectDecision; ACK/ DISAGREED может изменить только сам участник.


## 2.19. AGREEMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Agreement | agreement.create | Project actor → Agreement | Project | Agreement создаётся в конкретном Project; Actor должен иметь активное участие и соответствующее permission | Обязательный AuditEvent |
| Просмотр Agreement | AgreementParty либо явно разрешённый Project access (ACL-06); отдельного agreement.view нет | Actor → Agreement | Agreement внутри Project | Workspace Admin/Platform Operator не получают доступ автоматически; видимость ограничивается сторонами/явным Project grant | Аудировать чувствительные просмотры |
| Изменение Agreement draft (type/status и draft metadata) | agreement.edit_draft | Уполномоченный Project actor → Agreement | Project | Только до вступления условий в силу; нельзя изменять исторический Agreement | Обязательный AuditEvent |
| Изменение Agreement status / закрытие | **GAP A-01:** точные допустимые status transitions и отдельное значение edit_draft для закрытия не определены | Actor → Agreement | Project | Не считать любое изменение status разрешённым | Аудировать после определения |
| Удаление Agreement | Не определено; не выполнять физическое удаление, если уже есть parties/versions/facts | — | — | История договорённости должна сохраняться | — |

## 2.20. AGREEMENT_PARTIES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Добавление стороны в draft | agreement.edit_draft | Agreement editor → ProjectParticipant as party | Agreement/Project | ProjectParticipant должен относиться к тому же Project; организация/LegalEntity в MVP не допускается | Обязательный AuditEvent |
| Просмотр состава сторон | AgreementParty либо явно разрешённый Project access по ACL-06 | Actor → AgreementParty | Agreement/Project | Не раскрывать чужие Agreement | Чтение по политике; административные запросы аудировать |
| Изменение party_role / состава до вступления версии в силу | agreement.edit_draft | Agreement editor → AgreementParty | Agreement/Project | Проверить уникальность (agreement, participant, role); после вступления условий в силу не переписывать историю сторон | Обязательный AuditEvent |
| Подтверждение своей стороны | agreement.confirm_party | User, соответствующий ProjectParticipant → собственная AgreementParty | Agreement/Project | Нельзя подтверждать от имени другого участника; подтверждение не заменяет agreement.publish_version | Обязательный AuditEvent |
| Удаление стороны после подтверждения/использования | Не допускается обычным удалением; требуется отдельная версия/процедура изменения сторон, если применимо | — | — | Сохранить provenance и историю | — |

## 2.21. AGREEMENT_VERSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание/редактирование draft version | agreement.edit_draft | Agreement editor → AgreementVersion | Agreement/Project | Только draft; обе текстовые формы должны быть согласованы со структурированными AgreementTerm | Обязательный AuditEvent |
| Публикация/введение версии в действие | agreement.publish_version | Уполномоченный Project actor → AgreementVersion | Agreement/Project | Проверить подтверждения необходимых сторон, даты, целостность текста/terms/rules; опубликованная версия immutable | Обязательный AuditEvent |
| Просмотр версии и исторических условий | AgreementParty либо явно разрешённый Project access | Actor → AgreementVersion | Agreement/Project | История доступна только при доступе к Agreement; чтение не даёт права редактирования | Чувствительные просмотры аудируются |
| Изменение вступившей в силу версии | Запрещено | — | — | Только новая версия с новым version_no и change_reason | — |
| Физическое удаление версии | Запрещено после публикации/использования | — | — | Исторические условия сохраняются | — |

## 2.22. AGREEMENT_TERMS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание/изменение term в draft | agreement.edit_draft | Agreement editor → AgreementTerm | Agreement/Project | Для MVP только утверждённые term_type HOURLY_RATE и RISK_COEFFICIENT; typed values должны соответствовать term_type | Обязательный AuditEvent |
| Просмотр term | AgreementParty либо явно разрешённый Project access | Actor → AgreementTerm | Agreement/Project | Экономические условия не открываются по одному Workspace membership | По политике чтения |
| Изменение term опубликованной версии | Запрещено | — | — | Изменение оформляется новой AgreementVersion | — |
| Физическое удаление term опубликованной версии | Запрещено | — | — | Сохранить историческую воспроизводимость | — |

## 2.23. CONTRIBUTION_TYPES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение каталога ContributionType | Разрешённый Project/Agreement context; внутренний catalog read | Actor → ContributionType | Global reference | Не раскрывает Project data | По необходимости |
| Создание/изменение/retire code/name/description/status | Только versioned catalog/deployment principal; Project role permissions не определены | Catalog admin → ContributionType | Platform/config | Расширяемый справочник; использованные коды не переименовывать/не удалять, только retire | Deployment audit |

## 2.24. MEASUREMENT_METHODS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение справочника Method | Внутренний catalog read либо в контексте доступного Agreement/ContributionInput | Actor → MeasurementMethod | Global reference | Само чтение не даёт права менять методику | По необходимости |
| Создание/изменение/retire Method definition | **GAP M-01:** владелец и permission управления глобальным каталогом методик не определены | Catalog admin → MeasurementMethod | Platform/config | Не выводить из agreement.edit_draft или measurement.create | Deployment/config audit после определения |

## 2.25. METHOD_VERSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание новой версии методики | **GAP M-02:** нет permission на управление глобальными MethodVersion | Catalog admin → MethodVersion | Platform/config | Новая версия с version_no; проверка valid interval; used version immutable | Deployment/config audit после определения |
| Просмотр версии | В контексте AgreementContributionRule/MeasurementRecord и доступного parent object | Actor → MethodVersion | Global reference | Не открывает связанный закрытый Project/Agreement | По политике чтения |
| Изменение definition/period использованной версии | Запрещено | — | — | Только новая версия; воспроизводимость ранее выполненных измерений обязательна | — |
| Удаление использованной версии | Запрещено | — | — | Сохранять версии, на которые ссылаются AgreementContributionRule/MeasurementRecord | — |

## 2.26. AGREEMENT_CONTRIBUTION_RULES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание/изменение правила в draft AgreementVersion | agreement.edit_draft | Agreement editor → AgreementContributionRule | Agreement/Project | UNIQUE(version, contribution_type); method_version совместима с contribution_type; measurement_required требует method_version; profile-stage compatibility проверяется до публикации | Обязательный AuditEvent |
| Просмотр правила | AgreementParty либо явно разрешённый Project access; для Input — через разрешённое чтение parent ContributionInput | Actor → Rule | Agreement/Project | Не раскрывать условия чужого Agreement | По политике чтения |
| Публикация правил вместе с AgreementVersion | agreement.publish_version | Уполномоченный Project actor → version + rules snapshot | Agreement/Project | Все rules immutable после публикации; проверка FULL/EXTENDED/BASIC, required stages, MethodVersion и type compatibility | Обязательный AuditEvent |
| Изменение опубликованного правила | Запрещено | — | — | Только новая AgreementVersion и новый rule set | — |
| Физическое удаление правила, использованного ContributionInput | Запрещено | — | — | Исторические Input сохраняют применимое правило | — |

## 3.1. Обновлённое состояние предметного прохода

Дополнительно покрыты 8 таблиц Agreements / Types / Methods:
`agreements`, `agreement_parties`, `agreement_versions`, `agreement_terms`, `contribution_types`, `measurement_methods`, `method_versions`, `agreement_contribution_rules`.

Новые permission-коды для этих таблиц не вводились. Используются `agreement.create`, `agreement.edit_draft`, `agreement.publish_version`, `agreement.confirm_party`, а также существующие Project/profile/read permissions.

Открыты: A-01 — Agreement lifecycle transitions; M-01/M-02 — владелец и permission для изменения глобального каталога Method/MethodVersion. До решения глобальные каталоги не должны изменяться через пользовательские Project commands.



## 2.27. WORK_ITEMS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание WorkItem | project.manage | Project actor → WorkItem | Project | WorkItem.project_id берётся из разрешённого Project | Обязательный AuditEvent |
| Просмотр WorkItem/list | project.view | Project actor → WorkItem | Project | Только соответствующий Project | По политике чтения |
| Изменение title/description/status | project.manage | Project actor → WorkItem | Project | Допустимые status transitions проверяются доменной командой; нельзя менять Project ownership | Обязательный AuditEvent |
| Закрытие WorkItem | project.manage | Project actor → WorkItem | Project | Закрытие не удаляет WorkLog и историю | Обязательный AuditEvent |
| Физическое удаление | Запрещено обычной командой; soft lifecycle только если определён статусом | — | — | Сохранять ссылки из WorkLog | — |

## 2.28. WORK_LOGS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание собственного WorkLog | work_log.create_own | User → собственный ProjectParticipant | Project | created_by_user_id совпадает с User ProjectParticipant; делегированное создание запрещено; work_item и ContributionInput должны принадлежать тому же Project/Participant | Обязательный AuditEvent |
| Просмотр собственного WorkLog | Own-read при активном ProjectParticipant | User → собственные WorkLog | Project | Только собственные записи; после выхода доступ прекращается | Чувствительные просмотры по политике |
| Просмотр WorkLog проекта | work_log.view_project | Project actor → WorkLog | Project | Только соответствующий Project; permission read-only | По политике чтения |
| Изменение до downstream lock | work_log.edit_own | Автор → собственный WorkLog | Project | Только до блокировки; до UPDATE создаётся WorkLogRevision в одной транзакции; обязательная причина | Обязательный AuditEvent + Revision |
| Отмена до downstream lock | work_log.cancel_own | Автор → собственный WorkLog | Project | Только до блокировки; CANCELLED; физическое удаление запрещено; Revision создаётся атомарно | Обязательный AuditEvent + Revision |
| Коррекция после downstream lock | work_log.correct_own | Автор → собственный WorkLog | Project | Только собственная заблокированная запись; обязательная причина; REPLACE сохраняет Project/Participant/Input; открывает review при связке с ContributionInput | Обязательный AuditEvent + WorkLogCorrection |
| Изменение после lock напрямую | Запрещено | — | — | Только WorkLogCorrection; не переписывать downstream | Отказ аудируется |

## 2.29. WORK_LOG_REVISIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Revision | Системная часть work_log.edit_own / work_log.cancel_own | System → WorkLogRevision | Project | Снимок прежних значений, причина, changed_by и changed_at создаются в одной транзакции с изменением WorkLog | Append-only; audit в составе команды |
| Просмотр собственной истории | Own-read при активном ProjectParticipant | Автор → собственные revisions | Project | Только собственный WorkLog; после выхода недоступна | По политике чтения |
| Просмотр истории проекта | work_log.view_project | Project actor → revisions | Project | В рамках Project scope | По политике чтения |
| Изменение/удаление Revision | Запрещено | — | — | Append-only | — |

## 2.30. WORK_LOG_CORRECTIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание correction | work_log.correct_own | Автор исходного WorkLog → WorkLogCorrection | Project | corrected_by_user_id должен совпадать с автором source WorkLog; source должна быть ACTIVE и downstream-locked; один direct correction; REPLACE/CANCEL typed rules | Обязательный AuditEvent |
| Создание replacement WorkLog | Системная часть work_log.correct_own | System → новая WorkLog | Project | Тот же Project/Participant/ContributionInput; created_by_user_id совпадает с автором исходной WorkLog; source получает SUPERSEDED | Audit в составе correction |
| Просмотр собственной correction/status | Own-read автора при активном ProjectParticipant | Автор → собственная WorkLogCorrection | Project | Только созданная им correction и статус review; не открывает чужие downstream records | По политике чтения |
| Просмотр review correction | contribution.review.view | Назначенный Reviewer → correction и dependency closure | Project | Только назначенный review; Evidence binary отдельно требует evidence.view | Аудировать доступ к review |
| Закрытие/отмена correction после создания | Не предусмотрено как свободное удаление; lifecycle определяется review status и typed outcome | — | Project | Не переписывать correction; все шесть стадий должны получить исход | Audit |
| Изменение/удаление correction | Запрещено | — | — | История сохраняется | — |

## 2.31. WORK_LOG_CORRECTION_REVIEW_ITEMS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание initial review items | Системная часть WorkLogCorrection create | System → ReviewItems | Project | Создать items по dependency closure для всех шести стадий атомарно | Audit в составе correction |
| Просмотр items | contribution.review.view | Назначенный Reviewer → ReviewItems | Project | Только dependency closure назначенного review | Аудировать |
| Фиксация решения item | contribution.review.work | Назначенный Reviewer → ReviewItem | Project | Rationale обязателен для NO_CHANGE_REQUIRED/NOT_APPLICABLE; REVISED требует соответствующего stage-specific permission и replacement FK; item decision immutable | Обязательный AuditEvent |
| Закрытие всего review | contribution.review.close | Назначенный Reviewer → WorkLogCorrection | Project | Только после исхода каждого item и полного покрытия применимых стадий; stage-specific permissions не подменяются | Обязательный AuditEvent |
| Изменение/удаление item после фиксации решения | Запрещено | — | — | Исправление — новая корректирующая цепочка, не переписывание принятого item | — |

## 2.32. CONTRIBUTION_INPUTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание собственного Input | contribution_input.create_own | User → собственный ProjectParticipant | Project | Own check; требует действующей ProfileVersion и атомарной начальной ProfileAssignment; AgreementRule nullable для сырого факта | Обязательный AuditEvent |
| Создание Input за другого участника | contribution_input.create_for_other + действующая Delegation | Delegate User → Input, принадлежащий другому ProjectParticipant | Project/object/time | Delegation совпадает по Project, permission, сроку и object scope; submitted_by_user_id — фактический Actor; delegator не может расширить полномочия | Обязательный AuditEvent с delegation_id |
| Просмотр собственного Input | contribution_input.view_own при активном ProjectParticipant | User → собственные Input | Project | Только own records; после выхода доступ прекращается | По политике чтения |
| Просмотр Input проекта | contribution_input.view_project | Project actor → ContributionInput | Project | Только соответствующий Project; поля ограничиваются ролью/Agreement visibility | По политике чтения |
| Изменение submitted fact/status | **GAP CI-01:** отдельная команда редактирования/отмены ContributionInput и permission не определены | Actor → Input | Project | Не выводить из create/view permissions; после downstream-обработки изменения должны проходить версионный/корректирующий процесс | До решения — deny |
| Физическое удаление | Запрещено для зарегистрированного факта | — | — | Исторический факт сохраняется | — |

## 2.33. CONTRIBUTION_INPUT_VALUES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание значений при Input create | Системная часть contribution_input.create_own / contribution_input.create_for_other | System → InputValue | Project | Атомарно с Input; все значения относятся к родительскому Input | Audit в составе Input create |
| Просмотр значений | Наследуется от contribution_input.view_own / contribution_input.view_project | Actor → InputValue | Project | Поля и история только в рамках видимости parent Input | По политике чтения |
| Изменение/удаление | **GAP CI-02:** отдельная семантика исправления значений не определена | Actor → InputValue | Project | Не допускать прямой UPDATE, который меняет уже использованные source values | До решения — deny; сохранять историю |

## 2.34. MEASUREMENT_RECORDS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание MeasurementRecord | measurement.create | Уполномоченный Project actor → MeasurementRecord | Project | Только при measurement_required, применимом AgreementRule и профиле EXTENDED/FULL; MethodVersion совместима с ContributionType; review lock отсутствует | Обязательный AuditEvent |
| Просмотр MeasurementRecord | measurement.view | Actor → MeasurementRecord | Project | Доступ только при доступе к parent Input/Project; бинарное Evidence отдельно требует evidence.view | По политике чтения |
| Пересмотр результата | measurement.create | Уполномоченный actor → новая MeasurementRecord | Project | Новая запись supersedes предыдущую; прежняя immutable; полный новый WorkLogMeasurement set создаётся атомарно | Обязательный AuditEvent |
| Изменение результата/метода в существующей записи | Запрещено | — | — | Исправление только новой superseding записью/review flow | — |
| Физическое удаление | Запрещено после фиксации | — | — | Сохранять lineage | — |

## 2.35. WORK_LOG_MEASUREMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание полного набора links | Системная часть measurement.create | System → WorkLogMeasurement set | Project | Проверить один Project, один Participant, один Input; included_quantity в WorkLog.unit; full vs partial exclusivity; aggregate <= WorkLog.quantity | Audit в составе Measurement create |
| Просмотр links | measurement.view + доступ к parent MeasurementRecord и WorkLog | Actor → links | Project | Не раскрывать WorkLog, недоступные Actor | По политике чтения |
| Добавление/изменение/удаление link после фиксации MeasurementRecord | Запрещено | — | — | При пересмотре новая MeasurementRecord и полный новый link set; старые связи неизменяемы | — |

## 2.36. EVIDENCE

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Загрузка нового Evidence | evidence.upload | User → новый Evidence | Project | owner_user_id — фактический uploader; проверка Project access, размера, MIME/content sniffing, SHA-256 и storage key | Обязательный AuditEvent |
| Просмотр метаданных | Доступ к разрешённой родительской записи или разрешённая операция управления Evidence | Actor → Evidence metadata | Project | Нет общего самостоятельного каталога; не раскрывать связи к недоступным parent records | По политике чтения |
| Получение бинарного содержимого | evidence.view | Actor → binary Evidence | Project | Permission проверяется отдельно от parent metadata; URI/key не является разрешением; проверяется Project и ownership/relationship | Чтение/выдача содержимого аудируется |
| Повторная загрузка поверх существующего Evidence | Запрещено | — | — | Новый файл = новая Evidence запись | — |
| Физическое удаление | Не допускается обычным пользователем | — | Project | Удаление/отзыв доступа — отдельная аудируемая процедура; retention rules сохраняют provenance | — |

**GAP E-01:** Contributor seed boundary включает evidence.upload и evidence.attach_own, но не включает evidence.view автоматически. Следовательно, автор загрузки не получает право читать бинарное содержимое автоматически. Нужно подтвердить, что Contributor должен получать evidence.view для собственных Evidence, либо сохранить строгое разделение.

## 2.37. CONTRIBUTION_INPUT_EVIDENCE

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Привязка собственного Evidence к собственному Input | evidence.attach_own | User → ContributionInputEvidence | Project | Evidence.owner_user_id соответствует Actor; Input собственный; один Project; Input доступен Actor | Обязательный AuditEvent |
| Привязка чужого Evidence к Input | Отдельное основание не утверждено; knowledge of ID недостаточно | Actor → link | Project | Не разрешать через evidence.attach_own | До решения — deny |
| Просмотр связи/метаданных | Наследуется от видимости parent Input; содержимое отдельно требует evidence.view | Actor → link | Project | Нет доступа через одну только видимость другой сущности | По политике чтения |
| Отвязка/удаление link | **GAP E-02:** нет отдельного permission/точного parent operation | Actor → link | Project | Не удалять Evidence; unlink — отдельная аудируемая команда | До решения — deny |

## 2.38. MEASUREMENT_EVIDENCE

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Привязка Evidence к MeasurementRecord | measurement.evidence.attach | Project actor → MeasurementEvidence | Project | Проверить доступ к MeasurementRecord, Evidence Project/owner, отсутствие review lock; чужой Evidence не связывать только по ID | Обязательный AuditEvent |
| Просмотр связи/метаданных | measurement.view и видимость parent MeasurementRecord; содержимое дополнительно evidence.view | Actor → link | Project | Связь не раскрывает binary | По политике чтения |
| Отвязка/удаление link | **GAP E-03:** точное permission/правило unlink не определено | Actor → link | Project | Не удалять Evidence; сохранить аудит | До решения — deny |

## 3.2. Обновлённое состояние предметного прохода

Добавлен первый рабочий ACL-проход по 12 таблицам WorkItem / WorkLog / ContributionInput / Measurement / Evidence:
`work_items`, `work_logs`, `work_log_revisions`, `work_log_corrections`, `work_log_correction_review_items`, `contribution_inputs`, `contribution_input_values`, `measurement_records`, `work_log_measurements`, `evidence`, `contribution_input_evidence`, `measurement_evidence`.

Новые вопросы, требующие решения:
- CI-01: можно ли редактировать/отменять уже отправленный ContributionInput, и каким version/correction workflow;
- CI-02: как исправлять ContributionInputValue, особенно после использования в ContributionSource;
- E-01: должен ли uploader иметь evidence.view для собственного бинарного Evidence;
- E-02/E-03: отдельное основание для unlink ContributionInputEvidence и MeasurementEvidence.

До решения действует deny-by-default; никаких новых permission-кодов для этих пробелов не придумано.


## 2.19. AGREEMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Agreement | agreement.create | Project actor с permission → Agreement | Project | Agreement создаётся только внутри Project, где Actor имеет действующее участие/основание; стороны назначаются отдельно | Обязательный AuditEvent |
| Просмотр Agreement | AgreementParty либо явно предоставленный project access (ACL-06) | Actor → Agreement | Agreement/Project | Сам факт Workspace membership не даёт доступа; проверяется принадлежность Agreement к Project и видимость сторон | Чтение по политике; административные просмотры аудируются |
| Изменение draft metadata/status | agreement.edit_draft | Project actor → Agreement | Project | Только пока нет вступившей в силу версии; нельзя переписывать уже заключённые условия | Обязательный AuditEvent |
| Архивирование/закрытие Agreement | **GAP A-01:** явный lifecycle permission/transition не определён | Actor → Agreement | Project | Не удалять AgreementVersion и исторические связи | До решения — deny |
| Физическое удаление Agreement | Запрещено при наличии истории/связей | — | — | Не каскадно удалять AgreementParty/Version/Contribution records | — |

## 2.20. AGREEMENT_PARTIES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Добавление стороны | agreement.edit_draft | Project actor → ProjectParticipant как AgreementParty | Agreement/Project | ProjectParticipant должен быть из того же Project; LegalEntity/организации в MVP не допускаются | Обязательный AuditEvent |
| Просмотр состава сторон | AgreementParty либо явно предоставленный project access по ACL-06 | Actor → AgreementParty | Agreement | Только разрешённая Agreement | По политике чтения |
| Изменение party_role в draft | agreement.edit_draft | Project actor → AgreementParty | Agreement | Только до вступления версии в силу; уникальность пары Agreement/Participant/role | Обязательный AuditEvent |
| Удаление стороны из draft | agreement.edit_draft | Project actor → AgreementParty | Agreement | Только до заключения/использования версии; после вступления в силу историческую сторону не удалять, изменение — новая версия/процедура | Обязательный AuditEvent |
| Подтверждение собственной стороны | agreement.confirm_party | User → собственная AgreementParty | Agreement | Только собственная сторона; подтверждение не даёт права менять текст/условия; чужую сторону подтвердить нельзя | Обязательный AuditEvent |

## 2.21. AGREEMENT_VERSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание draft version | agreement.edit_draft | Project actor → новая AgreementVersion | Agreement/Project | version_no уникален; автор/причина фиксируются; версия относится к тому же Agreement | Обязательный AuditEvent |
| Просмотр версии и согласованного текста | AgreementParty либо явно предоставленный project access по ACL-06 | Actor → AgreementVersion | Agreement | Доступ к версии наследуется от Agreement; тексты не открываются только по знанию ID | По политике чтения |
| Публикация/вступление версии в силу | agreement.publish_version | Уполномоченный Project actor → AgreementVersion | Agreement/Project | Должны быть выполнены необходимые подтверждения сторон по agreement.confirm_party; явные valid_from/valid_to; не публиковать неоднозначные/несогласованные условия | Обязательный AuditEvent |
| Изменение версии после вступления в силу | Запрещено | — | — | Любое изменение текста, параметров или периода — новая версия | — |
| Отзыв/закрытие действующей версии | **GAP A-02:** permission и правила досрочного прекращения не определены | Actor → AgreementVersion | Agreement | Не переписывать исторический текст; новая версия/отдельное событие lifecycle требует решения | До решения — deny |
| Физическое удаление версии | Запрещено после согласования/публикации/использования | — | — | Сохранять исходный и parameterized text | — |

## 2.22. AGREEMENT_TERMS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание/изменение Term в draft version | agreement.edit_draft | Project actor → AgreementTerm | Agreement/Project | Проверить term_type и PD-04 mapping: HOURLY_RATE = rate_amount + currency_code; RISK_COEFFICIENT = risk_coefficient; mixed/partial values запрещены | Обязательный AuditEvent |
| Просмотр Term | AgreementParty либо явно предоставленный project access по ACL-06 | Actor → AgreementTerm | Agreement | Видимость наследуется от AgreementVersion | По политике чтения |
| Фиксация Term при публикации | Системная часть agreement.publish_version | System → неизменяемые Term values | Agreement | Структурированные значения должны соответствовать parameterized_agreed_text | Аудировать вместе с публикацией |
| Изменение Term опубликованной версии | Запрещено | — | — | Новая AgreementVersion | — |

## 2.23. CONTRIBUTION_TYPES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение каталога типов | В контексте разрешённой Project/Agreement операции; отдельный permission каталога не определён | Actor → ContributionType | Catalog | Не открывать скрытые/retired типы как доступные для новых фактов; исторические ссылки должны читаться | По политике каталога |
| Создание/изменение/retire типа | **GAP C-01:** нет permission и владельца каталога в ACL | Catalog administrator → ContributionType | Platform/config | Не переименовывать используемые code; не удалять использованные типы; retirement вместо удаления | Только versioned config/admin audit |
| Выбор типа в AgreementContributionRule / ContributionInput | agreement.edit_draft или contribution_input.create_own/create_for_other соответственно | Actor → ссылка на ContributionType | Project | Тип должен быть активным для новых операций; Input type должен совпадать с типом Rule | Аудировать в составе parent command |

## 2.24. AGREEMENT_CONTRIBUTION_RULES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание/изменение Rule в draft AgreementVersion | agreement.edit_draft | Project actor → AgreementContributionRule | Agreement/Project | Уникальная пара AgreementVersion + ContributionType; MethodVersion должна быть совместима с ContributionType; measurement_required требует MethodVersion | Обязательный AuditEvent |
| Просмотр Rule | AgreementParty либо явно предоставленный project access по ACL-06; также через разрешённый ContributionInput | Actor → Rule | Agreement/Project | Не открывать правила другого Project | По политике чтения |
| Публикация Rule | Системная проверка при agreement.publish_version | System → Rule | Agreement/Project | Проверить применимость к Project profile: BASIC не допускает MeasurementRecord; valuation только FULL; valuation_required конфликт должен блокировать последующую valuation/completion | Audit вместе с публикацией |
| Изменение Rule после публикации версии | Запрещено | — | — | Новая AgreementVersion и новые Rules; исторические Input сохраняют точную ссылку на правило | — |

## 2.25. MEASUREMENT_METHODS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение справочника методик | В контексте разрешённого Agreement/Measurement; отдельный catalog permission не определён | Actor → MeasurementMethod | Catalog | Доступ только к методикам, доступным для соответствующего Project/Agreement | По политике каталога |
| Создание/изменение/retire методики | **GAP M-01:** нет permission/владельца каталога в ACL | Catalog administrator → MeasurementMethod | Platform/config | Используемые code не переименовывать и не удалять; retirement вместо удаления | Versioned config/admin audit |

## 2.26. METHOD_VERSIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание новой версии методики | **GAP M-02:** нет отдельного catalog permission; не следует автоматически использовать agreement.edit_draft для глобального MethodVersion | Method owner/catalog administrator → MethodVersion | Platform/config | version_no уникален; definition с schema_version для JSON; дата — календарная; после использования неизменяема | Versioned config audit |
| Просмотр MethodVersion | AgreementParty/project access через Rule или measurement.view для связанного MeasurementRecord | Actor → MethodVersion | Project/Agreement | Показывать версию, фактически использованную в Rule/Measurement; не заменять историческую версию текущей | По политике чтения |
| Retire MethodVersion | **GAP M-03:** lifecycle permission/правило отсутствует | Catalog administrator → MethodVersion | Platform/config | Не удалять и не менять уже использованную версию; новые Rule не должны ссылаться на retired version без явного разрешения | До решения — deny |
| Изменение определения после использования | Запрещено | — | — | Только новая MethodVersion | — |

## 2.27. CONTRIBUTION_INPUTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание собственного Input | contribution_input.create_own | Активный ProjectParticipant → собственный ContributionInput | Project | project_participant_id принадлежит Actor; при отсутствии AgreementRule разрешён только raw fact; должна атомарно создаться initial ProfileAssignment | Обязательный AuditEvent |
| Создание Input за другого участника | contribution_input.create_for_other + действующая Delegation с тем же permission | Delegate User → ContributionInput для указанного ProjectParticipant | Project/object | Проверить делегатора, target participant, object scope, срок, Project и отсутствие self-escalation; submitted_by_user_id — фактический Actor | Обязательный AuditEvent с delegation_id |
| Просмотр собственного Input | contribution_input.view_own + активное ProjectParticipant | User → собственный ContributionInput | Project | Только own subject; после выхода из Project доступ прекращается | По политике чтения |
| Просмотр Input проекта | contribution_input.view_project | Project actor → ContributionInput | Project | Только разрешённый Project; не даёт прав на изменение/recognition/valuation | По политике чтения |
| Изменение описания/параметров/значений до downstream processing | **GAP I-01:** отдельное permission и точные границы редактирования не определены | Actor → ContributionInput | Project | Не предполагать, что create_own даёт update; после downstream processing immutable/correction process required | До решения — deny |
| Отмена/withdrawal Input | **GAP I-02:** нет явного permission и lifecycle transitions | Actor → ContributionInput | Project | Не путать с WorkLogCorrection; при наличии зависимых результатов требуется отдельный review/correction protocol | До решения — deny |
| Физическое удаление Input | Запрещено после регистрации/использования | — | — | Исторические связи/аудит сохраняются | — |

## 2.28. CONTRIBUTION_INPUT_VALUES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание значений вместе с Input | Системная часть contribution_input.create_own / contribution_input.create_for_other | System → ContributionInputValue | Project | Проверить единицы, value_role, валюту; сумма/количество не агрегируются между разными ролями/единицами | Аудит в составе Input |
| Просмотр значений | Наследуется от contribution_input.view_own / contribution_input.view_project | Actor → values своего разрешённого Input | Project | Значения не открывают parent Input или другие values | По политике чтения |
| Изменение значений до downstream processing | **GAP I-03:** наследовать право изменения Input нельзя, пока не утверждено I-01 | Actor → InputValue | Project | После downstream processing неизменяемы; correction требует отдельного процесса | До решения — deny |
| Удаление/перезапись исторических значений | Запрещено после регистрации/использования | — | — | Исправление — отдельная версия/correction, если будет утверждено | — |

## 2.29. MEASUREMENT_RECORDS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание MeasurementRecord | measurement.create | Уполномоченный Project actor → MeasurementRecord | Project | Только если правило требует measurement и ProfileVersion допускает этап; MethodVersion должна совпадать с AgreementRule; проверить lock/dependency closure | Обязательный AuditEvent |
| Просмотр MeasurementRecord | measurement.view | Project actor → MeasurementRecord | Project | Проверить parent ContributionInput visibility; не выдавать доступ к Evidence content без evidence.view | По политике чтения |
| Фиксация результата/изменение до использования | **GAP M-04:** создание определено, update semantics не определена | Actor → MeasurementRecord | Project | Безопасный default: результат immutable после записи; исправление — новая MeasurementRecord с supersedes link | До решения — deny |
| Пересмотр результата | measurement.create как создание новой записи (если это точная семантика команды) | Уполномоченный Project actor → новая MeasurementRecord | Project | Предыдущая становится SUPERSEDED; один непосредственный successor; фиксировать причину и provenance; проверять dependency closure и lock | Обязательный AuditEvent |
| Удаление MeasurementRecord | Запрещено | — | — | Только superseding revision; сохранять прежний результат | — |

## 3. Обновлённое состояние первого прохода

Добавлены 10 таблиц Agreement / Method / ContributionInput / Measurement:
- agreements;
- agreement_parties;
- agreement_versions;
- agreement_terms;
- contribution_types;
- agreement_contribution_rules;
- measurement_methods;
- method_versions;
- contribution_inputs;
- contribution_input_values;
- measurement_records.

Фактически это 11 таблиц (перечень выше имеет 11 строк). С учётом предыдущих 18 таблиц документированный проход охватывает 29 из 51 предметной таблицы.

**Открытые ACL gaps этого сегмента:** A-01/A-02 (Agreement lifecycle), C-01 (ContributionType catalog governance), M-01/M-02/M-03 (Method catalog/version governance), I-01/I-02/I-03 (ContributionInput update/withdraw/value corrections), M-04 (MeasurementRecord update/revision authority). До решения эти операции закрыты по умолчанию; create permissions не трактуются как update/delete.


## 2.30. WORK_ITEMS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание WorkItem | project.manage | Project actor → WorkItem | Project | project_id должен быть Project, где Actor имеет permission | Обязательный AuditEvent |
| Просмотр WorkItem | project.view в разрешённом Project | Project actor → WorkItem | Project | Только Project scope | По политике чтения |
| Изменение title/description/status | project.manage | Project actor → WorkItem | Project | Допустимые status transitions должны проверяться; не изменять WorkLog/ContributionInput автоматически | Обязательный AuditEvent |
| Закрытие WorkItem | project.manage | Project actor → WorkItem | Project | Закрытие не удаляет WorkLog; проверить незавершённые зависимости | Обязательный AuditEvent |
| Физическое удаление | Не допускается после использования; отдельное permission не определено | — | — | Сохранять WorkLog и provenance | — |

## 2.31. WORK_LOGS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание собственного WorkLog | work_log.create_own | User → собственный ProjectParticipant / WorkLog | Project | created_by_user_id соответствует User ProjectParticipant; делегированное создание WorkLog запрещено; work_item и ContributionInput должны принадлежать тому же Project/Participant | Обязательный AuditEvent |
| Просмотр собственного WorkLog | Собственный ProjectParticipant при активном участии | User → собственный WorkLog | Project | Только собственные записи; после выхода из Project доступ прекращается | По политике чтения |
| Просмотр WorkLog проекта | work_log.view_project | Project actor → WorkLog | Project | Founder/Owner и PM в пределах полномочий; Reviewer/Observer/прочие — только при явном grant; право не даёт write | По политике чтения |
| Изменение до downstream lock | work_log.edit_own | Автор → собственный WorkLog | Project | Только до первой downstream-записи, блокирующей WorkLog; старая версия и причина фиксируются в WorkLogRevision в той же транзакции | Обязательный AuditEvent |
| Отмена до downstream lock | work_log.cancel_own | Автор → собственный WorkLog | Project | Только до блокировки; статус CANCELLED, физическое удаление запрещено; создаётся WorkLogRevision | Обязательный AuditEvent |
| Коррекция после lock | work_log.correct_own | Автор → собственная WorkLogCorrection | Project | Только собственная запись; обязательная причина; REPLACE сохраняет того же ProjectParticipant и ContributionInput; correction и review открываются атомарно | Обязательный AuditEvent |
| Прямое изменение/удаление после lock | Запрещено | — | — | Только WorkLogCorrection; downstream results не переписываются автоматически | — |

## 2.32. WORK_LOG_REVISIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Revision | Системная часть work_log.edit_own / work_log.cancel_own | System → WorkLogRevision | Project | Снимок прежних значений, changed_by_user_id, changed_at и обязательная причина; атомарно с изменением WorkLog | Audit в составе команды |
| Просмотр собственной истории | Собственное участие и собственный WorkLog | Автор → WorkLogRevision | Project | Только история собственного WorkLog; после выхода доступ прекращается | По политике чтения |
| Просмотр истории проекта | work_log.view_project | Project actor → WorkLogRevision | Project | Наследует видимость WorkLog; не открывает другие Project | По политике чтения |
| Изменение/удаление Revision | Запрещено | — | — | Append-only history | — |

## 2.33. WORK_LOG_CORRECTIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Correction | work_log.correct_own | Автор исходного WorkLog → WorkLogCorrection | Project | Источник должен быть заблокирован; одна непосредственная correction; обязательная причина; replacement сохраняет Project/Participant/Input и исходного автора | Обязательный AuditEvent |
| Просмотр собственной Correction и статуса review | Автор correction; собственное участие активно | Автор → WorkLogCorrection | Project | Не даёт доступа к unrelated downstream results; после выхода доступ прекращается | По политике чтения |
| Просмотр review и dependency closure | contribution.review.view | Назначенный Reviewer → Correction/review closure | Project | Только зафиксированный closure; бинарное Evidence отдельно требует evidence.view | Значимый read audit |
| Ведение review / решения по items | contribution.review.work | Назначенный Reviewer → review items | Project | Само по себе не создаёт Measurement/Verification/Acceptance/Contribution/Valuation/Ledger; для REVISED нужны stage-specific permissions | Обязательный AuditEvent |
| Закрытие review | contribution.review.close | Назначенный Reviewer → Correction | Project | Все items решены; покрыты все шесть стадий; author WorkLogCorrection не получает review powers автоматически; конфликт интересов/саморевью должен быть исключён по назначению | Обязательный AuditEvent |
| Изменение correction после создания | Запрещено; review state изменяется только допустимыми workflow commands | — | — | История correction immutable | — |

## 2.34. WORK_LOG_CORRECTION_REVIEW_ITEMS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Начальное создание items | Системная часть work_log.correct_own | System → ReviewItem set | Project | Полный dependency closure; один item на каждый текущий эффективный результат и stage-level item для стадии без результата; атомарно с Correction/locks | Audit в составе открытия review |
| Просмотр items | contribution.review.view; автор видит только статус своей Correction в объёме ACL-AUD-05 | Actor → ReviewItems | Project | Reviewer видит только назначенный closure; автор не получает автоматический доступ к содержимому всех downstream records | По политике чтения |
| Фиксация решения item | contribution.review.work | Назначенный Reviewer → один ReviewItem | Project | REVISED требует соответствующую stage-specific permission и replacement FK; NO_CHANGE_REQUIRED требует rationale; item immutable после фиксации | Обязательный AuditEvent |
| Повторное изменение принятого decision | Запрещено | — | — | Ошибка исправляется новым допустимым review/correction flow, не UPDATE history | — |
| Физическое удаление | Запрещено | — | — | Review provenance и dependency closure сохраняются | — |

## 2.35. WORK_LOG_MEASUREMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание link set при MeasurementRecord | Системная часть measurement.create | System → WorkLogMeasurement set | Project | Только WorkLog того же Project/Participant и с допустимым Input; NULL included_quantity означает полное включение и эксклюзивно; partial quantities > 0, unit совпадает, сумма не превышает WorkLog.quantity | Audit в составе measurement command |
| Просмотр links | measurement.view + visibility parent MeasurementRecord/WorkLog | Actor → WorkLogMeasurement | Project | Не раскрывать чужие WorkLog сверх разрешённого closure | По политике чтения |
| Изменение links после фиксации MeasurementRecord | Запрещено | — | — | При пересмотре MeasurementRecord создаётся новая запись и полный новый link set; старый набор неизменяем | — |
| Удаление links | Запрещено | — | — | Не переносить/не перепривязывать старые links к новой MeasurementRecord | — |

## 2.36. EVIDENCE

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Загрузка нового Evidence | evidence.upload | User → новый Evidence | Project | Проверить active ProjectParticipant, Project scope, MIME sniffing, allowlist и лимит PT-07; owner_user_id устанавливает сервер | Обязательный AuditEvent |
| Просмотр метаданных | Видимость разрешённой parent ContributionInput/MeasurementRecord либо операция управления Evidence | Actor → Evidence metadata | Project | Самостоятельный общий каталог/поиск не открывается; знать evidence_id недостаточно | Чувствительные запросы аудируются |
| Получение бинарного содержимого | evidence.view + видимость разрешённой parent record | Actor → Evidence content | Project | Проверка при каждой выдаче; URI/key не является bearer authorization; выдавать короткоживущую ссылку только после проверки | Обязательный AuditEvent |
| Изменение описания/метаданных | **GAP E-01:** нет отдельной команды/permission для редактирования Evidence metadata | Owner/authorized actor → Evidence | Project | Не расширять evidence.upload или evidence.view на update | До решения — deny |
| Удаление/отзыв доступа к файлу | Отдельная аудируемая операция, permission не определён | Authorized actor → Evidence | Project | Не удалять, пока Evidence используется связями; физическое удаление не является обычным ACL action | До решения — deny |
| Перезагрузка/замена бинарного файла | Новая Evidence record; старую сохранять | User → new Evidence | Project | Не переписывать checksum/content существующей Evidence | Audit |

## 2.37. CONTRIBUTION_INPUT_EVIDENCE

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Привязка Evidence к собственному Input | evidence.attach_own | Owner/автор → link | Project | Только собственный ContributionInput и собственное Evidence; совпадение Project; чужой evidence_id не даёт доступа | Обязательный AuditEvent |
| Привязка Evidence к чужому Input | Отдельная делегация на contribution_input.create_for_other не расширяется автоматически на attach; требуется отдельное явное полномочие/основание | Actor → link | Project | До утверждения команды считать запрещённой | Deny by default |
| Просмотр связи и метаданных | Видимость parent ContributionInput | Actor → link/Evidence metadata | Project | Бинарное содержимое дополнительно требует evidence.view | По политике чтения |
| Отвязка Evidence | **GAP E-02:** отдельное permission и условия immutable provenance не определены | Actor → link | Project | Не удалять Evidence; сохранить audit/provenance | До решения — deny |
| Физическое удаление link | Запрещено для уже использованной связи без отдельной процедуры | — | — | Историческая доказательная связь сохраняется | — |

## 2.38. MEASUREMENT_EVIDENCE

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Привязка Evidence к MeasurementRecord | measurement.evidence.attach | Project actor с доступом к MeasurementRecord → link | Project | Проверить Project ownership; не подменяет ContributionInputEvidence; Evidence и MeasurementRecord одного Project | Обязательный AuditEvent |
| Просмотр связи/метаданных | measurement.view + видимость parent MeasurementRecord | Actor → link/Evidence metadata | Project | Бинарное содержимое отдельно требует evidence.view | По политике чтения |
| Отвязка Evidence | **GAP E-03:** отдельная операция/permission не определены | Actor → link | Project | После фиксации MeasurementRecord не изменять набор Evidence; пересмотр — новая MeasurementRecord и полный новый набор | До решения — deny |
| Физическое удаление link | Запрещено после фиксации MeasurementRecord | — | — | Исторический набор Evidence сохраняется | — |

## 3. Обновлённое состояние первого прохода

Добавлены 9 таблиц:
- work_items;
- work_logs;
- work_log_revisions;
- work_log_corrections;
- work_log_correction_review_items;
- work_log_measurements;
- evidence;
- contribution_input_evidence;
- measurement_evidence.

С учётом предыдущих 29 таблиц документированный проход охватывает 38 из 51 предметной таблицы.

Открытые ACL gaps: E-01/E-02/E-03 (редактирование метаданных и detach Evidence); отдельно делегированное attach к чужому Input; точные правила конфликта интересов для reviewer WorkLogCorrection. До решения — deny by default. WorkLog correction/review permissions и lock closure остаются раздельными; review permissions не заменяют stage-specific permissions.


## 2.39. VERIFICATION_RECORDS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание VerificationRecord | contribution_input.verify | Назначенный Reviewer/уполномоченный Project actor → ContributionInput | Project | Проверка факта и Evidence не равна Acceptance; проверить parent visibility, Evidence metadata/content отдельно; self-verification определяется Agreement/Project policy, универсального запрета в ER нет | Обязательный AuditEvent |
| Просмотр VerificationRecord | Наследуется от contribution_input.view_own / contribution_input.view_project или contribution.review.view внутри correction closure | Actor → VerificationRecord | Project | Только связанный Input; бинарное Evidence требует evidence.view | По политике чтения |
| Повторная проверка/пересмотр | contribution_input.verify | Уполномоченный Reviewer → новая VerificationRecord | Project | Предыдущая запись SUPERSEDED; новая с supersedes_verification_id; один непосредственный successor; Input тот же | Обязательный AuditEvent |
| Изменение/удаление существующей записи | Запрещено | — | — | Только новая superseding запись | — |

## 2.40. ACCEPTANCES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Acceptance | acceptance.decide | Назначенный Reviewer/Acceptor → ContributionInput | Project | Самоприёмка запрещена: decided_by_participant_id != participant исходного Input; делегирование приёмки в MVP запрещено | Обязательный AuditEvent |
| Просмотр Acceptance | Наследуется от contribution_input.view_own / contribution_input.view_project; Reviewer дополнительно contribution.review.view в correction closure | Actor → Acceptance | Project | Доступ только к parent Input; собственное участие не даёт доступа к другим участникам | По политике чтения |
| Пересмотр решения | acceptance.decide | Уполномоченный Acceptor → новая Acceptance | Project | Старая запись SUPERSEDED; новая с supersedes_acceptance_id; один непосредственный successor; повторно проверить запрет самоприёмки | Обязательный AuditEvent |
| Изменение/удаление существующего решения | Запрещено | — | — | Только новая superseding Acceptance | — |

## 2.41. CONTRIBUTIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Признание Contribution | contribution.recognize | Уполномоченный Project actor → новый Contribution | Project | Только на основании допустимых Input/Measurement/Acceptance; все источники должны иметь исторический ProfileAssignment FULL для valuation; проверить все source rules, allocations и lock closure | Обязательный AuditEvent |
| Просмотр Contribution | Наследуется от разрешённой Project/object visibility по ACL-AUD-07 | Actor → Contribution | Project | Founder — Project scope; PM/Reviewer — назначенные полномочия/dependency closure; Contributor — собственные и явно открытые данные; Observer — явно разрешённое чтение | По политике чтения |
| Пересмотр/замена Contribution | contribution.recognize | Уполномоченный Project actor → новая Contribution | Project | Ссылка supersedes_contribution_id; тот же Project/Participant/ContributionType; старая версия SUPERSEDED; одна непосредственная successor; provenance источников сохраняется | Обязательный AuditEvent |
| Отзыв без замены | contribution.recognize | Уполномоченный Project actor → Contribution | Project | WITHDRAWN только отдельным обоснованным решением; не удалять источники и историю | Обязательный AuditEvent |
| Изменение/удаление существующего Contribution | Запрещено | — | — | Новая версия или withdrawal | — |

## 2.42. CONTRIBUTION_SOURCES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Source allocations | Системная часть contribution.recognize | System → ContributionSource set | Project | Проверить Contribution и Input в одном Project; InputValue принадлежит тому же Input; сумма активных allocations не превышает source value; lock InputValue и Project anchor | Аудит в составе recognition |
| Просмотр Source links | Наследуется от разрешённого чтения Contribution и parent ContributionInput | Actor → ContributionSource | Project | Показывать только источники, доступные Actor; не раскрывать чужие Input через ссылку | По политике чтения |
| Изменение allocation / состава источников | Не UPDATE; новая Contribution version через contribution.recognize | Actor/System → новый Source set | Project | Предыдущий Source set остаётся историческим; суммарные allocations проверяются под lock | Обязательный AuditEvent |
| Физическое удаление/перезапись | Запрещено после признания | — | — | Исторический provenance сохраняется | — |

## 2.43. CONTRIBUTION_VALUATIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание Valuation | valuation.create | Уполномоченный Project actor → ContributionValuation | Project | Все source Input имеют историческую ProfileAssignment FULL; valuation_required всех source rules должно совпадать; конфликт блокирует; валюта/unit и basis фиксируются | Обязательный AuditEvent |
| Просмотр Valuation | Наследуется от разрешённой видимости соответствующей Contribution по ACL-AUD-07 | Actor → Valuation | Project | Не вводить отдельное valuation.view; право чтения не даёт create/withdraw | По политике чтения |
| Пересмотр оценки | valuation.create | Уполномоченный actor → новая Valuation | Project | Старая SUPERSEDED; новая с supersedes_valuation_id; сохраняются Contribution/lineage, currency_or_unit и valuation_basis; одна непосредственная successor | Обязательный AuditEvent |
| Отзыв оценки без замены | valuation.create | Уполномоченный actor → Valuation | Project | WITHDRAWN; обязательная причина в AuditEvent; не считать отзывом Contribution | Обязательный AuditEvent |
| Изменение/удаление содержимого оценки | Запрещено | — | — | Только новая valuation или withdrawal | — |

## 2.44. BALANCE_TYPES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Чтение справочника | В составе разрешённого Ledger view | Actor → BalanceType | Project/catalog | Не даёт доступ к LedgerEntry | По политике чтения |
| Создание/изменение/retire кода | **GAP L-01:** владелец справочника и catalog permission не определены | Trusted catalog administrator → BalanceType | Platform/config | Код не переиспользовать, используемые значения не удалять/не менять смысл | До определения — только versioned config path |
| Удаление используемого BalanceType | Запрещено | — | — | Исторические LedgerEntry сохраняют FK | — |

## 2.45. CONTRIBUTION_LEDGER_ENTRIES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Первичная posting при recognition | Системная часть contribution.recognize | System → LedgerEntry | Project | Нельзя принимать произвольный Ledger payload; posting следует из признанного Contribution и согласованных правил; одна транзакция с recognition | Audit в составе recognition |
| Другие системные posting | Только соответствующая доменная команда и её permission | System → LedgerEntry | Project | Каждая запись имеет доменное основание; не использовать ручной generic posting | Обязательный AuditEvent |
| Просмотр собственного Ledger | ledger.view_own + активное ProjectParticipant | User → LedgerEntry собственного участника | Project | Own-read прекращается при выходе из Project | По политике чтения |
| Просмотр Ledger проекта | ledger.view_project | Project actor → LedgerEntry | Project | Только разрешённый Project; не даёт права корректировки | По политике чтения |
| Ручное создание/изменение/удаление | Запрещено | — | — | LedgerEntry immutable; произвольный CRUD отсутствует | — |
| Исправление | ledger.adjust только через LedgerCorrection (см. следующую таблицу) | Actor → correction workflow | Project | Не UPDATE source entry | Обязательный AuditEvent |

## 2.46. CONTRIBUTION_LEDGER_CORRECTIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание LedgerCorrection | ledger.adjust | Уполномоченный Project actor → LedgerCorrection | Project | Только current effective source; source не исправлялся ранее; full reversal обязателен, replacement optional; одинаковые Project/Participant/balance_type и форма измерения; atomic source+reversal+replacement+correction | Обязательный AuditEvent |
| Просмотр Correction и причины | Наследуется от ledger.view_own / ledger.view_project соответствующей записи | Actor → LedgerCorrection | Project | Не вводить отдельное permission; видимость обеих legs и причины согласована с source Ledger visibility | По политике чтения |
| Повторная коррекция | ledger.adjust | Уполномоченный actor → новая Correction на текущую replacement leg | Project | Оригинал immutable; исправлять можно только текущую effective leg, не исходный уже компенсированный entry | Обязательный AuditEvent |
| Изменение/удаление Correction | Запрещено | — | — | Только новая Correction chain | — |

## 3. Обновлённое состояние первого прохода

Добавлены 8 предметных таблиц:
- verification_records;
- acceptances;
- contributions;
- contribution_sources;
- contribution_valuations;
- balance_types;
- contribution_ledger_entries;
- contribution_ledger_corrections.

Balance остаётся SQL VIEW в MVP и не считается отдельной предметной таблицей.

Итого документированный пооперационный проход: 46/51 предметных таблиц. Открытый вопрос L-01: владелец и permission для управления справочником BalanceType. Также нужно подтвердить project-level self-verification policy; логическая модель не устанавливает универсальный запрет самопроверки, в отличие от самоприёмки.


## 2.47. GOVERNANCE_POLICIES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Просмотр опубликованной/исторической Policy | governance.decision.view для Policy, связанной с доступным Decision; либо явно разрешённое Project read | Actor → GovernancePolicy | Project | Только Project scope; не открывает individual votes | По политике чтения |
| Подготовка draft новой версии | governance.policy.manage | Уполномоченный Project actor → новая GovernancePolicy | Project | Новая версия; существующая Policy immutable; version_no уникален | Обязательный AuditEvent |
| Одобрение новой Policy | governance.decision.create в рамках отдельного GovernanceDecision по действующей Policy | Участники, допущенные к этой категории решения → GovernanceDecision | Project | Policy не может одобрить сама себя; решение использует ранее действовавшую Policy | Audit vote/decision |
| Публикация одобренной Policy | governance.policy.manage | Уполномоченный actor → GovernancePolicy | Project | approved_by_decision_id обязателен и ссылается на закрытое положительное Decision того же Project; valid_from может быть будущим; интервалы не пересекаются | Обязательный AuditEvent |
| Изменение опубликованной Policy | Запрещено | — | — | Только новая версия; исторические Decision сохраняют ссылку на конкретную Policy | — |
| Досрочное прекращение/отзыв Policy | **GAP G-01:** отдельный permission/переход не определён | Actor → Policy | Project | Не переписывать историю; до решения — deny | — |

## 2.48. VOTING_WEIGHT_ASSIGNMENTS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Назначение веса | governance.weight.assign | Уполномоченный Project actor → ProjectParticipant | Project | Вес не выводится из роли, вклада, оценки или доли; обязателен reason; интервалы не перекрываются | Обязательный AuditEvent |
| Изменение веса | governance.weight.assign | Actor → новая VotingWeightAssignment | Project | Закрыть прежний интервал и создать новый; не UPDATE истории | Обязательный AuditEvent |
| Отзыв/закрытие назначения | governance.weight.assign | Actor → active assignment | Project | Закрыть valid_to; уже открытый Decision сохраняет свой electorate snapshot и applied_weight | Обязательный AuditEvent |
| Просмотр собственного веса | Собственный ProjectParticipant + разрешённый Project read | User → собственные assignments | Project | Не раскрывает чужие назначения | По политике чтения |
| Просмотр/листинг всех весов | governance.weight.assign либо явно назначенное governance read basis | Actor → assignments | Project | Только конкретный Project; не смешивать с индивидуальными голосами | Аудировать административный листинг |
| Физическое удаление/перезапись | Запрещено | — | — | Исторические интервалы сохраняются | — |

## 2.49. GOVERNANCE_DECISIONS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание draft Decision | governance.decision.create | Уполномоченный Project actor → GovernanceDecision | Project | Зафиксировать точную GovernancePolicy, category, subject, description, immutable options; допуск задаётся Policy, не ролью автоматически | Обязательный AuditEvent |
| Открытие голосования | governance.decision.create | Уполномоченный actor → Decision + electorate snapshot | Project | Снимок создаётся атомарно; если snapshot не сформирован полностью, Decision не открывается; участник допускается только по decision_rules | Обязательный AuditEvent |
| Просмотр Decision и агрегированного результата | governance.decision.view | Project actor → Decision | Project | Не раскрывает индивидуальные чужие голоса; random draw protocol входит в агрегированный audit view | По политике чтения |
| Досрочное закрытие | governance.decision.close | Явно уполномоченный actor → open Decision | Project | До обычного deadline; обязательная причина; закрытый результат не редактируется | Обязательный AuditEvent |
| Продление срока | governance.decision.extend | Явно уполномоченный actor → open Decision | Project | Только до текущего deadline; новый срок и причина обязательны; после истечения/закрытия запрещено | Обязательный AuditEvent |
| Автоматическое закрытие/подсчёт | Trusted Governance system | System → Decision | Project | Атомарно с голосами/раундами; closed_by_user_id NULL для system close | System AuditEvent |
| Изменение options/policy после открытия | Запрещено | — | — | Исходные options и pinned Policy immutable; исключение — вычисляемый список вариантов раунда из Draw history | — |

## 2.50. GOVERNANCE_ELECTORATE_ENTRIES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Создание electorate snapshot | Системная часть governance.decision.create при открытии | System → полный electorate set | Project | Один участник на Decision; фиксировать eligibility, reason, weight и captured_at; NOT_ELIGIBLE остаётся в snapshot, weight=0 если нет assignment | Audit в составе открытия |
| Просмотр собственного snapshot entry | Собственный ProjectParticipant + governance.decision.view | User → собственная запись | Project | Участник видит собственную eligibility/weight, не чужие индивидуальные данные | По политике чтения |
| Просмотр полного electorate snapshot | governance.decision.view | Project actor → snapshot | Project | Показывать состав/eligibility согласно Policy; не раскрывать individual votes | По политике чтения |
| Изменение/удаление snapshot | Запрещено после открытия Decision | — | — | Snapshot общий для всех раундов и immutable | — |

## 2.51. GOVERNANCE_VOTES

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Подача собственного голоса | governance.vote.cast + ELIGIBLE snapshot entry | User → собственный логический голос | Project/Decision/round | Только собственный ProjectParticipant; только до deadline; только активный option key текущего раунда либо ABSTAIN | Обязательный AuditEvent |
| Изменение собственного голоса | governance.vote.cast | User → новая immutable vote version | Project/Decision/round | Закрыть предыдущую версию и создать новую атомарно; вес брать из snapshot, не из текущего assignment | Обязательный AuditEvent |
| Отзыв собственного голоса | governance.vote.cast | User → новая version со статусом WITHDRAWN и vote_value NULL | Project/Decision/round | Только собственный голос до deadline; история сохраняется | Обязательный AuditEvent |
| Просмотр собственного голоса/history | Собственный ProjectParticipant + governance.decision.view | User → собственные Vote versions | Project/Decision | Участник всегда видит собственные волеизъявления в доступном Decision | По политике чтения |
| Просмотр чужих индивидуальных голосов | governance.vote.view_individual | Явно уполномоченный actor → чужие Vote versions | Project/Decision | Не выдаётся автоматически Founder/PM/Reviewer/Observer/Platform Operator; scope конкретного Decision; аудит обязателен | Обязательный AuditEvent |
| Просмотр агрегированного результата | governance.decision.view | Project actor → aggregated tally | Project/Decision | Не раскрывать индивидуальные голоса | По политике чтения |
| Изменение/удаление старой vote version | Запрещено | — | — | Только новая version; intervals non-overlapping and contiguous | — |

## 2.52. GOVERNANCE_RANDOM_DRAWS

| Команда | Permission / основание | Actor → Subject | Scope | Self/conflict/delegation | Audit / тип |
|---|---|---|---|---|---|
| Проведение жеребьёвки | Trusted Governance system внутри close/count/next-round command | System → GovernanceRandomDraw | Project/Decision/round | CSPRNG; canonical candidate order; commitment/context; algorithm id/version; result immutable; seed disclosure per PT-08 | System AuditEvent |
| Просмотр протокола жеребьёвки | governance.decision.view | Project actor → Draw | Project/Decision | Доступ к protocol не раскрывает индивидуальные голоса | По политике чтения |
| Независимая проверка результата | governance.decision.view + доступ к завершённому protocol/revealed seed, когда раскрытие безопасно | Authorized auditor/Project actor → Draw evidence | Project/Decision | Повторное вычисление по сохранённым candidate order/algorithm/version/seed; не менять исход | Проверка аудируется |
| Изменение/повторная запись Draw | Запрещено | — | — | Ошибка требует отдельной корректирующей governance procedure; исходная запись immutable | — |

## 3. Финальный охват ACL command matrix

Добавлены последние 6 предметных таблиц Governance:
- governance_policies;
- voting_weight_assignments;
- governance_decisions;
- governance_electorate_entries;
- governance_votes;
- governance_random_draws.

В сумме с ранее документированными 45 предметными таблицами получается 51/51 предметная таблица MVP. BALANCE — SQL VIEW; BALANCE_TYPES — supporting reference catalog и не входит в 51. Review Lock Registry — техническая таблица, не предметная сущность.

Открытый ACL gap G-01: досрочное прекращение GovernancePolicy. Операция остаётся deny-by-default до решения. Остальные Governance operations сопоставлены с существующими permissions или системными действиями; individual vote read остаётся отдельным `governance.vote.view_individual`.
