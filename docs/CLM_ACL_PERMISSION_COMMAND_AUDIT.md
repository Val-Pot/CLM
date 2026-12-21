# CLM — Permission → Command Audit (working findings)

**Статус:** решения FND-01, REV-01, CON-01 и DEL-01 утверждены; нормативные уточнения зафиксированы в §11. Исходные findings ниже сохранены как история аудита.  
**Ветка:** `physical/mysql-design`  
**Базовый контрольный commit:** `75044ddc15a089e863716f1fd2c482c43ea9af2e`  
**Состояние ветки при аудите:** на 10 commits ahead от указанной базы; проверены файлы текущего branch ref.  
**Границы первоначального аудита:** сам аудит не менял 57 permission codes, grants, ER, SQL seed или MySQL DDL. Последующие утверждённые изменения перечислены нормативно в §11.

## 1. Метод проверки

Сверены:
- `docs/CLM_ACCESS_MODEL.md`;
- `docs/CLM_ACL_COMMAND_MATRIX_MVP.md`;
- `docs/CLM_ACL_OPEN_DECISIONS.md`;
- `docs/CLM_ROLE_PERMISSION_SEED_MATRIX.md`;
- `docs/CLM_ACL_SEED_VALIDATION_AND_TESTS.md`;
- `docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md`;
- `docs/CLM_ER_MODEL.md`.

В каталоге и role matrix найдено 57 permission codes. Все 57 встречаются в command matrix. Само наличие ссылки не считается достаточным подтверждением: далее проверяются семантика команды, actor/subject, scope, ownership, state transition, conflict guard и delegation.

## 2. Founder

### 2.1. Зафиксированная матрица

| Permission | Grant | Командная семантика |
|---|---|---|
| `project.participant.manage` | AUTO | Добавление/приглашение участника, изменение статуса/приостановка, повторное вступление |
| `project.role.assign` | AUTO | Назначение/отзыв ProjectRole |
| `agreement.create` | AUTO | Создание draft Agreement |
| `agreement.edit_draft` | AUTO | Изменение draft Agreement, AgreementParty, draft AgreementVersion и Terms |
| `agreement.publish_version` | AUTO | Публикация версии после выполнения требований к подтверждению сторон |
| `agreement.confirm_party` | EXPLICIT | Только подтверждение собственной AgreementParty |

### 2.2. Ограничения, которые должны проверяться каждой командой

- Изменение состава Founder не может выполняться единолично: только через коллективную ProjectDecision procedure.
- `project.role.assign` не даёт права на self-escalation.
- Подтверждение Agreement не выводится из роли Founder: Actor должен быть конкретной AgreementParty и подтверждать только собственную сторону.
- Публикация версии не заменяет consent сторон; обязательные подтверждения проверяются до перехода версии в силу.
- Agreement и опубликованные версии не удаляются и не переписываются; изменение условий требует новой версии и согласия сторон.
- Agreement archive/close/early termination в MVP отсутствуют.

### 2.3. Найденное противоречие — FND-01

Command matrix требует, чтобы назначаемые права не были шире полномочий Actor. Одновременно Founder получает `project.role.assign`, но не получает автоматически весь набор permissions Contributor, Reviewer и других ролей.

В буквальном прочтении ограничения Founder не сможет назначить роль, набор прав которой шире его собственного.

**Требуется уточнить:** проверяется ли при назначении:
1. включённость эффективных permissions целевой роли в полномочия Actor; или
2. наличие у Actor специального права назначать конкретный role code из ограниченного allowlist.

Нельзя молча ослаблять запрет self-escalation или коллективное правило для Founder.

### 2.4. Недостающие authorization tests

Текущие 40 сценариев не покрывают явно:
- назначение Contributor/Reviewer роли Founder;
- запрет единоличного назначения/отзыва Founder;
- невозможность назначить собственную роль/повысить собственные права;
- публикацию Agreement без подтверждения всех обязательных сторон;
- попытку подтвердить Agreement за другого участника;
- изменение опубликованной AgreementVersion.

## 3. Reviewer

### 3.1. Разделение прав

| Permission | Grant | Разрешённое действие |
|---|---|---|
| `contribution.review.view` | AUTO | Просмотр назначенного Correction review и dependency closure |
| `contribution.review.work` | AUTO | Перевод review в работу и фиксация решений по ReviewItem |
| `contribution.review.close` | AUTO | Закрытие после решения всех items и покрытия всех шести стадий |

Эти права не дают сами по себе права создавать или изменять downstream-результаты.

Для исхода `REVISED` дополнительно требуется stage-specific permission:
- `measurement.create`;
- `contribution_input.verify`;
- `acceptance.decide`;
- `contribution.recognize`;
- `valuation.create`;
- `ledger.adjust`.

