# CLM — Результат первого аудита Physical ER MySQL

**Статус:** рабочая редакция 0.3; аудит не завершён  
**База сравнения:** логическая ER-модель на ветке `physical/mysql-design`, совпадающая с утверждённой логической редакцией.  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB.  
**Ограничение:** MySQL DDL и MySQL-тестовая БД не создавались. В `db/migrations/0001_bootstrap.sql`–`0004_json_parameters.sql` присутствуют ранние миграции SQLite; это отдельный prototype/legacy контур, не реализация текущей Physical ER MySQL.

## 1. Проверка покрытия

1. В актуальном каталоге Physical ER перечислена 51 предметная таблица MVP.
2. Все 51 имя найдены в пяти поколоночных спецификациях: Identity/ACL — 14; Agreements/Input/Measurement — 11; Decisions/Evidence/Governance — 13; Recognition/Ledger — 7; WorkLog/Review — 6. Сумма разделов равна 51; уникальное покрытие каталога — 51/51.
3. Техническая Review Lock Registry отдельно обозначена как техническая таблица, а не предметная сущность.
4. Отдельная таблица WorkLogCorrectionReview не добавлена: review lifecycle хранится в WorkLogCorrection, а детализация — в WorkLogCorrectionReviewItem.
5. Balance оставлен производным представлением; предпочтительный стартовый вариант — SQL VIEW.
6. Settlement, Conversion, выплаты и ProjectValuation не добавлены в MVP.

Проверка покрытия по именам не доказывает соответствие каждого атрибута и ограничения логической модели. ResourceProvision и IPProvision исключены из MVP; актуальный перечень и поколоночные спецификации должны содержать только оставшиеся 51 предметную таблицу. Полная поатрибутная сверка этих 51 таблиц ещё не выполнена.

## 2. Исправления, сделанные в ходе аудита

### 2.1. WorkLogMeasurement: семантика единиц

Исправлено описание included_quantity: это количество исходной WorkLog, включённое в конкретную MeasurementRecord, и оно выражается в WorkLog.unit. Оно не обязано совпадать с выходной единицей measured_value. Смешивать исходное распределение и измеренный результат нельзя.

### 2.2. AgreementContributionRule: обязательность MethodVersion

Добавлено локальное условие:
- если measurement_required = TRUE, method_version_id обязателен;
- если measurement_required = FALSE, NULL разрешён;
- существование и соответствие MethodVersion проверяются FK и транзакционной командой.

### 2.3. Профиль процесса и применимость правила

Уточнено, что совместимость AgreementContributionRule проверяется с ProfileAssignment конкретного ContributionInput при создании факта и при явном переводе профиля. Нельзя проверять только текущий профиль Project: ранее созданные процессы сохраняют свою версию.

### 2.4. Acceptance и Valuation

В физическую спецификацию recognition добавлена проверка:
- при acceptance_required = TRUE положительная Acceptance является условием признания;
- при acceptance_required = FALSE отсутствие Acceptance само по себе не блокирует признание;
- valuation_required определяет обязательность договорного этапа оценки; физическая схема не должна автоматически выводить обязательность из одного только FULL-профиля.

Эти правила должны быть ещё раз сверены с пользовательскими сценариями до DDL.

### 2.5. Покрытие и первая поатрибутная выборка

- В каталоге — 51 предметная таблица; отдельные разделы присутствуют для всех 51/51 в пяти поколоночных спецификациях.
- Дополнительно введён supporting reference table BalanceType / balance_types для реализации ранее согласованного FK LedgerEntry; он не меняет число предметных таблиц MVP.
- В выборочной сверке совпадают поля AgreementContributionRule (8), GovernancePolicy (10 после добавления approval provenance), GovernanceElectorateEntry (7), GovernanceVote (13), LedgerEntry (15), LedgerCorrection (8), ContributionSource (7) и ContributionValuation (10).
- AgreementTerm — выявленное исключение: логическое поле value пока не отображено конкретной физической колонкой/подтипом. В спецификации стоит только placeholder typed value representation; это остаётся блокером завершения PD-04.
- Источник доменной инвентаризации AgreementTerm: текущие экономические типы — ставка за нормо-час и коэффициент риска; процент денежных вкладов/денежная база относятся к будущему контуру выплат, который не входит в текущую границу MVP. ContributionType и MethodVersion уже представлены отдельными связями AgreementContributionRule и не должны дублироваться в AgreementTerm.

### 2.6. Identity / ACL: покрытие полей и серверные инварианты

Проведена сверка 14 таблиц группы Identity/Workspace/Project/ACL с логической ER и CLM_ACCESS_MODEL.md.

