# CLM — ACL Seed Validator и тестовая спецификация MVP

**Статус:** расширенная проектная спецификация проверок для утверждённых ACL решений и role seed matrix. Runtime authorization tests не реализованы.  
**Основа:** CLM_ROLE_PERMISSION_SEED_MATRIX.md, CLM_ACCESS_MODEL.md, CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md, CLM_ACL_COMMAND_MATRIX_MVP.md.

## 1. Нормативные источники

- Каталог permissions: 57 codes в Physical ACL catalog §17.1.
- Нормативные role codes: WorkspaceRole WORKSPACE_ADMINISTRATOR; ProjectRole FOUNDER, PROJECT_MANAGER, CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT.
- Platform Operator — отдельный технический principal, не role code.
- Базовые grants и EXPLICIT-only назначения: CLM_ROLE_PERMISSION_SEED_MATRIX.md.
- Любая неопределённость означает deny. Ни один permission не выводится из названия роли или интерфейсной кнопки.

## 2. Seed generation rules

1. Seed generator читает матрицу и создаёт только назначения AUTO и OWN.
2. EXPLICIT не создаётся при первоначальном seed. Такой grant появляется только отдельной командой назначения WorkspaceRolePermission/ProjectRolePermission либо действующей Delegation в допустимом scope.
3. Значение «—» означает отсутствие grant. Запрещено заполнять пропуски по аналогии с соседними ролями.
4. Platform Operator не участвует в role seed и не получает business permissions.
5. Seed должен быть детерминированным: одинаковые версии каталога и матрицы дают одинаковый набор grants.
6. Повторный запуск seed идемпотентен: не создаёт дубликатов и не меняет вручную добавленные EXPLICIT grants.
7. Seed не удаляет неизвестные/пользовательские назначения автоматически. Несоответствие выводится как drift и требует отдельной reconciliation procedure.
8. Любое изменение role code, permission code, scope или AUTO/OWN значения требует versioned seed revision и проверки обратной совместимости.
9. Исторические SQLite role codes не являются источником seed.

## 3. Scope validation

| Проверка | Условие |
|---|---|
| WorkspaceRolePermission | Permission scope должен быть WORKSPACE или BOTH. |
| ProjectRolePermission | Permission scope должен быть PROJECT или BOTH. |
| BOTH allowlist | Единственный permission с BOTH в MVP — audit.view. |
| audit.view | Каждый вызов содержит ровно один конкретный Workspace или Project scope; BOTH никогда не означает глобальный доступ. |
| project.create | Только WORKSPACE scope; создание Project не даёт автоматически Project access. |
| workspace.manage | Только WORKSPACE scope. |
| project.metadata.manage | Только PROJECT scope; не является алиасом project.manage. |
| Workspace isolation | Workspace membership/admin role не открывает Project data. |
| Project isolation | Project permission требует активное участие или иное прямо предусмотренное основание, плюс проверку Project object ownership. |
| Delegation | Delegated permission не шире прав делегатора, относится к тому же Project/scope/object и действует только внутри valid interval. |
| Platform Operator | Запрещены business role assignments и business grants по умолчанию. |

## 4. Проверки role seed matrix

Для candidate matrix validator должен проверить:

- Ровно 57 уникальных permission codes; каждый существует в физическом каталоге.
- Каждый каталоговый permission встречается в матрице ровно один раз.
- Нет неизвестных role codes; семь нормативных role codes присутствуют все.
- Workspace Administrator получает AUTO/OWN только для WORKSPACE scope.
- ProjectRole получает AUTO/OWN только для PROJECT scope.
- BOTH допускается только для audit.view, причём только как EXPLICIT grant.
- Platform Operator не имеет AUTO, OWN или EXPLICIT business grants в role seed matrix.
- Consultant не имеет AUTO/OWN grants.
- PM имеет только один базовый grant: project.view; остальные permissions только EXPLICIT или deny.
- Founder не получает OWN grants автоматически: собственные Contributor operations доступны через отдельную роль CONTRIBUTOR либо явное назначение.
- Contributor own grants не позволяют работать с чужими WorkLog/ContributionInput/Evidence/Ledger.
- Reviewer AUTO grants ограничены correction review; stage-specific permissions не входят в автоматический Reviewer seed.
- Project-wide reads, которые в Access Model обозначены как условные, требуют EXPLICIT assignment: для Reviewer/Observer — `contribution_input.view_project`, `measurement.view`, `ledger.view_project`; для Contributor/Reviewer/Observer — `project.decision.view` и `governance.decision.view`. Own-read Contributor (`measurement.view`/OWN) не подменяется project-wide read. `work_log.view_project` для Observer также только EXPLICIT.
- Ни одно из audit.view, ledger.adjust, delegation.manage, project.restore, project.export не имеет AUTO/OWN.
- project.create — единственный базовый Workspace permission, который создаёт Project; он не создаёт ProjectParticipant и не выдаёт Project permissions.
- EXPLICIT grants требуют actor, reason, scope, assignment target и audit event; для Delegation дополнительно обязательны permission/object scope/valid_from/valid_to.