### 3.2. Обязательные ограничения

- Reviewer работает только в назначенном review и его зафиксированном dependency closure.
- Для получения binary Evidence дополнительно требуется `evidence.view`.
- CO-01: участник не проверяет собственный ContributionInput.
- CO-02: автор WorkLogCorrection и владелец исходного WorkLog не принимают решения по items этой Correction.
- CO-01 и CO-02 проверяются сервером при каждой фиксации решения, а не только при назначении Reviewer.
- При отсутствии независимого Reviewer review не закрывается.
- `contribution.review.close` не заменяет stage-specific permissions.

### 3.3. Найденный пробел — REV-01

В командах многократно используется субъект «назначенный Reviewer», однако:
- в command matrix нет отдельной команды назначения/отзыва Reviewer для конкретной WorkLogCorrection;
- в описании WorkLogCorrection и WorkLogCorrectionReviewItem не обнаружено отдельного поля назначения Reviewer;
- `reviewed_by_user_id` фиксирует фактического проверяющего после решения, но само по себе не определяет предварительное назначение.

ProjectRole REVIEWER не равнозначен назначению на конкретный Correction: иначе любой Reviewer проекта потенциально получает доступ ко всем correction closures.

**Требуется определить:** источник назначения Reviewer, область назначения, срок, отзыв/замену и поведение при выходе участника из Project. До этого нельзя считать проверку границы «только назначенный Reviewer» полностью реализуемой.

### 3.4. Недостающие authorization tests

- отсутствие назначения Reviewer;
- Reviewer вне назначенного Correction;
- отзыв/замена назначения в процессе review;
- попытка автора Correction или владельца исходного WorkLog принять item;
- отсутствие stage-specific permission отдельно для каждой из шести стадий;
- запрет stage-specific операций вне review closure;
- проверка повторной авторизации при фиксации каждого item.

Тест ACL-SEED-022 покрывает только Measurement, Verification и Acceptance; отдельное покрытие Contribution, Valuation и Ledger не подтверждено.

## 4. Contributor

### 4.1. Собственные права

| Permission | Grant | Ограничение |
|---|---|---|
| `work_log.create_own` | OWN | Собственный ProjectParticipant; делегированное создание WorkLog запрещено |
| `work_log.edit_own` | OWN | Только до downstream lock; Revision и Audit |
| `work_log.cancel_own` | OWN | Только до lock; без физического удаления |
| `work_log.correct_own` | OWN | После lock; Correction и review открываются атомарно |
| `contribution_input.create_own` | OWN | Только собственный Input; initial ProfileAssignment создаётся атомарно |
| `contribution_input.view_own` | OWN | Только собственный Input; после выхода из Project доступ прекращается |
| `evidence.upload` | OWN | Новый Evidence; owner устанавливается сервером |
| `evidence.attach_own` | OWN | Только собственный Evidence к собственному Input |
| `measurement.view` | OWN | Только MeasurementRecord, доступная через собственный Input |
| `ledger.view_own` | OWN | Только собственные разрешённые Ledger entries |

Contributor не получает права менять ContributionInput после регистрации, менять InputValue, удалять Evidence links или вручную изменять LedgerEntry.

### 4.2. Найденная асимметрия — CON-01

Contributor получает `evidence.upload` и `evidence.attach_own`, но не получает OWN grant на `evidence.view`.

Command matrix требует `evidence.view` для получения binary content при каждой выдаче. Значит, после загрузки и привязки собственный Evidence может оказаться недоступным Contributor для повторного просмотра/скачивания.

Это не следует обходить через URI/key или считать `evidence.upload` неявным правом чтения.

**Требуется решить:** должен ли владелец Evidence получать OWN read либо текущая модель намеренно запрещает ему повторное получение binary. Если OWN read допускается, он должен проверять одновременно owner, parent visibility, Project scope и active ProjectParticipant.

### 4.3. Недостающие authorization tests

- Contributor получает доступ только к собственному Evidence binary;
- Contributor не читает чужой Evidence при знании evidence_id;
- Contributor читает только собственные MeasurementRecord и Ledger entries;
- Contributor теряет own-read после выхода из Project;
- Contributor не изменяет зарегистрированный ContributionInput/InputValue;
- Contributor не создаёт WorkLog/Input за другого без действующей Delegation.

## 5. Delegation

### 5.1. Текущая модель