- Атрибуты 14 таблиц физической группы покрывают соответствующие сущности: User, Workspace, WorkspaceMember, WorkspaceRole, WorkspaceRoleAssignment, Project, ProjectParticipant, ProjectRole, ProjectRoleAssignment, Permission, ProjectRolePermission, WorkspaceRolePermission, Delegation и AuditEvent.
- В физической спецификации зафиксирован согласованный UUIDv7 / BINARY(16) / canonical RFC byte order; UUID codec и golden test vectors остаются техническим deliverable до DDL.
- Список permission-кодов в физической спецификации сверяется с ACL-моделью: 47 кодов совпадают; неизвестный или отсутствующий permission означает отказ.
- Добавлены обязательные серверные проверки ACL-01…ACL-11: коллективное изменение Founder, изоляция Project, delegation scope, запрет самоприёмки, отзыв доступа после выхода, AgreementParty, конфиденциальность голосов, WorkItem/WorkLog, WorkLogCorrection и downstream review.
- Уточнены границы гарантий БД: scope mapping, полиморфные object references, периодические назначения и транзакционные ACL-проверки не могут быть гарантированы простым FK/CHECK и должны выполняться seed validator/command service под нужными блокировками.
- Эта сверка подтверждает согласованность документированных правил, но не заменяет тесты реализации ACL и проверки каждого endpoint/command.

Открытыми остаются каталоги статусов и action/result codes, окончательный role→permission mapping, active membership semantics, пересечения role assignments, Delegation uniqueness и AuditEvent retention.


### 2.7. Agreements / ContributionInput / Measurement: первая поатрибутная сверка

Сверены 11 таблиц поколоночной группы с логической ER и экономической моделью; также проверена отдельная таблица ContributionInputProfileAssignment.

**Синхронизировано:**
- AgreementVersion.valid_from / valid_to — DATE, как явно согласованные календарные даты. Устаревшая формулировка DATE или DATETIME(6) удалена из списка открытых вопросов.
- UUID PK/FK — UUIDv7 в BINARY(16), canonical RFC byte order; codec и golden vectors остаются deliverable до DDL.
- ResourceProvision и IPProvision исключены из MVP; открытый вопрос по их временным полям удалён.
- Из ContributionInputProfileAssignment убран лишний created_at: логическая ER содержит valid_from, assigned_by_user_id и reason; отдельный created_at не является атрибутом этой сущности.

**Открытые физические/предметные вопросы:**
1. PD-04: в экономической модели для текущего MVP остаются два расчётных AgreementTerm — ставка за нормо-час и коэффициент риска. В поколоночной спецификации записан кандидат: rate_amount + currency_code либо risk_coefficient, с отдельными DECIMAL(p,s) и CHECK по term_type. Рабочие term_type codes HOURLY_RATE / RISK_COEFFICIENT и такое отображение требуют подтверждения пользователя; универсальный JSON не является источником расчётных значений.
2. MethodVersion.valid_from / valid_to: DATE или DATETIME(6) определяется после фиксации смысла периода; MethodVersion.definition также требует выбора между структурированным JSON и документированным текстом/DSL.
3. AgreementParty, AgreementContributionRule и ContributionInputProfileAssignment содержат связи к объектам, которые должны принадлежать одному Project, но текущие колонки не дают полного composite FK. Нужно выбрать supporting project_id + составные FK либо транзакционные проверки/trigger; для ContributionInput дополнительно проверяется, что Rule принадлежит тому же Project и contribution_type совпадает.
4. ContributionInput.occurred_at физически nullable, но логическая модель не фиксирует nullability по input_kind. Нужна таблица правил обязательности для каждого input_kind.
5. AgreementVersion raw_text_hash / parameterized_text_hash: формат и алгоритм хеша не утверждены; максимальный размер обоих текстов также требует эксплуатационного лимита.
6. ContributionInputValue: точность DECIMAL, каталог unit/value_role и условие обязательности currency_code должны быть определены; разные unit/value_role не агрегируются.
7. AgreementVersion: допустимость открытых и пересекающихся периодов, а также полные каталоги статусов/типов остаются открытыми.

Сверка выявила отсутствие прямой гарантии некоторых cross-project отношений в текущем наборе FK. До DDL эти инварианты должны получить конкретный механизм, а не оставаться только текстовыми замечаниями в спецификации.


### 2.8. Project Decisions / Profiles / Evidence / Governance: проверка связей

Проверены 13 таблиц этой физической группы и их логические атрибуты/отношения. По принятому PD-11 supporting project_id добавлен в простые association tables.

