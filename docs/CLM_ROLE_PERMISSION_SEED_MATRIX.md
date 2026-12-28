# CLM — Role → Permission Seed Matrix (MVP)

**Статус:** human-readable matrix with six newly approved onboarding grants, синхронизируемая с canonical manifest `config/acl/acl-manifest.v1.json`. Решение CON-01 применено (Contributor OWN на evidence.view); шесть onboarding mappings approved: FOUNDER и PROJECT_ADMIN для project.view, project.participant.manage, project.role.assign. Остальные mappings сохраняют candidate status. Это design artifact, не SQL seed.  
**Ветка:** `sqlite/project-onboarding-lifecycle`  
**Основание:** утверждённые R-01/R-02, ACL-AUD-01…12 и пакет `CLM_ACL_OPEN_DECISIONS.md`.

## 1. Правила чтения матрицы

Нормативные role codes:
- WorkspaceRole: WORKSPACE_ADMINISTRATOR.
- ProjectRole: FOUNDER, PROJECT_MANAGER, PROJECT_ADMIN, CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT.
- Platform Operator — технический principal вне этих семи role codes.

- **AUTO** — включать permission в базовый seed grant данной роли.
- **OWN** — включать permission, но command service обязан ограничить действие собственным User/ProjectParticipant/AgreementParty и собственными объектами.
- **EXPLICIT** — не включать в role seed. Разрешать только отдельным Project/Workspace role-permission assignment или допустимой Delegation с конкретным scope.
- **—** — базового grant нет; отсутствие grant означает deny.
- Ни одна роль не получает `audit.view`, `ledger.adjust`, `delegation.manage`, `project.restore`, `project.export` автоматически.
- `Platform Operator` не получает ни одного business permission. Технические операции выполняются отдельными trusted system principals, не этой ролью.
- Наличие permission не отменяет membership, active ProjectParticipant, AgreementParty, object visibility, valid interval, own-scope и CO-01/CO-02 checks.

## 2. Полная матрица (58 permissions; 9 role/principal columns)

