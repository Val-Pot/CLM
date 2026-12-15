# CLM — Реестр решений физической модели MySQL

**Статус:** рабочий реестр, редакция 0.1  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB  
**Назначение:** собрать решения, без которых нельзя утвердить Physical ER и перейти к DDL. Ни одно предложение ниже не считается согласованным только потому, что оно записано в этом реестре.

## 1. Решения, влияющие на предметную модель

| ID | Вопрос | Варианты / последствия | Рабочая рекомендация | Статус |
|---|---|---|---|---|
| PD-01 | Как задаётся balance_type для LedgerEntry? | Добавить поле в LedgerEntry; либо хранить неизменяемое версионируемое соответствие entry_type → balance_type; либо разрешить одной записи влиять на несколько balance_type через отдельную связь | Если одна LedgerEntry относится ровно к одному остатку — явный balance_type snapshot в LedgerEntry проще и надёжнее. Если один entry распределяется по нескольким остаткам — отдельная allocation relation. Это меняет логическую ER и требует согласования | USER DECISION |
| PD-02 | Допускаются ли одновременно quantity/unit и amount/currency в LedgerEntry? | Взаимоисключающие формы или оба набора в одной записи | Логическая формулировка «количественные и денежные значения не смешиваются» склоняет к взаимоисключению; рекомендуемый CHECK — ровно одна форма, если не существует реального сценария одновременной записи | USER CONFIRMATION |
| PD-03 | Как трактовать applied_weight у NOT_ELIGIBLE без активного VotingWeightAssignment? | NULL, 0 или отсутствие записи в snapshot | Если снимок содержит всех рассматриваемых участников и applied_weight обязателен, использовать 0 как «вес не применён»; NOT_ELIGIBLE всё равно исключён из числителя и знаменателя. Если в snapshot входят только участники с назначенным весом, нужна другая модель допуска | USER DECISION |
| PD-04 | Как физически хранить AgreementTerm.value? | Универсальный TEXT/JSON; типизированные колонки; subtype tables по term_type | Не делать универсальный JSON единственным источником договорных значений. Сначала закрыть каталог term_type; затем выбрать typed columns или subtype tables для расчётно значимых типов | USER / DOMAIN REVIEW |
| PD-05 | Какие временные типы у ResourceProvision и MethodVersion? | DATE для календарной даты; DATETIME(6) для момента | Выбирать по смыслу каждого поля. AgreementVersion и IPProvision rights dates уже зафиксированы как DATE. Не переводить календарные даты в timestamps без необходимости | USER CONFIRMATION |

| PD-06 | Как фиксировать approval provenance GovernancePolicy? | GovernancePolicy хранит версию/status, но логическая ER не содержит явной ссылки на GovernanceDecision, которым одобрена новая версия | Сначала проверить, достаточно ли AuditEvent + статусного перехода. Если для аудиторского воспроизведения нужен точный указатель, добавить nullable approved_by_decision_id / approval reference только после изменения логической ER | USER / DOMAIN REVIEW |
| PD-07 | Включать ли ResourceProvision и IPProvision в MVP и какие у них атрибуты? | Сейчас в логической ER есть только 0..1 отношения на общей диаграмме; самостоятельные определения сущностей и атрибутов отсутствуют | Либо определить сущности/атрибуты/lifecycle в логической ER, либо исключить их из MVP до подтверждения. Физические поля текущего черновика — гипотезы, DDL запрещён | USER / DOMAIN REVIEW |

| PD-08 | Как трактовать valid_from/valid_to у GovernancePolicy? | Действующая версия по моменту времени; возможна заранее запланированная публикация новой версии | DATETIME(6) UTC для абсолютного момента вступления в силу; интервалы полуоткрытые [valid_from, valid_to), предыдущая версия закрывается на границе публикации новой. Подтвердить допустимость заранее запланированных пересекающихся/будущих версий | USER CONFIRMATION |

| PD-09 | Как применять профиль и valuation_required к Contribution с несколькими источниками? | Contribution может объединять ContributionInput с разными ProfileAssignment и AgreementContributionRule, а ContributionValuation относится к Contribution целиком | Консервативный вариант: разрешать valuation только если все source inputs имеют FULL; обязательность определять по согласованному правилу всех source AgreementContributionRule. Если правила источников конфликтуют, признание/valuation блокируется до отдельного решения. Подтвердить или выбрать другую модель | USER / DOMAIN REVIEW |

| PD-10 | Что хранит GovernanceVote.vote_value? | В логике фигурируют vote_status ACTIVE/WITHDRAWN и vote_value ACTIVE/ABSTAIN, но подсчёт победителя требует идентификатора выбранного варианта из options | Рекомендация: vote_value хранит option_id/key либо ABSTAIN; vote_status отдельно ACTIVE/WITHDRAWN. Для кворума ACTIVE + (option key или ABSTAIN). Если ACTIVE — самостоятельное значение vote_value, потребуется отдельное поле выбранного варианта | USER / DOMAIN REVIEW |

## 2. Технические решения перед DDL

