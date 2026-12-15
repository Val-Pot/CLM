# CLM — Permission → Command Audit (working findings)

**Статус:** рабочий аудит; решения по выявленным вопросам не приняты этим документом.  
**Ветка:** `physical/mysql-design`  
**Базовый контрольный commit:** `75044ddc15a089e863716f1fd2c482c43ea9af2e`  
**Состояние ветки при аудите:** на 10 commits ahead от указанной базы; проверены файлы текущего branch ref.  
**Ограничения:** не менять 57 permission codes, role grants, ER, SQL seed или MySQL DDL в рамках этого аудита.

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

## 7. Границы этого аудита

- Не утверждает новые AUTO/OWN grants.
- Не меняет 57 permission codes.
- Не добавляет role codes, сущности, поля или таблицы.
- Не создаёт SQL seed, MySQL DDL или миграции.
- Не утверждает Physical ER.
- Все четыре finding IDs требуют отдельного решения до фиксации окончательной матрицы.