**Синхронизировано:**
- UUIDv7 / BINARY(16) / canonical RFC byte order отражён в соглашениях группы.
- SHA-256 для Evidence физически отображён как BINARY(32) raw digest.
- GovernanceDecision → GovernancePolicy использует составной FK (project_id, governance_policy_id), поскольку обе таблицы содержат project_id и родительский candidate key существует.
- ProjectDecision.supersedes_decision_id оформлен как composite self-FK с project_id.
- ProjectDecisionParticipant получил supporting project_id и два composite FK к ProjectDecision и ProjectParticipant.
- ContributionInputProfileAssignment получил supporting project_id и два composite FK к ContributionInput и ProjectProcessProfileVersion.
- ContributionInputEvidence и MeasurementEvidence получили supporting project_id и composite FK к обеим сторонам; MeasurementRecord получил supporting project_id из ContributionInput и candidate key (project_id, measurement_record_id).
- GovernanceElectorateEntry получил supporting project_id и два composite FK к GovernanceDecision и ProjectParticipant.
- Согласованное значение applied_weight для NOT_ELIGIBLE сохранено; устаревший открытый вопрос о нуле/NULL/отсутствии строки удалён.

**Оставшиеся вопросы:**
1. PD-11 применён к простым связям; необходимо проверить, что все parent candidate keys и child composite FKs перечислены в матрице и согласованы по порядку колонок.
2. GovernanceVote наследует принадлежность к Project через GovernanceElectorateEntry; связь participant к snapshot остаётся scoped составным FK (governance_decision_id, project_participant_id), а принадлежность snapshot к Project теперь обеспечивается PD-11.
3. Полные каталоги статусов/типов, JSON schemas и canonical formats остаются открытыми; для голосования также остаются точность DECIMAL, seed/draw protocol, generated active key и scheduling Policy.
4. Сроки хранения AuditEvent и жеребьёвок требуют отдельной эксплуатационной политики.

Документальная сверка не является проверкой реальной изоляции данных: после DDL нужны negative tests на попытки связать объекты разных Project и конкурентные tests для открытия/закрытия голосования.


### 2.9. Verification / Acceptance / Recognition / Ledger

Проверены 8 таблиц предметной группы и supporting BalanceType.

**Синхронизировано:**
- PD-01: LedgerEntry хранит обязательный balance_type_id с FK на BalanceType; справочник добавлен в логическую и физическую модель.
- PD-02: quantity/unit и amount/currency взаимоисключающие; обе пары должны быть заполнены целиком.
- PD-06: Balance в MVP — SQL VIEW, без отдельной таблицы/cache/snapshot.
- PD-09: valuation разрешена только при FULL для всех source ContributionInput; valuation_required определяется согласованными правилами всех источников; конфликт блокирует операцию.
- VerificationRecord и Acceptance получили candidate keys и composite self-FK, ограничивающие supersedes-связь одним ContributionInput.
- Contribution получил candidate key и composite self-FK, ограничивающие supersedes-связь теми же Project, ProjectParticipant и ContributionType.

**Оставшиеся вопросы:**
1. Recognition command должна проверять одинаковые Project/Participant/ContributionType между Contribution и каждым ContributionInput в ContributionSource; текущая таблица не содержит supporting context columns для полного composite FK.
2. Если ContributionValuation ссылается на AgreementVersion, необходимо проверять принадлежность обоих одному Project; текущая схема полагается на transactional command либо потребует supporting project_id + composite FK.
3. Проверки same-Project для Verification/Acceptance, actor-user ↔ participant, а также совместимости всех LedgerCorrection legs по Participant/balance_type/unit/currency выполняются command service; точный перечень DB vs command guarantees требуется закрепить.
4. Точные DECIMAL(p,s), знаки/диапазоны/округление, entry_type и BalanceType catalogs, source_reference format и retention остаются открытыми.
5. UNIQUE по паре Contribution + ContributionInput + source_role остаётся кандидатом до подтверждения допустимости нескольких allocations одной пары.


### 2.10. WorkLog / WorkLogCorrection / downstream review

Проверены 6 предметных таблиц WorkLog/Review и отдельная техническая lock registry.

**Синхронизировано:**
- UUIDv7 / BINARY(16) / canonical RFC byte order.
- Lifecycle review хранится в WorkLogCorrection; отдельная бизнес-таблица WorkLogCorrectionReview не вводится.
- ReviewItem хранит stage-specific source/replacement FK по шести стадиям.
- Review закрывается только после исхода всех применимых items; REVISED и создание replacement/correction атомарны.
- Во время review чтение допускается с вычисляемой пометкой review_pending; обычные downstream writes блокируются по полному dependency closure.
- Hybrid lock architecture согласована: краткоживущий Project serialization anchor + persistent resource locks с typed FK. Старый вариант «generic polymorphic registry без typed FK» не является финальным.

