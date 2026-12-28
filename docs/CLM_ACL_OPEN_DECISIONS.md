# CLM — Открытые решения ACL после полного инвентаря

**Статус:** УТВЕРЖДЕНО ПОЛЬЗОВАТЕЛЕМ ЦЕЛИКОМ. Все рекомендуемые решения разделов 2–4, включая CO-01 и CO-02, приняты без изменений. Альтернативы отклонены.  
**Основание:** `CLM_ACL_COMMAND_MATRIX_MVP.md`, `CLM_ACCESS_MODEL.md`, `CLM_ER_MODEL.md`, физические спецификации MySQL.  
**Назначение:** закрыть 25 зафиксированных ACL gaps и два правила конфликта интересов до seed mapping и runtime implementation.

## 1. Принцип

До утверждения:
- перечисленные команды остаются deny-by-default;
- не расширять существующие permissions по аналогии;
- не добавлять таблицы или поля в Logical/Physical ER только ради удобства ACL;
- не создавать MySQL DDL;
- системные/каталожные операции не превращать в пользовательские полномочия без отдельного основания.

## 2. Рекомендуемый пакет решений

| ID | Вопрос | Рекомендуемое решение | Альтернатива |
|---|---|---|---|
| U-01 | User profile, provisioning, deactivate/delete | Вынести в Auth/Identity contour. User видит только собственный профиль; создание/деактивация — trusted identity provider. Не удалять User, пока на него есть исторические ссылки; при необходимости — деактивация/анонимизация по отдельной retention procedure. | Ввести отдельную platform-level административную роль и команды профиля/блокировки; потребует расширить scope model за пределы WORKSPACE/PROJECT. |
| W-01 | Создание Workspace | Создавать Workspace только через trusted onboarding/provisioning command. Не добавлять Workspace Admin permission на создание собственного Workspace. | Добавить `workspace.create` с отдельным PLATFORM scope и назначением authenticated User; потребует расширить permission scope catalog. |
| W-02 | Изменение Workspace metadata/settings | Добавить отдельный `workspace.manage` (WORKSPACE); выдавать Workspace Administrator. `workspace.member.manage` оставить только для membership lifecycle. | Расширить `workspace.member.manage` на настройки Workspace, смешав две ответственности. |
| W-03 | Archive/close Workspace | Не включать в MVP. Workspace нельзя физически удалять; lifecycle archive/retention — отдельный future requirement. | Ввести `workspace.archive` и отдельную процедуру восстановления/retention. |
| P-01 | Создание Project | Добавить `project.create` со scope WORKSPACE; назначать Workspace Administrator. Project создаётся внутри доступного Workspace, но Workspace membership не даёт доступа к его бизнес-данным. | Создание только через trusted onboarding/system command без пользовательского permission. |
| P-02 | Изменение Project metadata | Добавить `project.metadata.manage` со scope PROJECT; Founder и назначенный PM могут получить его явно. Не расширять `project.manage`, который сейчас означает WorkItem lifecycle. | Расширить `project.manage` и на Project metadata. |
| P-03 | Project status/close/archive | `project.archive` остаётся единственной командой перевода в ARCHIVED. Не разрешать произвольное изменение status. Если нужен отдельный бизнес-статус CLOSED, определить его переходы и отдельное право позднее. | Ввести `project.close` отдельно от `project.archive`. |
| D-01 | Чтение Delegation | Читают delegator и delegate — только собственные Delegation; пользователь с `delegation.manage` видит Delegation своего Project. Founder/PM не получают доступ автоматически. | Открыть список всем участникам с `project.view`; менее конфиденциально. |
| R-01 | Нормативные role.code | Утвердить WorkspaceRole: `WORKSPACE_ADMINISTRATOR`. ProjectRole: `FOUNDER`, `PROJECT_MANAGER`, `CONTRIBUTOR`, `REVIEWER`, `OBSERVER`, `CONSULTANT`. Project Owner считать отображаемым синонимом FOUNDER. Platform Operator оставить вне ProjectRole/WorkspaceRole как технический principal. Исторические SQLite codes FOUNDER/CONTRIBUTOR/REVIEWER — только совпадающие прототипные подсказки, не источник миграции. | Ввести отдельный PROJECT_OWNER и отдельную PlatformRole модель; расширяет число ролей/контуров. |
| R-02 | Полный role→permission seed mapping | После R-01 утвердить least-privilege mapping: Workspace Administrator — только Workspace permissions; Founder — Project governance/management базового уровня; PM — только явно назначенное operational management; Contributor — own WorkLog/Input; Reviewer — review и явно назначенные stage permissions; Observer — только read-only grants; Consultant — без автоматических grants, отдельный допуск к голосованию; Platform Operator — без business grants. `audit.view`, `ledger.adjust`, `delegation.manage`, `project.restore`, `project.export` не выдавать базовым ролям автоматически. | Назначать все permissions индивидуально без role seed grants; проще в модели, но тяжелее администрировать. |
| A-01 | Agreement archive/close | Не вводить отдельное архивирование Agreement в MVP. Не удалять Agreement; история определяется версиями и valid periods. Состояние/закрытие договора уточнять отдельным решением, если появится сценарий. | Добавить `agreement.close` с отдельным approval/consent workflow сторон. |
| A-02 | Досрочное прекращение AgreementVersion | Не поддерживать досрочное termination отдельной командой в MVP. Период версии — явно согласованные valid_from/valid_to; изменение условий/срока требует новой AgreementVersion и согласия сторон. | Добавить `agreement.terminate_version` с обязательным подтверждением сторон и отдельным событием termination. |
| C-01 | ContributionType catalog | Каталог управляется versioned deployment/seed principal; business users не создают и не меняют type. Используемый code не переименовывать/не удалять; только retire. | Добавить `contribution_type.manage` для отдельной catalog-admin роли. |
| M-01 | MeasurementMethod catalog | Управление глобальным каталогом через versioned deployment/seed principal; нет пользовательского CRUD. | Добавить `measurement_method.manage` для catalog administrator. |
| M-02 | Создание MethodVersion | Новые версии создаются только через versioned catalog deployment. Автор и дата сохраняются; после использования definition immutable. `agreement.edit_draft` не даёт права менять глобальную методику. | Добавить `method_version.create` для назначенного Method Owner. |
| M-03 | Retire MethodVersion | Только catalog deployment может переводить версию в RETIRED. Существующие AgreementRule/MeasurementRecord продолжают ссылаться на неё; новые Rules не могут выбирать retired version. | Ввести отдельный `method_version.retire` permission. |
| I-01 | Изменение ContributionInput | В MVP сделать ContributionInput immutable после регистрации. Не выдавать update из `create_own`. Если бизнесу потребуется correction, сначала спроектировать отдельный correction workflow с историей; WorkLogCorrection не подменяет его. | Разрешить автору редактировать Input до первой downstream-записи через `contribution_input.edit_own`, но потребуется определить хранение прежних значений/provenance. |
| I-02 | Withdrawal ContributionInput | В MVP не поддерживать отдельное withdrawal после регистрации. Ошибочный Input сохраняется как исторический факт; новая запись не переписывает старую. Для withdrawal после downstream нужен отдельный correction workflow. | Добавить `contribution_input.withdraw_own` для собственного Input до downstream lock с причиной и AuditEvent; после lock — только отдельная correction procedure. |
| I-03 | Correction ContributionInputValue | Values immutable вместе с Input. Не обновлять/удалять отдельную величину. Исправление возможно только в рамках будущего ContributionInputCorrection workflow. | Разрешить замену values до downstream lock через `contribution_input.edit_own` с полной историей изменений. |
| M-04 | MeasurementRecord revision | Существующий `measurement.create` разрешает создать новую superseding MeasurementRecord; не вводить отдельный permission. Исходная запись и WorkLogMeasurement links immutable; причина и actor фиксируются в AuditEvent. | Ввести отдельный `measurement.revise` для явного разграничения первичного измерения и пересмотра. |
| E-01 | Evidence metadata update | Метаданные Evidence immutable после upload. Ошибка исправляется новой Evidence record; старая сохраняется. Не расширять `evidence.upload` на update. | Добавить `evidence.metadata.edit_own` с историей metadata changes. |
| E-02 | Detach Evidence from ContributionInput | Link immutable после создания. Не удалять связь; если неверная, сохранить ошибочную provenance и добавить правильную связь. Отдельный detach workflow — вне MVP. | Добавить `evidence.detach` с причиной, AuditEvent и soft-revocation status на link. |
| E-03 | Detach Evidence from MeasurementRecord | Link set immutable после фиксации MeasurementRecord. При пересмотре — новая MeasurementRecord и полный новый link set. | Добавить `measurement.evidence.detach` до фиксации MeasurementRecord, после — запрещать. |
| L-01 | BalanceType catalog | Versioned deployment/seed principal управляет BalanceType. Business users не меняют catalog; используемый code не переименовывать/не удалять, только retire. | Добавить `balance_type.manage` для отдельной catalog-admin роли. |
| G-01 | Досрочное прекращение GovernancePolicy | Не вводить отдельное early termination в MVP. Действие Policy ограничено valid interval; изменение — новая одобренная версия. Нельзя задним числом отменить Policy, по которой уже открыты Decision. | Добавить `governance.policy.terminate` с обязательным GovernanceDecision и сохранением открытых Decision на pinned Policy. |