- `delegation.manage` — EXPLICIT для Founder и Project Manager; базового grant нет.
- `contribution_input.create_for_other` — EXPLICIT для Founder и Project Manager; базового grant нет.
- Создание Delegation требует `delegation.manage` у делегатора.
- Делегируется конкретный permission с Project/object scope и обязательным сроком.
- Использование требует переданного permission и действующей Delegation.
- Actor сохраняется как фактический исполнитель; AuditEvent содержит delegation_id.
- Self-delegation, self-escalation и subdelegation запрещены.
- Отзыв/истечение прекращает delegated access; историческая запись сохраняется.
- Acceptance delegation в MVP запрещена.
- `work_log.create_own` не допускает делегированное создание WorkLog.
- `evidence.attach_own` не расширяется автоматически на чужой Input.
- Review, Acceptance, Recognition, Valuation и Ledger rights не передаются автоматически.

### 5.2. Найденный пробел — DEL-01

Формулировка «только собственные передаваемые полномочия» не сопровождается полным allowlist/denylist permission codes.

Не определено:
- какие permission codes вообще transfer-eligible;
- может ли передаваться только право на создание Input за другого;
- допускается ли передача отдельных read/write прав;
- какие permissions безусловно non-transferable;
- сохраняются ли дополнительные ограничения исходного permission после передачи;
- прекращается ли Delegation при отзыве исходного grant или ProjectRole;
- запрещено ли делегировать право, полученное самому через Delegation.

До утверждения allowlist все permissions, для которых передача прямо не описана, трактуются как non-transferable.

**Минимальный кандидат для allowlist, который требует отдельного согласования:** `contribution_input.create_for_other`. Это единственная команда, для которой command matrix прямо описывает использование Delegation. Это наблюдение не является утверждением, что остальные права разрешено передавать.

### 5.3. Дополнительные правила, обязательные для проверки

- Делегатор имеет передаваемый permission в момент создания и на всём интервале действия Delegation.
- Delegation не может расширить permission scope, object scope, Project scope или valid interval.
- Делегат не получает права на чужой Evidence attach, Review, Acceptance, Recognition, Valuation или Ledger adjustment только из-за передачи другого permission.
- Отзыв исходного grant, роли или участия должен немедленно инвалидировать основанную на нём Delegation.
- Нельзя делегировать permission, который сам был получен по Delegation.
- Нельзя менять permission/scope/срок существующей Delegation через UPDATE: только revoke + create новой записи.

### 5.4. Недостающие authorization tests

В существующих ACL-SEED-035…037 проверяются отсутствие права у делегатора, расширение scope и expiry/revocation. Дополнительно нужны:
- передача permission вне allowlist;
- self-delegation;
- subdelegation;
- передача permission, полученного через Delegation;
- отзыв исходного grant/ProjectRole/ProjectParticipant;
- выход делегата из Project;
- попытка использовать Delegation для другого object_id;
- попытка передать stage-specific, review, acceptance, recognition, valuation, ledger.adjust или role-management permission.

## 6. Общие выводы по покрытию

1. Все 57 permission codes встречаются в command matrix, но наличие ссылки не доказывает полного command-level покрытия.
2. Главные открытые несогласованности этого прохода: FND-01, REV-01, CON-01, DEL-01.
3. Текущие 40 ACL-SEED сценариев не закрывают все обнаруженные комбинации.
4. Статический validator проверяет документационную матрицу и scope consistency, но не проверяет фактическую авторизацию команд.
5. Runtime authorization tests не реализованы и не запускались; нельзя считать ACL runtime readiness подтверждённой.

## 7. Границы первоначального аудита (до утверждения решений)

- Не утверждает новые AUTO/OWN grants.
- Не меняет 57 permission codes.
- Не добавляет role codes, сущности, поля или таблицы.
- Не создаёт SQL seed, MySQL DDL или миграции.
- Не утверждает Physical ER.
- Все четыре finding IDs требуют отдельного решения до фиксации окончательной матрицы.

## 8. Полный crosswalk 57 permissions

Таблица построена по текущим role seed matrix и command matrix. Колонка «Командные строки» — число строк command matrix, где permission прямо указан; это не число уникальных runtime endpoints. «Тесты» — релевантные сценарии из спецификации ACL-SEED-001…040. Сценарий может проверять только часть семантики permission; наличие ID не означает runtime implementation или PASS.

