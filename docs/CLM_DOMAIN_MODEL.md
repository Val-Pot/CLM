# CLM — Концептуальная модель предметной области

**Статус:** проектная редакция  
**Связанный документ:** [CLM_PLATFORM_TZ.md](CLM_PLATFORM_TZ.md)  
**Назначение:** определить основные сущности, их ответственность, связи и кардинальности до проектирования физической БД.

---

## 1. Основные принципы модели

1. Пользователь платформы, член Workspace, участник Project и сторона Agreement — разные роли одного или нескольких предметных отношений. Их нельзя сводить к одной записи.
2. Project принадлежит одному Workspace. В Project может участвовать несколько фаундеров и других участников.
3. Условия участия фиксируются не непосредственно в ProjectParticipant, а в Agreement и его версиях.
4. Измерение вклада, проверка, приёмка, оценка и отражение в учёте — отдельные операции.
5. Contribution представляет признанный платформой вклад. Само по себе наличие MeasurementRecord ещё не означает, что вклад принят.
6. Ledger хранит историю учётных изменений. Текущий баланс является производным представлением, а не первичным источником истории.
7. Методика и условия должны быть воспроизводимы на дату регистрации результата.
8. В модели не задаются универсальные юридические или финансовые правила.

## 2. Слои предметной модели

- **Идентичность и доступ:** User, Workspace, WorkspaceMember, WorkspaceRole, WorkspaceRoleAssignment.
- **Проекты и участие:** Project, ProjectParticipant, ProjectRole, ProjectRoleAssignment, Permission, Delegation.
- **Профили процессов:** ProjectProcessProfileVersion, ContributionInputProfileAssignment.
- **Фиксация решений:** ProjectDecision, ProjectDecisionParticipant.
- **Управление проектом (расширенный контур):** GovernancePolicy, VotingWeightAssignment, GovernanceDecision, GovernanceElectorateEntry, GovernanceVote, GovernanceRandomDraw.
- **Договорённости:** Agreement, AgreementParty, AgreementVersion, AgreementTerm, AgreementContributionRule.
- **Регистрация фактов:** ContributionInput, ContributionInputValue, ResourceProvision, IPProvision, Evidence, ContributionInputEvidence.
- **Измерение и признание:** WorkItem, WorkLog, WorkLogMeasurement, WorkLogRevision, WorkLogCorrection, WorkLogCorrectionReviewItem, MeasurementMethod, MethodVersion, MeasurementRecord, MeasurementEvidence, VerificationRecord, Acceptance, Contribution, ContributionSource.
- **Оценка и учёт:** ContributionValuation, ContributionLedgerEntry, LedgerCorrection, Balance, AuditEvent.

SettlementPolicy, Settlement, Conversion и ProjectValuation остаются будущим контуром.

## 3. Сущности и ответственность

### 3.1. Идентичность и рабочие пространства

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| User | Учётная запись физического лица | id, status, created_at |
| Workspace | Контур владения и администрирования данных | id, name, status, created_at |
| WorkspaceMember | Членство User в Workspace | id, workspace_id, user_id, status, joined_at, left_at |

Ограничения:
- User существует независимо от Workspace.
- Один User может иметь членство во многих Workspace.
- В одном Workspace один User представлен не более чем одной активной записью членства.
- WorkspaceMember не означает автоматического участия во всех проектах Workspace.

### 3.2. Проекты и участники

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Project | Самостоятельный проект в Workspace | id, workspace_id, name, description, status, created_at |
| ProjectParticipant | Факт участия User в Project | id, project_id, user_id, status, joined_at, left_at |
| ProjectRole | Справочник ролей в контексте проекта | id, code, name, description |
| ProjectRoleAssignment | Назначение роли участнику на период | id, project_participant_id, project_role_id, valid_from, valid_to |

Ограничения и смысл:
- Каждый Project относится ровно к одному Workspace.
- ProjectParticipant связывает User и Project; один User не должен иметь несколько параллельных записей участия в одном Project.
- Роли назначаются участнику проекта, а не глобально пользователю.
- Наличие роли Founder не ограничивается одним участником.
- Роль и участие имеют собственные периоды действия.
- Выход участника из проекта не удаляет историю его участия и вкладов.

### 3.2.1. Профиль глубины процесса

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| ProjectProcessProfileVersion | Неизменяемая версия выбранного для Project профиля глубины | id, project_id, version_no, profile_code, specification_revision, valid_from, created_by_user_id, created_at, reason |
| ContributionInputProfileAssignment | Историческая привязка версии профиля к процессу обработки ContributionInput | id, contribution_input_id, project_process_profile_version_id, valid_from, valid_to, assigned_by_user_id, reason |

Project может быть создан без версии профиля глубины. До регистрации первого ContributionInput для Project должна быть опубликована хотя бы одна версия профиля. Код профиля принимает одно из согласованных значений: BASIC, EXTENDED или FULL. Новая версия вступает в силу для новых ContributionInput с указанного valid_from. При создании ContributionInput создаётся начальная ContributionInputProfileAssignment на действующую версию профиля. У одного ContributionInput в каждый момент времени может быть только одна активная привязка.

Изменение профиля Project не меняет привязку уже начатого процесса. Перевод незавершённого процесса на другую версию оформляется новой исторической ContributionInputProfileAssignment: предыдущая привязка закрывается, новая создаётся с тем же временным моментом границы, сохраняются автор и причина. Уже совершённые операции и их основания не удаляются и не переписываются. История позволяет определить версию профиля, действовавшую на каждом этапе.

Профиль глубины задаёт набор стадий, но не создаёт AgreementContributionRule, не отменяет условия Agreement и не предоставляет полномочия доступа.

### 3.2.2. Фиксация обычных решений проекта

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| ProjectDecision | Зафиксированное решение проекта без процедуры голосования CLM | id, project_id, title, decision_text, rationale, recorded_by_user_id, recorded_at, status, supersedes_decision_id |
| ProjectDecisionParticipant | Участник, чьё участие в обсуждении/согласовании решения зафиксировано | id, project_decision_id, project_participant_id, participation_role, acknowledgement_status, acknowledged_at, comment |

ProjectDecision предназначена для протоколирования обычного решения: что решено, кем зафиксировано, на каком основании и когда. ProjectDecisionParticipant фиксирует участников и факт ознакомления/подтверждения, если он требуется. Эта функция не является голосованием, не рассчитывает кворум и не выводит результат из весов участников. Запись после фиксации не переписывается; исправление или отмена оформляется новой связанной записью. Если решение изменяет договорные условия, соответствующая новая AgreementVersion всё равно оформляется отдельно.


## 3.2.3. Жизненный цикл Project

Жизненный цикл Project независим от жизненного цикла ProjectParticipant, Agreement и ContributionInput. Переход Project не переписывает историю этих объектов и сам по себе не закрывает договорённости или учётные записи.

### Состояния Project

Поле `Project.status` использует закрытый набор значений:

| Код | Семантика |
|---|---|
| DRAFT | Проект создан, штатная совместная работа не открыта |
| FORMING | Формируются команда, роли, правила и договорённости |
| ACTIVE | Обычная деятельность разрешена |
| PAUSED | Обычная деятельность приостановлена; отдельные операции могут быть разрешены явно |
| COMPLETED | Проект завершён; допускаются только разрешённые завершающие операции |
| CANCELLED | Проект прекращён до достижения запланированного результата |
| ARCHIVED | Проект переведён в долговременное хранение; обычные изменения запрещены |

### Разрешённые переходы