## 5. Authorization test cases

Все тесты выполняются через domain command/service boundary, не только через UI. Для каждого отказа проверяется отсутствие side effects и наличие отказного AuditEvent там, где это предусмотрено общей audit policy.

| ID | Сценарий | Ожидаемый результат |
|---|---|---|
| ACL-SEED-001 | Каталог содержит ровно 57 кодов и матрица содержит каждый ровно один раз | PASS |
| ACL-SEED-002 | Неизвестный permission code в seed | Seed validation fails; deployment blocked |
| ACL-SEED-003 | Дублированная строка permission в матрице | Seed validation fails |
| ACL-SEED-004 | Неизвестный role code | Seed validation fails |
| ACL-SEED-005 | WorkspaceRole получает PROJECT-only permission | Deny / seed validation fails |
| ACL-SEED-006 | ProjectRole получает WORKSPACE-only permission | Deny / seed validation fails |
| ACL-SEED-007 | Permission кроме audit.view объявлен BOTH | Seed validation fails |
| ACL-SEED-008 | audit.view вызван без конкретного Workspace/Project scope | Deny |
| ACL-SEED-009 | Workspace Administrator пытается читать Project data только на основании Workspace role | Deny |
| ACL-SEED-010 | Workspace Administrator с project.create создаёт Project в своём Workspace | Allow create; Project access не возникает автоматически |
| ACL-SEED-011 | Workspace Administrator меняет Workspace settings с workspace.manage | Allow в пределах своего Workspace |
| ACL-SEED-012 | Workspace Administrator вызывает Project metadata update без Project grant | Deny |
| ACL-SEED-013 | PM имеет только базовый project.view и пытается изменить WorkItem | Deny |
| ACL-SEED-014 | PM получает explicit project.manage и меняет WorkItem в своём Project | Allow |
| ACL-SEED-015 | PM пытается изменить Project metadata без explicit project.metadata.manage | Deny |
| ACL-SEED-016 | Founder пытается выполнить Contributor own operation без роли CONTRIBUTOR/explicit grant | Deny |
| ACL-SEED-017 | Contributor создаёт собственный WorkLog | Allow |
| ACL-SEED-018 | Contributor создаёт WorkLog за другого ProjectParticipant без Delegation | Deny |
| ACL-SEED-019 | Contributor читает чужой ContributionInput через contribution_input.view_own | Deny |
| ACL-SEED-020 | Contributor attach Evidence к чужому ContributionInput через evidence.attach_own | Deny |
| ACL-SEED-021 | Reviewer просматривает и обрабатывает Correction Review | Allow при назначении в том же Project и без CO-02 конфликта |
| ACL-SEED-022 | Reviewer пытается выполнить Verification/Acceptance/Measurement без stage-specific grant | Deny |
| ACL-SEED-023 | Reviewer проверяет собственный ContributionInput (тот же ProjectParticipant) | Deny по CO-01 |
| ACL-SEED-024 | Автор WorkLogCorrection фиксирует решение по собственному ReviewItem | Deny по CO-02 |
| ACL-SEED-025 | Владелец исходного WorkLog фиксирует решение по ReviewItem этой Correction | Deny по CO-02 |
| ACL-SEED-026 | Для Correction нет независимого Reviewer | Review остаётся PENDING/IN_PROGRESS; close запрещён |
| ACL-SEED-027 | Observer выполняет разрешённое read-only чтение в Project | Allow |
| ACL-SEED-028 | Observer пытается выполнить write command | Deny |
| ACL-SEED-029 | Consultant без explicit grants обращается к Project data | Deny |
| ACL-SEED-030 | Consultant с governance.vote.cast, но без ELIGIBLE electorate entry | Deny |
| ACL-SEED-031 | Consultant с explicit vote permission и ELIGIBLE entry подаёт собственный голос до deadline | Allow |
| ACL-SEED-032 | Platform Operator вызывает любую business command без отдельного break-glass workflow | Deny |
| ACL-SEED-033 | Любая роль получает ledger.adjust только из role seed | Seed validation fails |
| ACL-SEED-034 | Любая роль получает audit.view, delegation.manage, project.restore или project.export через AUTO/OWN | Seed validation fails |
| ACL-SEED-035 | Delegation пытается передать permission, которого нет у delegator | Deny |
| ACL-SEED-036 | Delegation scope шире исходного permission scope | Deny |
| ACL-SEED-037 | Delegation истекла или отозвана | Немедленный Deny |
| ACL-SEED-038 | Пользователь вышел из Project, но пытается читать собственную историю по прежнему grant | Deny; исторические записи сохраняются |
| ACL-SEED-039 | Повторный запуск seed на неизменном каталоге | Idempotent; no duplicate grants |
| ACL-SEED-040 | Изменён AUTO/OWN grant без новой версии seed manifest | Deployment validation fails |