| Permission | Scope | Candidate grants | Командные строки | Тесты спецификации |
|---|---|---|---:|---|
| workspace.view | WORKSPACE | Workspace Administrator:AUTO | 5 | 009 |
| workspace.member.manage | WORKSPACE | Workspace Administrator:AUTO | 9 | — |
| workspace.role.assign | WORKSPACE | Workspace Administrator:AUTO | 4 | — |
| workspace.manage | WORKSPACE | Workspace Administrator:AUTO | 1 | 011 |
| project.create | WORKSPACE | Workspace Administrator:AUTO | 1 | 010 |
| project.metadata.manage | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 1 | 012, 015 |
| project.view | PROJECT | Founder:AUTO<br>Project Manager:AUTO<br>Contributor:AUTO<br>Reviewer:AUTO<br>Observer:AUTO | 5 | 009, 013 |
| project.manage | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 7 | 014 |
| work_log.create_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 1 | 016–018 |
| work_log.edit_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 2 | 016 |
| work_log.cancel_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 2 | 016 |
| work_log.correct_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 3 | 016, 024–026 |
| work_log.view_project | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 2 | — |
| contribution.review.view | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Reviewer:AUTO | 4 | 021 |
| contribution.review.work | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Reviewer:AUTO | 2 | 021, 024–025 |
| contribution.review.close | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Reviewer:AUTO | 1 | 026 |
| project.process_profile.view | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT<br>Contributor:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 2 | — |
| project.process_profile.manage | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 2 | — |
| project.decision.create | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 3 | — |
| project.decision.view | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT<br>Contributor:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 2 | — |
| project.decision.acknowledge | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 1 | — |
| project.participant.manage | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 5 | — |
| project.role.assign | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 3 | — |
| agreement.create | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 1 | — |
| agreement.edit_draft | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 9 | — |
| agreement.publish_version | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 3 | — |
| agreement.confirm_party | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:EXPLICIT<br>Reviewer:EXPLICIT | 2 | — |
| contribution_input.create_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 4 | — |
| contribution_input.create_for_other | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 4 | — |
| contribution_input.view_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 5 | 019 |
| contribution_input.view_project | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 5 | — |
| evidence.upload | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 2 | — |
| evidence.attach_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 1 | 020 |
| evidence.view | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 7 | — |
| measurement.evidence.attach | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 1 | — |
| measurement.create | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Reviewer:EXPLICIT | 4 | 022 |
| measurement.view | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT<br>Contributor:OWN<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 4 | — |
| contribution_input.verify | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Reviewer:EXPLICIT | 2 | 022–023 |
| acceptance.decide | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Reviewer:EXPLICIT | 2 | 022–023 |
| contribution.recognize | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 6 | — |
| valuation.create | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 3 | — |
| ledger.view_own | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:OWN | 2 | — |
| ledger.view_project | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 2 | — |
| ledger.adjust | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 3 | 033 (seed restriction only) |
| project.archive | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 4 | — |
| project.restore | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 1 | 034 (seed restriction only) |
| project.export | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 2 | 034 (seed restriction only) |
| delegation.manage | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 5 | 035–037 |
| audit.view | BOTH | Workspace Administrator:EXPLICIT<br>Founder:EXPLICIT<br>Project Manager:EXPLICIT | 4 | 008, 034 (seed/scope only) |
| governance.policy.manage | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 2 | — |
| governance.weight.assign | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 4 | — |
| governance.decision.create | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT | 4 | — |
| governance.decision.view | PROJECT | Founder:AUTO<br>Project Manager:EXPLICIT<br>Contributor:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT | 8 | 030–031 (eligibility/aggregate context only) |
| governance.vote.view_individual | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 1 | — |
| governance.vote.cast | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT<br>Contributor:EXPLICIT<br>Reviewer:EXPLICIT<br>Observer:EXPLICIT<br>Consultant:EXPLICIT | 3 | 030–031 |
| governance.decision.close | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 1 | — |
| governance.decision.extend | PROJECT | Founder:EXPLICIT<br>Project Manager:EXPLICIT | 1 | — |

### 8.1. Что показывает crosswalk

- Все 57/57 permission codes присутствуют в role seed matrix.
- Все 57/57 codes имеют хотя бы одно упоминание в command matrix; однако часть команд описана только в нормативном дополнении §4.1, а не в исходных таблицах §2.1–2.52.
- Количество строк в колонке не доказывает полноту command semantics: одна permission может обслуживать несколько операций, а некоторые строки являются наследованием read visibility или системной частью другой команды.
- Из 40 тестовых сценариев 8 (001–008) относятся к статической проверке каталога/матрицы/scope, 039–040 — к seed idempotency/versioning; остальные сценарии покрывают отдельные выборочные runtime-поведения.
- Спецификация не содержит пооперационного положительного и отрицательного теста для каждого из 57 permissions. Особенно слабо покрыты Workspace/Project role assignment, membership lifecycle, Agreement lifecycle, Process Profile, ProjectDecision, Evidence binary read, recognition/valuation, Ledger read, Project archive/export/restore и Governance administration.

### 8.2. Риски, выходящие за четыре ранее зарегистрированных finding

**XW-01 — отсутствие command-level тестов для административных permissions.**  
workspace.role.assign, project.role.assign, project.participant.manage, project.archive, project.restore, project.export, audit.view и agreement.* имеют описанные правила, но 40-сценарная спецификация не проверяет полный набор actor/subject/scope/self-escalation/transition/side-effect условий. ACL-SEED-034 проверяет только запрет elevated grants в базовом seed, а не выполнение команд.