| Из | В | Условие |
|---|---|---|
| DRAFT | FORMING | Начато формирование проекта |
| DRAFT | ACTIVE | Проект уже сформирован и выполнены минимальные условия начала работы |
| DRAFT | CANCELLED | Проект прекращён до начала формирования |
| FORMING | ACTIVE | Выполнены минимальные условия начала обычной деятельности |
| FORMING | PAUSED | Формирование временно остановлено |
| FORMING | CANCELLED | Принято решение прекратить проект |
| ACTIVE | PAUSED | Уполномоченное решение о приостановке |
| PAUSED | ACTIVE | Уполномоченное решение о возобновлении |
| ACTIVE | COMPLETED | Уполномоченное решение о завершении |
| PAUSED | COMPLETED | Уполномоченное решение о завершении без возобновления |
| ACTIVE / PAUSED / FORMING | CANCELLED | Уполномоченное решение о прекращении |
| COMPLETED | ARCHIVED | Завершены обязательные завершающие процедуры и наступил срок архивирования |
| CANCELLED | ARCHIVED | Завершены обязательные процедуры прекращения и наступил срок архивирования |

Переходы из COMPLETED, CANCELLED и ARCHIVED обратно в ACTIVE не допускаются. Продолжение деятельности после COMPLETED оформляется новым Project со ссылкой на предыдущий. Поле/сущность связи predecessor-successor и её ограничения требуют отдельной детализации.

### Инварианты

1. Project.status не является заменой ProjectParticipant.status, Agreement.status, AgreementVersion.status или состояния обработки ContributionInput.
2. При PAUSED обычная регистрация новых вкладов приостановлена. Исключения и разрешённые операции требуют явного полномочия и аудируемого основания.
3. При COMPLETED и CANCELLED новые обычные ContributionInput не создаются. Ранее зарегистрированные процессы не удаляются, не отклоняются и не признаются автоматически.
4. Незавершённый ContributionInput после завершения/отмены требует отдельного решения; допустимые варианты и команды уточняются в процессной спецификации.
5. Существующие Agreement, AgreementVersion, ProjectParticipant, Evidence metadata, Contribution, ContributionLedgerEntry и AuditEvent сохраняются. Статус Project не меняет их автоматически.
6. Новые ProjectParticipant могут подключаться в ACTIVE и PAUSED по установленной процедуре. Подключение не изменяет задним числом договорённости других участников.
7. ARCHIVED не означает физического удаления данных. Политика retention/deletion определяется отдельно.

### Полномочия и история переходов

Переход разрешается только серверной командой, проверяющей роль и полномочие актора, допустимость пары состояний, guard conditions и необходимые связанные условия. Завершение и отмена требуют полномочия Founder либо предусмотренной GovernancePolicy процедуры. Часть операционных переходов может быть делегирована в явно ограниченном объёме.

Каждый переход должен оставлять неизменяемую запись PROJECT_STATUS_TRANSITION: Project, предыдущее и новое состояние, актор, время, основание/причина и ссылку на ProjectDecision или GovernanceDecision, если применимо. Логическая сущность выбрана в ER Model; точные ACL, guard conditions и физические ключи остаются предметом дальнейшей детализации. Это описание не разрешает создавать DDL.

**Происхождение:** USER_CONFIRMED — принятое продуктовое направление; технические ограничения и ACL требуют детализации.

### 3.3. Договорённости

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Agreement | Самостоятельная договорённость в рамках Project | id, project_id, agreement_type, status, created_at |
| AgreementParty | Сторона договорённости; в MVP — участник-физическое лицо | id, agreement_id, project_participant_id, party_role |
| AgreementVersion | Неизменяемая редакция условий и согласованного текста | id, agreement_id, version_no, status, valid_from, valid_to, raw_agreed_text, parameterized_agreed_text, text_hashes, created_at |
| AgreementTerm | Структурированное условие редакции | id, agreement_version_id, term_type, value, unit, parameters |

Назначение:
- Agreement объединяет стороны и предмет договорённости.
- AgreementParty определяет, кто участвует в конкретной договорённости и в каком качестве. В MVP сторона представлена ProjectParticipant (физическим лицом). Модель не вводит LegalEntity; расширение для юридических лиц отложено, но Agreement и AgreementVersion не должны зависеть от предположения, что все будущие стороны обязательно являются ProjectParticipant.
- AgreementVersion хранит редакцию условий, действовавшую в определённый период, а также два согласованных текстовых представления договора.
- `raw_agreed_text` — исходный/сырой текст до подстановки значений параметров, включая обозначения или плейсхолдеры.
- `parameterized_agreed_text` — полный текст той же редакции с подставленными конкретными согласованными значениями параметров.
- `text_hashes` — необязательные контрольные хеши текстовых представлений для проверки неизменности.
- AgreementTerm содержит структурированные условия: тип вклада, методику, ставку, коэффициент риска, процент распределения денежных вкладов, период действия и другие согласованные параметры.

Оба текста сохраняются непосредственно как часть исторического снимка AgreementVersion в БД. Для этой версии также прямо хранятся согласованные сторонами даты начала и окончания действия (`valid_from`, `valid_to`). Эти даты вводятся как условия договорённости; CLM хранит их, но не вычисляет период действия из текста, параметров или иных событий. Текст фиксирует полное содержание договорённости для чтения и подтверждения, а структурированные параметры используются системой в расчётах и проверках. Изменение текста, параметров или дат оформляется новой AgreementVersion; ранее сохранённые значения не перезаписываются.

Внешний договор или иной документ не тождественен Agreement. При наличии подписанного файла Agreement может дополнительно ссылаться на него и хранить сведения о подписании, но наличие файла не отменяет обязательного хранения обоих текстовых представлений в БД.

### 3.4. Типы вкладов, исходные факты и методики

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| ContributionType | Классификация вкладов | id, code, name, description |
| AgreementContributionRule | Правила обработки типа вклада в версии Agreement, включая PD-12 scalar allocation | id, agreement_version_id, contribution_type_id, method_version_id, measurement_required, acceptance_required, valuation_required, shared_result_allocation_required, allocation_unit_or_currency, full_allocation_required |
| ContributionInput | Зарегистрированный факт/заявление о вкладе | id, project_id, project_participant_id, agreement_contribution_rule_id (legacy nullable), contribution_type_id, input_kind, description, occurred_at, submitted_at, submitted_by_user_id, status |
| ContributionInputRuleAssignment | Неизменяемая история явного назначения договорного правила к Input | id, project_id, contribution_input_id, agreement_contribution_rule_id, supersedes_assignment_id, assigned_by_user_id, assigned_at, reason |
| ContributionInputValue | Исходная величина факта | id, contribution_input_id, value, unit, value_role, currency_code |
| MeasurementMethod / MethodVersion | Методика и её версия | id, code, version_no, definition, valid_from, valid_to |
| MeasurementRecord | Результат применения методики | id, contribution_input_id, method_version_id, measured_value, unit, measured_at, recorded_at, created_by_user_id, supersedes_measurement_record_id (nullable), status |

