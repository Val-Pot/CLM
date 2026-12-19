# CLM — Техническое задание на SQLite Static Audit

**Ветка:** `physical/mysql-design`  
**Статус:** подготовка аудита; запуск и результаты тестов отсутствуют  
**Назначение:** предварительная проверка полноты и целостности физической модели CLM в SQLite как дополнительной тестовой среде.  
**Каноническая целевая СУБД:** MySQL 8.4 LTS / InnoDB.

## 1. Назначение и границы

SQLite используется только для предварительного статического аудита схемы и базовых проверок целостности. Он не является канонической БД CLM, не определяет физическую архитектуру продукта и не заменяет проверку на MySQL 8.4.

Аудит должен выявить:
- пропущенные таблицы и атрибуты относительно утверждённой логической модели и согласуемой Physical ER;
- некорректные PK, FK, UNIQUE, CHECK и nullable-правила;
- межпроектные и межсущностные нарушения ссылочной целостности;
- ошибки CRUD и базовых транзакционных сценариев;
- расхождения seed/test data с моделью;
- ошибки, возникающие при исполнении SQL на выбранной версии SQLite.

Не проверяются и не считаются доказанными SQLite-аудитом:
- совместимость MySQL DDL и типов;
- точное поведение MySQL CHECK, generated columns, collation и JSON;
- InnoDB locking, isolation, deadlock и concurrency;
- производительность и планы запросов MySQL;
- runtime ACL/API/MCP, которые ещё не реализованы.

## 2. Источники и исходные артефакты

На ветке `physical/mysql-design` обнаружены следующие SQLite-артефакты:

- `db/migrations/0001_bootstrap.sql`
- `db/migrations/0002_agreements.sql`
- `db/migrations/0003_contribution_workflow.sql`
- `db/migrations/0004_json_parameters.sql`
- `db/seeds/0001_self_pilot_bootstrap.sql`

Это ранний SQLite-прототип. Его нельзя считать актуальной реализацией текущей Physical ER или переносить механически в MySQL.

Основные документы для сверки:
- `docs/CLM_ER_MODEL.md`
- `docs/CLM_DOMAIN_MODEL.md`
- `docs/CLM_PHYSICAL_MODEL_MYSQL.md`
- `docs/CLM_PHYSICAL_ER_CATALOG_MYSQL.md`
- пять документов поколоночных спецификаций Physical ER;
- `docs/CLM_PHYSICAL_INTEGRITY_MATRIX_MYSQL.md`
- `docs/CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md`
- `docs/CLM_PHYSICAL_ER_AUDIT_MYSQL.md`
- `docs/CLM_SCENARIO_VALIDATION.md`

Сверять нужно с актуальными версиями файлов именно этой ветки. Если документ или миграция отсутствует в указанной ветке, это фиксируется как отсутствие артефакта, а не заменяется предположением.

## 3. Предварительно выявленные расхождения и блокеры

### 3.1. Старое обязательное правило ContributionInput

В `0003_contribution_workflow.sql` поле `agreement_contribution_rule_id` объявлено NOT NULL. Текущая логическая модель допускает ContributionInput без применимого AgreementContributionRule: сырой факт регистрируется, а downstream-операции блокируются до появления применимого правила.

Это обязательный предметный gap. Старую миграцию нельзя считать прошедшей аудит без исправления модели SQLite fixture и теста на nullable rule.

### 3.2. Неполнота SQLite-прототипа

Прототип содержит ограниченный ранний набор сущностей (Workspace, User, Project, Agreement, ContributionInput, Evidence, Acceptance, Contribution и связанные таблицы). Он не эквивалентен текущему каталогу MVP Physical ER.

Нужно отдельно сверить наличие всех актуальных таблиц, включая новые и уточнённые сущности. В частности, проверить физическое отображение:
- `PROJECT_STATUS_TRANSITION`;
- `SELF_ATTESTATION`;
- `SHARED_RESULT_ALLOCATION`;
- `SHARED_RESULT_ALLOCATION_LINE`;
- supporting reference table `balance_types`;
- технической review lock registry, если она включается в audit fixture.

