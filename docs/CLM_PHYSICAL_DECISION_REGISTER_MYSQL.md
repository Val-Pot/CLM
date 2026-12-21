# CLM — Реестр решений физической модели MySQL

**Статус:** рабочий реестр, редакция 0.4  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB  
**Назначение:** собрать решения, без которых нельзя утвердить Physical ER и перейти к DDL. Статусы `USER APPROVED` отражают явное согласование пользователем; параметры, отмеченные `PENDING`, требуют детализации до DDL.

## 1. Решения, влияющие на предметную модель

| ID | Вопрос | Варианты / последствия | Рабочая рекомендация | Статус |
|---|---|---|---|---|
| PD-01 | Как задаётся balance_type для LedgerEntry? | Отдельное поле `balance_type` в LedgerEntry с FK на справочник типов баланса | Хранить явный `balance_type_id` с FK на справочник BalanceType; не выводить тип через `entry_type` | USER APPROVED |
| PD-02 | Допускаются ли одновременно quantity/unit и amount/currency в LedgerEntry? | Взаимоисключающие формы или оба набора в одной записи | Ровно одна форма на запись: quantity + unit либо amount + currency; одновременное заполнение обеих форм запрещено | USER APPROVED; PHYSICAL CHECK REQUIRED |
| PD-03 | Как трактовать applied_weight у NOT_ELIGIBLE без активного VotingWeightAssignment? | Хранить `0`, сохраняя участника в electorate snapshot | Нулевой вес означает «вес не применён»; NOT_ELIGIBLE исключается из числителя и знаменателя | USER APPROVED |
| PD-04 | Как физически хранить AgreementTerm.value? | Универсальный TEXT/JSON; типизированные колонки; subtype tables по term_type | MVP mapping утверждён: HOURLY_RATE → rate_amount + currency_code; RISK_COEFFICIENT → risk_coefficient. CHECK запрещает смешанное/частичное заполнение; JSON — только дополнительные параметры | USER APPROVED; COLUMN MAPPING APPROVED; PRECISION/RANGE PENDING |
| PD-05 | Какие временные типы у полей MethodVersion? | DATE для календарной даты; DATETIME(6) для абсолютного момента | MethodVersion.valid_from/valid_to — DATE, календарный полуоткрытый интервал [valid_from, valid_to); версия неизменяема после использования. AgreementVersion dates — DATE | USER APPROVED; CALENDAR DATE MAPPING APPROVED |

| PD-06 | Как фиксировать approval provenance GovernancePolicy? | Явная ссылка на GovernanceDecision, которым одобрена новая версия | Добавить `approved_by_decision_id` (nullable до одобрения) с FK; перед физической реализацией синхронизировать атрибут и правило с логической ER | USER APPROVED; LOGICAL ER + PHYSICAL SPEC SYNCED |
| PD-07 | Включать ли ResourceProvision и IPProvision в MVP и какие у них атрибуты? | Исключить обе сущности из MVP; сохранить как отложенные (`DEFERRED`) до появления подтверждённых требований | Не создавать физические таблицы и поля для этих сущностей в MVP | USER APPROVED; DEFERRED |

| PD-08 | Как трактовать valid_from/valid_to у GovernancePolicy? | `DATETIME(6)` UTC; полуоткрытые интервалы `[valid_from, valid_to)` | Будущая версия допускается без пересечений; одновременно действует не более одной Policy на Project; новая версия одобряется по действующей ранее Policy; решения сохраняют ссылку на конкретную версию | USER APPROVED; SCHEDULING RULES APPROVED |

| PD-09 | Как применять профиль и valuation_required к Contribution с несколькими источниками? | ContributionValuation разрешена только если все source inputs имеют FULL; обязательность определяется согласованными правилами всех источников; конфликт блокирует операцию | Проверять ProfileAssignment каждого source ContributionInput, не текущий Project profile | USER APPROVED |

| PD-10 | Что хранит GovernanceVote.vote_value? | Голос должен различать выбранный вариант, воздержание и отзыв | `vote_value` хранит стабильный option_id/key из GovernanceDecision.options либо `ABSTAIN`; `vote_status` отдельно хранит `ACTIVE/WITHDRAWN`. В подсчёте учитываются только ACTIVE-версии; option key участвует в сумме варианта, ABSTAIN — в участии/кворуме, но не в сумме вариантов | USER APPROVED; OPTION VALIDATION REQUIRED |
| PD-11 | Как гарантировать межпроектную целостность простых association tables? | Только command checks; supporting project_id + composite FKs; гибрид | Для простых связей добавить физический supporting project_id и составные FK; сложные цепочки оставить транзакционным domain commands под Project anchor. Supporting columns не меняют логическую ER и заполняются из родительского объекта в одной транзакции | USER APPROVED; PHYSICAL SPECS SYNCED; DDL TEST PENDING |

## 2. Технические решения перед DDL