**Оставшиеся вопросы:**
1. Полный whitelist ресурсов dependency closure и typed FK columns; точный deterministic lock order для всех типов.
2. Проверка MySQL 8.4 DDL-поведения generated nullable columns, UNIQUE и CHECK для ReviewItem и lock registry.
3. WorkLogMeasurement: NULL included_quantity означает полное включение WorkLog ровно в одну MeasurementRecord. Нужен механизм, запрещающий сочетание полной связи с другими частичными связями; одной UNIQUE(work_log_id, measurement_record_id) недостаточно.
4. Согласованность Project/Participant/Input между WorkItem, WorkLog, MeasurementRecord и WorkLogMeasurement: часть связей пока требует command-level transactional validation либо supporting columns + composite FK.
5. Точность quantity/included_quantity, обязательность пары quantity/unit и JSON schema/version для previous_values.
6. Isolation level, deadlock/retry policy и конкурентные тесты review-open, downstream writes и review-close.

### 2.11. Общая проверка имён атрибутов

Выполнен дополнительный name-level sweep логических атрибутов ER против всех пяти поколоночных спецификаций. Все имена атрибутов, извлечённые из логической модели, присутствуют в физическом наборе колонок; дополнительные поля относятся к технической Review Lock Registry. Это подтверждает отсутствие очевидно потерянных атрибутов на уровне общего набора имён, но не доказывает правильное размещение каждого поля по таблицам, nullability, типы или составные FK. Эти проверки продолжаются по сущностям и связям.


### 2.12. PD-11: supporting project_id для простых association tables

Пользователь принял гибридный вариант межпроектной целостности.

В физические спецификации внесены supporting project_id и composite FK:
- AgreementParty — Agreement + ProjectParticipant;
- ProjectDecisionParticipant — ProjectDecision + ProjectParticipant;
- ContributionInputProfileAssignment — ContributionInput + ProjectProcessProfileVersion;
- ContributionInputEvidence — ContributionInput + Evidence;
- MeasurementEvidence — MeasurementRecord + Evidence;
- GovernanceElectorateEntry — GovernanceDecision + ProjectParticipant.

Дополнительно MeasurementRecord получил supporting project_id, копируемый из ContributionInput, и UNIQUE(project_id, measurement_record_id) для scoped FK из MeasurementEvidence.

Supporting project_id — физический integrity column, не новый бизнес-атрибут логической ER. Значение устанавливается из родительской записи в одной транзакции и не изменяется отдельно. Parent candidate keys и оба composite FK должны быть проверены совместно перед DDL.

Сложные цепочки (ContributionSource, WorkLogMeasurement, ContributionValuation, Verification/Acceptance actor consistency, WorkItem/WorkLog и LedgerCorrection legs) остаются транзакционными domain commands под Project serialization anchor.



### 2.13. Независимый аудит сложных транзакционных цепочек после PD-11

Проверены физические колонки, candidate keys, FK и доменные инварианты для ContributionSource, WorkLogMeasurement, ContributionValuation и LedgerCorrection.

**Результат проверки структуры**
- ContributionSource: composite FK (contribution_input_id, contribution_input_value_id) → ContributionInputValue и parent candidate key присутствуют. Прямого FK, гарантирующего одинаковые Project/Participant/ContributionType у Contribution и Input, нет; supporting columns не вводятся. Это остаётся обязательной проверкой recognition command.
- WorkLogMeasurement: UNIQUE(work_log_id, measurement_record_id) присутствует; WorkLog содержит Participant и nullable Input, MeasurementRecord содержит supporting project_id и Input. Отдельного project/participant/input FK через link table нет; согласованность проверяется command service. Generated unique key может ограничить число NULL/full rows одной, но не запрещает partial rows одновременно с full row.
- ContributionValuation: FK на Contribution и nullable FK на AgreementVersion присутствуют; candidate key для same-Project composite FK AgreementVersion в текущем наборе не подготовлен. Project consistency остаётся command-level проверкой без нового supporting project_id.
- LedgerCorrection: все три legs используют composite FK (project_id, ledger_entry_id) → LedgerEntry; candidate key UNIQUE(project_id, ledger_entry_id) присутствует. Эти FK гарантируют общий Project, но не Participant, balance_type, unit/currency или формулу сторно.