## 6. Runtime test requirements

- Проверять положительные и отрицательные сценарии на уровне команд, включая отсутствие side effects после deny.
- Проверять scope не только по permission row, но и по фактическому Project/Workspace родительских объектов.
- Проверять actor identity отдельно от ProjectParticipant owner identity.
- Проверять Delegation validity/revocation на каждой операции, а не только при создании Delegation.
- Проверять CO-01/CO-02 на каждой фиксации review/verification action.
- Проверять конкурирующие запросы и транзакционные блокировки отдельно от обычных ACL unit tests.
- Не считать эти сценарии пройденными до появления исполняемых тестов и результатов CI.

## 7. Текущий статус

- Design matrix: создана, 57/57 permission codes сверены с каталогом.
- Scope compatibility: статически проверена по scope types.
- Seed SQL/JSON: не создан.
- Runtime validator: не создан.
- Authorization tests: специфицированы, но не реализованы и не запускались.
- MySQL DDL/migrations: не создавались.
- Physical ER: не утверждена.


## 8. Дополнительные authorization test cases после утверждения четырёх ACL решений

ACL-SEED-001…040 сохранены без изменения идентификаторов. Новые случаи являются спецификацией, а не доказательством реализации или PASS.

| ID | Сценарий | Ожидаемый результат |
|---|---|---|
| ACL-SEED-041 | Founder назначает CONTRIBUTOR активному участнику | Allow; AuditEvent; тот же Project |
| ACL-SEED-042 | Founder назначает REVIEWER | Allow по Founder allowlist |
| ACL-SEED-043 | Founder назначает PROJECT_MANAGER | Allow по Founder allowlist |
| ACL-SEED-044 | Founder назначает роль самому себе | Deny; no side effects |
| ACL-SEED-045 | Founder единолично назначает/отзывает FOUNDER | Deny; только collective ProjectDecision |
| ACL-SEED-046 | PM назначает CONTRIBUTOR/REVIEWER/OBSERVER/CONSULTANT | Allow только по PM allowlist |
| ACL-SEED-047 | PM назначает PROJECT_MANAGER или FOUNDER | Deny |
| ACL-SEED-048 | Actor назначает role code вне своего allowlist | Deny |
| ACL-SEED-049 | Actor назначает роль участнику другого Project | Deny |
| ACL-SEED-050 | Target не является active ProjectParticipant | Deny |
| ACL-SEED-051 | Reviewer без active assignment открывает Correction review | Deny |
| ACL-SEED-052 | Reviewer назначен на Correction A, но открывает B | Deny |
| ACL-SEED-053 | Founder/PM назначает независимого Reviewer с нужной ролью | Allow через contribution.review.work + ASSIGN_REVIEWER |
| ACL-SEED-054 | Actor без contribution.review.work назначает Reviewer | Deny |
| ACL-SEED-055 | Reviewer пытается сам назначить/переназначить Reviewer | Deny |
| ACL-SEED-056 | Кандидат — автор Correction или владелец исходного WorkLog | Deny по CO-02 |
| ACL-SEED-057 | Замена Reviewer | Атомарное закрытие старого и создание нового assignment |
| ACL-SEED-058 | Два конкурентных назначения на одну Correction | В итоге ровно одно active assignment |
| ACL-SEED-059 | Прежний Reviewer обращается после revoke/reassignment | Немедленный Deny |
| ACL-SEED-060 | Reviewer потерял ProjectRole или active membership | Deny |
| ACL-SEED-061 | CO-02 конфликт проверяется повторно при ReviewItem decision | Deny при конфликте |
| ACL-SEED-062 | Contributor получает binary собственного Evidence своего Input | Allow при active membership и parent visibility |
| ACL-SEED-063 | Contributor запрашивает чужой Evidence по известному ID/URI | Deny; binary не раскрывается |
| ACL-SEED-064 | Contributor запрашивает свой Evidence после выхода из Project | Deny |
| ACL-SEED-065 | Evidence свой, но parent visibility или Project scope не проходит | Deny |
| ACL-SEED-066 | Delegation создаётся для contribution_input.create_for_other при прямом grant | Allow в заданном scope/time |
| ACL-SEED-067 | Delegation создаётся для любого другого permission | Deny по allowlist |
| ACL-SEED-068 | Делегатор потерял исходный grant/роль/membership | Delegation немедленно неактивна |
| ACL-SEED-069 | Делегатор пытается передать permission, полученный через Delegation | Deny |
| ACL-SEED-070 | Делегат применяет Delegation к другому Project/object | Deny |
| ACL-SEED-071 | Использование до valid_from или после valid_to | Deny |
| ACL-SEED-072 | Delegation отозвана во время действия | Следующая команда получает Deny |
| ACL-SEED-073 | AgreementVersion публикуется без обязательных confirmations | Deny; version не активируется |
| ACL-SEED-074 | Actor подтверждает AgreementParty другого участника | Deny |
| ACL-SEED-075 | Actor изменяет опубликованную AgreementVersion | Deny; только новая версия |
| ACL-SEED-076 | REVISED требует одну из шести стадий без stage-specific grant | Deny отдельно для Measurement, Verification, Acceptance, Contribution, Valuation, Ledger |
| ACL-SEED-077 | Stage operation относится к объекту вне назначенного Correction closure | Deny |
| ACL-SEED-078 | Review закрывается с нерешённым item/непокрытой стадией | Deny; review остаётся открытым |
| ACL-SEED-079 | ReviewItem decision отклонён ACL/CO guard | No state mutation; отказ аудируется по policy |
| ACL-SEED-080 | Governance admin command без permission или вне deadline/state | Deny; no side effects |
| ACL-SEED-081 | Чужой individual vote читается без governance.vote.view_individual | Deny; aggregate read не раскрывает individual vote |
| ACL-SEED-082 | Permission отсутствует в command crosswalk или action mapping | Manifest validation fails |
| ACL-SEED-083 | Manifest содержит неизвестный role/permission/transferable code | Manifest validation fails |
| ACL-SEED-084 | Denied command меняет бизнес-объект до authorization | Transaction rollback; no business side effects |
| ACL-SEED-085 | Конкурирующее Founder role assignment/collective change | Lock/transaction не допускает self-escalation или обхода |
| ACL-SEED-086 | Повторный запуск неизменного manifest/seed version | Idempotent; EXPLICIT grants не перезаписываются |
| ACL-SEED-087 | Allowlist/grants изменены без новой manifest version | Deployment validation fails |
| ACL-SEED-088 | Role assignment, Reviewer assignment, delegation и Evidence binary access | AuditEvent содержит Actor, subject, scope, decision и correlation/reason data |