| ID | Вопрос | Рабочая рекомендация | Что требуется |
|---|---|---|---|
| PT-01 | UUID и BINARY(16) byte order | UUIDv7 в каноническом RFC byte order; без time-part swapping | Зафиксировать единый codec в приложении и миграциях | USER APPROVED; CODEC SPECIFICATION PENDING |
| PT-02 | Точность DECIMAL | Отдельные p/s по смысловым группам | Money, quantities, measured_value, included_quantity/allocated_value, valuation, voting weight, risk_coefficient; без промежуточного округления | USER APPROVED; NUMERIC BOUNDARIES PENDING | |
| PT-03 | WorkLogCorrection lock registry | Гибрид: общий краткоживущий Project anchor и typed FK для блокируемых ресурсов dependency closure | Whitelist и глобальный lock order утверждены; проверить полноту dependency closure и typed FK/generated key feasibility до DDL | USER APPROVED; WHITELIST/ORDER APPROVED; CLOSURE VALIDATION PENDING |
| PT-04 | JSON schema/version | Versioned JSON objects с backward-compatible readers | Каждый JSON object содержит `schema_version`; фиксируются root type, required keys, types/enums; старые версии читаются, исторические документы не переписываются автоматически | USER APPROVED; FIELD SCHEMAS PENDING |
| PT-05 | Каталоги кодов | Не использовать MySQL ENUM; VARCHAR + CHECK либо справочники | VARCHAR+CHECK для малых закрытых технических кодов; lookup tables для расширяемых бизнес-каталогов; использованные коды не переименовывать/не удалять, только RETIRED | USER APPROVED; FULL CODE LIST PENDING |
| PT-06 | Balance implementation | SQL VIEW в MVP; без cache/snapshot до подтверждённой потребности по результатам измерений | Balance остаётся производным от Ledger | USER APPROVED |
| PT-07 | Evidence checksum и upload limits | SHA-256; серверный MIME allowlist, лимит размера и единая нормализация URI/key | Начальный лимит 25 MiB; allowlist PDF/JPEG/PNG/WebP; серверная проверка содержимого; архивы/исполняемые файлы запрещены; SHA-256 и URI/key normalization обязательны | USER APPROVED; OPERATIONAL DEFAULT APPROVED |
| PT-08 | Governance random draw | CSPRNG; фиксированные `algorithm_id/version`, канонический порядок candidates и сохраняемый проверяемый протокол | Сохранять context-bound seed commitment, algorithm_id/version и canonical candidates; seed раскрывать после завершения, если безопасно; результат независимо воспроизводим | USER APPROVED; PROTOCOL APPROVED; IMPLEMENTATION DETAIL PENDING |
| PT-09 | Audit retention и append-only | Для приложения — append-only; ограниченные lifecycle updates только по явно разрешённым переходам; retention — отдельная административная процедура/роль | Архивировать закрытые проекты без удаления исторических фактов; UUID, связи, Evidence metadata и AuditEvent сохраняются; срок хранения определить отдельно | USER APPROVED; ARCHIVE POLICY APPROVED; RETENTION PERIOD PENDING |
| PT-10 | Deployment и migrations | MySQL 8.4 LTS, InnoDB, forward-only SQL migrations, backup/PITR; CI и production на согласованной версии | Versioned forward-only migration runner, history/checksum/time/result, отдельный deployment step, backup перед migration, CI clean-install/upgrade и restore tests; hosting/topology и backup schedule остаются до production | USER APPROVED; MIGRATION STRATEGY APPROVED; INFRASTRUCTURE DETAILS PENDING |

## 3. Решения, которые уже закрыты логической моделью

- PD-11 межпроектная целостность: простые association tables используют supporting project_id + composite FK; сложные цепочки остаются транзакционными командами. Физические supporting columns не добавляются в логическую ER как бизнес-атрибуты. Реализация и DDL-тесты ожидают этапа после утверждения Physical ER.

- P-01 ContributionSource allocation: количественное/денежное основание обязательно ссылается на конкретный ContributionInputValue через nullable FK contribution_input_value_id; качественное основание оставляет value FK, allocated_value и unit равными NULL; сумма allocated_value по ContributionSource, чьи родительские Contribution имеют status=ACTIVE, не превышает исходное value; проверка транзакционная с блокировкой ContributionInputValue. Исторические SUPERSEDED/WITHDRAWN версии не входят в текущую сумму.
- Profile compatibility для каждого ContributionInput проверяется по его ProfileAssignment, а не по текущему Project profile. PD-09 закрыт: ContributionValuation разрешена только если все source ContributionInput имеют профиль FULL; valuation_required определяется согласованными AgreementContributionRule всех источников; конфликт правил блокирует операцию. Проверяется исторический ProfileAssignment каждого source input, не текущий Project profile.
- AgreementVersion.valid_from / valid_to — календарные DATE, явно согласованные сторонами.
- IPProvision rights dates были DATE в отложенной логической сущности; IPProvision не входит в MVP.
- GovernanceRandomDraw: не более одной жеребьёвки на один завершённый round_no; round либо снимает вариант, либо выбирает победителя.
- GovernanceVote разделяет `vote_status` (ACTIVE/WITHDRAWN) и `vote_value` (stable option_id/key либо ABSTAIN); допустимость option key проверяется по сохранённому набору options с учётом завершённых Draw.
- IPProvision.rights_start_date / rights_end_date — DATE.
- WorkLogMeasurement: M:N; UNIQUE(work_log_id, measurement_record_id); NULL included_quantity означает полное включение WorkLog только в одну MeasurementRecord; сумма частичных included_quantity по WorkLog не превышает WorkLog.quantity.
- WorkLogRevision.previous_values содержит только значения изменяемых полей, достаточные для восстановления состояния до изменения.
- Balance — производное представление, не самостоятельный журнал.
- Review lifecycle хранится в WorkLogCorrection; отдельной бизнес-таблицы WorkLogCorrectionReview нет.
- WorkLogCorrectionReviewItem использует шесть typed source/replacement FK групп и stage-level items.
- GovernanceRandomDraw: не более одной жеребьёвки на один завершённый round_no; round либо снимает вариант, либо выбирает победителя.
- Один GovernanceDecision допускает не более одной GovernanceRandomDraw на round_no: раунд либо снимает вариант, либо выбирает победителя.
- Все review и связанные downstream write commands используют общий краткоживущий Project serialization anchor; постоянные review locks действуют только на dependency closure.
- MySQL DDL и миграции не создаются до утверждения Physical ER. Наличие ранних SQLite-прототипов в db/migrations не означает утверждение MySQL Physical ER.

