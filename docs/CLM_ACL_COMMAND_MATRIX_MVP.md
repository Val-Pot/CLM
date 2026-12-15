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