**Зафиксированные command invariants**
- Для всех четырёх команд обязателен Project serialization anchor как первая блокировка. Все проверки изменяемого состояния выполняются после anchor через locking/current reads; прямые обходные записи запрещены.
- ContributionSource: Project/Participant/ContributionType должны совпадать; InputValue принадлежит указанному Input; сумма активных allocations не превышает исходное значение. Создание/смена статуса Contribution и изменение allocations сериализуются тем же Project anchor.
- WorkLogMeasurement: Project/Participant/Input должны совпадать; NULL/full взаимоисключается с любыми partial links; сумма partial included_quantity не превышает WorkLog.quantity. Проверка выполняется под блокировкой WorkLog.
- ContributionValuation: AgreementVersion, если указан, того же Project; исторический ProfileAssignment каждого source input равен FULL; valuation_required согласован по всем source rules, конфликт блокирует операцию.
- LedgerCorrection: source/reversal/replacement одного Project/Participant/balance_type и одной формы unit/currency; source текущий и ещё не исправлен; создание всех legs и Correction атомарно.

**Транзакционный протокол**
Project anchor → дочерние строки в фиксированном порядке команды → PK-упорядочивание строк одного типа. До anchor не выполнять обычные consistent reads, влияющие на решение; после anchor использовать locking/current reads либо READ COMMITTED. Уровень SERIALIZABLE не предписывается: согласованная сериализация зависит от обязательного соблюдения anchor всеми командами. Deadlock/timeout требует отката и ограниченного повтора всей команды.

Открытым остаётся экономическое правило знаков/сумм Ledger reversal и перечень entry_type combinations. Lock protocol зафиксирован на уровне общих правил, но полный whitelist ресурсов Review Lock Registry и единый deterministic order для всех типов остаются отдельной работой. Реальные конкурентные тесты и MySQL 8.4 DDL tests не запускались.

## 3. Решения и оставшиеся вопросы, блокирующие утверждение Physical ER

### P-01. ContributionSource allocation — ЗАКРЫТО
Сохранено решение: nullable `contribution_input_value_id` с составным FK на пару `(contribution_input_id, contribution_input_value_id)`; количественные/денежные распределения обязаны ссылаться на конкретное значение, качественные — оставляют value-поля NULL. Межстрочная сумма проверяется транзакционно с блокировкой исходного ContributionInputValue.

### P-02. GovernancePolicy approval provenance — СИНХРОНИЗИРОВАНО
Добавлен nullable approved_by_decision_id в логическую ER и физическую спецификацию GovernancePolicy. Composite FK вместе с project_id ограничивает решение тем же Project. До одобрения ссылка NULL; публикация требует закрытого GovernanceDecision с положительным результатом, принятого по ранее действовавшей Policy.

### P-03. applied_weight для NOT_ELIGIBLE — ЗАКРЫТО
Сохранять участника в electorate snapshot и записывать `applied_weight = 0`, если действующего VotingWeightAssignment нет. NOT_ELIGIBLE не входит в числитель и знаменатель подсчёта.

### P-04. Точность DECIMAL — ПРИНЦИП СОГЛАСОВАН
Не использовать FLOAT/DOUBLE. Определять precision, scale, знак, диапазон и округление отдельно для каждой смысловой группы величин. Конкретные p/s и диапазоны остаются параметрами спецификации до DDL.

### P-05. Временная семантика — ПРИНЦИП СОГЛАСОВАН
Выбирать тип по смыслу: календарные даты — DATE; абсолютные моменты — DATETIME(6) UTC. Для GovernancePolicy использовать DATETIME(6) UTC и полуоткрытые интервалы [valid_from, valid_to). AgreementVersion и IPProvision rights dates остаются DATE. ResourceProvision/IPProvision исключены из MVP; для MethodVersion требуется сверка семантики конкретных полей.

### P-06. Lock registry — АРХИТЕКТУРА СОГЛАСОВАНА
Использовать гибрид: краткоживущий Project serialization anchor плюс typed FK для ресурсов dependency closure. Общий command protocol (Project anchor первым, locking/current reads, фиксированный порядок дочерних блокировок, rollback/retry всей команды) документирован в §2.13 и матрице §3.6.1. До DDL остаются полный whitelist ресурсов Review Lock Registry и единый deterministic order для всех типов.

### P-07. Governance random draw — ЗАКРЫТО
Не более одной жеребьёвки на завершённый round_no; UNIQUE(governance_decision_id, round_no). Раунд либо снимает вариант, либо выбирает победителя.

### P-08. Append-only и audit retention — ПРИНЦИП СОГЛАСОВАН
Приложение не переписывает и не удаляет исторические факты. Допускаются только явно перечисленные lifecycle updates (например, закрытие интервала и допустимый статусный переход). Retention выполняется отдельной административной процедурой/ролью; сроки хранения и архивирования остаются открытыми.