## 4. Порядок закрытия

1. Предметные решения PD-01…PD-10 согласованы; PD-04 требует завершить физическое отображение после инвентаризации term_type, PD-05 — сверить семантику полей MethodVersion, PD-08 — детализировать расписание действия Policy.
2. Завершить детализацию PT-01…PT-10: UUID codec, точность DECIMAL, lock whitelist/order, JSON schemas, каталоги кодов, upload limits, random draw protocol, retention и deployment.
3. Синхронизировать все поколоночные спецификации, логическую ER, каталог и матрицу целостности.
4. Провести повторную сверку всех 53 предметных MVP-таблиц, supporting reference tables, candidate keys, FK, CHECK, generated keys, индексов, history, ACL и транзакций.
5. Представить Physical ER на утверждение.
6. Только после явного утверждения создавать MySQL DDL, forward-only migrations и интеграционные тесты.


## 2.1. Дополнение: пользователь согласовал предложенные решения

Это дополнение фиксирует согласие пользователя со всеми предложенными вариантами. Оно уточняет соответствующие статусы выше и не означает утверждение всей Physical ER.

- **PD-04 AgreementTerm:** MVP mapping: `HOURLY_RATE` → `rate_amount` + `currency_code`; `RISK_COEFFICIENT` → `risk_coefficient`. Наборы взаимоисключающие через CHECK. JSON — только дополнительные параметры. p/s и диапазоны остаются до DDL.
- **PD-05 MethodVersion:** `valid_from` / `valid_to` — DATE для календарного периода, полуоткрытый интервал `[valid_from, valid_to)`; после использования версия неизменяема.
- **PD-08 GovernancePolicy:** будущая версия допускается без пересечения интервалов; одна действующая Policy на Project; новая версия одобряется по действующей ранее Policy; GovernanceDecision сохраняет ссылку на конкретную Policy version.
- **LedgerCorrection:** MVP — полное сторно source в той же форме (quantity+unit либо amount+currency) и с теми же Project, Participant, balance_type, unit/currency. Replacement необязателен. Следующая correction может исправлять только текущую replacement leg. Матрица entry_type и знаков остаётся до DDL.
- **PT-02 DECIMAL:** отдельные p/s по группам money, quantities, measured_value, included_quantity/allocated_value, valuation, voting weight, risk_coefficient. Промежуточное округление запрещено; округление только на явной границе результата. Точные p/s/ranges — до DDL.
- **PT-03 Lock Registry:** typed whitelist: CONTRIBUTION_INPUT, WORK_LOG, MEASUREMENT_RECORD, VERIFICATION_RECORD, ACCEPTANCE, CONTRIBUTION, CONTRIBUTION_VALUATION, LEDGER_ENTRY. Evidence не отдельный lock resource. Порядок: Project anchor → ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry; внутри типа — PK BINARY(16) по возрастанию. Полнота closure подлежит проверке.
- **PT-04 JSON:** каждый JSON root — object с обязательным `schema_version`; фиксируются required keys/types/enums и backward compatibility. Readers поддерживают старые версии, новые записи используют текущую; исторический JSON автоматически не переписывается.
- **PT-05 Codes:** VARCHAR+CHECK для малых закрытых технических кодов; lookup tables для расширяемых бизнес-каталогов. Использованные коды не переименовываются/не удаляются, только RETIRED.
- **PT-07 Evidence:** начальный лимит 25 MiB на файл; allowlist PDF/JPEG/PNG/WebP; server-side content sniffing; архивы и исполняемые файлы запрещены; SHA-256 и URI/key normalization обязательны.
- **PT-08 Random draw:** CSPRNG, algorithm_id/version, canonical candidate order, context-bound seed commitment, сохранённый результат; seed раскрывается после завершения, если безопасно.
- **PT-09 Retention:** закрытые проекты архивируются без удаления исторических фактов, UUID, связей, Evidence metadata и AuditEvent; восстановление с проверкой целостности. Срок хранения отдельно.
- **PT-10 Migrations:** versioned forward-only migration runner; history version/checksum/time/result; запуск отдельным deployment step, не при старте приложения; backup перед migration; CI clean-install/upgrade и restore tests до production.

Статусы PENDING в таблицах выше означают только оставшуюся техническую детализацию (precision, ranges, code inventory, schema field definitions, closure validation, legal retention period, infrastructure details), а не отсутствие согласия с выбранным вариантом.


## 2.1. Дополнение: пользователь согласовал предложенные решения

Это дополнение фиксирует согласие пользователя со всеми предложенными вариантами. Оно уточняет соответствующие статусы выше и не означает утверждение всей Physical ER.

