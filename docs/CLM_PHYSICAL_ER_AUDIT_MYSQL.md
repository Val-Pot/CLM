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
- Все 47 исходных permission-кодов физической ACL-спецификации совпадали с каталогом доступа.
- Scope разделён на WORKSPACE и PROJECT; Workspace membership не даёт Project access.
- Делегированная регистрация ContributionInput требует отдельного `contribution_input.create_for_other`, действующей Delegation, object/project/time scope и аудита фактического actor.
- Приёмка, verification, recognition, valuation и Ledger adjustment разделены; самоприёмка запрещена.
- Доступ к бинарному содержимому Evidence отделён от доступа к родительской записи.
- Индивидуальные голоса защищены отдельным permission; агрегированный результат доступен отдельно.
- WorkLogCorrection review не расширяет stage permissions; downstream-команды блокируются на dependency closure.
- AuditEvent append-only; actor/delegation provenance обязателен.

**Решение пользователя: все ACL-AUD-01…ACL-AUD-12 приняты целиком.** Утверждённые правила и новые permissions перечислены в разделе 17.4 физической ACL-спецификации. Это закрывает предметные варианты аудита, но не означает, что полная матрица команд для всех 51 MVP-таблиц уже проверена или что ACL реализован и протестирован.

**Оставшаяся работа**
1. Составить полный реестр команд по всем 51 MVP-таблицам: операция, permission, субъект/объект, scope, self/conflict rules, delegation, audit, system/user origin.
2. Проверить role→permission seed mapping на соответствие существующим ролям и permission-кодам; выполнить seed validator.
3. Сверить logical access model с принятыми уточнениями и физической спецификацией.
4. После появления реализации выполнить ACL negative/positive tests; до DDL исполняемые MySQL ACL tests не запускались.



### 2.15. Первый пооперационный проход ACL: Identity / Workspace / Project

Подготовлен отдельный реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md`. Первый проход охватывает все 14 таблиц группы Identity / Workspace / Project:
`users`, `workspaces`, `workspace_members`, `workspace_roles`, `workspace_role_assignments`, `workspace_role_permissions`, `projects`, `project_participants`, `project_roles`, `project_role_assignments`, `project_role_permissions`, `permissions`, `delegations`, `audit_events`.

Для каждой таблицы перечислены команды lifecycle/read, permission или доверенное системное основание, actor/subject, scope, self/conflict/delegation rules и audit/system character.

**Выявленные блокеры, которые нельзя закрывать предположениями:**
- `workspace.create` отсутствует; основание создания Workspace не определено.
- Изменение Workspace metadata и Workspace lifecycle не имеют явной ACL-команды/permission.
- `project.create` отсутствует; `project.manage` в Access Model явно покрывает WorkItem, но не создание Project.
- Изменение Project metadata и status transitions не определены; нельзя автоматически расширять `project.manage`.
- User provisioning, профиль, деактивация, восстановление и retention должны быть согласованы с отдельным Auth/Identity контуром.
- Чтение/листинг Delegation требует точного круга читателей; до этого действует минимальная видимость для delegator/delegate и субъектов с `delegation.manage`.
- В логической модели не найден нормативный перечень фактических `workspace_roles.code` и `project_roles.code`; полную seed mapping нельзя безопасно материализовать без этих кодов.
- Consultant присутствует в базовых ролях, но ACL-AUD-11 не задаёт ему автоматический grant; до явного назначения права не выдаются.

**Синхронизация моделей:** принятые ACL-AUD-01…12 дополнены в `CLM_ACCESS_MODEL.md` и `CLM_ER_MODEL.md`. В логическую модель внесены семь новых permission codes и уточнение cross-scope `audit.view`; новые бизнес-сущности и таблицы не добавлялись.

**Статус:** 14/14 таблиц первого сегмента имеют документированный первый проход команд. Это не означает, что все вопросы закрыты: W-01…W-03, P-01…P-03, U-01, D-01, R-01/R-02 остаются открытыми. Для листингов/чтения, где старые документы не дают отдельной команды, реестр отмечает основание как предварительное и требует проверки против фактических пользовательских сценариев.

Исполняемые ACL-тесты и MySQL DDL не запускались и не создавались. Physical ER остаётся неутверждённой.


### 2.16. Второй проход ACL: Project Decisions и Process Profiles

Реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` дополнен командами для четырёх таблиц:
- `project_decisions`;
- `project_decision_participants`;
- `project_process_profile_versions`;
- `contribution_input_profile_assignments`.

Подтверждены действующие основания:
- ProjectDecision: `project.decision.create`, `project.decision.view`, `project.decision.acknowledge`;
- ProjectProcessProfileVersion: `project.process_profile.view`, `project.process_profile.manage`;
- начальная ProfileAssignment — системная часть создания ContributionInput; явный перевод — `project.process_profile.manage`.