| Permission | Scope | Workspace Administrator | Founder | Project Manager | Project Admin | Contributor | Reviewer | Observer | Consultant | Platform Operator | Правило / ограничение |
|---|---|---|---|---|----------------|---|---|---|---|---|---|
| `workspace.view` | WORKSPACE | AUTO | — | — | — | — | — | — | — | — | Просмотр собственного Workspace scope. |
| `workspace.member.manage` | WORKSPACE | AUTO | — | — | — | — | — | — | — | — | Membership lifecycle; не включает настройки и назначение ролей. |
| `workspace.role.assign` | WORKSPACE | AUTO | — | — | — | — | — | — | — | — | Отдельно от membership; self-escalation запрещён. |
| `workspace.manage` | WORKSPACE | AUTO | — | — | — | — | — | — | — | — | Настройки Workspace; не включает Project access. |
| `project.create` | WORKSPACE | AUTO | — | — | — | — | — | — | — | — | Создание Project внутри Workspace. |
| `project.metadata.manage` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Founder/PM получают только отдельным назначением. |
| `project.view` | PROJECT | — | AUTO | AUTO | AUTO | AUTO | AUTO | AUTO | — | — | Базовый Project access для деловых Project roles; scope membership обязателен. |
| `project.manage` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Только WorkItem lifecycle; PM — явное operational назначение. |
| `work_log.create_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | Только собственный ProjectParticipant; PM/Founder — только отдельный grant. |
| `work_log.edit_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | До downstream lock; собственная запись. |
| `work_log.cancel_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | До downstream lock; физическое удаление запрещено. |
| `work_log.correct_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | После lock; correction review обязателен, автор не участвует в review. |
| `work_log.view_project` | PROJECT | — | AUTO | EXPLICIT | — | — | EXPLICIT | EXPLICIT | — | — | Founder baseline; PM, Reviewer, Observer и другие участники — только при явном назначении. |
| `contribution.review.view` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | AUTO | — | — | — | Reviewer sees correction review dependency closure; author own correction status отдельно. |
| `contribution.review.work` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | AUTO | — | — | — | Не заменяет stage-specific permissions; CO-02 guard. |
| `contribution.review.close` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | AUTO | — | — | — | Не заменяет stage-specific permissions; независимый Reviewer. |
| `project.process_profile.view` | PROJECT | — | AUTO | EXPLICIT | EXPLICIT | EXPLICIT | EXPLICIT | EXPLICIT | — | — | Чтение профиля; Project Admin включён по утверждённому ACL-пакету. |
| `project.process_profile.manage` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Founder baseline; PM только explicit operational grant. |
| `project.decision.create` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Обычные ProjectDecision; коллективные решения не подменять Governance. |
| `project.decision.view` | PROJECT | — | AUTO | EXPLICIT | — | EXPLICIT | EXPLICIT | EXPLICIT | — | — | Founder baseline; остальные роли — при явном Project read grant. |
| `project.decision.acknowledge` | PROJECT | — | EXPLICIT | EXPLICIT | — | EXPLICIT | EXPLICIT | EXPLICIT | — | — | Только собственная позиция/acknowledgement; не голос. |
| `project.participant.manage` | PROJECT | — | AUTO | EXPLICIT | AUTO | — | — | — | — | — | Founder и Project Admin approved; PM только при отдельном operational grant. |
| `project.role.assign` | PROJECT | — | AUTO | EXPLICIT | AUTO | — | — | — | — | — | Назначение Project roles; Founder composition только коллективной процедурой; Project Admin — только lower roles. |
| `agreement.create` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Создание draft Agreement; PM — только explicit grant. |
| `agreement.edit_draft` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Только draft; не подтверждает Agreement за стороны. |
| `agreement.publish_version` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Публикация версии не заменяет consent сторон. |
| `agreement.confirm_party` | PROJECT | — | EXPLICIT | EXPLICIT | — | EXPLICIT | EXPLICIT | — | — | — | Только собственная сторона Agreement; роль сама по себе не заменяет AgreementParty. |
| `contribution_input.assign_rule` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Только назначение/явная замена опубликованного применимого Agreement rule; причина и AuditEvent обязательны. |
| `contribution_input.create_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | Contributor создаёт только собственный Input. |
| `contribution_input.create_for_other` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Требуется отдельная Delegation; не grant по роли. |
| `contribution_input.view_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | Только собственные Input; активное участие обязательно. |
| `contribution_input.view_project` | PROJECT | — | AUTO | EXPLICIT | — | — | EXPLICIT | EXPLICIT | — | — | Founder baseline; PM, Reviewer, Observer — explicit read assignment. |
| `evidence.upload` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | Upload permission не даёт права attach к чужому parent. |
| `evidence.attach_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | Только к собственному ContributionInput. |
| `evidence.view` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | EXPLICIT | EXPLICIT | — | — | Contributor OWN только для собственного Evidence при owner + parent visibility + Project scope + active membership; остальные grants — explicit. |
| `measurement.evidence.attach` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Отдельное право на Evidence→MeasurementRecord. |
| `measurement.create` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | EXPLICIT | — | — | — | Stage-specific; Reviewer получает только отдельным назначением. |
| `measurement.view` | PROJECT | — | AUTO | EXPLICIT | — | OWN | EXPLICIT | EXPLICIT | — | — | Founder baseline; Contributor own; PM, Reviewer, Observer explicit. |
| `contribution_input.verify` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | EXPLICIT | — | — | — | Stage-specific; CO-01 self-verification запрещена. |
| `acceptance.decide` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | EXPLICIT | — | — | — | Stage-specific; self-acceptance запрещена. |
| `contribution.recognize` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Stage-specific recognition; отдельное назначение. |
| `valuation.create` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Stage-specific; valuation_required and source rules enforced. |
| `ledger.view_own` | PROJECT | — | EXPLICIT | EXPLICIT | — | OWN | — | — | — | — | Только собственные разрешённые сведения Ledger. |
| `ledger.view_project` | PROJECT | — | AUTO | EXPLICIT | — | — | EXPLICIT | EXPLICIT | — | — | Founder baseline; PM, Reviewer, Observer explicit. |
| `ledger.adjust` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Elevated; full reversal + optional replacement only. |
| `project.archive` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Единственный MVP archive transition; Founder baseline. |
| `project.restore` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Elevated; restore after integrity validation. |
| `project.export` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Elevated; explicit assignment and audit. |
| `delegation.manage` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Elevated; can delegate only own transferable permissions. |
| `audit.view` | BOTH | EXPLICIT | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Never base-seeded; exact scope required and access itself audited. |
| `governance.policy.manage` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Founder baseline; new policy requires collective approval. |
| `governance.weight.assign` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Explicit appointment; weight is not a role. |
| `governance.decision.create` | PROJECT | — | AUTO | EXPLICIT | — | — | — | — | — | — | Founder baseline; electorate snapshot is system-generated. |
| `governance.decision.view` | PROJECT | — | AUTO | EXPLICIT | — | EXPLICIT | EXPLICIT | EXPLICIT | — | — | Founder baseline; остальные роли — явное чтение агрегатов/протокола, без individual votes. |
| `governance.vote.view_individual` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Elevated; not automatically assigned to any role. |
| `governance.vote.cast` | PROJECT | — | EXPLICIT | EXPLICIT | — | EXPLICIT | EXPLICIT | EXPLICIT | EXPLICIT | — | Requires explicit eligibility and weight; Consultant has no automatic grant. |
| `governance.decision.close` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Early close only with explicit grant, reason and audit. |
| `governance.decision.extend` | PROJECT | — | EXPLICIT | EXPLICIT | — | — | — | — | — | — | Before deadline only; explicit grant, reason and audit. |

## 3. Обязательные правила развёртывания

1. Seed создаёт только строки **AUTO** и **OWN**. **EXPLICIT** никогда не материализуется как grant только из факта назначения роли.
2. Для Workspace Administrator допустимы только WORKSPACE-scope permissions. `project.create` — WORKSPACE scope и не даёт доступа к созданным Project.
3. Project roles получают только PROJECT-scope permissions. Исключение `audit.view` с scope BOTH остаётся только индивидуально назначаемым и всегда требует конкретный Workspace или Project scope.
4. Consultant и Platform Operator не получают базовых grants. Для Consultant допускается только отдельное назначение; голосование дополнительно требует включения в GovernanceElectorateEntry со статусом ELIGIBLE и назначенного веса.
5. PM получает только базовый `project.view`; все остальные permissions, включая собственные операции, acknowledgements и party confirmations, назначаются явно. Management role не наследует Contributor own grants. `project.manage` ограничен WorkItem и не включает metadata.
6. Founder baseline не включает elevated permissions и stage-specific permissions, если в матрице явно не стоит AUTO.
7. Reviewer AUTO grants ограничены downstream correction review. Для Verification, Acceptance, Measurement, Recognition, Valuation и Ledger нужны отдельные stage-specific grants.
8. Только роль Contributor получает базовые own grants WorkLog/Input. Founder и PM не наследуют их автоматически; при совмещении ролей grants приходят через Contributor. Эти grants не позволяют создавать WorkLog/Input за другого участника. Делегированная операция требует действующей Delegation и сохраняет фактического actor.
9. Ни один grant не отменяет CO-01: verifier ProjectParticipant не может совпадать с владельцем ContributionInput.
10. Ни один grant не отменяет CO-02: author of WorkLogCorrection и owner of source WorkLog не могут принимать решения по её review items.
11. `agreement.confirm_party` — только собственное подтверждение фактической AgreementParty; role grant не создаёт AgreementParty и не позволяет подтверждать за другого.
12. `governance.vote.cast` не выдаётся автоматически. Даже при explicit assignment голос разрешён только eligible elector в пределах конкретного Decision и deadline.
13. Permission grant и его отзыв аудируются. Delegation expiry/revocation немедленно прекращает только права, основанные на этой Delegation.

## 4. Что ещё не определено этой матрицей

- Она задаёт базовый role seed и принцип явного назначения, но не фиксирует конкретные персональные grants для каждой бизнес-роли в каждом Project.
- Для PM и Reviewer stage-specific assignments остаются отдельными решениями Project setup/назначения review.
- Машинный формат и schema зафиксированы в `config/acl/acl-manifest.v1.json` и `config/acl/acl-manifest.schema.json`; validator сверяет manifest с этой матрицей и физическим каталогом. Runtime tests и seed generator не реализованы.
- Матрица не добавляет permission codes, роли, таблицы или поля; использует утверждённые 57 permissions и 7 нормативных role/principal codes.

## 5. Контроль количества

- Permissions: 58.
- Роли/принципы в матрице: 9.
- Новые permissions: 0.
- Новые сущности/атрибуты ER: 0.
- MySQL DDL/seed migration: не создавались.


## 6. Утверждённые ACL decision constraints

### 6.1. Role assignment allowlists

| Assigning role | Allowed target ProjectRole codes |
|---|---|
| FOUNDER | PROJECT_MANAGER, PROJECT_ADMIN, CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT |
| PROJECT_MANAGER | CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT |
| PROJECT_ADMIN | PROJECT_MANAGER, CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT |
| REVIEWER / CONTRIBUTOR / OBSERVER / CONSULTANT | none |

FOUNDER нельзя назначить/отозвать обычной role assignment command; изменение состава Founder — только collective ProjectDecision. Founder может назначить/отозвать PROJECT_ADMIN; сам PROJECT_ADMIN не может назначить/отозвать другого PROJECT_ADMIN. Self-assignment запрещён. Target должен быть active ProjectParticipant того же Project.

### 6.2. Reviewer assignment
Reviewer назначается на конкретную WorkLogCorrection, не на весь Project. Хранится отдельная assignment history entity; максимум одно active assignment. Назначение выполняется Founder/PM через contribution.review.work + ASSIGN_REVIEWER guard. Reviewer должен иметь active ProjectRole REVIEWER и active ProjectParticipant. CO-02 проверяется при назначении и каждом item decision. Reassignment атомарно закрывает прежнее назначение и создаёт новое.

### 6.3. Delegation transferability
Единственный transferable permission: contribution_input.create_for_other. Все остальные permission codes non-transferable. Делегатор обязан иметь исходный grant напрямую; delegated grant нельзя передавать дальше. Scope и срок не расширяются.

### 6.4. Project onboarding permissions

Founder и Project Admin имеют approved AUTO grants на `project.view`, `project.participant.manage` и `project.role.assign`. Project Admin может управлять приглашениями и участниками и назначать только разрешённые нижестоящие роли; он не может назначать Founder или другого Project Admin. Project Manager остаётся operational-only и не получает onboarding полномочий. Решение: `FOUNDER-ONBOARDING-ACL-APPROVAL-2026-12-21`.


## 7. Participant Matching ACL extension — separate candidate package

Participant Matching permissions are maintained separately from the base role seed matrix in [CLM_PARTICIPANT_MATCHING_ACL_COMMAND_MATRIX.md](CLM_PARTICIPANT_MATCHING_ACL_COMMAND_MATRIX.md) and `config/acl/participant-matching-acl-extension.v1.json`.

This extension does not change the base 58-permission catalogue, base role columns, or approved-grant register. All extension grants remain candidate; seed generation and effective authorization are disabled.

The two platform principals `CLM_CATALOG_AUTHOR` and `CLM_ADMIN` are not Project roles, Workspace roles, or Platform Operator. The former prepares global catalogue drafts; the latter publishes. The same User cannot prepare and publish the same version.

CandidateProfile owner permissions are ProjectParticipant-based and therefore are not represented as generic role grants. Candidate-profile delegation is the only proposed transferable Matching permission and is restricted to one ProjectParticipant object. The existing Delegation runtime must be extended and tested before activation.

Run `python tools/acl/validate_participant_matching_acl.py` to validate this candidate extension. Do not add its rows to the base seed until the canonical platform identity and resolver integration is approved and complete.