- **PD-04 AgreementTerm:** MVP mapping: `HOURLY_RATE` → `rate_amount` + `currency_code`; `RISK_COEFFICIENT` → `risk_coefficient`. Наборы взаимоисключающие через CHECK. JSON — только дополнительные параметры. p/s и диапазоны остаются до DDL.
- **PD-05 MethodVersion:** `valid_from` / `valid_to` — DATE для календарного периода, полуоткрытый интервал `[valid_from, valid_to)`; после использования версия неизменяема.
- **PD-08 GovernancePolicy:** будущая версия допускается без пересечения интервалов; одна действующая Policy на Project; новая версия одобряется по действующей ранее Policy; GovernanceDecision сохраняет ссылку на конкретную Policy version.
- **LedgerCorrection:** MVP — полное сторно source в той же форме (quantity+unit либо amount+currency) и с теми же Project, Participant, balance_type, unit/currency. Replacement необязателен. Следующая correction может исправлять только текущую replacement leg. Матрица entry_type и знаков остаётся до DDL.
- **PT-02 DECIMAL:** отдельные p/s по группам money, quantities, measured_value, included_quantity/allocated_value, valuation, voting weight, risk_coefficient. Промежуточное округление запрещено; округление только на явной границе результата. Точные p/s/ranges — до DDL.
- **PT-03 Lock Registry:** typed whitelist: CONTRIBUTION_INPUT, WORK_LOG, MEASUREMENT_RECORD, VERIFICATION_RECORD, ACCEPTANCE, CONTRIBUTION, CONTRIBUTION_VALUATION, LEDGER_ENTRY. Evidence не отдельный lock resource. Порядок: Project anchor → ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry; внутри типа — PK BINARY(16) по возрастанию. Полнота closure подлежит проверке.
- **PT-04 JSON:** каждый JSON root — object с обязательным `schema_version`; фиксируются required keys/types/enums и backward compatibility. Readers поддерживают старые версии, новые записи используют текущую; исторический JSON автоматически не переписывается.
- **PT-05 Codes:** VARCHAR+CHECK для малых закрытых технических кодов; lookup tables для расширяемых бизнес-каталогов. Использованные коды не переименовываются/не удаляются, только RETIRED.
- **PT-07 Evidence:** начальный лимит 25 MiB на файл; allowlist PDF/JPEG/PNG/WebP; server-side content sniffing; архивы и исполняемые файлы запрещены; SHA-256 и URI/key normalization обязательны.
- **PT-08 Random draw:** CSPRNG, algorithm_id/version, canonical candidate order, context-bound seed commitment, сохранённый результат; seed раскрывается после завершения, если безопасно.
- **PT-09 Retention:** закрытые проекты архивируются без удаления исторических фактов, UUID, связей, Evidence metadata и AuditEvent; восстановление с проверкой целостности. Срок хранения отдельно.
- **PT-10 Migrations:** versioned forward-only migration runner; history version/checksum/time/result; запуск отдельным deployment step, не при старте приложения; backup перед migration; CI clean-install/upgrade и restore tests до production.

Статусы PENDING в таблицах выше означают только оставшуюся техническую детализацию (precision, ranges, code inventory, schema field definitions, closure validation, legal retention period, infrastructure details), а не отсутствие согласия с выбранным вариантом.


### PT-11 — WorkLogCorrection Reviewer assignment history

| ID | Область | Кандидатное решение | Статус |
|---|---|---|---|
| PT-11 | `work_log_correction_reviewer_assignments` | Отдельная history table; project_id scope key + composite FK цепочка WorkLog → Correction → Assignment и Participant reviewer/assigner/revoker; generated active_correction_id + UNIQUE; active roles, Actor identity и CO-02 — command boundary; Project → Correction(s) → Participant/Role lock order; revoke/reassignment атомарны | LOGICAL ENTITY APPROVED; COLUMN/INDEX/FK DESIGN CANDIDATE; DDL PENDING |

- Assignment history не создаёт отдельную сущность WorkLogCorrectionReview: lifecycle и ReviewItem остаются в существующих таблицах.
- Потеря роли REVIEWER или active ProjectParticipant должна атомарно закрыть активное назначение, иначе уникальный active key будет блокировать последующее назначение.
- MySQL 8.4 generated-column UNIQUE feasibility и транзакционные гонки требуется подтвердить интеграционными тестами до DDL.


### PT-11 — результат проверки composite scope

- Обнаружен исходный пробел: FK на Correction и ProjectParticipant по отдельности не гарантировали same-Project relationship.
- Кандидатное исправление: добавить NOT NULL project_id в work_logs, work_log_corrections и work_log_correction_reviewer_assignments; в каждой таблице объявить необходимые UNIQUE(project_id, id) candidate keys и составные FK.
- WorkLog project_id связан с ProjectParticipant; Correction project_id связан с source и replacement WorkLog; assignment project_id связан с Correction и reviewer/assigner/revoker ProjectParticipant.
- Это контролируемая денормализация scope key, согласованность которой обеспечивается FK-цепочкой. Это предпочтительнее оставить same-Project только на уровне приложения.
- Остались DDL gates: точная MySQL 8.4 patch, generated STORED column + UNIQUE, CHECK и nullable composite FK; cross-project negative tests; concurrency/deadlock tests; combined lock order PT-03 + Reviewer lifecycle.
- PT-11 остаётся COLUMN/INDEX/FK DESIGN CANDIDATE. Никакого DDL или migration не создавать до прохождения gates и утверждения Physical ER.


### PT-03 + PT-11 — единый глобальный lock order

Вопрос о совмещении двух протоколов закрыт на уровне спецификации. Полный порядок: Project anchor → PT-03 typed resources → WorkLogCorrection → ReviewerAssignment → ReviewItem → ReviewLockRegistry → ProjectParticipant → ProjectRoleAssignment. Точный список и правила пропуска неиспользуемых классов закреплены в §7.6 `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md` и в `acl-manifest.v1.json`.

Статус: SPECIFICATION ORDER APPROVED FOR IMPLEMENTATION; RUNTIME DEADLOCK/RETRY TESTS PENDING. Любые межпроектные команды должны блокировать Project anchors в ascending BINARY(16) order до дочерних строк.

### PD-12 — Распределение ценности общего результата между несколькими участниками