ContributionInput является первичной регистрацией факта и существует независимо от измерения и наличия AgreementContributionRule. Исходный факт разрешено зарегистрировать без применимого правила; в этом случае он остаётся только зарегистрированным фактом. До появления применимого AgreementContributionRule запрещены измерение по правилам проекта, приёмка и признание Contribution. Отсутствие правила не означает автоматического разрешения на признание. Если правило появляется позднее, последующие операции выполняются по явно выбранной применимой версии AgreementContributionRule. Назначение фиксируется отдельной append-only сущностью ContributionInputRuleAssignment и не изменяет первичный ContributionInput. Замена требует явной ссылки на предыдущее назначение и причины; после начала downstream-обработки замена запрещена. Задним числом факт автоматически не признаётся. MeasurementRecord создаётся только при необходимости применения методики и доступен в профилях EXTENDED/FULL; один ContributionInput может иметь 0..N результатов измерения. Исходные величины и результаты измерения не подменяют друг друга. Профиль BASIC не допускает отдельное измерение; FULL дополнительно допускает ContributionValuation. Договорное правило не может требовать этап, недоступный выбранному профилю.

### 3.5. Работы, типизированные сведения и подтверждения

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| WorkItem | Работа/задача проекта | id, project_id, title, description, status |
| WorkLog | Запись о выполненной работе участника проекта; привязка к WorkItem и ContributionInput необязательна | id, work_item_id (nullable), project_participant_id, contribution_input_id (nullable), created_by_user_id, started_at, ended_at, quantity, unit, status, created_at |
| WorkLogRevision | История изменений WorkLog до блокировки и отмены до блокировки | id, work_log_id, previous_values, changed_by_user_id, changed_at, reason, change_type |
| WorkLogCorrection | Аудируемое исправление заблокированного WorkLog и жизненный цикл пересмотра | id, source_work_log_id, replacement_work_log_id (nullable), correction_type, reason, corrected_by_user_id, corrected_at, downstream_review_status, reviewed_by_user_id, reviewed_at |
| WorkLogCorrectionReviewItem | Аудируемое решение по одной существующей downstream-записи или по отсутствию стадии | id, work_log_correction_id, stage_code, typed source FK, typed replacement FK (nullable), decision, rationale, reviewed_by_user_id, reviewed_at |
| WorkLogMeasurement | Распределение записи о работе по результату измерения | id, work_log_id, measurement_record_id, included_quantity |
| MeasurementEvidence | Связь доказательства с результатом измерения | id, measurement_record_id, evidence_id, relation_description |
| ResourceProvision | Типизированные сведения о ресурсе | id, contribution_input_id, resource_description, provision_mode, valid_from, valid_to, return_expected, terms_reference |
| IPProvision | Результат ИС и режим предоставления прав | id, contribution_input_id, result_name, result_version, result_description, rights_mode, rights_scope, rights_start_date, rights_end_date, rights_terms_reference |
| Evidence | Метаданные и ссылка на подтверждающий материал | id, project_id, owner_user_id, evidence_type, storage_provider, uri_or_storage_key, filename, mime_type, size_bytes, checksum, description, created_at |
| ContributionInputEvidence | Связь подтверждения с фактом | id, contribution_input_id, evidence_id, relation_description |

WorkItem может иметь несколько WorkLog, но WorkLog может существовать и без привязки к WorkItem. WorkLog может быть напрямую связан не более чем с одним ContributionInput; один ContributionInput может объединять несколько WorkLog. Обе связи необязательны: WorkLog без contribution_input_id остаётся самостоятельной операционной записью. Project и ProjectParticipant для WorkLog должны совпадать с Project и ProjectParticipant связанного ContributionInput. Если WorkLog связан с MeasurementRecord через WorkLogMeasurement, contribution_input_id обязателен и должен совпадать с MeasurementRecord.contribution_input_id; WorkLog без прямой связи с ContributionInput не может иметь WorkLogMeasurement. Project определяется через ProjectParticipant; если work_item_id указан, WorkItem должен относиться к тому же Project. WorkLogMeasurement связывает WorkLog и MeasurementRecord отношением M:N; included_quantity фиксирует количество работы, включённое в конкретный результат измерения. Одна пара WorkLog + MeasurementRecord представлена одной строкой связи. NULL в included_quantity означает включение всей величины WorkLog в это измерение; в таком случае для данного WorkLog не допускаются другие строки WorkLogMeasurement. При частичном распределении included_quantity задаётся явно, а сумма по всем измерениям не превышает WorkLog.quantity. Evidence подтверждает исходный факт через ContributionInputEvidence или результат измерения через MeasurementEvidence; MeasurementEvidence связывает MeasurementRecord и Evidence отношением M:N. В MVP бинарное содержимое хранится во внешнем защищённом хранилище; Evidence содержит источник хранения и защищённый URI. Модель допускает собственное хранилище CLM в будущем без изменения предметного смысла Evidence. Фиксируются имя файла, MIME-тип, размер и checksum, если доступны. Доступ к метаданным и к самому содержимому Evidence проверяется отдельно; знание URI само по себе не даёт права чтения. ResourceProvision различает пользование и передачу ресурса; IPProvision фиксирует согласованный режим предоставления прав, не устанавливая юридическую квалификацию автоматически.

WorkLog хранит created_by_user_id — фактического пользователя, создавшего запись; он должен соответствовать пользователю указанного ProjectParticipant, поскольку делегированное создание WorkLog не входит в MVP. Это поле определяет автора для прав edit_own, cancel_own и correct_own. WorkLog нельзя физически удалять. Пока не началась последующая обработка связанного ContributionInput, автор может исправлять собственную запись; каждое изменение сохраняет предыдущие значения в WorkLogRevision с автором, временем и причиной. Отмена до блокировки также сохраняется как аудируемое изменение статуса, а не удаление. WorkLog блокируется от обычного редактирования с момента появления первой последующей записи обработки для связанного ContributionInput: VerificationRecord, MeasurementRecord, Acceptance, Contribution, ContributionValuation или ContributionLedgerEntry. Блокировка проверяется и при попытке привязать WorkLog к уже обрабатываемому ContributionInput; в этом случае запись сразу считается заблокированной. Само создание ContributionInput и прямая связь с ним не блокируют WorkLog. Для WorkLog без ContributionInput блокировка не наступает, пока запись не будет связана с обрабатываемым ContributionInput. После блокировки исправление возможно только через WorkLogCorrection: исходная запись сохраняется, получает статус SUPERSEDED или CANCELLED, а при замене создаётся новая WorkLog с тем же Project, ProjectParticipant и contribution_input_id; новая запись может быть исправлена отдельной последующей операцией. WorkLogCorrection содержит обязательную причину, автора и время. Если correction относится к WorkLog с contribution_input_id, она одновременно открывает обязательный downstream review этого ContributionInput со статусом PENDING и создаёт начальные WorkLogCorrectionReviewItem: по одному на каждую текущую эффективную downstream-запись и по одному stage-level item для каждой стадии без текущего эффективного результата; завершить correction без закрытия review нельзя. Для WorkLog без ContributionInput downstream review имеет статус NOT_APPLICABLE; review items не создаются, reviewed_by_user_id и reviewed_at остаются NULL. Review фиксирует исход каждой стадии отдельными неизменяемыми по смыслу WorkLogCorrectionReviewItem. Для каждой текущей эффективной downstream-записи создаётся отдельный item с типизированной ссылкой на исходную запись; исторические superseded/withdrawn версии и уже сторнированные LedgerEntry не создают повторных items. При REVISED создание новой версии/корректирующей операции и фиксация replacement-ссылки вместе с решением item выполняются одной транзакцией; если операция не завершилась, item остаётся без принятого решения. Для стадии без текущего эффективного результата создаётся один stage-level item: NOT_APPLICABLE, если стадия не предусмотрена профилем или AgreementContributionRule; NO_EXISTING_RESULT, если стадия применима, но на момент открытия review не имеет текущего эффективного результата. Для существующей записи допустимы решения REVISED или NO_CHANGE_REQUIRED; последнее требует обязательного rationale. Сводка review формируется из items и не хранится отдельным свободным полем. Статусы review: PENDING, IN_PROGRESS, COMPLETED, NO_CHANGE_REQUIRED; автор и время закрытия фиксируются в reviewed_by_user_id/reviewed_at. NO_CHANGE_REQUIRED — итоговый статус, если ни один item не получил REVISED. Если исходная запись участвовала в WorkLogMeasurement, её распределения не переписываются и не дополняются новыми строками для старого MeasurementRecord. При необходимости пересчёта создаётся новый MeasurementRecord с supersedes_measurement_record_id, указывающим на заменяемый результат. Для новой MeasurementRecord заново создаётся полный набор WorkLogMeasurement: замещающая WorkLog и все неизменённые WorkLog, продолжающие участвовать в измерении, получают новые связи; прежние связи не переносятся и не изменяются. Старый результат и его распределения сохраняются. Проверки, приёмки, признанные вклады и оценки пересматриваются новыми неизменяемыми записями с явными ссылками на заменяемые версии. Учётное влияние исправляется только через LedgerCorrection с обязательным сторно и необязательной заменяющей записью. Ни один downstream-результат не переписывается автоматически. Замещающая WorkLog сохраняет contribution_input_id исходной записи (включая NULL); перенос WorkLog в другой ContributionInput не входит в WorkLogCorrection.

