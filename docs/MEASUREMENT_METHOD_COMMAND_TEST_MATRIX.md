# CLM — MeasurementRecord / MethodVersion: матрица command-level тестирования

**Статус:** TEST PLAN / NOT EXECUTED  
**Основание:** docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md §§7, 13–15; docs/CLM_PROCESS_DEPTH_SPEC.md §§2, 6.1; docs/sqlite-audit/AGREEMENT_INPUT_MEASUREMENT_KEY_FK_AUDIT.md AGI-03/AGI-07; migration register COR-CMD-008…011.  
**Граница:** lifecycle и применимость MethodVersion/MeasurementRecord. Не вводит новые статусы, профильные правила или triggers.

## 1. Уже подтверждено

| Инвариант | Evidence | Ограничение |
|---|---|---|
| version_no > 0; UNIQUE(method_id, version_no); valid_to > valid_from | SQLite row-level smoke, run 49838162889 SUCCESS | MySQL 8.4 не проверен |
| MeasurementRecord self-link запрещён; predecessor имеет максимум одного successor | SQLite row-level smoke, run 49838162889 SUCCESS | Не исключает cycle длиной > 1 |
| Same-Input predecessor и same-Project/Input FK | SQLite FK fixture, run 49874955622 SUCCESS | Не проверяет применимость Rule/Profile |
| Valid multi-step supersedes chain | SQLite FK fixture, run 49874955622 SUCCESS | Не проверяет циклы и конкурентное изменение |
| Удаление MethodVersion, на которую ссылается MeasurementRecord, отклоняется FK | SQLite FK fixture, run 49874955622 SUCCESS | Leaf/unused MethodVersion deletion policy отдельно не определена |

Это REPO_SQLITE evidence. Исполняемые command-level тесты и MySQL 8.4 tests отсутствуют.

## 2. Правила применимости MeasurementRecord

Для конкретного ContributionInput проверяется историческая запись ContributionInputProfileAssignment, а не текущий профиль Project:

- BASIC запрещает MeasurementRecord.
- EXTENDED и FULL допускают MeasurementRecord только при measurement_required = TRUE и наличии применимой MethodVersion.
- MethodVersion должна соответствовать ContributionType и AgreementContributionRule, применимому к этому Input.
- Сырой ContributionInput без применимого AgreementContributionRule не может перейти к MeasurementRecord.
- При смене профиля уже начатого процесса используется история явного перевода и совместимость существующих этапов; текущий Project profile не подменяет историческое назначение.
- MeasurementRecord хранит точный method_version_id, применённый к результату.

**Открытая точность AGI-03:** физическая спецификация требует совместимости MethodVersion с Rule/ContributionType, но отдельные документы не до конца определяют, может ли MeasurementRecord использовать иную версию, чем method_version_id в применимом Rule, после явного изменения методики. До отдельного решения acceptance test должен проверять точную версию, разрешённую командой/правилом, а не самостоятельно выбирать политику замены.

## 3. Неизменяемость и supersedes

- После фиксации MeasurementRecord measured result и basis не переписываются; пересмотр — новая запись.
- Предыдущая запись переводится в SUPERSEDED в той же транзакции, что и создание новой.
- Физическое удаление исторической MeasurementRecord запрещено, включая leaf record без successor.
- Использованная MethodVersion остаётся доступной; её definition после использования неизменяема.
- Новая MeasurementRecord может supersede только запись того же ContributionInput; один predecessor имеет не более одного непосредственного successor; self-link и циклы запрещены.
- Статусный переход ACTIVE → SUPERSEDED допустим; он не даёт права менять измеренный результат или basis.

Единый enforcement mechanism (command service vs triggers) пока не утверждён. Не добавлять SQLite/MySQL triggers до согласования общего append-only подхода для исторических сущностей.

## 4. Матрица command-level сценариев