| ID | Вопрос | Зафиксированное состояние | Статус |
|---|---|---|---|
| PD-12 | Как распределять одну общую ценность результата между персональными вкладами без двойного учёта? | Ручное согласованное распределение подтверждено как MVP-подход. Пользователь выбрал один scalar allocation pool на WorkItem: одна общая величина и одна единица измерения/валюта на версию Allocation; разные независимо распределяемые компоненты оформляются отдельными WorkItem. Персональные ContributionInput/Contribution остаются раздельными. | PRODUCT RULE USER_CONFIRMED; MVP COMPONENT SCOPE CLOSED; PHYSICAL MAPPING CANDIDATE; REMAINING SEMANTICS OPEN |

**Зафиксированные правила MVP:**

1. Один WorkItem имеет не более одного эффективного scalar allocation pool в каждый момент времени. Версии Allocation для исправления/пересогласования допускаются; только одна эффективная CONFIRMED версия может покрывать результат.
2. Одна версия Allocation содержит одну `total_value` и одну `unit_or_currency`. Все AllocationLine используют ту же единицу/валюту; смешение разных единиц, валют или value roles внутри одного пула запрещено.
3. Несколько ContributionInput/ProjectParticipant могут иметь отдельные AllocationLine в одном пуле. Allocation не объединяет персональные Contribution.
4. Разные независимо распределяемые компоненты результата оформляются отдельными WorkItem с отдельными allocation series. Родительская группировка таких WorkItem не вводится решением PD-12 MVP.
5. Автоматическое определение долей по WorkLog, ИИ или косвенным сигналам не выполняется. Сумма AllocationLine не превышает общую величину; полное равенство требуется только если этого требует Agreement.

**Остаётся открытым:**
- каталог/формат кодов единиц и валют, семантическая категория scalar value и физическая точность чисел (место хранения правила закрыто: AgreementContributionRule);
- изменение/частичное отклонение результата;
- изменение/частичное отклонение результата и версия перераспределения;
- семантика scalar value (quantity, contractual value или monetary accrual), unit/currency registry и DECIMAL precision/scale;
- команды, права и подтверждения сторон;
- ContributionSource partial recognition, cumulative caps и транзакционная сериализация;
- PT-03 dependency closure/lock order, MySQL DDL и concurrency tests.

Подробности: `CLM_PD12_MANUAL_ALLOCATION_SPEC.md` и разделы 9–10 `CLM_PHYSICAL_MAPPING_GAP_REVIEW_MYSQL.md`. Выбор scalar pool закрывает только вопрос о количестве компонентов внутри WorkItem; он не означает, что PD-12 полностью реализован или физически утверждён.


### PD-13 — Project lifecycle persistence and authorization

| ID | Вопрос | Зафиксированное состояние | Статус |
|---|---|---|---|
| PD-13 | Как сохранять историю Project lifecycle и авторизовать переходы? | ER Model предлагает PROJECT_STATUS_TRANSITION с атомарным обновлением Project.status и проверкой from_status. ARCHIVED остаётся под project.archive, restore — под project.restore. COMPLETED/CANCELLED требуют Founder authority либо GovernancePolicy. | LOGICAL MODEL PROPOSED; ACL / GUARD CONDITIONS OPEN |

Требуется определить permission mapping и согласование для DRAFT/FORMING/ACTIVE/PAUSED, точные guard conditions, обязательные завершающие процедуры, переходы из PAUSED, а также restore semantics. Не вводить project.close или отдельный CLOSED business status.



## 4. Дополнение 19.12.2026 — физические mapping gaps

Подробный review: `docs/CLM_PHYSICAL_MAPPING_GAP_REVIEW_MYSQL.md`.

- **PT-03:** утверждённый typed whitelist не расширять молча. Найдены потенциальные новые зависимости WorkLogCorrection closure через SELF_ATTESTATION и SHARED_RESULT_ALLOCATION_LINE. До реализации нужно определить correction semantics; затем либо добавить ресурсы/edges и согласованно пересмотреть lock order, либо зафиксировать независимость/immutability этих записей. Статус остаётся CLOSURE VALIDATION PENDING.
- **PD-12:** ручное согласованное распределение подтверждено как бизнес-правило, но текущий candidate Allocation моделирует один scalar pool на WorkItem/allocation version. Multiple components and allocation-rule location are resolved for MVP. Remaining open items: partial recognition, scalar value semantic family (quantity vs contractual value vs monetary accrual), commands/permissions, numeric precision, and transaction/lock design. Не считать candidate schema полным покрытием PD-12.
- **PD-13:** физический mapping PROJECT_STATUS_TRANSITION предложен, но transition graph, ACL/guards, PAUSED allowlist, completion/cancellation guards и restore semantics открыты.
- **PT-02:** numeric semantic groups approved, exact p/s/ranges pending. Для Allocation не выбирать precision/scale без определения семантической группы и единицы/валюты.
- **GovernanceDecisionRound:** candidate column spec существует (§11.1 governance physical spec); integrity matrix review добавлен. MySQL 8.4 generated-key uniqueness DDL smoke остаётся pending.
- Четыре новые логические сущности имеют candidate mapping, но их MVP inclusion и полное физическое утверждение не зафиксированы.

Никакого DDL или тестов это дополнение не создаёт и не подтверждает.


## 5. Дополнение 19.12.2026 — SQLite / Physical ER reconciliation

Подробный аудит: `docs/CLM_SQLITE_PHYSICAL_ER_RECONCILIATION_AUDIT.md`.