| ID | Вопрос | Рабочая рекомендация | Что требуется |
|---|---|---|---|
| PT-01 | UUID и BINARY(16) byte order | UUIDv7 в каноническом RFC byte order; не применять time-part swapping поверх UUIDv7 | Подтвердить UUIDv7 либо UUIDv4; зафиксировать единый codec в приложении и миграциях |
| PT-02 | Точность DECIMAL | Отдельные p/s для WorkLog quantity, included_quantity, ContributionInputValue, MeasurementRecord, allocations, valuation, Ledger, voting weight | Указать диапазоны, максимальную точность, scale и правила округления; не выбирать одну точность для всех смыслов |
| PT-03 | WorkLogCorrection lock registry | Предпочтителен typed FK вариант или гибрид, сохраняющий FK на каждый resource type; общий Project anchor остаётся короткоживущим serialization lock | Утвердить whitelist ресурсов closure и выбрать общий polymorphic registry, typed lock table или набор typed tables |
| PT-04 | JSON schema/version | Для каждого JSON поля определить schema version, root type, обязательные ключи и правила обратной совместимости | Подготовить схемы для parameters_json, AgreementTerm.parameters, GovernancePolicy.decision_rules, GovernanceDecision.options/result и WorkLogRevision.previous_values |
| PT-05 | Каталоги кодов | Не использовать MySQL ENUM; использовать VARCHAR + CHECK либо справочники | Зафиксировать полный список кодов и правила добавления/устаревания для статусов, ролей, результатов, типов событий и Ledger |
| PT-06 | Balance implementation | SQL VIEW в MVP; cache/snapshot только после измерения производительности и с обязательной сверкой с Ledger | Подтвердить отсутствие потребности в cache на старте |
| PT-07 | Evidence checksum и upload limits | Один фиксированный алгоритм checksum, MIME allowlist, максимальный размер и единая нормализация URI/key | Выбрать алгоритм и лимиты; не принимать MIME/size от клиента как доверенные |
| PT-08 | Governance random draw | CSPRNG с фиксированными algorithm_id/version, каноническим порядком candidates и сохраняемым seed/протоколом | Утвердить механизм энтропии и воспроизводимости; отдельно оценить риск предсказуемости/манипуляции seed |
| PT-09 | Audit retention и append-only | Запрет UPDATE/DELETE для приложения, отдельный DB principal/trigger; retention не должен разрушать обязательную историю | Установить срок хранения, архивирование и роль, имеющую право на retention operations |
| PT-10 | Deployment и migrations | MySQL 8.4 LTS, InnoDB, forward-only migrations, автоматизированные backup/PITR и одинаковая major/minor линия в CI/production | Уточнить hosting/topology, migration runner, backup policy и необходимость переноса существующих данных |

## 3. Решения, которые уже закрыты логической моделью

- P-01 ContributionSource allocation: количественное/денежное основание обязательно ссылается на конкретный ContributionInputValue через nullable FK contribution_input_value_id; качественное основание оставляет value FK, allocated_value и unit равными NULL; сумма allocated_value по ContributionSource, чьи родительские Contribution имеют status=ACTIVE, не превышает исходное value; проверка транзакционная с блокировкой ContributionInputValue. Исторические SUPERSEDED/WITHDRAWN версии не входят в текущую сумму.
- Profile compatibility для каждого ContributionInput проверяется по его ProfileAssignment, а не по текущему Project profile. Однако сочетание нескольких source inputs с разными профилями/rules при создании ContributionValuation остаётся открытым решением PD-09.
- AgreementVersion.valid_from / valid_to — календарные DATE, явно согласованные сторонами.
- IPProvision.rights_start_date / rights_end_date — DATE.
- GovernanceRandomDraw: не более одной жеребьёвки на один завершённый round_no; round либо снимает вариант, либо выбирает победителя.
- GovernanceVote разделяет vote_status (ACTIVE/WITHDRAWN) и vote_value (выбор/ABSTAIN), но точное значение vote_value требует подтверждения (PD-10).
- IPProvision.rights_start_date / rights_end_date — DATE.
- WorkLogMeasurement: M:N; UNIQUE(work_log_id, measurement_record_id); NULL included_quantity означает полное включение WorkLog только в одну MeasurementRecord; сумма частичных included_quantity по WorkLog не превышает WorkLog.quantity.
- WorkLogRevision.previous_values содержит только значения изменяемых полей, достаточные для восстановления состояния до изменения.
- Balance — производное представление, не самостоятельный журнал.
- Review lifecycle хранится в WorkLogCorrection; отдельной бизнес-таблицы WorkLogCorrectionReview нет.
- WorkLogCorrectionReviewItem использует шесть typed source/replacement FK групп и stage-level items.
- GovernanceRandomDraw: не более одной жеребьёвки на один завершённый round_no; round либо снимает вариант, либо выбирает победителя.
- Один GovernanceDecision допускает не более одной GovernanceRandomDraw на round_no: раунд либо снимает вариант, либо выбирает победителя.
- Все review и связанные downstream write commands используют общий краткоживущий Project serialization anchor; постоянные review locks действуют только на dependency closure.
- DDL и миграции не создаются до утверждения Physical ER.

## 4. Порядок закрытия

1. Сначала решить PD-01…PD-05, поскольку они влияют на логический смысл и состав колонок.
2. Затем закрыть PT-01…PT-10 и зафиксировать технические соглашения.
3. После этого обновить поколоночные спецификации и матрицу целостности.
4. Провести повторную сверку всех 53 base tables, candidate keys, FK, CHECK, generated keys, индексов, history и транзакций.
5. Представить Physical ER на утверждение.
6. Только после явного утверждения создавать MySQL DDL, forward-only migrations и интеграционные тесты.