Зафиксированы неизменяемость обычного ProjectDecision и опубликованной ProfileVersion, self-only acknowledgement, запрет автоматического перевода существующих ContributionInput при публикации новой версии профиля и атомарность смены ProfileAssignment.

Открытый вопрос: изменение состава ProjectDecisionParticipant после фиксации решения. До отдельного решения участники считаются снимком при создании ProjectDecision; acknowledgement может менять только сам участник.

**Итого:** документированный пооперационный проход охватывает 18/51 предметных таблиц. Для этих 18 таблиц это документальный аудит, не реализационные ACL-тесты. DDL не создавался.


### 2.17. Третий проход ACL: Agreements, Types и Methods

Реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` дополнен восемью таблицами:
`agreements`, `agreement_parties`, `agreement_versions`, `agreement_terms`, `contribution_types`, `measurement_methods`, `method_versions`, `agreement_contribution_rules`.

Сопоставлены:
- `agreement.create`, `agreement.edit_draft`, `agreement.publish_version`, `agreement.confirm_party`;
- Agreement visibility по AgreementParty либо явно разрешённому Project access (ACL-06);
- immutable published AgreementVersion/AgreementTerm/AgreementContributionRule;
- создание и подтверждение только собственной AgreementParty;
- проверка совместимости AgreementContributionRule с ContributionType, MethodVersion и ProjectProcessProfileVersion.

Новые permission-коды для этого сегмента не добавлялись.

Открытые вопросы:
- A-01: полный Agreement status lifecycle, включая закрытие/отмену, не определён; `agreement.edit_draft` не расширяется автоматически на произвольные переходы.
- M-01/M-02: владелец и полномочия на изменение глобальных справочников ContributionType, MeasurementMethod и MethodVersion не определены. Проектные permissions не дают права менять общие каталоги.

**Итого:** пооперационный документальный проход охватывает 26/51 предметных таблиц. DDL и исполняемые ACL tests не запускались.


### 2.18. Четвёртый проход ACL: WorkLog, ContributionInput, Measurement и Evidence

Реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` дополнен 12 таблицами:
`work_items`, `work_logs`, `work_log_revisions`, `work_log_corrections`, `work_log_correction_review_items`, `contribution_inputs`, `contribution_input_values`, `measurement_records`, `work_log_measurements`, `evidence`, `contribution_input_evidence`, `measurement_evidence`.

Зафиксированы:
- `project.manage` для WorkItem;
- own WorkLog create/edit/cancel/correct с разными permissions и атомарной Revision/Correction;
- review lifecycle через `contribution.review.view/work/close` плюс stage-specific permissions;
- ContributionInput own/for_other с Delegation и раздельным submitted_by_user_id;
- InputValue как часть Input create/read;
- MeasurementRecord через `measurement.create/view`, immutable superseding и атомарный полный WorkLogMeasurement link set;
- Evidence upload, metadata, binary read и два независимых процесса attach.

Открытые вопросы:
- CI-01: edit/cancel уже отправленного ContributionInput;
- CI-02: исправление ContributionInputValue после создания/использования;
- E-01: должен ли uploader автоматически иметь `evidence.view` для собственного файла;
- E-02/E-03: полномочия и правила unlink для ContributionInputEvidence и MeasurementEvidence.

Для этих пробелов deny-by-default; дополнительные permissions не выдумывались. Проверка документальная; MySQL DDL и ACL tests не выполнялись.

**Итого:** документальный ACL-проход охватывает 38/51 предметных таблиц.


### 2.17. Третий проход ACL: Agreements, Method catalog, ContributionInput и MeasurementRecord

Реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` дополнен 11 таблицами:
`agreements`, `agreement_parties`, `agreement_versions`, `agreement_terms`, `contribution_types`, `agreement_contribution_rules`, `measurement_methods`, `method_versions`, `contribution_inputs`, `contribution_input_values`, `measurement_records`.

Подтверждены разделения:
- Agreement create/edit/publish/party confirmation: `agreement.create`, `agreement.edit_draft`, `agreement.publish_version`, `agreement.confirm_party`.
- ContributionInput own/delegated/project read: `contribution_input.create_own`, `contribution_input.create_for_other` + действующая Delegation, `contribution_input.view_own`, `contribution_input.view_project`.
- MeasurementRecord create/read: `measurement.create`, `measurement.view`, с проверкой AgreementRule, закреплённого ProfileVersion, MethodVersion, dependency closure и блокировок.
- AgreementTerm сохраняет PD-04; опубликованные AgreementVersion и их условия неизменяемы.
- Raw ContributionInput без AgreementRule допускается только как регистрация факта; downstream stages запрещены до явного применимого правила.
- Значения ContributionInput наследуют видимость parent Input; отдельные write/delete права не подразумеваются.

Выявлены открытые ACL gaps:
- Agreement lifecycle (archive/close и досрочное прекращение версии);
- управление справочниками ContributionType и MeasurementMethod/MethodVersion;
- редактирование/отмена ContributionInput и коррекция ContributionInputValue;
- полномочия и процедура пересмотра MeasurementRecord.

Эти операции не выводятся из create permissions; до отдельного решения действует deny-by-default. Исполняемые ACL-тесты и MySQL DDL не запускались/не создавались.

**Итого:** документированный первый проход охватывает 29/51 предметных таблиц. Physical ER остаётся неутверждённой.


### 2.18. Четвёртый проход ACL: WorkLog, correction review и Evidence

Реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` дополнен 9 таблицами:
`work_items`, `work_logs`, `work_log_revisions`, `work_log_corrections`, `work_log_correction_review_items`, `work_log_measurements`, `evidence`, `contribution_input_evidence`, `measurement_evidence`.