- Текущая SQLite-схема содержит 55 таблиц: 53 предметные таблицы каталога, supporting `balance_types` и technical `review_lock_registry`.
- CI run `50486068943` подтвердил SQLite DDL, integrity/FK checks, parity 454 полей, semantic/review/governance checks и 26 ACL unit tests. Это не MySQL DDL/concurrency evidence.
- Четыре новые логические сущности отсутствуют в SQLite и остаются candidate/open; не добавлять их до закрытия соответствующих решений.
- Обнаружено и исправлено расхождение счётчика в Integrity Matrix: 52 → 53, GovernanceDecisionRound добавлен в Governance inventory.
- Остаётся несогласованность описания Balance: Integrity Matrix говорит о SQL VIEW, физическая спецификация не требует отдельной таблицы/cache, текущая SQLite schema не содержит view. Решение отложено, view не создавался.
null

## 6. PD-12 — storage of allocation rule

Пользователь выбрал расширение существующего `AGREEMENT_CONTRIBUTION_RULE`; отдельная AllocationRule сущность для MVP не вводится. Кандидатные нормализованные поля: `shared_result_allocation_required`, `allocation_unit_or_currency`, `full_allocation_required`. Правило привязано к AgreementVersion + ContributionType и неизменяемо после публикации/использования; изменение оформляется новой AgreementVersion. Открыты каталог кодов unit/currency, semantic family и DECIMAL p/s, остаток/carry-forward, команды/подтверждения и физические/транзакционные проверки.


## 7. PD-12 — scalar value semantic review

The existing domain documents distinguish four concepts that must not be collapsed:
- ContributionInputValue: source fact value, interpreted by unit, value_role and optional currency;
- ContributionSource.allocated_value: recognized portion of a selected source value, capped against that source;
- ContributionValuation.amount: separate valuation of a recognized Contribution;
- ContributionLedgerEntry.amount/quantity: accounting legs subject to balance_type and unit/currency rules.

Therefore SHARED_RESULT_ALLOCATION.total_value is not automatically a valuation or a Ledger amount. It is a manually agreed scalar basis for distributing one shared result. The existing unit_or_currency alone does not identify whether the basis is a quantity, contractual value or monetary amount. Existing PT-02 DECIMAL grouping also does not approve p/s for Allocation.

Recommended next design step (proposal only): add one explicit semantic discriminator to the AgreementContributionRule/Allocation contract, or reuse a canonical ContributionInputValue.value_role code if its existing catalogue can express the required distinctions without ambiguity. Do not add both. Then decide whether each AllocationLine must reference a concrete ContributionInputValue or may carry an independent allocation basis. Until this is resolved, no numeric precision or MySQL DDL should be selected for PD-12.


## 7. PD-12 AllocationLine source binding — USER DECISION

Every AllocationLine must reference one exact ContributionInputValue belonging to its ContributionInput. Reuse existing ContributionInputValue.value_role through normalized AgreementContributionRule.allocation_value_role; no parallel enum. The rule fixes one value_role and one unit/currency. Qualitative-only inputs or independent contractual allocation bases without a matching numeric InputValue are outside MVP.

This decision closes the source-reference choice. DECIMAL precision/scale, remainder representation, PT-03 lock integration and DDL remain open.


## PD-12 source and lock design decision

Every AllocationLine is bound to one exact numeric ContributionInputValue. AgreementContributionRule stores allocation_value_role by reusing the existing InputValue.value_role domain. AllocationLine uses a mandatory composite FK over (contribution_input_id, contribution_input_value_id). This prevents a line from pointing to a numeric value belonging to another input.

PT-03 whitelist is unchanged. Project anchor serializes every allocation and recognition command; the existing ContributionInputValue typed lock is acquired next in the approved order. Confirmed Allocation/lines are immutable. Three aggregate caps are checked separately under the same serialization protocol. WorkLogCorrection impact on referenced allocation source values remains open.


## PD-12 / WorkLogCorrection dependency decision

A WorkLogCorrection never directly rewrites ContributionInputValue or PD-12 Allocation data. WorkLog correction and numeric InputValue amendment are separate operations. InputValues used by confirmed AllocationLines are immutable; replacement values are new rows, preserving history.

Before correction review closes, the command discovers AllocationLines referencing InputValues belonging to affected ContributionInputs. The Reviewer records NO_ALLOCATION_IMPACT if the referenced InputValue remains valid. If correction invalidates the InputValue basis, every affected effective CONFIRMED Allocation must first be superseded or withdrawn; replacement allocation versions must use valid InputValues and pass all three PD-12 aggregate caps. No automatic reallocation is allowed. This impact decision is correction-level audit metadata, not a seventh review stage or a new PT-03 typed lock resource. The Project serialization anchor protects discovery and all related commands.


## PD-12 allocation impact — decision record

The allocation-impact decision is recorded in the existing append-only AUDIT_EVENT, one event per affected AllocationLine. Use `object_type='SHARED_RESULT_ALLOCATION_LINE'`, `object_id=<line_id>`, `project_id`, `actor_user_id=<assigned Reviewer>`, `context_reference='WLC:<work_log_correction_id>'`, `result='SUCCESS'`, and action_code `work_log_correction.allocation_source.no_impact` or `work_log_correction.allocation_source.impact_detected`. This is not a seventh ReviewItem stage and requires no new table. Correction close requires one decision for every discovered line; impact_detected blocks close until the affected effective CONFIRMED Allocation is superseded or withdrawn. AuditEvent is append-only. Existing correction reason and ReviewItem rationale are unchanged.


## PD-12 / PT-03 — WorkLogCorrection transaction closure decision

The affected AllocationLine set is snapshotted at WorkLogCorrection review-open by one system-authored append-only AuditEvent per discovered effective CONFIRMED AllocationLine (`work_log_correction.allocation_source.discovered`). Reviewer decisions are separate immutable events (`...no_impact` / `...impact_detected`). Review close validates exactly one decision for every discovery event; it does not recompute membership from the current Allocation version.