**XW-02 — Governance permissions покрыты выборочно.**  
Тесты 030–031 проверяют eligibility и собственное голосование Consultant/eligible elector. Не обнаружены отдельные сценарии для governance.policy.manage, governance.weight.assign, governance.decision.create, governance.decision.view, governance.vote.view_individual, governance.decision.close и governance.decision.extend, включая deadline, pinned policy, electorate snapshot и privacy individual votes.

**XW-03 — неравномерность stage-specific coverage.**  
ACL-SEED-022 называет Measurement, Verification и Acceptance. Recognition, Valuation и Ledger correction не имеют эквивалентных позитивных/негативных stage-level тестов. Проверка elevated seed запрета в ACL-SEED-033 не проверяет корректность runtime ledger.adjust.

**XW-04 — неполнота статического validator.**  
validate_seed_matrix.py проверяет:
- 57 уникальных permission codes и точное совпадение каталога с матрицей;
- допустимые значения ячеек и совместимость scope;
- BOTH только для audit.view и отсутствие AUTO/OWN для BOTH;
- отсутствие business grants у Platform Operator и base grants у Consultant;
- единственный PM base grant project.view;
- отсутствие Founder OWN grants;
- отдельные ограничения Observer и conditional project-wide reads;
- elevated permissions только как EXPLICIT;
- нормативные role codes и наличие 40 test IDs.

Validator не проверяет:
- соответствие каждого grant AUTO/OWN реальной команде и её actor/subject semantics;
- полноту permission→command mapping и отсутствие команд без permission;
- Reviewer assignment на конкретный Correction;
- transferability allowlist для Delegation;
- Evidence owner read semantics;
- согласованность permission descriptions между Access Model, command matrix и seed matrix;
- наличие runtime test implementation или результаты CI.

### 8.3. Статус проверки

| Область | Статус |
|---|---|
| 57 permission codes ↔ seed matrix | Статически сверено по документам |
| 57 permission codes ↔ command matrix | Все упомянуты; полнота семантики требует отдельной проверки |
| Role grant ↔ command authority | Не подтверждено runtime |
| 40 ACL-SEED сценариев | Спецификация существует; выполнение не подтверждено |
| Static validator | Проверяет только design/document consistency |
| Runtime command authorization | Не подтверждено |
| MySQL seed/DDL | Не создавались в рамках этой проверки |

## 9. Дополнительные finding IDs

### XW-01 — административное command test coverage
Не менять grants. Добавить отдельные тесты на Workspace membership/role assignment, Project participant/role assignment, Agreement publication/party consent, Project lifecycle и audit visibility.

### XW-02 — Governance command test coverage
Добавить тесты на policy versioning, weight assignment, electorate snapshot, decision open/close/extend, individual vote privacy и deadline enforcement.

### XW-03 — шесть стадий review coverage
Добавить отдельные тесты для Measurement, Verification, Acceptance, Contribution, Valuation и Ledger: allow с stage grant, deny без stage grant, deny вне closure, deny при conflict, атомарность replacement + ReviewItem decision.

### XW-04 — пределы static validator
Расширить validator только после согласования нормативного crosswalk: не пытаться выводить runtime behavior из Markdown эвристиками. Источником машинной проверки должна стать versioned manifest/schema команд и grants; до её утверждения это рекомендация, не изменение текущего проекта.


### 8.4. Разделение test specification и исполняемых tests

Проверка файлов тестов выявила важное различие:
- docs/CLM_ACL_SEED_VALIDATION_AND_TESTS.md содержит 40 сценариев ACL-SEED-001…040 как спецификацию ожидаемого поведения.
- tests/acl/test_seed_matrix.py содержит 12 Python unittest методов, но они тестируют только парсер, статический validator, структуру candidate matrix и наличие 40 ID в документе.
- Эти 12 unit tests не вызывают domain command/service boundary, не подключаются к MySQL и не доказывают runtime authorization.
- В tools/acl/validate_seed_matrix.py явно указано, что скрипт проверяет только документационные артефакты, не создаёт seed rows и не доказывает runtime behavior.

Следовательно, формулировку «40 authorization test cases» нельзя трактовать как «40 реализованных runtime tests». На текущем подтверждённом состоянии runtime command authorization test suite отсутствует.

### 9. Дополнительные finding IDs

#### XW-05 — тестовый код не реализует runtime ACL tests

Имеющийся tests/acl/test_seed_matrix.py проверяет design artifacts, а не команды приложения. 40 сценариев находятся в Markdown-спецификации. Нельзя считать их реализованными или пройденными без отдельных тестов на service/command boundary и результатов CI.