### 3.5.1. Общий результат и ручное распределение ценности (PD-12)

Один WorkItem/общий результат может включать персональные вклады нескольких ProjectParticipant. Каждый участник регистрирует собственный ContributionInput; Contribution остаётся персональным. Если AgreementVersion предусматривает одну общую распределяемую величину, стороны согласуют её ручное распределение через SHARED_RESULT_ALLOCATION и SHARED_RESULT_ALLOCATION_LINE. Allocation не объединяет авторство и не создаёт Contribution автоматически. Сумма распределённых величин не должна превышать общую величину; неполное распределение допускается только при прямом договорном разрешении. ContributionSource для распределённого основания может ссылаться на AllocationLine. Автоматический вывод долей из WorkLog, применения ИИ или иных косвенных признаков не входит в MVP.

Структура Allocation является предложением логической ER-модели; физические ключи, ограничения, команды и точное размещение договорного правила остаются открытыми. Подробности — в CLM_PD12_MANUAL_ALLOCATION_SPEC.md.


Для MVP договорное правило распределения хранится в существующем AgreementContributionRule, а не в отдельной сущности. Нормализованные атрибуты правила: shared_result_allocation_required, allocation_unit_or_currency и full_allocation_required. При включённом распределении правило задаёт один допустимый код единицы/валюты для scalar pool; каждая AllocationVersion и все её AllocationLine должны ему соответствовать. Если полное распределение не требуется, остаток фиксируется явно, но его перенос и дальнейшее использование пока не определены. Изменение правила оформляется новой версией Agreement, без переписывания использованного правила.
### 3.6. Проверка и приёмка

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| VerificationRecord | Исторический результат проверки ContributionInput | id, contribution_input_id, result, record_status, verified_by_participant_id, verified_by_user_id, verified_at, comment, supersedes_verification_id |
| Acceptance | Решение о признании ContributionInput | id, contribution_input_id, decision, record_status, decided_by_participant_id, decided_by_user_id, decided_at, comment, supersedes_acceptance_id |

VerificationRecord и Acceptance относятся к ContributionInput, а не к MeasurementRecord. Проверка фиксирует достоверность/соответствие факта и Evidence, а Acceptance — отдельное решение о принятии. История обеих операций сохраняется. Повторная проверка или пересмотр при WorkLogCorrection создаёт новую запись с supersedes_verification_id; пересмотр Acceptance создаёт новую запись с supersedes_acceptance_id. Ссылка ведёт к предыдущей записи того же ContributionInput; предыдущая запись не редактируется и получает статус SUPERSEDED. Самоприёмка запрещена: принимающий ProjectParticipant не может совпадать с участником, которому принадлежит ContributionInput. Совмещение Contributor и Reviewer допустимо для приёмки вкладов других участников.

### 3.6.1. Предварительное самоудостоверение в самопилоте

Для ограниченного самопилота допускается предварительная запись SELF_ATTESTED_PENDING_AUDIT, фиксирующая заявление участника о собственном факте и Evidence. Она не является VerificationRecord или Acceptance, не создаёт Contribution и ContributionLedgerEntry и не заменяет независимую проверку. После назначения независимого Reviewer факт проходит обычные стадии по AgreementContributionRule. Запрет self-verification CO-01 и запрет самоприёмки сохраняются. Точная сущность/статус, команда, permission и runtime-поведение требуют отдельной спецификации; до её реализации это не считается реализованной функцией.

### 3.7. Признанный вклад и оценка

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Contribution | Признанный вклад с историей пересмотра | id, project_id, project_participant_id, contribution_type_id, recognized_at, status, supersedes_contribution_id (nullable) |
| ContributionSource | Основание признанного вклада | id, contribution_id, contribution_input_id, allocated_value, unit, source_role |
| ContributionValuation | Историческая оценка признанного вклада; не является самостоятельной приёмкой или подтверждением | id, contribution_id, amount, currency_or_unit, valuation_basis, valued_at, agreement_version_id, created_by_user_id, status (ACTIVE/SUPERSEDED/WITHDRAWN), supersedes_valuation_id (nullable) |

Contribution создаётся на основании принятого ContributionInput или другого основания, прямо предусмотренного Agreement. Один ContributionInput может быть основанием нескольких Contribution при частичном признании; один Contribution может иметь несколько ContributionInput как основания. Исходная величина хранится в ContributionInputValue, распределённая признанная величина — в ContributionSource, отдельная оценка — в ContributionValuation. Для денежного поступления исходная сумма и валюта являются фактом, а не оценкой. История оценок сохраняется. ContributionValuation не заменяет Acceptance и сама по себе не означает одобрения/утверждения оценки. В MVP нет универсального workflow утверждения оценки: необходимость и критерии её использования определяются AgreementContributionRule; если отдельное утверждение обязательно, оно должно быть явно определено соответствующей договорённостью до использования оценки. Статус отражает только жизненный цикл записи: ACTIVE — текущая зафиксированная оценка; SUPERSEDED — заменена новой сопоставимой оценкой; WITHDRAWN — отозвана без замены. Значения оценки и основание после создания неизменяемы; смена статуса аудируется. При пересмотре создаётся новая ContributionValuation с supersedes_valuation_id, ссылающимся на предыдущую сопоставимую оценку; новая запись получает ACTIVE, прежняя — SUPERSEDED. Если признанный вклад отзывается или меняется после WorkLogCorrection, создаётся новая версия Contribution с supersedes_contribution_id; исходный Contribution не редактируется и получает статус SUPERSEDED. В рамках MVP пересмотр Contribution выполняется один-к-одному: разделение или объединение уже признанных Contribution в рамках одного review не поддерживается и требует отдельного решения.

### 3.7.1. Пересмотр downstream-результатов после WorkLogCorrection

