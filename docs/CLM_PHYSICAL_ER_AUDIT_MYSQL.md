# CLM — Результат первого аудита Physical ER MySQL

**Статус:** рабочая редакция 0.1; аудит не завершён  
**База сравнения:** логическая ER-модель на ветке `physical/mysql-design`, совпадающая с утверждённой логической редакцией.  
**Целевая СУБД:** MySQL 8.4 LTS / InnoDB.  
**Ограничение:** DDL, миграции и тестовая БД не создавались.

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

## 3. Открытые вопросы, которые блокируют окончательное утверждение Physical ER

### P-01. ContributionSource allocation — РЕШЕНО

Пользователь согласовал точную ссылку на исходную величину через nullable FK `contribution_input_value_id` → `CONTRIBUTION_INPUT_VALUE`, при сохранении обязательного `contribution_input_id`.

Принятая семантика:
- количественное/денежное распределение обязательно указывает конкретный ContributionInputValue;
- качественное основание оставляет contribution_input_value_id, allocated_value и unit равными NULL;
- составной FK (contribution_input_id, contribution_input_value_id) гарантирует принадлежность величины тому же ContributionInput;
- unit распределения должен совпадать с unit выбранного ContributionInputValue; currency_code наследуется через FK на выбранную исходную величину и не дублируется в ContributionSource;
- сумма распределений по выбранному ContributionInputValue среди ContributionSource с родительским Contribution.status=ACTIVE не превышает исходное значение; исторические superseded/withdrawn версии не входят в текущую сумму; межстрочная проверка выполняется транзакционно с блокировкой строки ContributionInputValue.

Изменены логическая ER, поколоночная физическая спецификация Recognition/Ledger, каталог Physical ER и матрица целостности. Это принятое проектное решение; DDL пока не создавался.

### P-02. Approval provenance для GovernancePolicy

Физическая GovernancePolicy хранит version, status, valid_from/valid_to и decision_rules. В описании процесса новая версия должна быть одобрена участниками по действующей GovernancePolicy, но в таблице не определена явная ссылка на GovernanceDecision/результат, которым эта версия одобрена.

Нужно установить, достаточно ли AuditEvent + status transition или нужна явная approval reference. Не вводить отдельную сущность без решения: сначала проверить, предусмотрена ли она в логической модели и нужна ли для аудиторского воспроизведения.

### P-03. Вес исключённого участника в electorate snapshot

GOVERNANCE_ELECTORATE_ENTRY содержит applied_weight NOT NULL. Не определено, что хранить для NOT_ELIGIBLE участника без действующего VotingWeightAssignment: ноль, NULL или вообще не включать его в snapshot. В физической спецификации вопрос уже отмечен, решение требуется до DDL.

### P-04. Полные денежные и количественные типы

Не закрыты p/s, знак, допустимый диапазон и округление для:
- ContributionInputValue.value;
- WorkLog.quantity и WorkLogMeasurement.included_quantity;
- MeasurementRecord.measured_value;
- ContributionSource.allocated_value;
- ContributionValuation.amount;
- Ledger quantity/amount;
- VotingWeightAssignment.weight.

Не использовать FLOAT/DOUBLE. Значения и единицы разных ролей не агрегировать.

### P-05. Временная семантика — ЧАСТИЧНО ЗАКРЫТО

AgreementVersion.valid_from/valid_to зафиксированы как DATE: логическая ER прямо определяет их как календарные даты, согласованные сторонами. IPProvision.rights_start_date/rights_end_date также DATE. Открыты DATE vs DATETIME(6) для ResourceProvision и MethodVersion, а также интервалы/будущая публикация GovernancePolicy. UTC применяется для абсолютных моментов; календарные права/даты остаются DATE.

### P-06. Lock registry и enforcement

Описан кандидат на общий registry с полиморфным resource_type/resource_id и active generated key. До DDL нужно:
- утвердить полный whitelist типов ресурсов;
- проверить, какие ресурсы требуют typed FK;
- закрепить deterministic lock order;
- определить DB principal/command boundary, не позволяющий обходить блокировки;
- проверить deadlock/retry поведение на реальной MySQL 8.4.

### P-07. Governance random draw — РЕШЕНО

Логика раундов задаёт не более одной жеребьёвки на завершённый round_no: при равенстве более чем двух вариантов один вариант снимается и начинается следующий раунд; при равенстве двух вариантов жеребьёвка выбирает победителя и закрывает решение. Одновременное выполнение обоих назначений в одном раунде не требуется. Физический candidate key — UNIQUE(governance_decision_id, round_no); sequence_no не нужен.

### P-08. Append-only и audit retention

Нужно определить разрешённые status/valid_to updates, DB permissions, триггеры и retention. Общий запрет UPDATE не должен блокировать легальные закрытия интервалов и переходы SUPERSEDED/WITHDRAWN.

### P-10. RESOURCE_PROVISION и IP_PROVISION определены только диаграммой

Обе сущности присутствуют в общей ER-диаграмме как необязательные отношения 0..1 к ContributionInput, но в логической модели нет отдельных определений атрибутов, назначения и lifecycle. Поля resource_description/provision_mode/validity/return_expected и IP result/rights attributes были предложены на физическом этапе без полного логического основания. Они помечены в поколоночном документе как предварительные гипотезы. Нужно либо определить сущности и атрибуты в логической ER, либо исключить их из физического каталога до согласования. Не создавать DDL для этих таблиц.