Отсутствие сущности в SQLite-прототипе не означает, что её можно исключить из актуальной модели.

### 3.3. Несовпадение количества таблиц и новые логические сущности

Повторная сверка выявила актуальный статус: физический каталог содержит 53 предметные строки, включая `governance_decision_rounds`; предыдущий аудит документально подтверждал покрытие 52, поэтому новая строка требует отдельной спецификации и проверки. `balance_types` — supporting reference table, отдельно от предметного счёта. Review Lock Registry — техническая таблица, также отдельно.

Кроме того, логическая ER содержит четыре сущности, отсутствующие в физическом каталоге: `PROJECT_STATUS_TRANSITION`, `SELF_ATTESTATION`, `SHARED_RESULT_ALLOCATION`, `SHARED_RESULT_ALLOCATION_LINE`. Их физическое отображение и включение в MVP открыты. Не включать их в SQLite fixture до отдельного решения и физической спецификации. Таким образом, противоречие 51/52 было не единственным gap: сейчас нужно закрыть 52/53 coverage и определить судьбу четырёх новых логических сущностей.

### 3.4. Старые статусы и соглашения

В `0001_bootstrap.sql` присутствуют SQLite-статусы Project и Workspace из ранней модели. Их нельзя автоматически принимать за актуальный каталог статусов. Сверить с текущей логической моделью и PD-13, включая Project lifecycle и историю переходов.

### 3.5. JSON и синтаксис SQLite

В `0004_json_parameters.sql` JSON хранится в TEXT с SQLite JSON functions. Это допустимо только как SQLite fixture. В MySQL целевая спецификация предусматривает нативный JSON и versioned object schema. Не переносить SQLite JSON expressions в MySQL.

## 4. Подготовка fixture

До создания или изменения SQLite schema выполнить:

1. Получить актуальный каталог всех предметных и supporting таблиц.
2. Составить таблицу соответствия: Logical Entity → Physical Table → SQLite Table → статус (MATCH / GAP / NOT IN FIXTURE / DEFERRED).
3. Сверить для каждой включаемой таблицы атрибуты, nullable, PK, FK, candidate keys, UNIQUE, CHECK и индексы.
4. Сверить все новые логические сущности и изменения после ранних SQLite migrations.
5. Составить перечень SQLite-специфичных замен для MySQL-конструкций. Каждая замена должна сохранять проверяемый инвариант и быть отмечена как test-fixture adaptation.
6. Только после закрытия предметных gaps подготовить отдельную SQLite audit schema/fixture. Не изменять исторические миграции молча и не выдавать их за новую каноническую lineage.

Если физическая спецификация атрибута/ограничения ещё не определена, не придумывать значение в SQLite. Зафиксировать BLOCKED / DESIGN OPEN и вернуть вопрос в Physical ER.

## 5. Обязательные проверки SQLite

### 5.1. Schema inventory
- все ожидаемые таблицы присутствуют;
- все ожидаемые колонки присутствуют с согласованной nullable-семантикой;
- PK и candidate keys определены;
- FK включены и проверяются;
- индексы соответствуют FK и основным audit queries;
- отсутствуют лишние дублирующие источники истины.

### 5.2. Referential integrity
- `PRAGMA foreign_keys = ON` для каждого соединения;
- `PRAGMA foreign_key_check` после загрузки fixture и тестовых операций;
- `PRAGMA integrity_check`;
- отрицательные тесты для отсутствующих родителей и неверных связей;
- проверка межпроектных ограничений и согласованности Project/Participant/Agreement/ContributionInput/Evidence.

### 5.3. Constraints and lifecycle
- PK, UNIQUE, CHECK и nullable;
- активная уникальность членства/назначений там, где она задана;
- допустимые и недопустимые Project lifecycle transitions;
- append-only/history и supersedes constraints, насколько они представлены fixture;
- запрет некорректных self-attestation и allocation состояний;
- ограничения PD-12 на распределение общей ценности, включая контроль суммы и отсутствие двойного начисления.