Пересмотр обязателен для WorkLogCorrection, если исходная WorkLog связана с ContributionInput. Он охватывает только фактически существующие downstream-стадии и проверяет зависимость каждой из них от исправленной записи. Для каждой текущей эффективной downstream-записи на момент открытия review создаётся отдельный WorkLogCorrectionReviewItem: REVISED со ссылкой на новую версию либо NO_CHANGE_REQUIRED с обязательным обоснованием. Исторические версии со статусом SUPERSEDED/WITHDRAWN и уже сторнированные LedgerEntry сохраняются для происхождения, но повторно не рассматриваются как текущие результаты. Для Ledger текущим считается исходный или заменяющий LedgerEntry, чьё влияние остаётся в текущем net balance; компенсированная исходная запись и её reversal leg не создают повторных review items. Если стадия применима, но на момент открытия review не имеет текущего эффективного результата (в том числе после отзыва без замены), фиксируется NO_EXISTING_RESULT; если стадия не предусмотрена профилем или AgreementContributionRule — NOT_APPLICABLE. Пропуск стадии без записи решения не допускается. Порядок пересмотра следует зависимостям: MeasurementRecord и VerificationRecord; затем Acceptance; затем Contribution/ContributionSource; затем ContributionValuation; затем Ledger через LedgerCorrection. Если этап не применялся по AgreementContributionRule или профилю глубины, он отмечается как неприменимый. Пока review имеет статус PENDING или IN_PROGRESS, существующие downstream-результаты сохраняются, но их актуальность помечается вычисляемым признаком review_pending и они не показываются как окончательно подтверждённые. При открытии review фиксируется и блокируется полный транзитивный набор зависимостей: исходный ContributionInput, все WorkLog этого ContributionInput, downstream-записи по нему, все затронутые Contribution и их ContributionSource, все их ContributionValuation и LedgerEntry, а также все другие ContributionInput, входящие в эти Contribution. Пока review открыт, обычные downstream-операции запрещены для всего этого набора, включая операции через другие исходные ContributionInput и любые изменения зависимых Contribution/Valuation/Ledger; разрешены только действия, выполняемые в рамках данного review. Если Contribution основан на нескольких ContributionInput, он и все его источники помечаются review_pending, когда review затрагивает хотя бы один источник. Один источник или зависимый downstream-объект не может одновременно входить в два открытых review: пересекающаяся WorkLogCorrection отклоняется до закрытия предыдущего review. Это правило сериализует пересмотр общих Contribution, даже если они имеют несколько ContributionInput. Признак review_pending вычисляется по незакрытым WorkLogCorrection и не заменяет историю. Review считается завершённым только после фиксации исхода каждого item и полного покрытия всех шести стадий: MEASUREMENT, VERIFICATION, ACCEPTANCE, CONTRIBUTION, VALUATION и LEDGER. Стадии, не применимые по профилю/правилу, должны иметь явный item NOT_APPLICABLE; применимые, но не имеющие текущего эффективного результата на момент открытия review — NO_EXISTING_RESULT. Старые записи, распределения и учётные события сохраняются.

### 3.7.1.1. WorkLogCorrectionReviewItem

WorkLogCorrectionReviewItem — нормализованная запись результата проверки одной downstream-стадии. При открытии review item создаётся с decision=NULL: для текущей эффективной записи он содержит ровно одну typed source FK, для стадии без текущих эффективных записей не содержит source/replacement FK. После рассмотрения для решений REVISED и NO_CHANGE_REQUIRED он ссылается ровно на одну исходную запись через FK соответствующего типа. Для REVISED дополнительно фиксируется FK новой версии или LedgerCorrection; новая версия должна ссылаться на исходную через supersedes-FK, а LedgerCorrection — иметь source_entry_id, равный исходной LedgerEntry. Для NOT_APPLICABLE и NO_EXISTING_RESULT ссылки на исходные и новые записи отсутствуют. rationale обязателен для NO_CHANGE_REQUIRED и NOT_APPLICABLE; reviewed_by_user_id и reviewed_at обязательны при любом принятом решении item. Один ContributionInput и любой зависимый source record могут входить только в один открытый review. Для одного WorkLogCorrection каждая исходная запись включается не более одного раза; если у стадии нет текущих эффективных записей, допускается ровно один stage-level item с NOT_APPLICABLE или NO_EXISTING_RESULT.

### 3.8. Исторический реестр

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| BalanceType | Справочник допустимых типов остатка Ledger | id, code, name, description, status |\n| ContributionLedgerEntry | Неизменяемая по смыслу учётная запись | id, project_id, project_participant_id, contribution_id (nullable), entry_type, balance_type_id, quantity, unit, amount, currency, occurred_at, recorded_at, source_reference, reason |
| LedgerCorrection | Отдельная операция исправления записи реестра | id, project_id, source_entry_id, reversal_entry_id, replacement_entry_id (nullable), reason, created_by_user_id, created_at |
| Balance | Производное представление накопленного состояния | project_id, project_participant_id, balance_type, unit_or_currency, calculated_value, calculated_at |

Правила:
- LedgerEntry отражает факт включения вклада, корректировки или иного предусмотренного учётного события.
- Исправление проводится отдельной операцией LedgerCorrection, которая ссылается на исходную запись и содержит причину, автора и время. Операция создаёт сторнирующую запись; если исправленный результат отличается от исходного, дополнительно создаётся заменяющая запись. Сущность LedgerCorrection связывает исходную, сторнирующую и заменяющую записи.
- Исходная и созданные при исправлении записи не редактируются и не удаляются. Связь между ними должна позволять однозначно восстановить цепочку исправления.
- Произвольные ручные записи в Ledger без допустимого основания и типа операции в MVP запрещены.
- Balance рассчитывается по реестру и не заменяет его.
- Разные единицы измерения нельзя без отдельного правила суммировать в один баланс.
- LedgerEntry должен иметь ссылку на допустимое основание: Contribution либо иной явно разрешённый источник; для корректирующих записей contribution_id может быть NULL.
- LedgerCorrection является единственным механизмом связи исходной записи со сторнирующей и необязательной заменяющей записью; отдельный reverses_entry_id в LedgerEntry не используется.
- Balance разделяется по balance_type, участнику, проекту и единице измерения/валюте. balance_type_id ссылается на справочник BalanceType; тип остатка не выводится из entry_type. Конкретные коды справочника фиксируются отдельно.
- Изменения реестра должны быть аудируемыми.

### 3.9. Будущие расчёты

SettlementPolicy, Settlement, Conversion и ProjectValuation остаются отдельным будущим контуром. Их детальная модель не определяется в этой редакции. Они не должны влиять на смысл MeasurementRecord, VerificationRecord, Acceptance, Contribution и Ledger.

### 3.10. Управление проектом и голосование

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| GovernancePolicy | Версионируемые правила коллективных решений в Project | id, project_id, version_no, status, valid_from, valid_to, decision_rules, approved_by_decision_id (nullable до одобрения) |
| VotingWeightAssignment | Назначение участнику веса голоса на период | id, project_participant_id, weight, valid_from, valid_to, assigned_by_user_id, reason |
| GovernanceDecision | Вопрос, вынесенный на коллективное решение | id, project_id, governance_policy_id, decision_type, subject, description, options, current_round_no, status, opened_at, voting_deadline, closed_at, result, close_reason, created_by_user_id, closed_by_user_id |
| GovernanceElectorateEntry | Неизменяемый снимок допуска и веса участника для одного решения | id, governance_decision_id, project_participant_id, applied_weight, eligibility_status, eligibility_reason, captured_at |
| GovernanceVote | Неизменяемая версия голоса участника по конкретному решению | governance_vote_id, governance_decision_id, round_no, project_participant_id, version_no, valid_from, valid_to, vote_status, vote_value, applied_weight, comment, created_by_user_id, created_at |
| GovernanceRandomDraw | Протоколируемый случайный выбор при равенстве весов вариантов | governance_random_draw_id, governance_decision_id, round_no, draw_purpose, candidates, algorithm_id, algorithm_version, seed, selected_candidate, drawn_at |