### P-09. Неопределённость balance_type в LedgerEntry

Логический Balance имеет обязательный ключ Project + ProjectParticipant + balance_type + unit/currency, а физические индексы и правила LedgerCorrection также ссылаются на balance_type. При этом логический перечень атрибутов ContributionLedgerEntry содержит entry_type, но не balance_type. Поколоночная спецификация теперь явно помечает balance_type как нерешённое поле/производное измерение. Нужно решить, является ли balance_type отдельным нормализованным атрибутом LedgerEntry или однозначно выводится из entry_type. Это влияет на ключ Balance, проверку совместимости correction legs и индексы; до решения DDL не утверждать.

### P-11. Профиль и valuation для Contribution с несколькими источниками

Contribution может иметь несколько ContributionSource, а каждый ContributionInput имеет собственный ProfileAssignment и применимое AgreementContributionRule. При этом ContributionValuation связана с Contribution, а не с отдельным ContributionInput. Не определено, как разрешать valuation, если источники одного Contribution имеют разные profile versions (например, BASIC и FULL) или разные AgreementContributionRule с различным valuation_required.

До DDL нужно закрепить одно правило:
- требовать одинаковый профиль и совместимое valuation_required у всех источников Contribution;
- разрешать ContributionValuation только если все источники имеют FULL, а обязательность выводить по согласованному правилу источников;
- либо изменить модель, чтобы valuation относилась к отдельному source/allocation.

Не выводить решение из текущего профиля Project: проверять именно ProfileAssignment каждого ContributionInput.

### P-12. GovernanceVote.vote_value: выбор варианта или статус участия

Логическая ER определяет vote_status = ACTIVE/WITHDRAWN и vote_value как nullable значение голоса. Одновременно формулировка кворума говорит о vote_status=ACTIVE и vote_value=ACTIVE или ABSTAIN, тогда как победитель рассчитывается по сумме весов конкретных вариантов из options. Не определено, где именно хранится выбранный вариант: в vote_value как option key либо отдельным полем/связью.

До DDL нужно закрепить семантику:
- предпочтительный вариант: vote_value хранит стабильный option_id/key из GovernanceDecision.options либо ABSTAIN; vote_status отдельно хранит ACTIVE/WITHDRAWN; для кворума ACTIVE + (option key или ABSTAIN);
- если ACTIVE является отдельным значением vote_value, требуется отдельное поле выбранного варианта, иначе невозможно воспроизвести tally.

Не кодировать текущее двусмысленное описание в CHECK до подтверждения.

## 4. Проверки MySQL, которые нужно выполнить до миграций

1. Generated columns + UNIQUE для активных membership, profile assignments, vote versions и lock resources.
2. Поведение UNIQUE с NULL для stage-specific ReviewItem source identities.
3. CHECK для typed FK комбинаций, REPLACE/CANCEL, даты, JSON root object и положительных чисел.
4. Составные FK для tenant/project consistency и отсутствие циклических FK-зависимостей при создании схемы.
5. Trigger/privilege strategy для immutable payload при разрешённых lifecycle updates.
6. Transactional concurrency tests: correction review overlap, WorkLogMeasurement allocation, ContributionSource allocation, LedgerCorrection, governance vote/close race.
7. Индексы и планы representative queries после появления DDL и реалистичных объёмов.

Проверки должны выполняться на MySQL 8.4, а не считаться подтверждёнными только по тексту документации.

## 5. Итог первого прохода

- Покрытие по именам: 53/53 таблиц; полная поатрибутная логическая основа подтверждена для 51/53. RESOURCE_PROVISION и IP_PROVISION пока определены только на диаграмме (P-10).
- Несколько физико-логических формулировок уточнены и синхронизированы.
- P-01 ContributionSource allocation закрыт согласованным решением и синхронизирован в логической ER, физической спецификации, каталоге и матрице.
- Открытыми остаются P-02 GovernancePolicy approval provenance, P-03 applied_weight для NOT_ELIGIBLE, P-06 lock registry, P-09 balance_type в LedgerEntry, P-10 логическое определение ResourceProvision/IPProvision, P-11 profile/valuation applicability для Contribution с несколькими источниками и P-12 семантика GovernanceVote.vote_value.
- P-07 GovernanceRandomDraw закрыт: одна жеребьёвка на завершённый раунд, UNIQUE(decision_id, round_no).
- Ещё решения требуют явного закрытия: GovernancePolicy approval provenance, applied_weight для NOT_ELIGIBLE и физическая сериализация review locks.
- Типы, оставшиеся временные интервалы, каталоги кодов и DECIMAL остаются открытыми.
- Physical ER пока не готова к утверждению; DDL и миграции не начинать.

## 6. Следующий шаг

Продолжить attribute-by-attribute сверку логической ER с каждой поколоночной спецификацией. P-01 закрыт. Следующими вынести на согласование P-09 (balance_type) и P-10 (ResourceProvision/IPProvision), затем закрыть технические параметры. Не создавать DDL до утверждения Physical ER.