Подтверждены:
- WorkItem управляется через `project.manage`.
- WorkLog create/edit/cancel/correct/read разделены между `work_log.create_own`, `work_log.edit_own`, `work_log.cancel_own`, `work_log.correct_own`, `work_log.view_project`; собственное чтение действует только при активном участии.
- Revision — системная неизменяемая история изменений WorkLog до downstream lock.
- WorkLogCorrection и review — отдельный workflow: `contribution.review.view/work/close`; он не выдаёт stage-specific полномочий.
- WorkLogMeasurement создаётся системно в составе `measurement.create`; после фиксации MeasurementRecord link set immutable, пересмотр создаёт новый полный набор.
- Evidence upload/content/attach разделены: `evidence.upload`, `evidence.view`, `evidence.attach_own`, `measurement.evidence.attach`. Метаданные видны через разрешённый parent object, общего самостоятельного каталога нет.

Открытые ACL gaps:
- E-01 — редактирование Evidence metadata;
- E-02/E-03 — отвязка Evidence от ContributionInput/MeasurementRecord и условия сохранения provenance;
- отдельное основание для привязки Evidence к чужому ContributionInput не выводится из Delegation на создание Input;
- конфликт интересов при назначении Reviewer на WorkLogCorrection требует точного правила.

Эти пробелы отмечены как deny-by-default; DDL и исполняемые ACL-тесты не создавались/не запускались.

**Итого:** документированный пооперационный проход охватывает 38/51 предметных таблиц. Physical ER остаётся неутверждённой.


### 2.19. Пятый проход ACL: Verification, Acceptance, Contribution и Ledger

Реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` дополнен 8 таблицами:
`verification_records`, `acceptances`, `contributions`, `contribution_sources`, `contribution_valuations`, `balance_types`, `contribution_ledger_entries`, `contribution_ledger_corrections`.

Подтверждены разделения:
- Verification: `contribution_input.verify`; не равна Acceptance и не создаёт Contribution.
- Acceptance: `acceptance.decide`; самоприёмка запрещена, делегирование приёмки в MVP не поддерживается.
- Contribution recognition/revision/withdrawal: `contribution.recognize`; исторические версии неизменяемы.
- ContributionSource allocations — системная часть recognition; видимость наследуется от Contribution и разрешённых Input.
- Valuation create/revision/withdrawal: `valuation.create`; все source Input должны иметь исторический FULL ProfileAssignment, а valuation_required по всем source rules должно совпадать.
- Первичная Ledger posting — системная часть `contribution.recognize`; произвольный CRUD LedgerEntry запрещён.
- Ledger read разделён на `ledger.view_own` и `ledger.view_project`; Correction read наследуется от Ledger.
- LedgerCorrection — единственный пользовательский путь корректировки через `ledger.adjust`; полный reversal обязателен, replacement optional; исправляется только текущая effective leg.

Открытый вопрос L-01: владелец справочника BalanceType и его catalog permission. Также логическая модель не устанавливает универсальный запрет self-verification; эта политика должна быть определена Project/Agreement rules, тогда как self-acceptance запрещена безусловно.

**Итого:** документированный пооперационный проход охватывает 46/51 предметных таблиц. Balance — SQL VIEW, не отдельная предметная таблица. Исполняемые ACL-тесты и MySQL DDL не создавались/не запускались.


### 2.20. Завершён пооперационный ACL-инвентарь предметных таблиц MVP

Реестр `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` дополнен последними шестью Governance-таблицами:
`governance_policies`, `voting_weight_assignments`, `governance_decisions`, `governance_electorate_entries`, `governance_votes`, `governance_random_draws`.

Зафиксированы:
- подготовка и публикация GovernancePolicy через `governance.policy.manage`, с обязательной ссылкой на закрытое положительное GovernanceDecision по ранее действовавшей Policy;
- назначение/изменение/отзыв веса через `governance.weight.assign`; открытый electorate snapshot не меняется при последующем изменении веса;
- создание/открытие/просмотр/досрочное закрытие/продление Decision через `governance.decision.create/view/close/extend`;
- формирование electorate snapshot и random draw как системные атомарные операции;
- подача/изменение/отзыв только собственного голоса через `governance.vote.cast` и только для ELIGIBLE participant;
- просмотр чужих индивидуальных голосов исключительно через `governance.vote.view_individual`; агрегированный результат доступен через `governance.decision.view`;
- неизменяемость vote versions, electorate snapshot, исходных options и Draw protocol.

**Итог по охвату:** ACL command matrix теперь документирует операции для всех 51/51 предметных таблиц MVP. BALANCE — SQL VIEW; BALANCE_TYPES — supporting reference catalog вне предметного счёта; Review Lock Registry — техническая таблица вне предметного счёта.

**Оставшиеся явно отмеченные ACL-вопросы:** W-01…W-03, P-01…P-03, U-01, D-01, R-01/R-02, A-01/A-02, C-01, M-01/M-02/M-03, I-01/I-02/I-03, M-04, E-01/E-02/E-03, L-01, G-01 и отдельное правило self-verification/reviewer conflict. Их нельзя закрывать предположениями. Следующий этап аудита — разрешение этих вопросов, полная сверка role.code → permission seed mapping, затем проверка каждой ACL-команды на отсутствие пропусков и конфликтов с транзакционными правилами.

**Статус реализации:** ACL runtime/tests не реализовывались и не запускались; MySQL DDL не создавался. Завершён документальный инвентарь, а не коммерческая/техническая приёмка ACL. Physical ER не утверждена.


### 2.21. Контроль полноты и устранение дублирования ACL-матрицы

После завершения инвентаря выполнена автоматизированная сверка разделов `CLM_ACL_COMMAND_MATRIX_MVP.md` с каталогом `CLM_PHYSICAL_ER_CATALOG_MYSQL.md`:
- в физическом каталоге — 52 таблицы/строки;
- 51 предметная таблица MVP;
- 1 supporting reference table `balance_types`, не входящая в предметный счёт;
- в ACL-матрице — ровно 52 уникальных табличных раздела;
- отсутствующие таблицы — 0;
- лишние табличные разделы — 0;
- повторяющиеся разделы — 0 после очистки.

При проверке обнаружены дублированные блоки разделов Agreement и WorkLog/Evidence; они удалены, сохранена единая последовательная версия разделов 2.1–2.52. Содержимое сохранённых разделов проверено по именам таблиц каталога.

Уточнение промежуточного счёта в разделе 2.19: там было указано 46/51, поскольку в число включили supporting reference `balance_types`. Правильный предметный счёт на тот момент — 45/51; итоговый результат раздела 2.20 — 51/51 предметная таблица — остаётся верным.

Эта проверка подтверждает полноту покрытия по таблицам, но не доказывает полноту всех команд/полей/ACL-переходов и не заменяет последующую проверку seed mapping, conflict rules и runtime tests.


### 2.22. Проверка ссылок на permission codes и provenance role catalog

Выполнена сверка dot-separated permission references из ACL command matrix с кодами, перечисленными в `CLM_ACCESS_MODEL.md`:
- все используемые матрицей permissions имеют описание/основание в Access Model;
- `workspace.create` встречается только как явно обозначенный отсутствующий permission (GAP W-01), не как действующее право;
- не обнаружено использование неописанных permission codes в качестве разрешённого основания команды;
- устаревшие/отложенные коды `contribution.view`, `valuation.view`, `evidence.metadata.view`, `work_item.manage` не используются как grants матрицы.

Проверена историческая SQLite migration `db/migrations/0001_bootstrap.sql`: в ней есть только старые ProjectRole codes FOUNDER, CONTRIBUTOR, REVIEWER. Эти значения относятся к историческому прототипу, не являются нормативным MySQL seed и не закрывают R-01. Коды Project Manager, Observer, Consultant, Workspace Administrator, Platform Operator и все WorkspaceRole codes остаются неподтверждёнными. Переносить старые коды или создавать недостающие без подтверждения нельзя.

Результаты: 52/52 таблицы физического каталога имеют ровно по одному ACL-разделу; 51 из них — предметные таблицы, одна — supporting BalanceType. Отсутствующих/лишних/дублированных табличных разделов нет.


### 2.23. Подготовлен пакет решений по оставшимся ACL gaps

Создан `docs/CLM_ACL_OPEN_DECISIONS.md`. В нём собраны 25 gap IDs из ACL-матрицы и два дополнительных conflict-of-interest вопроса (CO-01/CO-02). Для каждого приведены рекомендуемый вариант и альтернатива.

Ключевые рекомендации:
- создание Workspace — trusted onboarding; создание Project — отдельное `project.create` в Workspace scope;
- Workspace settings и Project metadata — отдельные permissions, не расширять `workspace.member.manage` или `project.manage`;
- Agreement early termination, Workspace archive, ContributionInput correction и Evidence detach — не включать в MVP без отдельного workflow;
- справочники ContributionType, MeasurementMethod/MethodVersion и BalanceType вести через versioned deployment, без пользовательского CRUD;
- ContributionInput и его Values считать immutable после регистрации; MeasurementRecord revision выполнять новой superseding записью по `measurement.create`;
- role codes и seed mapping утвердить отдельно; старые SQLite seed codes не переносить автоматически;
- self-verification и участие автора WorkLogCorrection в собственном review вынесены в отдельные CO-01/CO-02 решения.

Предлагается добавить только три новых permissions сверх уже принятых ACL-AUD-01…12: `workspace.manage`, `project.create`, `project.metadata.manage`. Это предложение не утверждено и не внесено в Access Model/ER.

**Статус:** пакет решений подготовлен для согласования. Неутверждённые команды остаются deny-by-default; Physical ER и DDL не утверждены/не создавались.


### 2.24. Утверждение и синхронизация пакета ACL open decisions

Пользователь утвердил целиком `docs/CLM_ACL_OPEN_DECISIONS.md`, включая все 25 ACL gap IDs и CO-01/CO-02. Решения синхронизированы в:
- `docs/CLM_ACCESS_MODEL.md` — раздел 15;
- `docs/CLM_ACL_COMMAND_MATRIX_MVP.md` — раздел 4;
- `docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md` — раздел 17.5;
- `docs/CLM_ER_MODEL.md` — уточнение VerificationRecord и WorkLogCorrection conflict rules;
- `docs/CLM_ACL_OPEN_DECISIONS.md` — статус пакета изменён на УТВЕРЖДЕНО.

Утверждены три новых permission codes:
- `workspace.manage` — WORKSPACE;
- `project.create` — WORKSPACE;
- `project.metadata.manage` — PROJECT.

Утверждены role codes:
- WorkspaceRole: `WORKSPACE_ADMINISTRATOR`;
- ProjectRole: `FOUNDER`, `PROJECT_MANAGER`, `CONTRIBUTOR`, `REVIEWER`, `OBSERVER`, `CONSULTANT`;
- Project Owner — alias `FOUNDER`;
- Platform Operator — технический principal вне WorkspaceRole/ProjectRole.

Утверждены ограничения: Workspace создаётся trusted onboarding; Workspace archive/close и Project CLOSED status не входят в MVP; Agreement/Policy early termination отсутствует; ContributionInput/Value immutable после регистрации; Evidence metadata/links immutable; catalogs управляются versioned deployment; MeasurementRecord revision — новая запись; self-verification запрещена; автор WorkLogCorrection и владелец исходной WorkLog не могут участвовать в review decisions.

**ACL gap register:** все 25 IDs и два conflict rules закрыты на уровне design decisions. Это не означает, что исполняемая role→permission seed matrix уже создана. Следующий обязательный этап — точное отображение каждого существующего permission на нормативные role codes, проверка scope и подготовка validator/tests. До завершения этого этапа ACL runtime readiness не подтверждена.

**ER impact:** новые permissions и роли не требуют новых предметных сущностей/бизнес-атрибутов. В ER уточнены только серверные инварианты CO-01/CO-02.

**Статус:** MySQL DDL не создавался; миграции, seed и runtime tests не запускались. Physical ER остаётся неутверждённой до завершения полной сверки атрибутов, FK/constraints и ACL implementation design.


### 2.25. Синхронизация permission catalog завершена

Список permissions в разделе 5 `CLM_ACCESS_MODEL.md` и физическом каталоге 17.1 `CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md` сверён автоматически:
- Access Model: 57 уникальных permission codes;
- Physical seed catalog: 57 уникальных permission codes;
- отсутствующие в Access Model: 0;
- лишние в Access Model: 0.

В синхронизированный список входят новые `workspace.manage`, `project.create`, `project.metadata.manage`, а также ранее утверждённые `workspace.role.assign`, `delegation.manage`, `evidence.upload`, `measurement.evidence.attach`, `audit.view`, `project.restore`, `project.export`.

**Остаётся до реализации:** точная таблица role.code → permission grants (seed mapping), validator scope/назначений и исполняемые ACL tests. Нормативные role codes и границы базовых grants уже утверждены, но автоматический seed mapping ещё не создан. Никакой MySQL DDL/seed не создавался.


### 2.26. Подготовлена role → permission seed matrix

Создано проектное предложение `docs/CLM_ROLE_PERMISSION_SEED_MATRIX.md` — распределение всех 57 permission codes по семи нормативным role codes (Workspace Administrator и шесть ProjectRole) с отдельной колонкой Platform Operator как технического principal. Границы R-02 утверждены, но точные AUTO/OWN grants по каждой роли ещё требуют отдельного согласования.

Каждое назначение классифицировано как AUTO (базовый seed grant), OWN (базовый grant с обязательной self-scope проверкой), EXPLICIT (только индивидуальное назначение/Delegation) или отсутствие grant. Platform Operator не получает business grants. Elevated permissions и stage-specific permissions не выдаются автоматически.

Матрица не создаёт новые permission codes, роли, сущности или поля. SQL/JSON seed, scope validator и runtime tests пока не созданы. Следующая проверка — автоматическая сверка 57 codes и scope против каталога, затем тестовые сценарии для каждого AUTO/OWN/EXPLICIT класса.


### 2.27. Подготовлена спецификация seed validator и ACL tests

Создан `docs/CLM_ACL_SEED_VALIDATION_AND_TESTS.md`:
- правила детерминированной/idempotent seed generation;
- проверка role/scope compatibility и BOTH allowlist;
- отдельные проверки AUTO/OWN/EXPLICIT;
- 40 сценариев seed validation и command-level authorization;
- требования к CO-01/CO-02, Delegation, own-scope, Project isolation и отрицательным side effects.

Проверки пока специфицированы, но не исполнялись. Реализация validator, SQL/JSON seed и runtime tests остаётся следующим техническим этапом.


### 2.28. Добавлен статический валидатор матрицы

Добавлены:
- `tools/acl/validate_seed_matrix.py` — статическая проверка документационных источников;
- `tests/acl/test_seed_matrix.py` — unit tests валидатора.

Независимая структурная сверка содержимого через GitHub API подтвердила: 57 строк матрицы, 57 уникальных permission codes каталога, полное совпадение множеств, 40 последовательных тестовых IDs ACL-SEED-001…040, корректное число ячеек матрицы и отсутствие обнаруженных scope violations. Python unit tests и CI ещё не запускались; этот результат не следует трактовать как PASS исполняемого валидатора.



## 12. Post-audit delta: Reviewer assignment history

После завершения первоначального аудита 51-table catalog добавлена новая логическая сущность WorkLogCorrectionReviewerAssignment по REV-01.

- Предметный MVP catalog теперь содержит 52 таблицы; новая таблица — `work_log_correction_reviewer_assignments`.
- Logical ER содержит assignment history relation к WorkLogCorrection и двум ProjectParticipant roles (назначенный Reviewer и назначивший Actor).
- Поколоночная WorkLog/Review спецификация содержит candidate columns, generated active key, CHECK, indexes и транзакционные guards.
- ACL command matrix описывает назначение, отзыв и замену; FND-01/REV-01 constraints отражены в ACL manifest.
- Первоначальные результаты 51/51 в разделах 1–11 остаются историческим снимком на дату того аудита. Они не утверждают поатрибутную проверку новой 52-й таблицы.
- Новая таблица требует отдельной проверки FK, generated UNIQUE semantics, same-Project consistency и concurrency tests. DDL не создавался; Physical ER в целом не утверждена.


## 14. Reviewer assignment — физическая same-Project проверка

Проверены существующие физические опоры:
- project_participants уже содержит project_id и candidate UNIQUE(project_id, project_participant_id);
- project_role_assignments ссылается на ProjectParticipant, поэтому принадлежность role assignment к Project наследуется через participant;
- work_logs содержит project_participant_id, но исходная редакция не имела project_id;
- work_log_corrections ссылалась на source/replacement WorkLog без project-scoped candidate key;
- reviewer assignment имела три независимых FK и потому не гарантировала, что Correction, reviewer, assigner и revoker принадлежат одному Project.

**Вывод:** независимые FK недостаточны. Предложена цепочка composite FK через явный project_id в work_logs, work_log_corrections и reviewer_assignments. Дизайн добавлен в поколоночную спецификацию и матрицу целостности как candidate; PT-11 обновлён. Это намеренная денормализация scope key с декларативной проверкой FK.

**Lock review:** Reviewer lifecycle требует Project anchor → Correction(s) sorted by PK → ProjectParticipant → ProjectRoleAssignment. Изменение membership/role не должно блокировать participant/role раньше связанных Correction assignments. Порядок PT-03 для downstream dependency closure остаётся отдельным; единый combined order для команды, одновременно затрагивающей оба агрегата, ещё требует проверки.

**Concurrency acceptance scenarios:** 10 сценариев добавлены в матрицу целостности. Это спецификация будущих интеграционных тестов, а не результаты исполнения.

**Не выполнено:** MySQL 8.4 DDL test, Python tests, runtime authorization tests, concurrency/deadlock tests, CI. DDL и миграции не создавались. PT-11 остаётся candidate.


## 15. Закрытие combined lock order PT-03 + Reviewer lifecycle

Ранее открытый вопрос об объединении PT-03 dependency closure order и Reviewer lifecycle order закрыт в документации и ACL manifest.

Зафиксирован единый порядок:
Project anchor → PT-03 typed resources → WorkLogCorrection → ReviewerAssignment → ReviewItem → ReviewLockRegistry → ProjectParticipant → ProjectRoleAssignment.

Дополнительные правила:
- команда пропускает неиспользуемые классы, но никогда не захватывает более ранний класс после более позднего;
- Reviewer role/membership termination сначала получает Project anchor, затем current-reads affected Correction IDs, блокирует Correction/assignment rows sorted by binary PK, и только затем Participant/RoleAssignment;
- команда, которая одновременно меняет downstream typed resources и Reviewer lifecycle, сначала блокирует PT-03 ресурсы;
- межпроектные команды получают все Project anchors по ascending BINARY(16) project_id до любых дочерних locks;
- deadlock/timeout требует rollback всей транзакции и ограниченного полного retry.

ACL manifest lock_order и JSON Schema синхронизированы. Это закрывает design-level combined-order question; не доказывает отсутствие deadlocks в исполняемой реализации. Runtime MySQL concurrency tests, DB command implementation and CI remain pending.


## 16. Детальная FK / candidate-key сверка WorkLog → Reviewer assignment

Проверена актуальная редакция поколоночных спецификаций ветки `physical/mysql-design` на HEAD `d0d7ac46fd76a2413076b9d9e5fa416a0a3b890b`; сверка документальная, не DDL execution.

### 16.1. Candidate keys цепочки

В документации явно заданы необходимые составные ключи:
- `project_participants`: UNIQUE(`project_id, project_participant_id`);
- `work_items`: UNIQUE(`project_id, work_item_id`);
- `work_logs`: UNIQUE(`project_id, work_log_id`);
- `work_log_corrections`: UNIQUE(`project_id, work_log_correction_id`).

`projects.project_id` является PK. Все project scope / entity ID в рассматриваемой цепочке определены как BINARY(16); текстовая collation и signedness к BINARY не применяются. Фактические типы и определения индексов должны быть подтверждены через SHOW CREATE TABLE после появления DDL.

### 16.2. FK-покрытие

Документированы составные ссылки:
- WorkLog → ProjectParticipant и nullable WorkItem;
- Correction → source WorkLog и nullable replacement WorkLog;
- ReviewerAssignment → Correction, Reviewer ProjectParticipant, assigning ProjectParticipant и nullable revoking ProjectParticipant.

Это обеспечивает декларативную same-Project целостность для указанной цепочки. В ходе сверки обнаружено текстовое расхождение: строка `revoked_by_project_participant_id` в колонковой таблице указывала простой FK, хотя последующие разделы уже требовали composite FK. Строка исправлена на composite FK (project_id, revoked_by_project_participant_id) → project_participants(project_id, project_participant_id). Это синхронизация документации, а не изменение утверждённой физической реализации.

Nullable composite FK корректны при NOT NULL `project_id` и nullable optional ID: MySQL пропускает проверку составного FK, когда nullable компонент равен NULL. Для revocation fields поэтому обязателен CHECK, связывающий NULLability всех трёх полей.

### 16.3. Границы декларативной целостности

- ReviewItem не имеет собственного `project_id`; FK к Correction и typed downstream FK не доказывают сами по себе, что downstream запись принадлежит тому же Project и той же supersedes-цепочке. Это остаётся проверкой domain command / transaction.
- ReviewLockRegistry содержит typed FK и polymorphic resource identity. Равенство `resource_id` typed FK и соответствие `resource_type` проверяются CHECK; полнота dependency closure и Project scope остаются командными инвариантами.
- Active role, membership, Actor identity, полномочия assigner и CO-02 не являются FK-инвариантами и проверяются при назначении и повторно при каждой review decision.
- В рассмотренной цепочке не обнаружена циклическая зависимость FK. Кандидатный порядок создания: projects → project_participants / work_items → work_logs → work_log_corrections → reviewer_assignments → review_items / review_lock_registry.

### 16.4. Generated key, CHECK и уникальность

Для ReviewerAssignment документирован STORED generated `active_correction_id`: correction ID при `revoked_at IS NULL`, иначе NULL; UNIQUE по generated column обеспечивает максимум одно активное назначение на Correction и допускает несколько исторических NULL. CHECK требует all-NULL/all-NOT-NULL для revoked_at / revoked_by / revocation_reason и `revoked_at > assigned_at`.

Механизм согласован на уровне конструкции и документации MySQL 8.4, но его точное CREATE TABLE сочетание не исполнено. Отдельный тестовый план создан: `docs/CLM_MYSQL_84_REVIEWER_SCHEMA_SMOKE_TEST_PLAN.md`.

### 16.5. Результат и оставшиеся gates

- Candidate-key / FK chain: **документально согласована**.
- Расхождение по nullable revoker FK: **исправлено в колонковой спецификации**.
- Nullable composite FK, CHECK enforcement, generated STORED + UNIQUE, RESTRICT behavior: **ожидают исполнения на закреплённом patch MySQL 8.4**.
- Cross-Project negative inserts и positive same-Project inserts: **ожидают DDL smoke test**.
- Reviewer lifecycle races, role-loss races, review-close races и deadlock/retry: **ожидают runtime concurrency tests**.
- Python tests, CI и MySQL DDL в этой работе не запускались; production DDL/migrations не создавались.

PT-11 остаётся: **LOGICAL ENTITY APPROVED; COLUMN/INDEX/FK DESIGN CANDIDATE; DDL PENDING**.


## 17. Актуализация статусов после согласования решений и расширения каталога

Этот раздел является актуальным статусным срезом и имеет приоритет над более ранними промежуточными снимками внутри документа.

### 17.1. Число таблиц

Текущий каталог содержит **53 предметные строки + 1 supporting reference table `balance_types` = 54 строки каталога**. Число 52 относится к предыдущему срезу до добавления `governance_decision_rounds`; по нему завершён предыдущий проход покрытия. Новая строка требует отдельной поколоночной сверки. Review Lock Registry — техническая таблица и отдельно от предметного счёта; `balances` — производный VIEW/optional cache.

### 17.2. Решения, которые уже согласованы

- **PD-04 AgreementTerm:** `HOURLY_RATE` → `rate_amount` + `currency_code`; `RISK_COEFFICIENT` → `risk_coefficient`; CHECK исключает смешанное/частичное заполнение. Открыты только точные DECIMAL precision/range и полный code inventory.
- **PD-05 MethodVersion:** `valid_from` / `valid_to` — DATE, календарный полуоткрытый интервал `[valid_from, valid_to)`; версия неизменяема после использования.
- **PD-08 GovernancePolicy:** будущие версии без пересечений, не более одной действующей Policy на Project; новая версия утверждается по действующей ранее Policy; Decision ссылается на конкретную версию.
- **PD-11:** простые association tables используют supporting `project_id` и composite FK; сложные цепочки обеспечиваются транзакционными командами под Project anchor.
- **PT-03:** typed resource whitelist и глобальный lock order согласованы. Открыты проверка полноты dependency closure и будущие runtime tests, а не выбор архитектуры/порядка.
- **PT-04:** JSON object + `schema_version`, backward-compatible readers; конкретные схемы полей остаются до DDL.
- **PT-05:** VARCHAR+CHECK для малых закрытых кодов; lookup tables для расширяемых бизнес-каталогов. Полный inventory кодов остаётся до DDL.
- **LedgerCorrection:** полное сторно в той же форме и с теми же balance dimensions; replacement необязателен. Матрица entry_type/sign compatibility остаётся обязательным открытым пунктом.
- **PT-11 Reviewer Assignment:** логическая сущность одобрена; column/index/FK design остаётся candidate; DDL и runtime проверки не выполнены.

### 17.3. Остаточные gates перед утверждением Physical ER / DDL

1. Точные DECIMAL precision, scale, ranges, signs и rounding boundaries по семантическим группам.
2. Полный inventory status/action/result/role/permission и BalanceType codes, сверенный с утверждённой ACL seed matrix.
3. Конкретные JSON schemas: root, required keys, types, enums, version compatibility.
4. UUIDv7 BINARY(16) codec и golden test vectors.
5. Полная проверка PT-03 dependency closure против всех downstream write commands.
6. Завершение column/key/FK/CHECK/index audit для 53 текущих предметных строк каталога и supporting `balance_types`, включая отдельную проверку `governance_decision_rounds`.
7. Финализация Ledger entry_type/sign compatibility.
8. Согласование технических параметров retention и deployment environment до production; они не должны блокировать фиксацию бизнес-смысла полей, но остаются operational gates.

**Статус:** Physical ER всё ещё не утверждена. MySQL DDL/migrations не созданы; MySQL 8.4 DDL/concurrency tests не запускались.


## 18. Сверка после расширения логической ER и каталога

Повторная проверка текущих файлов выявила два новых слоя расхождений, которые предыдущие статусы не отражали:

1. В каталоге присутствует `governance_decision_rounds`, но предыдущий audit snapshot и пять поколоночных спецификаций не подтверждают завершённую поатрибутную проверку этой таблицы. Поэтому текущий каталог содержит 53 предметные строки, но документально подтверждённое предыдущее покрытие составляло 52. До закрытия отдельной спецификации нельзя считать её проверенной.
2. Логическая ER содержит `PROJECT_STATUS_TRANSITION`, `SELF_ATTESTATION`, `SHARED_RESULT_ALLOCATION` и `SHARED_RESULT_ALLOCATION_LINE`; эти четыре сущности отсутствуют в текущем физическом каталоге и integrity matrix. Их физическое отображение открыто и должно быть решено до утверждения Physical ER. Они не включаются автоматически в число 53 текущих физических строк.

Итого на данном шаге: **53 предметные строки в текущем каталоге (52 ранее покрытые + 1 ожидает отдельной спецификации), 1 supporting reference table, 4 новые логические сущности с открытым физическим отображением**. Это инвентарный статус документов, не утверждение состава схемы и не результат DDL/test execution.