**Требуемое действие:** после утверждения решений FND-01, REV-01, CON-01 и DEL-01 создать runtime test suite с реальными Actor/Subject/Project scope fixtures, позитивными и негативными командами, проверкой отсутствия side effects после deny, audit trail и concurrency/transaction cases. До этого ACL runtime readiness не подтверждена.


## 10. Варианты решений — историческая запись до утверждения

Ни один вариант ниже не меняет текущую матрицу. Это рекомендации для отдельного решения владельца проекта.

### FND-01 — полномочие Founder назначать роли

**Вариант A — явная матрица assignable role codes (рекомендуется).**
- Отделить право назначать роль от права лично выполнять все permissions этой роли.
- Для каждой управляющей роли зафиксировать allowlist целевых role codes.
- Founder может назначать обычные Project roles; добавление/отзыв Founder — только коллективной ProjectDecision procedure.
- PM может назначать только роли из своего отдельного allowlist при наличии explicit project.role.assign.
- Запретить self-assignment, повышение собственных прав и обход коллективной процедуры.
- Не вводить новые permission codes.

**Вариант B — строгое подмножество permissions.**
- Разрешать назначение только если все effective permissions целевой роли входят в permissions Actor.
- Формально просто, но Founder не сможет назначить Reviewer/Contributor, если сам не имеет всех их прав; может сделать управление ролями практически неработоспособным.

**Вариант C — отдельный permission на каждый тип назначения.**
- Самая точная гранулярность, но увеличивает каталог permissions и усложняет seed/тестирование. Для текущего MVP не рекомендуется.

### REV-01 — назначение Reviewer на конкретную Correction

**Вариант A — отдельная таблица assignment history (рекомендуется).**
- Ввести объект назначения Reviewer на WorkLogCorrection с reviewer ProjectParticipant, назначившим Actor, временем назначения/отзыва и причиной.
- В каждый момент — не более одного активного Reviewer для Correction; замена закрывает прежнее назначение и создаёт новое.
- Кандидат должен иметь активное участие и ProjectRole REVIEWER; конфликт CO-02 проверяется при назначении и повторно при каждом item decision.
- Доступ к Correction/review closure выдаётся только при активном назначении.
- Полномочие назначающего требуется определить отдельно: либо использовать существующее contribution.review.work с дополнительным ограничением на назначающего, либо добавить отдельное permission (это изменит каталог 57 codes).

**Вариант B — одно поле в WorkLogCorrection.**
- Хранить assigned_reviewer_participant_id и данные назначения непосредственно в Correction.
- Меньше сущностей, но история замен/отзывов потребует AuditEvent и будет хуже пригодна для запросов/аудита.

**Вариант C — любой участник ProjectRole REVIEWER.**
- Не рекомендуется: не обеспечивает ограничение «только назначенный Reviewer» и расширяет доступ на все Correction проекта.

### CON-01 — собственный Evidence binary для Contributor

**Вариант A — OWN grant на evidence.view (рекомендуется, если владелец должен повторно открывать свой файл).**
- Добавить Contributor=OWN для существующего evidence.view.
- При каждой выдаче binary проверять owner_user_id, собственный ContributionInput, parent visibility, Project scope и active ProjectParticipant.
- Не давать доступа к чужим Evidence по известному evidence_id.

**Вариант B — сохранить текущий запрет.**
- Contributor может загрузить и прикрепить файл, но не может повторно получить binary; это должно быть явно обозначено как продуктовая политика и проверено тестом.
- Не выдавать upload/attach как подразумеваемое право чтения.

### DEL-01 — transferability allowlist

**Вариант A — только contribution_input.create_for_other (рекомендуется для MVP).**
- Единственный transferable permission — contribution_input.create_for_other.
- Делегатор должен иметь этот permission самостоятельно, а не через Delegation.
- Делегат получает его только на указанный Project/object/time scope.
- Все остальные permissions, включая read, WorkLog, Evidence, review, verification, acceptance, recognition, valuation, ledger, governance и role-management, non-transferable.
- Список реализуется как versioned allowlist в ACL configuration/validator; физическое FK на permissions остаётся, но не заменяет проверку allowlist.

**Вариант B — расширенный allowlist.**
- Добавлять другие permissions только по отдельным бизнес-сценариям с определёнными ownership semantics и тестами. Не разрешать передачу по умолчанию всем PROJECT-scope permissions.

### XW-01…XW-05 — тестовый пакет