Normal Allocation create/edit/confirm/revise operations against ContributionInputs in an active correction review are blocked by the existing ContributionInput review lock. A narrowly scoped remediation exception is permitted only through a command carrying the same correction_id and a prior impact_detected decision for a discovered line. It may supersede/withdraw the affected effective Allocation and create a replacement version, using Project anchor and existing PT-03 InputValue locks; replacement lines do not enter the original discovery snapshot. Close requires all impact-detected source Allocations to be no longer effective CONFIRMED. No Allocation/AllocationLine persistent typed lock is added.

AuditEvent remains append-only. Same-decision retries are idempotent; an opposite decision is rejected under Project-anchor serialization. Close status, close AuditEvent and review-lock release are atomic. MySQL 8.4 two-session tests are required for allocation-before-review, review-before-allocation, same/opposite decision races, remediation/close race, missing decision and rollback.


## 8. PD-12 SQLite-stage structural proposals — awaiting user confirmation

The following are proposals only and do not change the USER APPROVED status of prior decisions:

1. Allocation series identity: `(project_id, work_item_id)`; at most one CONFIRMED Allocation per WorkItem.
2. Stored `allocation_ratio` is unnecessary and should be removed from MVP; derive a display ratio from exact `allocated_value / total_value`.
3. Remainder should be derived exactly as `total_value - SUM(allocated_value)`, visible but not persisted or carried forward.
4. Require exact unit/currency code equality between rule, Allocation, AllocationLine and source InputValue; no unit conversion in MVP.
5. Keep decimal values as canonical TEXT in SQLite and use Python Decimal for all calculations. Do not assign numeric bounds until value_role and unit catalogues are enumerated.

These proposals are detailed in `CLM_PD12_MANUAL_ALLOCATION_SPEC.md` §14 and `docs/sqlite-audit/PD12_SQLITE_VALIDATION_PLAN.md` §7. User confirmation is required before schema inclusion.


## 8. PD-12 SQLite-stage structural decisions — USER CONFIRMED

The user confirmed all five structural proposals:
1. Allocation series identity is `(project_id, work_item_id)`; at most one effective CONFIRMED Allocation per WorkItem.
2. Do not persist `allocation_ratio`; derive the display ratio exactly from `allocated_value / total_value`.
3. Do not persist or carry forward remainder; derive `total_value - SUM(allocated_value)` exactly. If full allocation is required, remainder must be zero at confirmation.
4. Require exact unit/currency code equality between rule, Allocation, AllocationLine and source InputValue; no conversion or aliases in MVP.
5. SQLite decimal values are canonical TEXT and all calculations use Python Decimal; no SQLite REAL. Numeric bounds await value_role and unit/currency domain inventory.

These decisions are approved for the SQLite stage. They do not authorize MySQL DDL or tests and do not yet authorize Allocation table inclusion in SQLite.


## 9. PD-12 domain catalogue gap — SQLite audit finding

Repository audit confirms no authoritative finite `ContributionInputValue.value_role` or unit-code catalogue exists in the current SQLite schema/seed. Both are free-form TEXT; currency_code is only shape-checked as uppercase three-character text. InputValue.unit is currently NOT NULL even when currency_code is populated, so the canonical monetary dimension is ambiguous. See `docs/sqlite-audit/PD12_VALUE_ROLE_UNIT_CATALOG_AUDIT.md`. This is a SQLite model admission blocker; no MySQL action is implied.


## 10. PD-12 — ValueRole and UnitCode catalogue — USER CONFIRMED

The user approved the closed semantic role set and canonical unit/currency representation for the SQLite stage. Full specification and executable test matrix: `docs/sqlite-audit/PD12_VALUE_ROLE_UNIT_CATALOG_SPEC.md`.

Approved ValueRole codes:
- `EFFORT` — TIME;
- `QUANTITY` — QUANTITY;
- `CONTRACTUAL_VALUE` — CURRENCY;
- `MONETARY_AMOUNT` — CURRENCY.

Approved initial UnitCode set:
- TIME: `MIN`, `HOUR`;
- QUANTITY: `UNIT`;
- CURRENCY: `MAD`, `EUR`, `USD`, `RUB`.

Canonical InputValue shape:
- EFFORT/QUANTITY: `unit` required; `currency_code` NULL.
- CONTRACTUAL_VALUE/MONETARY_AMOUNT: `unit` NULL; `currency_code` required.
- `unit` and `currency_code` are mutually exclusive.
- Canonical dimension is `unit` for TIME/QUANTITY and `currency_code` for CURRENCY.
- Exact code equality only; no conversion or aliases.

SQLite catalogue design uses two reference tables, `value_roles` and `unit_codes`, with FKs for code existence and triggers/validated predicates for cross-table dimension compatibility. Existing-data inventory is mandatory before schema admission; unknown legacy codes must not be guessed or silently rewritten.

Numeric precision/scale, magnitude, sign/range and rounding remain PT-02 open decisions. This approval is for SQLite model specification and does not authorize MySQL DDL or tests.


## 5. Подтверждение решений владельцем — 2026-12-19

Пользователь подтвердил: **«Принял все»** — все варианты, ранее предложенные ассистентом в пакете U-PER-01, U-SCOPE-01, U-PD12-01, U-HIST-01, U-NUM-01, U-OPS-01 и U-OPS-02, приняты как решения владельца. Ниже фиксируется содержание согласованных рекомендаций. Это подтверждение **не является утверждением всей Physical ER** и не разрешает создание MySQL DDL или миграций.

### U-PER-01 — ACTIVE membership / participation