### P-09. balance_type в LedgerEntry — СИНХРОНИЗИРОВАНО
Добавлен supporting reference table balance_types и явный balance_type_id в LedgerEntry с FK на этот справочник. Тип остатка не выводится из entry_type; коды справочника должны быть стабильными и не удаляться после использования.

### P-10. ResourceProvision и IPProvision — ЗАКРЫТО ДЛЯ MVP
Исключить обе сущности из MVP и физического каталога; сохранить как DEFERRED до появления подтверждённых требований. Не создавать для них DDL.

### P-11. Profile/valuation для Contribution с несколькими источниками — ЗАКРЫТО
ContributionValuation разрешена только если все source ContributionInput имеют профиль FULL. Обязательность valuation определяется согласованными AgreementContributionRule всех источников; при конфликте правил операция блокируется. Проверять исторический ProfileAssignment каждого источника, не текущий Project profile.

### P-12. GovernanceVote.vote_value — ЗАКРЫТ
`vote_value` хранит стабильный option_id/key из `GovernanceDecision.options` либо `ABSTAIN`; `vote_status` отдельно хранит `ACTIVE/WITHDRAWN`. Для кворума учитываются только активные версии: option key участвует в сумме выбранного варианта, ABSTAIN — в участии/кворуме, но не в сумме вариантов. Допустимость option key проверяется по сохранённому набору options с учётом завершённых Draw.

### Дополнительные нерешённые предметные решения из реестра
- PD-02 и PD-10/P-12 синхронизированы. PD-04 согласован на уровне принципа, но физическое отображение AgreementTerm.value и точный каталог term_type остаются открытыми.

## 4. Проверки MySQL, которые нужно выполнить до миграций

1. Generated columns + UNIQUE для активных membership, profile assignments, vote versions и lock resources.
2. Поведение UNIQUE с NULL для stage-specific ReviewItem source identities.
3. CHECK для typed FK комбинаций, REPLACE/CANCEL, даты, JSON root object и положительных чисел.
4. Составные FK для tenant/project consistency и отсутствие циклических FK-зависимостей при создании схемы.
5. Trigger/privilege strategy для immutable payload при разрешённых lifecycle updates.
6. Transactional concurrency tests: correction review overlap; WorkLogMeasurement full/partial exclusivity и aggregate; ContributionSource aggregate и status changes; ContributionValuation/profile consistency; LedgerCorrection source uniqueness и leg compatibility; governance vote/close race.
7. Индексы и планы representative queries после появления DDL и реалистичных объёмов.

Проверки должны выполняться на MySQL 8.4, а не считаться подтверждёнными только по тексту документации.

## 5. Итог текущего прохода

- Исторический каталог содержал 53 таблицы; после исключения RESOURCE_PROVISION и IP_PROVISION актуальный каталог содержит 51 предметную таблицу. Наличие разделов проверено: 51/51; поатрибутная сверка остаётся незавершённой.
- Несколько физико-логических формулировок уточнены и синхронизированы.
- P-01 ContributionSource allocation закрыт согласованным решением и синхронизирован в логической ER, физической спецификации, каталоге и матрице.
- P-02, P-03, P-06, P-09, P-10, P-11 и P-12 согласованы. P-02 и P-09 синхронизированы с логической ER, физическими спецификациями и матрицей. Для P-06 остаётся детализация whitelist и порядка блокировок.
- P-07 GovernanceRandomDraw закрыт: одна жеребьёвка на завершённый раунд, UNIQUE(decision_id, round_no).
- Физическая детализация Identity/ACL синхронизирована с ACL-01…ACL-11; фактические ACL command tests ещё не выполнены. WorkLog/Review согласован по архитектуре lock, но whitelist/typed FK и concurrency tests открыты.
- Типы, оставшиеся временные интервалы, каталоги кодов и DECIMAL остаются открытыми; отдельно блокирует завершение PD-04 физическая форма AgreementTerm.value.
- Независимый документальный аудит четырёх сложных цепочек завершён; command invariants и общий lock/read protocol внесены в матрицу. Исполняемые concurrency tests не запускались.
- Physical ER пока не готова к утверждению: остаются PD-04, DECIMAL, каталоги, JSON schemas, lock registry whitelist и экономическая формула Ledger reversal. DDL и миграции не начинать.

## 6. Следующий шаг

Следующий шаг: закрыть оставшиеся предметные решения (PD-04 AgreementTerm, DECIMAL, каталоги, JSON schemas, MethodVersion temporal semantics и Ledger reversal rules), определить whitelist/lock order Review Lock Registry и выполнить полную поатрибутную повторную сверку всех 51 предметных таблиц и supporting tables. Identity/ACL документальная сверка завершена, но реализационные ACL-тесты остаются после DDL. Миграции 0001–0004 подтверждены как отдельный SQLite-прототип и не относятся к MySQL Physical ER. Не создавать MySQL DDL до полного утверждения Physical ER.