Рекомендуемый порядок:
1. Зафиксировать FND-01, REV-01, CON-01, DEL-01.
2. Уточнить командный crosswalk и обновить test specification 40+ сценариями без потери существующих IDs.
3. Расширить static validator проверками согласованного manifest, а не неустойчивым парсингом произвольных формулировок Markdown.
4. Реализовать command/service-level runtime tests: allow/deny, scope, own, membership, assignment, delegation, CO guards, no-side-effects, AuditEvent.
5. Отдельно реализовать concurrency/transaction tests для Founder collective assignment, Reviewer assignment/reassignment, Correction closure и delegated command revocation.
6. Только после этого оценивать ACL runtime readiness и переходить к seed/DDL.

**Текущий статус:** варианты подготовлены для согласования. Ни один не внесён в role matrix, permission catalog, ER, validator или runtime.


## 11. Утверждённые решения FND-01, REV-01, CON-01, DEL-01

**Статус:** пользователь утвердил рекомендованные варианты A по всем четырём findings. Этот раздел нормативный и имеет приоритет над формулировками «требуется решить», «кандидат» и «не применены» в исторических разделах 2–10. Каталог остаётся из 57 permission codes.

### 11.1. FND-01 — назначение ProjectRole
- Полномочие назначать роль определяется явным allowlist целевых role codes, а не сравнением полного набора permissions целевой роли с личными permissions Actor.
- Founder (FOUNDER) может назначать/отзывать: PROJECT_MANAGER, CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT.
- Project Manager (PROJECT_MANAGER) может назначать/отзывать: CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT.
- Назначение/отзыв FOUNDER не входит в обычный allowlist. Изменение состава Founder — только коллективная ProjectDecision procedure.
- Self-assignment, self-escalation и назначение вне allowlist запрещены.
- Actor должен иметь active membership в Project; target должен быть active ProjectParticipant того же Project.
- Каждая операция оставляет AuditEvent с Actor, target, role code, причиной и результатом.

### 11.2. REV-01 — назначение Reviewer на WorkLogCorrection
- Ввести отдельную логическую сущность/таблицу истории назначений Reviewer на конкретную WorkLogCorrection; рабочее имя таблицы: work_log_correction_reviewer_assignments.
- Запись связывает Correction и Reviewer ProjectParticipant, фиксирует назначившего, время назначения, отзыв/замену, причину и AuditEvent.
- Одновременно допускается не более одного active assignment на Correction. Замена атомарно закрывает прежнее назначение и создаёт новое.
- Кандидат должен иметь active membership в том же Project и ProjectRole REVIEWER.
- Кандидат не может быть автором Correction или владельцем исходного WorkLog (CO-02). Проверка повторяется при каждом ReviewItem decision.
- Доступ к review closure и право фиксировать ReviewItem decision/close есть только у назначенного Reviewer; Actor должен совпадать с assigned ProjectParticipant/User. Отзыв, замена, выход из Project или потеря ProjectRole немедленно прекращают доступ.
- Для назначения используется существующее contribution.review.work с command action guard ASSIGN_REVIEWER. Назначать могут только Founder/PM с active membership. Новое permission не вводится.
- Конкурирующие назначения сериализуются транзакционно; уникальность active assignment обеспечивается MySQL physical design.

### 11.3. CON-01 — собственный Evidence binary
- В role seed matrix установить Contributor = OWN для существующего evidence.view.
- При каждом получении binary проверять owner, собственный ContributionInput, parent visibility, Project scope и active ProjectParticipant.
- Знание evidence_id, URI или object key не даёт доступа к чужому Evidence. Binary link выдаётся только после серверной проверки.
- Выход из Project прекращает own-read.

### 11.4. DEL-01 — Delegation allowlist
- Единственный transferable permission в MVP: contribution_input.create_for_other.
- Делегатор должен иметь этот permission напрямую, а не через Delegation, на всём интервале действия.
- Делегат ограничен тем же Project, разрешённым object scope и valid interval.
- Все остальные permissions non-transferable, включая read, WorkLog, Evidence, review, verification, acceptance, recognition, valuation, ledger, governance и role-management.
- Allowlist проверяется при создании и использовании Delegation. FK на permissions(code) не заменяет эту проверку.
- Отзыв исходного grant, роли или участия делегатора немедленно инвалидирует Delegation. Self-delegation, subdelegation и передача permission, полученного через Delegation, запрещены.

### 11.5. Следствия для артефактов
- Каталог permission codes остаётся 57; новые codes не добавляются.
- Role seed matrix меняется только для evidence.view → Contributor OWN.
- Command matrix дополняется Reviewer assignment и явными role/delegation allowlists.
- Logical ER дополнена сущностью WorkLogCorrectionReviewerAssignment. Physical column specification и Physical ER catalog дополнены candidate table design; точные physical details остаются предметом последующей сверки. MySQL DDL не создавался.
- Test specification расширяется новыми ID после ACL-SEED-040 без переименования старых.
- Versioned machine-readable manifest создан в config/acl/acl-manifest.v1.json; static validator сравнивает manifest, human-readable matrix и physical catalog. Это по-прежнему не runtime ACL validator.
- Runtime authorization readiness не подтверждена до реализации command/service-level tests и успешных CI результатов.