## 3. Правила конфликта интересов — отдельное согласование

| ID | Вопрос | Рекомендуемое решение | Альтернатива |
|---|---|---|---|
| CO-01 | Может ли участник проверять собственный ContributionInput? | Запретить self-verification по тому же ProjectParticipant, как минимум когда AgreementContributionRule требует независимую проверку. Reviewer может проверять факты других участников. | Оставить решение за AgreementContributionRule/Project policy без общего запрета. |
| CO-02 | Может ли автор WorkLogCorrection участвовать в её downstream review? | Запретить автору correction и владельцу исходного WorkLog принимать решения по review items; требуется независимый Reviewer. При нехватке Reviewer review остаётся открытым до назначения. | Запретить только принятие REVISED, но разрешить автору фиксировать NO_CHANGE_REQUIRED; менее строго. |

## 4. Предлагаемые новые permission codes (только если пакет утверждён)

- `workspace.manage` — изменение настроек Workspace;
- `project.create` — создание Project в Workspace scope;
- `project.metadata.manage` — изменение метаданных Project.

Остальные рекомендуемые решения намеренно не создают новые пользовательские permissions: они либо оставляют операции системными/каталожными, либо откладывают их из MVP.

## 5. Что зависит от решений

1. R-01 → нормативные role.code и R-02 seed mapping.
2. W-02/P-01/P-02 → обновление permission catalog и scope validation.
3. I-01/I-02/I-03 → решение о неизменяемости ContributionInput и необходимость отдельной correction сущности.
4. E-02/E-03 → политика сохранения/отзыва Evidence links.
5. CO-01/CO-02 → серверные conflict-of-interest guards.
6. После утверждения — обновить Access Model, Logical ER (только если меняется семантика), ACL matrix и audit register; затем построить seed mapping и тестовые сценарии.