## 1.1. Согласованные решения, не означающие утверждение Physical ER

Пользователь согласовал все предложенные варианты по PD-04, PD-05, PD-08, LedgerCorrection и PT-02…PT-10. Они зафиксированы в Decision Register и соответствующих физических спецификациях.

- AgreementTerm: HOURLY_RATE → rate_amount + currency_code; RISK_COEFFICIENT → risk_coefficient; CHECK исключает смешанное заполнение.
- MethodVersion validity — DATE и [valid_from, valid_to); GovernancePolicy — future scheduling без пересечений и approval по ранее действующей Policy.
- LedgerCorrection — полное сторно, same measurement form and balance dimensions; replacement optional; entry_type/sign mapping открыт.
- DECIMAL — отдельные смысловые группы без промежуточного округления; точные p/s/ranges открыты.
- Review Lock Registry — утверждены typed whitelist и глобальный lock order; полнота closure и MySQL 8.4 DDL tests открыты.
- JSON — object + schema_version и backward-compatible readers; concrete schemas открыты.
- Codes — VARCHAR+CHECK для закрытых кодов, lookup tables для расширяемых; полный inventory открыт.
- Evidence — 25 MiB initial limit, PDF/JPEG/PNG/WebP, server-side sniffing, SHA-256.
- Random draw — context-bound seed commitment and safe reveal.
- Retention — archive without deleting historical facts; legal retention period open.
- Migrations — versioned forward-only runner, history/checksum, separate deployment, backup and clean-install/upgrade/restore tests.

Аудит остаётся незавершённым: эти решения не утверждают полную поатрибутную сверку 51 предметной таблицы, ACL по каждой операции, физические ограничения и транзакционные тесты. MySQL DDL не создаётся до отдельного явного утверждения Physical ER.


### 2.14. Независимый аудит ACL по операциям, Evidence, Ledger и делегированию

Проверены в связке:
- `CLM_ACCESS_MODEL.md`: базовая матрица ролей, каталог permissions, ограничения и ACL-01…ACL-11;
- `CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md`: физические Permission/RolePermission/Delegation/AuditEvent и серверные инварианты;
- физические спецификации Evidence/Governance, Agreement/Input/Measurement и Recognition/Ledger.

**Что подтверждено**
- Все 47 permission-кодов, перечисленные в физической ACL-спецификации, совпадают с каталогом `CLM_ACCESS_MODEL.md`. Отсутствующий/неизвестный permission должен приводить к отказу.
- Scope разделён на WORKSPACE и PROJECT; mapping роли к permission должен проверяться seed/deployment validator, а не выводиться из названия роли.
- Workspace membership не даёт Project access; ProjectParticipant может существовать без WorkspaceMember.
- Делегированная регистрация ContributionInput требует отдельного `contribution_input.create_for_other`, действующей Delegation, object/project/time scope и аудита фактического actor.
- Приёмка, verification, recognition, valuation и Ledger adjustment разделены отдельными permission-кодами; самоприёмка запрещена.
- `evidence.view` не выводится из права видеть родительскую запись; доступ к бинарному содержимому проверяется отдельно.
- Индивидуальные голоса защищены отдельным `governance.vote.view_individual`; агрегированный результат доступен через `governance.decision.view`.
- WorkLogCorrection review не расширяет stage permissions; обычные downstream-команды блокируются на dependency closure, пока review открыт.
- Append-only AuditEvent, actor/delegation provenance и безопасный отказ описаны как обязательные инварианты.

**Найденные пробелы / неоднозначности, блокирующие заключение «ACL полон для каждой операции»**