## 12. Реализация versioned ACL manifest и Reviewer assignment

- `config/acl/acl-manifest.v1.json` — canonical machine-readable ACL manifest, version 1.0.0; JSON Schema — `config/acl/acl-manifest.schema.json`.
- В manifest внесены 57 permissions, scope, role mappings, approval status, FND-01 allowlists, REV-01 assignment guards и DEL-01 delegation allowlist.
- Только Contributor OWN на `evidence.view` помечен approved. Остальные 157 role mappings остаются candidate: 41 base-seed mapping и 116 explicit mapping.
- Seed generation отключён до отдельного утверждения всей матрицы.
- Static validator сравнивает manifest с Markdown matrix и Physical permission catalog. Его проверки остаются статическими; runtime authorization не доказана.
- В Logical ER добавлена WorkLogCorrectionReviewerAssignment; в Physical WorkLog/Review specification описаны колонки, generated active key, ограничения и транзакционные операции.
- Assignment table включена в предметный Physical ER catalog; предметный каталог увеличен с 51 до 52 таблиц.
- Точные физические типы, candidate/composite FK и конкурентная реализация должны пройти отдельную сверку. DDL не создавался.


## 13. Cross-artifact consistency check at current branch HEAD

Проверка содержимого файлов через GitHub repository refs (не запуск Python runtime suite):

| Проверка | Результат |
|---|---:|
| Permission catalog ↔ role matrix ↔ ACL manifest | 57/57 codes совпадают |
| Role mappings в manifest | 158 |
| Approved mappings | 1 — CON-01 |
| Candidate mappings | 157: 41 AUTO/OWN seed candidates + 116 EXPLICIT candidates |
| ACL test specification | 93 IDs: ACL-SEED-001…093 |
| Physical ER subject tables | 52 |
| Physical column headings | 52 уникальных heading для 52 subject tables |
| JSON manifest / schema structural check | 0 обнаруженных несоответствий по используемым schema constraints |
| Python design unit test methods | 21 в файле; не запускались в этой среде |

**Ограничение проверки:** cross-artifact checks выполнены над полученными текстами/JSON. Сам `tools/acl/validate_seed_matrix.py` и 21 Python unittest method фактически не запускались; GitHub Actions workflow runs и commit statuses для branch HEAD отсутствуют. Runtime authorization tests не реализованы. Это не PASS CI и не runtime ACL readiness.

## 14. CI execution boundary — static ACL design validation

The SQLite schema workflow now also runs:

- `python3 tools/acl/validate_seed_matrix.py --json`;
- `python3 -m unittest discover -s tests/acl -p 'test_*.py' -v`.

The workflow is triggered by changes to the ACL manifest/schema, role-permission matrix, physical permission catalog, ACL test specification, validator and its unit tests. This executes the static design validator and its 21 design unit tests in CI. It does **not** generate seed rows, connect to MySQL, or execute runtime allow/deny authorization tests. The 93 ACL-SEED scenarios remain test specifications, not runtime PASS evidence. Candidate grants remain candidate and seed generation remains disabled.

The previous statement in §13 that these Python tests had not been run is a historical snapshot, not the status after this CI integration. The exact run result and commit must be recorded after the new workflow completes.



CI run **#131**, run ID **49887673109**, commit `7cf605cdd0df3f93d7bfb31eac4f436fbcc570f4`: **SUCCESS**. Static validator: 57 catalog codes / 57 unique, 57 matrix rows / 57 unique, 93 documented ACL test IDs, 57 manifest permissions, 157 candidate mappings, seed generation disabled, `errors=[]`. All 21 ACL design unit tests passed. This is static cross-artifact validation only; runtime authorization and delegation tests remain NOT EXECUTED.



### 14.1. Fail-closed validator regression tests

Added five negative unit tests to ensure the static validator rejects: enabling seed generation while grants are candidate; promoting the manifest without approval; permission scope drift; expansion of the DEL-01 transferable permission allowlist; and expansion of the FND-01 role-assignment allowlist.

CI run **#134**, run ID **49887878792**, commit `d7c8e279394fa44375f464277e433fdd5e2814c0`: **SUCCESS**. ACL design unit tests increased from 21 to **26**, all passing. Static validator remains at 57/57 catalog/matrix codes, 93 documented test IDs, 57 manifest permissions, 157 candidate grants, seed generation disabled and zero validation errors. No runtime ACL behavior is proven.