- Строка считается активной, только если одновременно `status = 'ACTIVE'` и `left_at IS NULL`.
- При выходе участника устанавливается неактивный статус и `left_at`; повторное вступление создаёт новую строку, историческая строка не переиспользуется.
- Отдельный статус SUSPENDED для MVP не вводится; временное ограничение доступа относится к ACL.
- Технический выбор partial/generated unique key и тесты остаются инженерной задачей.

### U-SCOPE-01 — admission кандидатов

| Entity | Решение |
|---|---|
| `project_status_transitions` | INCLUDE — включить в MVP Physical ER |
| `self_attestations` | DEFER — отложить, не включать в MVP |
| `shared_result_allocations` | INCLUDE — включить в MVP Physical ER |
| `shared_result_allocation_lines` | INCLUDE — включить в MVP Physical ER |

Admission не означает, что текущая SQLite-реализация автоматически считается полностью сверенной: требуется завершить field/constraint/command reconciliation и PD-11 same-Project проверку.

### U-PD12-01 — partial allocation и изменение результата

- Если `full_allocation_required = FALSE`, подтверждённая Allocation может оставлять остаток нераспределённым; остаток не переносится автоматически и вычисляется как разница.
- Если `full_allocation_required = TRUE`, сумма распределения должна равняться исходному значению.
- При изменении исходного результата прежняя Allocation не редактируется по месту: прежняя версия закрывается/суперседируется, создаётся новая версия.
- Автоматическое перераспределение запрещено; новая версия должна быть явно рассчитана и подтверждена. Ранее подтверждённые ограничения PD-12 сохраняются.

### U-HIST-01 — границы неизменяемости

Принят вариант B: payload фиксируется на соответствующем событии/этапе жизненного цикла; разрешённые переходы статуса и служебные temporal updates задаются отдельно для каждого типа записи. Универсальный blanket immutable trigger не применяется.

- **AgreementVersion:** редактируема до вступления в силу; после effective — неизменяема; изменения оформляются новой версией.
- **ProjectDecision:** payload неизменяем с регистрации; допустим только переход RECORDED → SUPERSEDED; DELETE запрещён.
- **ProjectProcessProfileVersion:** неизменяема после публикации; изменения — новой версией.
- **Evidence:** metadata/content неизменяемы после загрузки; физическое удаление запрещено; отзыв доступа/связи оформляется отдельно.
- **MeasurementRecord:** payload неизменяем после фиксации; допускается только ACTIVE → SUPERSEDED; payload не редактируется.
- **WorkLogCorrection:** source, author и reason неизменяемы с создания; workflow-поля изменяемы во время review; после завершения запись неизменяема.
- **WorkLogCorrectionReviewItem:** source/stage/lineage неизменяемы; decision изменяем до фиксации; после фиксации неизменяем.
- **GovernanceVote:** vote и actor неизменяемы; допускается контролируемое однократное закрытие `valid_to` предыдущей версии; DELETE запрещён.
- **ContributionSource:** lineage неизменяема после фиксации Contribution; изменения оформляются новой версией Contribution.
- **ContributionLedgerCorrection:** проведённая correction неизменяема; source/reversal/replacement legs не переписываются.
- **ContributionInputValue:** значение неизменяемо после ссылки из CONFIRMED AllocationLine; замена — новой строкой.
- Для остальных исторических семейств действует тот же принцип: конкретная freeze boundary и исключения должны быть отражены в таблице/команде, без расширения запретов за пределы согласованного контракта.

Инженерная задача: выбрать enforcement (trigger, command, privilege boundary или комбинацию) для каждого семейства и покрыть все write paths положительными/отрицательными тестами.

### U-NUM-01 — numeric domains и rounding

- Принят вариант B: отдельные precision/scale по смысловым группам, а не единый универсальный DECIMAL.
- Денежные значения и обычные количества неотрицательны; measured value допускает знак, определяемый методом; included_quantity неотрицательно; allocated_value строго положительно; valuation amount неотрицательно; VotingWeight неотрицателен (ноль означает отсутствие применимого веса); RiskCoefficient неотрицателен и ограничивается согласованным диапазоном.
- Ledger sign/dimension compatibility определяется отдельно по `entry_type`, включая reversal/correction; нельзя применять общее правило положительности ко всем ledger legs.
- Промежуточное округление запрещено. Округление выполняется только на явно определённых границах результата с правилом, соответствующим валюте/операции.
- Точные p/s, максимумы и конкретный диапазон RiskCoefficient остаются инженерной детализацией на основании инвентаризации реальных диапазонов; их нельзя выдумывать.

### U-OPS-01 — retention и archive

- Принят вариант B: разные сроки/правила для категорий данных.
- Раздельно управляются архивирование проекта, хранение Audit/history/ledger/governance, Evidence metadata и бинарного содержимого, а также удаление/анонимизация персональных данных.
- Сроки хранения и правовое основание по категориям должны быть определены до production; настоящее согласие не задаёт произвольные числовые сроки.

### U-OPS-02 — backup / recovery

- Принят вариант B: backup + PITR + проверка восстановления.
- До production должны быть назначены операционный владелец, расписание и контроль backup, периодические restore tests, incident responsibility, а также числовые RPO/RTO.
- Конкретные RPO/RTO и инфраструктурные параметры остаются production-operational детализацией.

### Статус после подтверждения

Все семь групп owner decisions закрыты на уровне выбранных продуктовых правил. Технические действия T-01–T-15 остаются открытыми до выполнения и предъявления evidence. Не закрываются автоматически B-01/B-02 и остальные технические blockers. **Physical ER не утверждена; MySQL DDL и forward-only migrations не разрешены.**