## 9. Реализационные границы новых тестов
- 041–050: Project role assignment command boundary.
- 051–061: Reviewer assignment entity, транзакционные тесты и повторный CO-02.
- 062–065: binary delivery boundary, включая обход через URI/object key.
- 066–072: Delegation create/use/revoke boundary.
- 073–075: Agreement lifecycle commands.
- 076–079: шесть стадий correction review, closure и no-side-effects.
- 080–081: Governance command coverage.
- 082–088: machine-readable manifest, seed validation, transaction integrity и audit coverage.
- Все 88 случаев остаются спецификацией до появления исполняемых runtime tests. Имеющиеся 12 Python tests по-прежнему проверяют только design artifacts.


## 10. Versioned ACL manifest contract

Canonical machine-readable artifact:
- Manifest: `config/acl/acl-manifest.v1.json`.
- JSON Schema: `config/acl/acl-manifest.schema.json`.
- Manifest version: `1.0.0`.
- `manifest_status=candidate` and `effective_seed_generation=false` пока вся role → permission matrix не утверждена.
- Permission catalog: ровно 57 codes; каждый code имеет scope и role mapping, синхронизированный с human-readable matrix и Physical ACL catalog.
- Каждый role mapping помечен `approved` или `candidate`. В текущей версии approved только `evidence.view` → Contributor OWN (CON-01). Остальные 157 mappings являются candidate, включая AUTO/OWN seed candidates и EXPLICIT assignment candidates.
- Раздельные счётчики: 41 candidate base seed mapping (AUTO/OWN), 116 candidate explicit mapping, 157 pending mappings.
- FND-01 role assignment allowlists, REV-01 Reviewer assignment guards и DEL-01 transferable permission allowlist хранятся в том же manifest.
- REV-01 lock order: Project anchor → WorkLogCorrection → ProjectParticipant/ProjectRoleAssignment. Reviewer action Actor должен совпадать с active assignment; role/membership loss атомарно закрывает assignment.
- Markdown role matrix остаётся удобным human-readable представлением. Static validator сравнивает её с manifest и физическим permission catalog; расхождение блокирует validation.
- Manifest не является runtime ACL implementation, SQL seed или разрешением включить grants. Изменение approved mapping требует отдельного решения, увеличения manifest_version и тестового обновления.


