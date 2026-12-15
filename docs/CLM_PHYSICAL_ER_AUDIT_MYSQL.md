# CLM — Результат первого аудита Physical ER MySQL

**Статус:** рабочая редакция 0.1; аудит не завершён  
**База сравнения:** логическая ER-модель на ветке `physical/mysql-design`, совпадающая с утверждённой логической редакцией.  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB.  
**Ограничение:** MySQL DDL и MySQL-тестовая БД не создавались. В `db/migrations/0001_bootstrap.sql`–`0004_json_parameters.sql` присутствуют ранние миграции SQLite; это отдельный prototype/legacy контур, не реализация текущей Physical ER MySQL.

## 1. Проверка покрытия

1. В каталоге Physical ER перечислено 53 предметные таблицы MVP.
2. Все 53 имени найдены в пяти поколоночных спецификациях.
3. Техническая Review Lock Registry отдельно обозначена как техническая таблица, а не предметная сущность.
4. Отдельная таблица WorkLogCorrectionReview не добавлена: review lifecycle хранится в WorkLogCorrection, а детализация — в WorkLogCorrectionReviewItem.
5. Balance оставлен производным представлением; предпочтительный стартовый вариант — SQL VIEW.
6. Settlement, Conversion, выплаты и ProjectValuation не добавлены в MVP.

Проверка покрытия подтверждает наличие физических разделов для всех имён таблиц, но сама по себе ещё не доказывает соответствие каждого атрибута и ограничения логической модели. При сверке заголовков ER обнаружено, что RESOURCE_PROVISION и IP_PROVISION присутствуют только в обобщённой ER-диаграмме (кардинальность 0..1), но не имеют самостоятельных определений и перечней атрибутов в логических разделах. Поэтому из 53 таблиц только 51 имеет полноценную поатрибутную логическую основу; две физические спецификации provisions пока являются гипотезами.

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

## 3. Решения и оставшиеся вопросы, блокирующие утверждение Physical ER

### P-01. ContributionSource allocation — ЗАКРЫТО
Сохранено решение: nullable `contribution_input_value_id` с составным FK на пару `(contribution_input_id, contribution_input_value_id)`; количественные/денежные распределения обязаны ссылаться на конкретное значение, качественные — оставляют value-поля NULL. Межстрочная сумма проверяется транзакционно с блокировкой исходного ContributionInputValue.

### P-02. GovernancePolicy approval provenance — НАПРАВЛЕНИЕ СОГЛАСОВАНО
Добавить явный nullable FK `approved_by_decision_id` на GovernanceDecision. Перед DDL синхронизировать атрибут и правило одобрения с логической ER. Публикация версии без подтверждённого одобрения запрещается.

### P-03. applied_weight для NOT_ELIGIBLE — ЗАКРЫТО
Сохранять участника в electorate snapshot и записывать `applied_weight = 0`, если действующего VotingWeightAssignment нет. NOT_ELIGIBLE не входит в числитель и знаменатель подсчёта.

### P-04. Точность DECIMAL — ПРИНЦИП СОГЛАСОВАН
Не использовать FLOAT/DOUBLE. Определять precision, scale, знак, диапазон и округление отдельно для каждой смысловой группы величин. Конкретные p/s и диапазоны остаются параметрами спецификации до DDL.

### P-05. Временная семантика — ПРИНЦИП СОГЛАСОВАН
Выбирать тип по смыслу: календарные даты — DATE; абсолютные моменты — DATETIME(6) UTC. Для GovernancePolicy использовать DATETIME(6) UTC и полуоткрытые интервалы [valid_from, valid_to). AgreementVersion и IPProvision rights dates остаются DATE. ResourceProvision/IPProvision исключены из MVP; для MethodVersion требуется сверка семантики конкретных полей.

### P-06. Lock registry — АРХИТЕКТУРА СОГЛАСОВАНА
Использовать гибрид: краткоживущий Project serialization anchor плюс typed FK для ресурсов dependency closure. До DDL определить полный whitelist ресурсов, deterministic lock order, DB command boundary и deadlock/retry strategy.

### P-07. Governance random draw — ЗАКРЫТО
Не более одной жеребьёвки на завершённый round_no; UNIQUE(governance_decision_id, round_no). Раунд либо снимает вариант, либо выбирает победителя.