| ID | Область | Наблюдение | Что требуется определить |
|---|---|---|---|
| ACL-AUD-01 | Delegation lifecycle | Есть `contribution_input.create_for_other`, но нет явного permission на создание, изменение/отзыв Delegation как самостоятельные операции. | Кто и при каких условиях может выдавать/отзывать делегирование; отдельный код или точное включение в существующий permission; запрет self-escalation. |
| ACL-AUD-02 | Evidence metadata/content | Разделение метаданных и бинарного содержимого заявлено, но не определено, какое основание открывает метаданные Evidence и его связи. `evidence.view` описан для содержимого, а отдельного metadata permission нет. | Зафиксировать: метаданные доступны только через уже доступную родительскую запись либо вводится отдельное permission; отдельно определить листинг/поиск Evidence. |
| ACL-AUD-03 | Evidence attach/link | `evidence.attach_own` описан как добавление Evidence к собственной записи, но физически существуют два разных link-процесса: ContributionInputEvidence и MeasurementEvidence. Не определено, покрывает ли код оба процесса и может ли пользователь прикрепить чужой Evidence или повторно связать его. | Развести upload/create Evidence, link к ContributionInput и link к MeasurementRecord; определить owner/project checks и допустимые роли для каждого действия. |
| ACL-AUD-04 | AuditEvent read | AuditEvent записывает значимые действия, но permission на просмотр/экспорт журнала и круг читателей не определены. | Определить отдельное право чтения аудита, scope и доступ к denial/context/delegation полям; Platform Operator не должен получать деловой доступ автоматически. |
| ACL-AUD-05 | WorkLog history | Правила дают автору просмотр собственной WorkLogCorrection и её review status, но не задают точное permission-основание для чтения WorkLogRevision и полного correction history; `work_log.view_project` не тождественен own-history access. | Установить точные правила чтения own/project history, включая видимость причин и прежних значений. |
| ACL-AUD-06 | Ledger / correction | `ledger.adjust` указан для корректировки, но не разведены ручное создание корректирующей записи, создание reversal/replacement через LedgerCorrection и системная запись при признании Contribution. Не определено право чтения Correction и её причин. | Зафиксировать команду и permission для каждой операции; system-generated posting должен иметь отдельное доверенное основание, не выдаваемое обычной роли. |
| ACL-AUD-07 | Contribution / Valuation read | Каталог содержит `contribution.recognize` и `valuation.create`, но нет явных read permissions для Contribution и ContributionValuation. | Определить, наследуется ли чтение от Project/Agreement/Review либо нужны отдельные `contribution.view` / `valuation.view`; отдельно ограничить поля/историю, если требуется. |
| ACL-AUD-08 | Workspace role administration | Есть `workspace.member.manage`, но не указано явно, включает ли он назначение/отзыв WorkspaceRoleAssignment; отдельного `workspace.role.assign` нет. | Уточнить полный набор операций, допустимые роли и запрет повышения собственных полномочий. |
| ACL-AUD-09 | Project role administration | `project.role.assign` и `project.participant.manage` существуют, но границы управления участником, статусом/выходом, приглашением и назначением/отзывом ролей не сведены в таблицу команд. | Разложить CRUD/lifecycle операции и определить, какие требуют обоих permissions; сохранить коллективное правило Founder. |
| ACL-AUD-10 | Archive / restore / retention | `project.archive` покрывает архивирование, но восстановление, экспорт, retention и административное архивирование не имеют явной ACL-матрицы. | Определить restore/export и retention principal/role, audit trail и запрет физического удаления исторических фактов. |
| ACL-AUD-11 | Role → permission mapping | Сам физический документ правильно не выводит права из названия роли, однако конкретный mapping базовых ролей к permission-кодам отсутствует. Матрица ролей содержит «условно» и не является исполняемой конфигурацией. | Утвердить seed mapping для Workspace Administrator, Founder, Project Manager, Contributor, Reviewer, Observer; Platform Operator оставить без деловых permissions по умолчанию. |
| ACL-AUD-12 | Own-read semantics | Для некоторых own-операций (WorkLog, ContributionInput, Ledger) есть `*_own`, но нет полного перечня читаемых собственных сущностей/истории и условий после выхода из Project. | Зафиксировать, какие own-read права действуют только при активном ProjectParticipant и как это согласуется с ACL-05 (после выхода исторический доступ прекращается). |

**Вывод аудита**
1. Permission catalog синхронизирован на уровне кодов, а ACL-01…ACL-11 описывают важные межоперационные ограничения.
2. Это ещё не полная ACL-матрица: отсутствует конкретный role→permission seed mapping и остаются перечисленные пробелы в lifecycle/read операциях.
3. Нельзя считать отсутствие отдельного permission ошибкой автоматически: часть операций может быть системной или покрываться родительским доступом. Но это должно быть явно записано для каждой команды, а не оставлено на усмотрение реализации.
4. Никакие новые permission-коды и полномочия в этом аудите не утверждены; перечислены вопросы для согласования.
5. Реальные endpoint/command ACL tests невозможны до реализации команд и DDL; текущая проверка документальная.

**Следующий этап ACL-аудита:** составить полный реестр команд по всем 51 MVP-таблицам (read/list/create/update/status transition/archive/correct/link/upload), для каждой указать permission, субъект/объект, scope, self/conflict rules, delegation, audit и системный/пользовательский характер. Затем предложить пользователю варианты закрытия ACL-AUD-01…ACL-AUD-12. До этого ACL не считать закрытым.