## 11. Дополнительные Reviewer assignment integrity cases

| ID | Сценарий | Ожидаемый результат |
|---|---|---|
| ACL-SEED-089 | Назначение Reviewer на Correction со статусом NOT_APPLICABLE | Deny; no assignment row |
| ACL-SEED-090 | Назначение без assignment_reason или отзыв без revocation_reason | Deny; no state mutation |
| ACL-SEED-091 | Reviewer теряет активную ProjectRole или ProjectParticipant | Assignment закрывается атомарно с изменением роли/участия; дальнейшие действия Deny |
| ACL-SEED-092 | Review закрывает User, не соответствующий активному назначенному Reviewer | Deny; reviewed_by_user_id не фиксируется |
| ACL-SEED-093 | ReviewItem decision отправляет Actor, не совпадающий с активным assigned Reviewer | Deny; decision и reviewed_by_user_id не фиксируются |

Эти случаи проверяются на Reviewer assignment command boundary и WorkLogCorrection close command; статический manifest validator не заменяет транзакционные тесты.


## 9. Executable approved-grant resolution contract — 2026-12-21

Added `tests/acl/test_acl_complete_grant_resolution.py`. It walks every role/permission cell in the canonical 58-permission manifest and compares the resolver result with the exact approval register. Candidate AUTO, OWN and EXPLICIT mappings must not produce authorization facts. The test also asserts the five elevated permissions remain denied for every normative role and that seed generation remains disabled.

Added a SQLite Command Layer integration probe in `tests/acl/test_sqlite_role_assignment_reader.py`. It assigns each normative Project role in turn and exercises every candidate mapping through the actual SQLite role-assignment reader and shared Command Layer authorization path. Each candidate permission must fail with FORBIDDEN before the handler executes.

**Current executable approval boundary:**
- Manifest: `candidate`; effective seed generation: disabled.
- Approved role mappings: exactly `evidence.view / CONTRIBUTOR / OWN` (CON-01).
- Pending mappings: 159 (42 base AUTO/OWN, 117 EXPLICIT).
- Elevated permissions `audit.view`, `ledger.adjust`, `delegation.manage`, `project.restore`, `project.export`: no role-derived authority.
- These tests prove the candidate mappings stay inert. They do not approve or activate them, generate seed rows, or establish a production authorization deployment.

This tranche is SQLite CI reference work only. No schema migration, seed generation, MySQL work, or production transport exposure is included.