### 5.4. CRUD and transaction smoke tests
- успешные INSERT/SELECT/UPDATE там, где изменение разрешено;
- отрицательные INSERT/UPDATE для нарушающих инварианты данных;
- rollback после намеренной ошибки внутри транзакции;
- атомарность базовых многошаговых операций в пределах возможностей SQLite;
- сохранение истории вместо недопустимого перезаписывания.

Эти проверки не являются доказательством конкурентной корректности MySQL.

## 6. Test data

Seed должен быть минимальным и воспроизводимым. Он должен соответствовать текущей модели, а не сохранять устаревшие предположения старого seed.

Набор должен покрыть:
- один Project и несколько ProjectParticipant;
- независимость ProjectParticipant от WorkspaceMember;
- валидный и сырой ContributionInput без применимого правила;
- допустимые и недопустимые Agreement/Rule/Participant связи;
- Evidence и cross-project negative cases;
- Acceptance с допустимым независимым Reviewer и запрещённым self-acceptance;
- PD-12: общий результат с несколькими персональными вкладами и ручными allocation lines;
- Project lifecycle transitions;
- self-attestation как предварительную запись, не создающую Contribution или LedgerEntry.

Тестовые идентификаторы должны быть стабильными, данные — изолированными от пользовательских/production данных.

## 7. Результаты и отчётность

Сохранить в репозитории:
1. соответствие Logical/Physical/SQLite tables;
2. список gaps и принятых fixture adaptations;
3. версию SQLite и команду запуска;
4. schema inventory;
5. результаты integrity_check и foreign_key_check;
6. результаты положительных и отрицательных тестов;
7. список failed / blocked tests с причиной;
8. итоговый статус каждого gate.

Каждый тест должен иметь идентификатор, проверяемый инвариант, входные данные, ожидаемый результат и фактический результат.

Статусы:
- PASS — проверка выполнена и ожидаемый результат получен;
- FAIL — проверка выполнена и обнаружено нарушение;
- BLOCKED — нет утверждённой спецификации или необходимого артефакта;
- NOT RUN — тест ещё не запускался;
- N/A — тест явно неприменим с обоснованием.

Не маркировать тесты PASS без фактического запуска.

## 8. Gates и последовательность

**Gate A — Model coverage:** состав таблиц и полей согласован с актуальными ER/Physical ER; противоречия и расхождение 51/52 устранены.

**Gate B — Fixture readiness:** SQLite fixture реализует согласованные инварианты; SQLite-specific adaptations документированы; исторические миграции не выдаются за актуальную схему.

**Gate C — Static audit:** schema inventory, FK, integrity, constraints, CRUD и базовые транзакционные тесты выполнены; отчёт сохранён.

**Gate D — Remediation:** ошибки исправлены в соответствующей спецификации и fixture; регрессионные тесты проходят.

После Gate D можно переходить к подготовке MySQL DDL и миграций только в соответствии с отдельным решением об утверждении Physical ER. Проверки MySQL 8.4, включая реальные типы, транзакции, locking, isolation и concurrency, выполняются отдельно.

## 9. Запреты

- Не считать SQLite canonical DB.
- Не переносить SQLite DDL напрямую в MySQL.
- Не создавать MySQL DDL до явного утверждения Physical ER.
- Не подменять незакрытые физические решения догадками.
- Не объявлять concurrency/locking проверенными на основании SQLite.
- Не изменять исторические миграции без отдельного коммита и описания причины.
- Не удалять legacy artifacts без отдельного решения.


**Уточнение после повторной инвентаризации:** GovernanceDecisionRound не является сущностью без column spec: её кандидатные колонки уже описаны в `CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md` §11.1. SQLite audit readiness всё равно зависит от сверки и проверки MySQL-специфичных механизмов (в частности active-round uniqueness).