Правила и ограничения:
- Вес голоса — самостоятельное проектное право. Он не является долей собственности, акцией, денежным или трудовым вкладом.
- Вес может быть назначен привлечённому консультанту или иному ProjectParticipant независимо от его вклада и роли.
- Участие в проекте и наличие веса сами по себе не означают право голосовать по любому вопросу. GovernancePolicy задаёт категории решений, круг допущенных участников, варианты голосования, кворум/порог и способ определения результата.
- Для каждого случайного разрешения равенства создаётся неизменяемая запись GovernanceRandomDraw, связанная с GovernanceDecision. Она хранит канонический список кандидатов, назначение жеребьёвки, идентификатор и версию алгоритма, seed, выбранный результат и время; алгоритм и порядок кандидатов должны обеспечивать независимое повторное вычисление.
- Вес поданного голоса соответствует базовому весу участника, зафиксированному в GovernanceElectorateEntry. При подсчёте веса суммируются отдельно по каждому предложенному варианту; число вариантов не ограничено двумя. Победителем считается вариант с наибольшей суммой веса среди вариантов (относительное большинство), а не вариант, набравший более 50% всего веса электората. При равенстве максимальных сумм среди двух вариантов победитель выбирается случайно. Если вариантов более двух и максимальную сумму делят несколько вариантов, один из связанных по максимальному весу вариантов случайно снимается с голосования, после чего проводится переголосование. Случайный выбор выполняется протоколируемым способом внутри CLM: сохраняются полный список кандидатов, алгоритм, исходное значение генератора (seed), выбранный результат, дата и время; сохранённых данных должно быть достаточно для независимого повторного вычисления результата.
- Кворум не является обязательным условием для каждого решения: его применение и порог задаются GovernancePolicy. Если кворум применяется, знаменатель равен сумме базовых весов всех участников со статусом ELIGIBLE в неизменяемом снимке GovernanceElectorateEntry. Числитель равен сумме базовых весов этих участников, чья последняя действующая версия непосредственно перед закрытием имеет статус ACTIVE и значение ACTIVE или ABSTAIN. ABSTAIN считается участием, но не добавляет вес ни одному варианту при определении победителя. Отсутствие голоса не добавляет вес в числитель, но участник остаётся в знаменателе. Участники со статусом не ELIGIBLE не входят ни в числитель, ни в знаменатель.
- Уполномоченный участник с permission `governance.policy.manage` инициирует и подготавливает проект новой версии GovernancePolicy. Новая версия подлежит одобрению участниками Project в рамках общей модели голосования; решение об одобрении проводится по действующей версии GovernancePolicy. После одобрения при публикации назначается отдельная дата вступления версии в силу; она не приравнивается автоматически к дате одобрения. Открытые решения завершаются по ранее зафиксированной версии.
- Право голоса определяется действующим назначением веса и допуском участника к конкретному типу решения.
- Каждая версия GovernanceVote — отдельная строка с собственным PK `governance_vote_id`. Отдельный идентификатор логического голоса не вводится: логическая запись определяется сочетанием `governance_decision_id + round_no + project_participant_id`; `version_no` нумерует версии этой записи.
- Версии одной логической записи неизменяемы по содержанию и имеют последовательные непересекающиеся полуоткрытые интервалы `[valid_from, valid_to)`. У текущей версии `valid_to = NULL`; у каждой следующей версии `valid_from` равен `valid_to` предыдущей.
- Изменение или отзыв выполняются одной серверной транзакцией: предыдущая версия закрывается, следующая создаётся с тем же временем границы. Время задаёт сервер; содержимое прежней версии не переписывается.
- Для одной логической записи в пределах одного раунда допускается не более одной текущей версии. Интервалы не пересекаются и не имеют разрывов; `valid_to`, если задан, строго больше `valid_from`.
- `ACTIVE` требует непустого `vote_value`; `WITHDRAWN` требует `vote_value = NULL`. Голосовать и менять голос может только участник, допущенный снимком GovernanceElectorateEntry.
- `applied_weight` каждой версии должен совпадать с `applied_weight` соответствующей GovernanceElectorateEntry. Снимок электората — источник веса для всех версий голоса; текущие назначения VotingWeightAssignment при изменении голоса повторно не читаются.
- Для подсчёта каждого раунда берётся последняя версия, действовавшая непосредственно перед моментом завершения этого раунда; `WITHDRAWN` означает отсутствие действующего голоса. Исторические версии и применённый вес не пересчитываются.
- Изменение GovernancePolicy оформляется новой версией; история предыдущих версий и решений сохраняется.
- Назначение веса не предоставляет автоматически полномочий на приёмку вкладов, изменение Agreement, управление финансами или другие операции.
- Роль Reviewer и право голоса независимы. Голосующий консультант не становится Reviewer автоматически.
- GovernanceVote не заменяет Acceptance. Приёмка вклада остаётся отдельной процедурой, если политика проекта явно не устанавливает иное.
- GovernanceDecision фиксирует opened_at и обязательный для открытого голосования voting_deadline; временные значения хранятся в UTC.
- Голосование открыто в интервале [opened_at, voting_deadline); после дедлайна сервер запрещает новые голоса, изменения и отзывы, а решение автоматически закрывается.
- Досрочное закрытие и продление срока — отдельные полномочия; продление возможно только до истечения текущего срока и аудируется.
- Состав и веса электората фиксируются при открытии решения отдельными GovernanceElectorateEntry; изменение назначений впоследствии не меняет снимок.

## 4. Связи и кардинальности