| ID | Сценарий | Ожидаемый результат | Статус |
|---|---|---|---|
| MR-CMD-001 | Создание MeasurementRecord при BASIC | Отказ | NOT EXECUTED |
| MR-CMD-002 | EXTENDED/FULL, measurement_required = FALSE | Отказ | NOT EXECUTED |
| MR-CMD-003 | Raw ContributionInput без AgreementContributionRule | Отказ | NOT EXECUTED |
| MR-CMD-004 | Rule требует измерение, MethodVersion отсутствует | Отказ | NOT EXECUTED |
| MR-CMD-005 | MethodVersion не соответствует ContributionType/Rule | Отказ | NOT EXECUTED |
| MR-CMD-006 | Исторический ProfileAssignment = BASIC, текущий Project profile уже EXTENDED/FULL | Отказ; использовать исторический профиль Input | NOT EXECUTED |
| MR-CMD-007 | Исторический ProfileAssignment = EXTENDED/FULL, текущий Project profile уже BASIC | Применять исторический профиль Input, не текущий профиль Project | NOT EXECUTED |
| MR-CMD-008 | Корректный MeasurementRecord с разрешённой MethodVersion | Создание успешно | NOT EXECUTED |
| MR-CMD-009 | UPDATE measured_value/unit/measured_at/method_version_id после фиксации | Отказ | NOT EXECUTED |
| MR-CMD-010 | Попытка изменить source/basis identity после фиксации | Отказ | NOT EXECUTED |
| MR-CMD-011 | ACTIVE → SUPERSEDED при создании новой версии | Разрешено атомарно с новой записью | NOT EXECUTED |
| MR-CMD-012 | DELETE MeasurementRecord, включая leaf без successor | Отказ | NOT EXECUTED |
| MR-CMD-013 | Изменение definition использованной MethodVersion | Отказ | NOT EXECUTED |
| MR-CMD-014 | DELETE MethodVersion, используемой MeasurementRecord | Отказ | SQLite FK evidence exists; command test NOT EXECUTED |
| MR-CMD-015 | Цикл A → B → C → A | Отказ | NOT EXECUTED |
| MR-CMD-016 | Две ветви от одного predecessor | Отказ | SQLite UNIQUE evidence exists; command test NOT EXECUTED |
| MR-CMD-017 | MeasurementRecord supersedes запись другого Input/Project | Отказ | SQLite composite FK evidence exists |
| MR-CMD-018 | Ошибка при создании новой версии после supersede старой | Полный rollback; прежняя запись остаётся текущей | NOT EXECUTED |
| MR-CMD-019 | Два конкурентных пересмотра одной MeasurementRecord | Ровно один successor фиксируется | NOT EXECUTED |
| MR-CMD-020 | Конкурентное создание MeasurementRecord и изменение MethodVersion.definition | Нельзя получить запись, ссылающуюся на изменяемое/непроверенное определение; обе команды сериализуются | NOT EXECUTED |

## 5. Требования к тестовой реализации

- Команды начинают с Project serialization anchor и выполняют зависимые чтения как locking/current reads.
- Supersedes cycle detection выполняется под сериализацией ContributionInput.
- Изменение MethodVersion.definition и создание MeasurementRecord должны иметь согласованный lock/serialization protocol, исключающий race между проверкой «не использована» и вставкой первой записи.
- Создание новой MeasurementRecord, переход предыдущей в SUPERSEDED, создание полного нового набора WorkLogMeasurement и AuditEvent (если требуется командой) должны быть атомарны.
- При любой ошибке новая запись и изменения прежней версии полностью откатываются.
- Для каждого negative case проверить, что ни одна частичная запись не осталась.

## 6. Блокеры выполнения

- Нет подтверждённого production command service в репозитории, который можно тестировать как исполняемый workflow.
- Не выбран единый механизм append-only enforcement для MeasurementRecord, MethodVersion и других исторических сущностей.
- AGI-03 требует точного решения о привязке версии метода к применимому Rule и возможной смене версии.
- MySQL 8.4 environment и multi-connection concurrency tests не выполнены.

**Не подменять отсутствующий command layer имитацией SQL-вставок.** Все command-level сценарии остаются NOT VERIFIED до появления исполняемого сервиса и согласования открытых правил.