**Решение пользователя:** весь рекомендуемый пакет принят целиком. Рекомендуемые role codes, permission codes, lifecycle ограничения, catalog ownership и conflict-of-interest guards являются утверждёнными требованиями MVP. Альтернативы в таблицах не приняты. Следующие документы должны быть синхронизированы с этим решением.


## 6. Последующее решение: назначение AgreementContributionRule к ContributionInput

**Статус:** принято пользователем 2026-12-20.

- Ввести отдельное Project-scoped permission `contribution_input.assign_rule`.
- Кандидатные role mappings: Founder — AUTO, Project Manager — EXPLICIT; seed generation остаётся выключенной до общего утверждения mapping.
- Назначение выполняется отдельной командой и хранится в append-only `ContributionInputRuleAssignment`; первичный ContributionInput и его значения не изменяются.
- Проверять совпадение Project и ContributionType, ACTIVE Agreement и AgreementVersion, эффективный период версии на момент назначения и совместимость с историческим ProjectProcessProfileVersion.
- Каждое назначение требует reason и AuditEvent.
- Повторное назначение требует явного supersedes_assignment_id. Предыдущая запись не обновляется и не удаляется.
- Замена запрещена после появления MeasurementRecord, VerificationRecord, Acceptance или ContributionSource.
- Recognition, review и Ledger Posting используют текущую запись назначения; поле ContributionInput.agreement_contribution_rule_id не переписывается.

Это решение дополняет I-01 и не отменяет независимость регистрации первичного факта от наличия AgreementContributionRule.


## 7. Participant Matching ACL package — accepted implementation direction

**Status:** package direction accepted by the product owner; candidate extension prepared, runtime integration pending.

- CandidateProfile authority is ProjectParticipant-owned. The owner may manage their own profile; delegation is restricted to the exact ProjectParticipant object.
- RequirementVersion, project property definitions, and Matching Session operations use Project scope: Founder baseline, Project Manager only by explicit grant.
- Reviewer may receive explicit read-only candidate/session/source permissions; no requirement or session management.
- Global catalogue preparation and publication are separate platform authorities: `CLM_CATALOG_AUTHOR` prepares; `CLM_ADMIN` publishes. Both are registered User identities assigned only through trusted platform identity provisioning.
- Platform Operator remains technical-only and is not a substitute for CLM_ADMIN.
- The author and publisher of one immutable global version must be different Users.
- Only CandidateProfile management may be delegated, and only for one ProjectParticipant object; no subdelegation, self-delegation, or scope widening.
- All six Project Manager Matching commands are explicitly listed in the extension's operational precedence allowlist.

The candidate package is in `config/acl/participant-matching-acl-extension.v1.json` with a separate schema, command matrix, validator, and tests. It does not change the base ACL manifest or activate grants. Platform identity provisioning, canonical PLATFORM-scope resolution, Delegation runtime integration, and Matching command integration remain engineering work before promotion.