| Родитель | Связь | Дочерний объект | Кардинальность |
|---|---|---|---|
| User | состоит в | WorkspaceMember | 1 : 0..N |
| Workspace | имеет участников | WorkspaceMember | 1 : 0..N |
| Workspace | содержит | Project | 1 : 0..N |
| User | участвует через | ProjectParticipant | 1 : 0..N |
| Project | имеет участников | ProjectParticipant | 1 : 0..N |
| ProjectParticipant | получает | ProjectRoleAssignment | 1 : 0..N |
| Project | содержит | WorkItem | 1 : 0..N |
| WorkItem | группирует | WorkLog | 0..1 : 0..N; work_item_id у WorkLog может быть NULL |
| ProjectParticipant | регистрирует | WorkLog | 1 : 0..N |
| WorkLog | имеет историю изменений | WorkLogRevision | 1 : 0..N |
| WorkLog | может иметь операцию исправления | WorkLogCorrection | 1 : 0..1 для исходной записи |
| WorkLogCorrection | может создавать замену | WorkLog | 0..1; только для REPLACE |
| WorkLogCorrection | состоит из | WorkLogCorrectionReviewItem | 1 : 6..N при связанном ContributionInput; 0 при NOT_APPLICABLE |
| WorkLogCorrectionReviewItem | ссылается на исходную downstream-запись | одна из типизированных сущностей | ровно одна для REVISED/NO_CHANGE_REQUIRED; ни одной для NOT_APPLICABLE/NO_EXISTING_RESULT |
| ContributionInput | может быть связан с | WorkLog | 0..1 : 0..N; contribution_input_id у WorkLog может быть NULL |
| Project | имеет | GovernancePolicy | 1 : 0..N |
| ProjectParticipant | получает | VotingWeightAssignment | 1 : 0..N |
| GovernancePolicy | регулирует | GovernanceDecision | 1 : 0..N |
| GovernanceDecision | фиксирует снимок | GovernanceElectorateEntry | 1 : 1..N |
| GovernanceDecision | хранит протокол случайного выбора | GovernanceRandomDraw | 1 : 0..N |
| ProjectParticipant | включается в снимок | GovernanceElectorateEntry | 1 : 0..N |
| GovernanceDecision | собирает версии голосов | GovernanceVote | 1 : 0..N |
| ProjectParticipant | подаёт версии голоса | GovernanceVote | 1 : 0..N |
| Project | имеет | Agreement | 1 : 0..N |
| Agreement | имеет стороны/версии | AgreementParty / AgreementVersion | 1 : 1..N |
| AgreementVersion | хранит тексты | raw_agreed_text / parameterized_agreed_text | 1 : 1 / 1 |
| AgreementVersion | задаёт | AgreementContributionRule | 1 : 0..N |
| ProjectParticipant | регистрирует | ContributionInput | 1 : 0..N |
| Project | имеет версии | ProjectProcessProfileVersion | 1 : 0..N; перед первым ContributionInput требуется 1..N |
| Project | фиксирует | ProjectDecision | 1 : 0..N |
| ProjectDecision | перечисляет участников | ProjectDecisionParticipant | 1 : 0..N |
| ProjectParticipant | участвует в фиксации решения | ProjectDecisionParticipant | 1 : 0..N |
| ProjectProcessProfileVersion | назначается процессу | ContributionInputProfileAssignment | 1 : 0..N |
| ContributionInput | имеет историю профиля | ContributionInputProfileAssignment | 1 : 1..N |
| ContributionInput | содержит величины | ContributionInputValue | 1 : 0..N |
| ContributionInput | имеет измерения | MeasurementRecord | 1 : 0..N |
| MeasurementRecord | может заменять предыдущий результат | MeasurementRecord | 0..1 : 0..1; через supersedes_measurement_record_id, в рамках одного ContributionInput |
| WorkLog | распределяется по | MeasurementRecord через WorkLogMeasurement | M : N |
| MeasurementRecord | подтверждается | Evidence через MeasurementEvidence | M : N |
| ContributionInput | подтверждается | Evidence через ContributionInputEvidence | M : N |
| ContributionInput | имеет результаты проверки | VerificationRecord | 1 : 0..N |
| ContributionInput | имеет решения о принятии | Acceptance | 1 : 0..N |
| ContributionInput | основание | Contribution через ContributionSource | M : N |
| Contribution | имеет оценки | ContributionValuation | 1 : 0..N |
| Contribution | отражается в | ContributionLedgerEntry | 0..1 : 0..N; contribution_id у записи может быть NULL |

ProjectParticipant может существовать без WorkspaceMember. В одном Project могут быть несколько Founder.

## 5. Упрощённая логическая последовательность

```text
User
 ├── WorkspaceMember ── Workspace ── Project
 └── ProjectParticipant ───────────── Project
                                  ├── ProjectRoleAssignment / Delegation
                                  ├── GovernancePolicy
                                  │    └── GovernanceDecision
                                  │    ├── GovernanceElectorateEntry
                                  │    ├── GovernanceVote
                                  │    └── GovernanceRandomDraw
                                  ├── VotingWeightAssignment
                                  ├── Agreement ── AgreementVersion ── AgreementContributionRule
                                  ├── ContributionInput
                                  │    ├── ContributionInputValue
                                  │    ├── ResourceProvision / IPProvision
                                  │    ├── Evidence
                                   │    ├── MeasurementRecord (EXTENDED/FULL, if required)
                                   │    ├── VerificationRecord (if required)
                                   │    └── Acceptance (if required)
                                  └── Contribution
                                       ├── ContributionSource
                                       ├── ContributionValuation (optional)
                                       └── ContributionLedgerEntry
```

Схема показывает логические группы, а не все внешние ключи.

## 6. Требования к идентификаторам и целостности

1. Каждая сущность имеет устойчивый первичный идентификатор.
2. Для каждой согласованной AgreementVersion в БД сохраняются оба текстовых представления: исходный текст и текст с подставленными согласованными параметрами. Они относятся к одной и той же версии и не перезаписываются.
3. Структурированные AgreementTerm должны соответствовать параметрам, подставленным в parameterized_agreed_text; расхождения должны выявляться до фиксации версии.
4. Даты valid_from и valid_to для AgreementVersion хранятся как явно согласованные значения. CLM не рассчитывает их по содержимому договора; допускается проверка корректности заполнения и порядка дат.
5. Во всех проектных сущностях контекст Project должен быть однозначно определим.
6. Для данных Workspace должна проверяться принадлежность Project соответствующему Workspace.
7. Нельзя связать AgreementParty с участником другого Project.
8. Нельзя применить AgreementVersion к MeasurementRecord другого Project.
9. Нельзя применить MethodVersion, не соответствующую выбранной методике.
10. Удаление участника не должно каскадно удалять его историю.
11. Закрытие Workspace или Project не должно уничтожать реестр и основания учёта.
12. Даты действия версий и назначений должны позволять определить применимые условия на момент события.
13. Критичные изменения должны фиксировать автора и время.
14. WorkLog может не иметь WorkItem; его Project определяется через ProjectParticipant. Если WorkItem указан, он должен принадлежать тому же Project.
15. WorkLogMeasurement может связывать только WorkLog и MeasurementRecord одного Project и одного ProjectParticipant. included_quantity выражается в WorkLog.unit. При частичном распределении сумма included_quantity по WorkLog не должна превышать WorkLog.quantity. NULL означает полное включение WorkLog в одну MeasurementRecord и запрещает другие связи WorkLogMeasurement для этой записи.
16. WorkLog хранит created_by_user_id, совпадающий с пользователем ProjectParticipant; делегированное создание не входит в MVP. WorkLog нельзя физически удалять. До начала downstream-обработки связанного ContributionInput автор может исправлять/отменять собственную запись с сохранением предыдущего состояния в WorkLogRevision. После первой VerificationRecord, MeasurementRecord, Acceptance, Contribution, ContributionValuation или ContributionLedgerEntry обычное редактирование запрещено; привязка к уже обрабатываемому ContributionInput также сразу блокирует запись. Исправление выполняется отдельной WorkLogCorrection с причиной, автором и временем, исходная запись сохраняется, замена создаётся новой записью. Связанные измерения и принятые результаты не переписываются автоматически.

## 7. Зафиксированные ответы и ограничения модели

| № | Вопрос | Текущая позиция |
|---|---|---|
| M-01 | Может ли Agreement охватывать нескольких участников? | Да, через AgreementParty. |
| M-02 | Может ли участник иметь несколько Agreement? | Да, для разных периодов или видов вкладов. |
| M-03 | Может ли исходный факт быть признан частично? | Да, через распределения ContributionSource; контроль сумм и единиц обязателен. |
| M-04 | Может ли один Contribution объединять разные типы вкладов или разных участников? | Нет; источники одного Contribution должны иметь совместимые Project, ProjectParticipant и ContributionType. |
| M-05 | Кто и по каким правилам принимает вклад? | Permission и AgreementContributionRule вместе; самоприёмка запрещена. |
| M-06 | Как хранить подтверждающие файлы? | Гибридная модель: в MVP защищённый внешний URI/ключ и метаданные; архитектура допускает собственное хранилище в будущем. Доступ к метаданным и содержимому проверяется отдельно. |
| M-07 | Нужен ли глобальный кабинет пользователя? | Модель допускает; доступ к каждому Project проверяется отдельно. |
| M-08 | Как обрабатывать повторное вступление? | Новые исторические периоды; одна активная запись на пару User + Workspace/Project. |