### P-08. Append-only и audit retention — ПРИНЦИП СОГЛАСОВАН
Приложение не переписывает и не удаляет исторические факты. Допускаются только явно перечисленные lifecycle updates (например, закрытие интервала и допустимый статусный переход). Retention выполняется отдельной административной процедурой/ролью; сроки хранения и архивирования остаются открытыми.

### P-09. balance_type в LedgerEntry — ЗАКРЫТО
Хранить отдельное поле `balance_type` в LedgerEntry с FK на справочник типов баланса. Не выводить balance_type через entry_type.

### P-10. ResourceProvision и IPProvision — ЗАКРЫТО ДЛЯ MVP
Исключить обе сущности из MVP и физического каталога; сохранить как DEFERRED до появления подтверждённых требований. Не создавать для них DDL.

### P-11. Profile/valuation для Contribution с несколькими источниками — ЗАКРЫТО
ContributionValuation разрешена только если все source ContributionInput имеют профиль FULL. Обязательность valuation определяется согласованными AgreementContributionRule всех источников; при конфликте правил операция блокируется. Проверять исторический ProfileAssignment каждого источника, не текущий Project profile.

### P-12. GovernanceVote.vote_value — ЗАКРЫТ
`vote_value` хранит стабильный option_id/key из `GovernanceDecision.options` либо `ABSTAIN`; `vote_status` отдельно хранит `ACTIVE/WITHDRAWN`. Для кворума учитываются только активные версии: option key участвует в сумме выбранного варианта, ABSTAIN — в участии/кворуме, но не в сумме вариантов. Допустимость option key проверяется по сохранённому набору options с учётом завершённых Draw.

### Дополнительные нерешённые предметные решения из реестра
- PD-02, PD-04 и PD-10/P-12 согласованы пользователем. Осталось отобразить их в физических спецификациях; для PD-04 сначала требуется инвентаризация term_type.

## 4. Проверки MySQL, которые нужно выполнить до миграций

1. Generated columns + UNIQUE для активных membership, profile assignments, vote versions и lock resources.
2. Поведение UNIQUE с NULL для stage-specific ReviewItem source identities.
3. CHECK для typed FK комбинаций, REPLACE/CANCEL, даты, JSON root object и положительных чисел.
4. Составные FK для tenant/project consistency и отсутствие циклических FK-зависимостей при создании схемы.
5. Trigger/privilege strategy для immutable payload при разрешённых lifecycle updates.
6. Transactional concurrency tests: correction review overlap, WorkLogMeasurement allocation, ContributionSource allocation, LedgerCorrection, governance vote/close race.
7. Индексы и планы representative queries после появления DDL и реалистичных объёмов.

Проверки должны выполняться на MySQL 8.4, а не считаться подтверждёнными только по тексту документации.

## 5. Итог текущего прохода

- Исходный каталог содержал 53 таблицы; RESOURCE_PROVISION и IP_PROVISION исключены из MVP решением P-10. Требуется пересчитать актуальный MVP-каталог и повторно проверить покрытие оставшихся таблиц.
- Несколько физико-логических формулировок уточнены и синхронизированы.
- P-01 ContributionSource allocation закрыт согласованным решением и синхронизирован в логической ER, физической спецификации, каталоге и матрице.
- P-02, P-03, P-06, P-09, P-10 и P-11 ранее согласованы; P-12 теперь также закрыт. Для P-02 требуется синхронизация с логической ER, для P-06 — детализация whitelist и порядка блокировок.
- P-07 GovernanceRandomDraw закрыт: одна жеребьёвка на завершённый раунд, UNIQUE(decision_id, round_no).
- Физическая детализация всё ещё требуется для approval provenance, applied_weight, review lock whitelist/order и конкретных реализаций согласованных ограничений.
- Типы, оставшиеся временные интервалы, каталоги кодов и DECIMAL остаются открытыми.
- Physical ER пока не готова к утверждению; DDL и миграции не начинать.

## 6. Следующий шаг

Следующий шаг: синхронизировать PD-02, PD-04 и P-12 с поколоночными спецификациями и матрицей целостности; проверить 0001–0004 как отдельный SQLite-прототип; затем продолжить поатрибутную сверку актуального MVP-каталога, FK, ACL, индексов, CHECK и транзакционных правил. Не создавать MySQL DDL до полного утверждения Physical ER.
