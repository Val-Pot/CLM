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
| PD-12 | Как определять и распределять ценность общего результата, созданного несколькими участниками, без двойного учёта самого результата? | В текущей модели можно отдельно регистрировать и признавать вклады разных участников: один WorkItem может иметь несколько WorkLog; Contribution принадлежит одному ProjectParticipant; ContributionSource связывает признанный вклад с одним или несколькими исходными ContributionInput и хранит распределённые величины. Однако договорная методика распределения ценности общего результата между участниками явно не специфицирована. AgreementContributionRule сейчас задаёт тип вклада, методику и необходимость измерения, принятия и оценки, но не полный алгоритм распределения общей ценности. | PRODUCT RULE USER_CONFIRMED; LOGICAL ER DESIGN PROPOSED; PHYSICAL DESIGN OPEN — НЕ СЧИТАТЬ РЕАЛИЗОВАННЫМ |

**Границы зафиксированного вопроса:**

1. Один WorkItem может описывать одну задачу и один конечный результат, созданный при участии нескольких ProjectParticipant.
2. Вклад каждого участника регистрируется отдельно через его ContributionInput и связанные WorkLog/Evidence; признанные Contribution остаются персональными и не объединяют участников в одного владельца вклада.
3. Необходимо различать уникальный конечный результат и несколько вкладов, участвовавших в его создании. Нельзя повторно учитывать полную ценность одного результата как самостоятельную ценность каждого участника, если договорённость предусматривает распределение одной общей ценности.
4. При этом нельзя автоматически делить ценность поровну или исключать промежуточный вклад. Способ определения долей/величин должен быть согласован сторонами.
5. Требуется определить, где хранится правило распределения: в AgreementTerm, в расширении AgreementContributionRule либо в отдельной связанной структуре. Решение о структуре данных не принято.
6. Требуется определить допустимые основания распределения (например, измеренные трудозатраты, самостоятельные этапы/результаты, вклад в исправление и проверку), правила учёта промежуточных результатов и контроль того, что распределённые величины не превышают общую величину/ценность результата.
7. Использование ИИ при подготовке промежуточного результата само по себе не задаёт нулевую или полную ценность вклада участника. Учитывается фактический вклад по согласованной методике; автоматическая оценка качества/значимости ИИ в MVP не предполагается.

**Проверочный сценарий:** участник A с помощью ИИ создаёт черновик; участник B обнаруживает ошибку, исправляет черновик и доводит результат до Acceptance. CLM должна позволять отдельно показать и подтвердить вклад A и вклад B, сохранить один WorkItem/конечный результат и применить заранее согласованное правило распределения его ценности без двойного начисления.

**Требуемый результат проработки:** отдельная спецификация бизнес-правил распределения общего результата, включая примеры, граничные случаи и инварианты. До её утверждения система может регистрировать и признавать отдельные вклады, но не должна заявлять, что умеет автоматически или универсально распределять ценность общего результата.


**Обновление 19.12.2026:** принятая ручная модель описана в `CLM_PD12_MANUAL_ALLOCATION_SPEC.md`. В ER Model предложены `SHARED_RESULT_ALLOCATION` и `SHARED_RESULT_ALLOCATION_LINE`, а `CONTRIBUTION_SOURCE` получает nullable ссылку на строку распределения. Это проектная логическая структура, не утверждённая физическая схема. До закрытия остаются:
- точное хранение договорного правила в AgreementTerm или отдельной структуре;
- допускается ли несколько allocation components на один WorkItem;
- правила остатка и частичного распределения;
- связь Allocation с Contribution/ContributionSource при частичном признании;
- MySQL candidate keys, composite FK, CHECK, индексы и транзакционная сериализация;
- сценарии конкурентного подтверждения и повторного признания.

### PD-13 — Project lifecycle persistence and authorization

| ID | Вопрос | Зафиксированное состояние | Статус |
|---|---|---|---|
| PD-13 | Как сохранять историю Project lifecycle и авторизовать переходы? | ER Model предлагает PROJECT_STATUS_TRANSITION с атомарным обновлением Project.status и проверкой from_status. ARCHIVED остаётся под project.archive, restore — под project.restore. COMPLETED/CANCELLED требуют Founder authority либо GovernancePolicy. | LOGICAL MODEL PROPOSED; ACL / GUARD CONDITIONS OPEN |

Требуется определить permission mapping и согласование для DRAFT/FORMING/ACTIVE/PAUSED, точные guard conditions, обязательные завершающие процедуры, переходы из PAUSED, а также restore semantics. Не вводить project.close или отдельный CLOSED business status.



## 4. Дополнение 19.12.2026 — физические mapping gaps

Подробный review: `docs/CLM_PHYSICAL_MAPPING_GAP_REVIEW_MYSQL.md`.

- **PT-03:** утверждённый typed whitelist не расширять молча. Найдены потенциальные новые зависимости WorkLogCorrection closure через SELF_ATTESTATION и SHARED_RESULT_ALLOCATION_LINE. До реализации нужно определить correction semantics; затем либо добавить ресурсы/edges и согласованно пересмотреть lock order, либо зафиксировать независимость/immutability этих записей. Статус остаётся CLOSURE VALIDATION PENDING.
- **PD-12:** ручное согласованное распределение подтверждено как бизнес-правило, но текущий candidate Allocation моделирует один scalar pool на WorkItem/allocation version. Multiple components, allocation-rule storage, partial recognition and carry-forward, quantity vs contractual value vs monetary accrual, commands/permissions remain open. Не считать candidate schema полным покрытием PD-12.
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