### 7.1. Согласованные уточнения DM-ER-13—23

| Код | Зафиксированное решение |
|---|---|
| DM-ER-13 | WorkLogMeasurement сохраняется как M:N между WorkLog и MeasurementRecord. included_quantity фиксирует количество работы, включённое в измерение; одна пара представлена одной строкой связи. |
| DM-ER-14 | MeasurementEvidence сохраняется как M:N между MeasurementRecord и Evidence. Связь не заменяет ContributionInputEvidence: это разные уровни подтверждения. |
| DM-ER-15 | VerificationRecord имеет полный набор атрибутов проверки и хранит неизменяемую историю; повторная проверка создаёт новую запись с supersedes_verification_id. |
| DM-ER-16 | Project может существовать без профиля. До первого ContributionInput должна быть опубликована версия профиля; каждый ContributionInput фиксирует свою версию через ContributionInputProfileAssignment. |
| DM-ER-17 | LedgerCorrection — единственный механизм сторно и замены. Поле reverses_entry_id в ContributionLedgerEntry не используется; исходные записи неизменяемы. |
| DM-ER-18 | Balance — производное представление Ledger с измерением balance_type наряду с Project, ProjectParticipant и unit/currency. Конкретный перечень balance_type пока не фиксируется. |
| DM-ER-19 | WorkLog получает необязательную прямую связь с ContributionInput для сквозной прослеживаемости во всех профилях. Один WorkLog относится максимум к одному ContributionInput; один ContributionInput может объединять несколько WorkLog. Если используется WorkLogMeasurement, прямая связь обязательна и должна указывать на тот же ContributionInput, что и MeasurementRecord. |
| DM-ER-20 | WorkLog исправляется по гибридной модели: до начала downstream-обработки автор может редактировать/отменять собственную запись с сохранением истории WorkLogRevision; после начала обработки исправление выполняется отдельной WorkLogCorrection через отмену или замену без переписывания связанных результатов. Физическое удаление запрещено; автор однозначно определяется по created_by_user_id. Замещающая WorkLog сохраняет исходный contribution_input_id; если исправление затрагивает ранее измеренную работу, пересчёт оформляется новой MeasurementRecord, связанной с предыдущей через supersedes_measurement_record_id, без изменения старого результата и его WorkLogMeasurement. |
| DM-ER-21 | WorkLogCorrection для связанного ContributionInput обязательно запускает downstream review. Проверки, измерения, приёмки, признанные вклады и оценки при необходимости пересоздаются как новые версии с supersedes-связями; Ledger исправляется через LedgerCorrection. Для каждой применимой стадии фиксируется изменение или обоснованное отсутствие изменения; review закрывается только после фиксации всех исходов. |
| DM-ER-22 | Исход каждой стадии downstream review нормализуется отдельной WorkLogCorrectionReviewItem на каждую текущую эффективную исходную запись; исторические superseded/withdrawn версии и уже сторнированные LedgerEntry не создают повторных items. Стадии без текущих эффективных записей получают NO_EXISTING_RESULT или NOT_APPLICABLE. Пересекающиеся открытые review запрещены и сериализуются. |
| DM-ER-23 | GovernancePolicy задаёт проектные категории и допуск; ядро не вводит автоматическое исключение по конфликту интересов. ContributionValuation получает lifecycle ACTIVE/SUPERSEDED/WITHDRAWN; ACTIVE не означает approval, универсальное утверждение оценки не входит в MVP, а lineage допускается только при совпадении basis и unit/currency. |

## 8. Что не следует включать в ядро

- Единую формулу стоимости часа.
- Обязательную денежную оценку каждого вклада.
- Универсальное правило распределения долей.
- Автоматическую конвертацию баланса в долю проекта.
- Автоматическое возникновение долга из любой записи Contribution.
- Единственную роль Founder на проект.
- Предположение, что все вклады являются трудозатратами.
- Предположение, что все результаты измерения обязательно принимаются.

## 9. Доступ, делегирование и аудит

WorkspaceMember и ProjectParticipant — независимые отношения; ProjectParticipant не требует членства в Workspace. Несколько участников могут иметь роль Founder. Роли назначаются в контексте Workspace или Project и разворачиваются в permission-коды. Делегирование фиксирует делегирующего, исполнителя, действие, объектные ограничения, срок и отзыв. При делегированной регистрации ContributionInput сохраняет участника, которому относится факт, и submitted_by_user_id — фактического автора. Делегирование не передаёт другие права автоматически; субделегирование и делегирование приёмки в MVP не поддерживаются. Самоприёмка запрещена. Значимые действия фиксируются в AuditEvent; техническая роль администратора не даёт автоматического доступа к деловым данным.

## 10. Границы GovernancePolicy и правила текущей редакции

1. Универсальный каталог категорий решений в ядре не фиксируется. Конкретные категории, состав допущенных участников и специальные условия определяются GovernancePolicy отдельного Project и фиксируются в неизменяемом снимке GovernanceElectorateEntry при открытии решения.
2. В ядре нет автоматического исключения участника из голосования по признаку роли, вклада, статуса Founder или предполагаемого конфликта интересов. Если для конкретной категории требуется ограничение, оно должно быть явно задано в GovernancePolicy; основание допуска/исключения сохраняется в eligibility_reason. До появления такого правила участник не исключается автоматически.
3. G16 закрыт: GovernanceDecision хранит исходный список вариантов и current_round_no; GovernanceVote имеет round_no, поэтому каждый раунд получает отдельные голоса участников. Голоса предыдущих раундов сохраняются как история, но не переносятся и не учитываются в новом раунде. Все ELIGIBLE участники могут проголосовать заново. Снимок электората и знаменатель кворума остаются неизменными; числитель участия и веса вариантов считаются только по последним действующим голосам текущего раунда.

Назначение веса, кворум и его расчёт, относительное большинство, разрешение равенства, ABSTAIN, отсутствие голоса, изменение/отзыв голоса и процедура утверждения новой GovernancePolicy определены в разделах Governance. Для текущей редакции логической модели Governance не содержит незакрытых вопросов; настройки конкретного Project остаются данными его политики.

## 11. Итог логической проверки

Сквозная проверка Domain Model, ER Model, Scenario Validation, Access Model, MVP Scope и Process Depth Spec завершена. Проверены и согласованы: границы MVP и будущего экономического контура; Governance как расширение вне MVP; жизненный цикл ContributionValuation без универсального approval workflow; разделение Ledger и Balance; WorkLogCorrection и stage-by-stage downstream review, включая историю, текущие эффективные записи и блокировку полного dependency closure.

Остаются намеренно открытыми и не блокируют текущую логическую модель:
1. Закрытый перечень balance_type — не фиксируется до появления конкретных типов учитываемых остатков.
2. SettlementPolicy, Settlement, Conversion, ProjectValuation, платежи, банковские операции, выплаты, погашения и реинвестирование — будущий экономический контур, не входящий в MVP.
3. Специальное утверждение ContributionValuation — не универсальное правило; если потребуется, должно быть прямо определено применимой AgreementContributionRule.
4. LegalEntity и стороны-организации — отложенное расширение.

В ER Model удалена привязка логического JSON к SQLite JSON1: физический тип и механизм валидации определяются только при физическом проектировании. Известных противоречий, блокирующих логическое закрытие текущего MVP, по итогам проверки не осталось. Это не является разрешением на DDL: переход к физической модели требует отдельного решения.
