# CLM — Физическая модель MySQL

**Статус:** рабочая редакция 0.3  
**Целевая СУБД:** MySQL 8.4 LTS, InnoDB  
**Основание:** утверждённые Domain Model, ER Model, Access Model, Scenario Validation, MVP Scope и Process Depth Spec.  
**Назначение:** определить физические соглашения MySQL и стратегию реализации ограничений. Это не готовый DDL и не production-миграция.

MySQL 8.4 выбран как LTS-линейка: Oracle описывает LTS как стабильную ветку с длительной поддержкой; InnoDB обеспечивает транзакции ACID, блокировки строк и внешние ключи. Источники: [Release Notes](https://dev.mysql.com/doc/relnotes/mysql/8.4/en/), [LTS and Innovation releases](https://dev.mysql.com/doc/refman/8.4/en/mysql-releases.html), [InnoDB](https://dev.mysql.com/doc/refman/8.4/en/innodb-introduction.html).

---

## 1. Принципы

1. Логическая ER-модель остаётся источником бизнес-смысла. Физическая модель не меняет утверждённые правила.
2. Движок всех бизнес-таблиц — InnoDB.
3. Идентичность, связи, статусы, версии и ключевые ограничения хранятся реляционно. JSON не заменяет FK и нормализованные сущности.
4. Исторические факты, версии и учётные операции не перезаписываются.
5. Каждое логическое ограничение получает физический механизм: тип, NOT NULL, CHECK, UNIQUE, FK, индекс, триггер или транзакционная серверная операция.
6. Серверный слой проверяет ACL и бизнес-правила. FK и триггеры не заменяют авторизацию.
7. DDL формируется после завершения Physical ER и матрицы ограничений.

## 2. Версия и режим MySQL

Базовая целевая линия — **MySQL 8.4 LTS**. Конкретный patch release фиксируется в окружениях и CI; production и тесты используют одну major/minor LTS-линейку.

Требования:
- InnoDB для всех таблиц;
- строгий SQL mode, запрещающий неявное усечение и некорректные даты;
- utf8mb4; для обычного текста — согласованная collation, для кодов и идентификаторов — бинарное/ASCII сравнение;
- foreign_key_checks не отключать в штатных миграциях и приложении;
- все timestamp values нормализуются приложением в UTC; session time_zone = '+00:00' используется для согласованной работы session-dependent функций и CURRENT_TIMESTAMP;
- критические операции выполняются в явных транзакциях;
- уровень изоляции и повторы при deadlock фиксируются в DB adapter и тестируются.

Переход на MySQL 9.x или другую LTS-линейку — отдельное решение.

## 3. Физические типы данных

### 3.1. Идентификаторы

Базовый вариант: **UUID в BINARY(16)** для PK и FK.

Требования:
- один формат UUID на уровне приложения и миграций;
- единые функции преобразования UUID ↔ BINARY(16);
- в API и логах идентификаторы представляются канонической строкой;
- не смешивать UUID_TO_BIN с разными параметрами byte order;
- использовать UUIDv7 в BINARY(16), canonical RFC byte order без time-part swapping; до DDL зафиксировать codec implementation и golden test vectors.

### 3.2. Время и даты

- Моменты времени: DATETIME(6), значение хранится по соглашению в UTC.
- DATETIME не содержит timezone и MySQL не выполняет для него автоматическое преобразование часового пояса; приложение обязано нормализовать входные значения и интерпретировать их как UTC.
- Соединение приложения устанавливает time_zone = '+00:00', чтобы session-dependent функции и CURRENT_TIMESTAMP работали в согласованной зоне.
- created_at, occurred_at, decided_at, reviewed_at имеют согласованную точность до микросекунд.
- Календарные даты хранятся как DATE, если именно дата является логическим смыслом поля.
- valid_from / valid_to получают DATE или DATETIME(6) согласно семантике соответствующего атрибута.
- Локальное время сервера не используется как источник бизнес-времени.

### 3.3. Денежные и количественные величины

Использовать DECIMAL(p,s), не FLOAT и не DOUBLE, для денежных сумм, ставок, коэффициентов, нормо-часов, измеренных количеств и долей.

Точные p и s задаются отдельно по каждому смысловому атрибуту с учётом валюты, единицы измерения, диапазона, точности методики и округления. Не назначать одну универсальную точность всем величинам.

Валюта и единица измерения хранятся отдельно от числа. Правило округления должно быть воспроизводимым и фиксироваться в применённой версии правила/методики/договорённости.

### 3.4. JSON

- Для логических JSON object использовать нативный JSON.
- Обязательный объект — NOT NULL; необязательный — NULL согласно логической модели.
- Проверка формы и обязательных ключей выполняется валидатором приложения; MySQL CHECK может дополнительно проверять JSON_TYPE и JSON_SCHEMA_VALID, если это поддерживается выбранной версией.
- Значения, требующие FK, уникальности, join, ACL или независимой истории, не помещать только в JSON.
- Параметры версионируемых правил сохраняются в составе соответствующей версии.

## 4. Ключи, FK и мультитенантная целостность

1. Все PK явно объявлены.
2. Тип, длина, signedness и collation FK-колонки точно соответствуют родительской.
3. Для объектов с project_id применять составные FK, если это позволяет схема: родительская таблица объявляет UNIQUE(project_id, entity_id), дочерняя хранит оба значения и ссылается на эту пару.
4. Аналогично проверять Workspace-контекст там, где он является инвариантом.
5. Для исторических и учётных данных не применять ON DELETE CASCADE. Базовая политика — RESTRICT/NO ACTION.
6. Удаление участника не должно физически удалять историю.
7. Ключевые бизнес-коды используют ограниченную длину и бинарную/ASCII collation.

## 5. Уникальность активных строк

MySQL не имеет PostgreSQL-подобных partial unique indexes с произвольным WHERE. Для инварианта «не более одной активной строки» использовать generated column, возвращающую ключ активной строки или NULL для неактивной, и UNIQUE по паре идентификаторов с generated column.

Иллюстрация, не финальный DDL:

    active_user_key BINARY(16)
      GENERATED ALWAYS AS (
        CASE WHEN status = 'ACTIVE' THEN user_id ELSE NULL END
      ) STORED,
    UNIQUE KEY uq_active_membership (workspace_id, active_user_key)

Конкретная форма зависит от сущности и статусов. Альтернатива — отдельная таблица текущего членства и append-only таблица истории. Не вводить второй источник истины без необходимости.

## 6. История и supersedes-цепочки

Для сущностей с версионированием:
- запись после фиксации неизменяема по бизнес-полям;
- новая версия получает собственный PK и FK на предыдущую запись;
- UNIQUE(supersedes_id) ограничивает одного непосредственного successor, где цепочка должна быть линейной;
- CHECK запрещает самоссылку;
- триггер/серверная транзакция проверяет совпадение Project и идентичности логического объекта;
- циклы и ветвления запрещаются;
- superseded/withdrawn запись не возвращается в активное состояние простым UPDATE.

Для неизменяемых таблиц рассмотреть BEFORE UPDATE/DELETE triggers как дополнительный предохранитель.

## 7. WorkLogCorrection и downstream review

### 7.1. Транзакционное открытие review

Предлагаемый консервативный MVP-алгоритм:
1. Начать транзакцию.
2. Первым anchor lock заблокировать Project через SELECT ... FOR UPDATE. Все команды, способные менять dependency graph или содержимое ресурсов closure в этом Project, обязаны брать тот же Project anchor первым.
3. Построить полный транзитивный dependency closure: root ContributionInput и все его WorkLog/downstream; затронутые Contribution и все ContributionSource; все sibling ContributionInput; для каждого включённого Input — все его WorkLog/downstream; для каждого включённого Contribution — все Valuation и LedgerEntry. Повторять обход до неподвижной точки; включить WorkLogMeasurement links и LedgerCorrection/legs, связанные с текущими LedgerEntry.
4. Заблокировать anchor rows closure в детерминированном порядке: ContributionInput → WorkLog → Contribution → остальные типы; внутри типа — по бинарному UUID. Повторно прочитать closure под удерживаемым Project anchor и повторить расширение lock set до стабильного набора.
5. Проверить active lock registry для всех ресурсов closure и отсутствие пересекающегося открытого review.
6. Создать WorkLogCorrection, полный начальный набор ReviewItem и persistent lock records. Review lifecycle и reviewer fields хранятся в WorkLogCorrection; отдельной бизнес-сущности WorkLogCorrectionReview в логической ER нет.
7. Зафиксировать транзакцию.

Операция атомарна. При ошибке всё откатывается.

### 7.2. Постоянные блокировки

Не держать SQL-транзакцию открытой всё время ручного рассмотрения. Freeze хранится как постоянные строки блокировок до закрытия review.

Поскольку полиморфная пара resource_type/resource_id не может иметь обычный FK на разные таблицы, остаются варианты:
- специализированные typed lock tables для критичных типов ресурсов;
- общий lock registry с FK на WorkLogCorrection и проверкой существования/принадлежности ресурса в транзакционном command service;
- гибрид: typed lock для anchor entities и общий registry для остальных зависимостей.

Предпочтение — гибрид после проверки полноты closure. Точная схема lock registry остаётся открытым физическим решением до Physical ER. Активная уникальность должна обеспечиваться реальным UNIQUE-механизмом, а не только предварительным SELECT.

### 7.3. REVISED и закрытие

- Создание замещающего результата и фиксация REVISED выполняются в одной транзакции.
- Для Ledger создаётся LedgerCorrection с обязательным сторно и необязательной заменой; решение review item фиксируется атомарно.
- Закрытие review блокирует строку review и проверяет отсутствие undecided items, полное покрытие всех шести стадий и обязательные reviewer/time поля.
- Снятие lock records выполняется в той же транзакции, что и перевод review в конечный статус.

## 8. WorkLogCorrectionReviewItem — typed FK

Использовать одну таблицу с отдельными nullable FK для каждой стадии, а не общий polymorphic object_id.

Source FK:
- measurement_record_id;
- verification_record_id;
- acceptance_id;
- contribution_id;
- contribution_valuation_id;
- ledger_entry_id.

Replacement FK:
- measurement_record_replacement_id;
- verification_record_replacement_id;
- acceptance_replacement_id;
- contribution_replacement_id;
- contribution_valuation_replacement_id;
- ledger_correction_id (для Ledger вместо replacement LedgerEntry).

stage_code и decision ограничиваются согласованными кодами. CHECK связывает stage_code с ровно одной допустимой парой FK. Дополнительно проверяется соответствие source/replacement одному Project и одной цепочке supersedes. Для Ledger source_ledger_entry_id должен совпадать с LedgerCorrection.source_entry_id.

Для stage-level item все source/replacement FK NULL. Уникальность логического source identity в пределах WorkLogCorrection реализуется отдельными уникальными индексами по стадиям либо generated identity columns; общий UNIQUE по nullable полям нельзя считать достаточным без проверки семантики NULL в MySQL.

## 9. Индексы и запросы

Индексы проектируются от сценариев и FK. Минимальные группы:
- все FK;
- активное членство/участие;
- Agreement по Project и версии по Agreement/period;
- ContributionInput по Project, участнику, типу, времени и статусу;
- WorkLog по участнику/задаче/периоду;
- downstream records по source FK и supersedes FK;
- review по downstream_review_status/corrected_at в WorkLogCorrection и по correction_id/stage_code/decision в ReviewItem; Project фильтруется через WorkLog/ContributionInput, если project_id не денормализуется;
- lock registry по resource identity, work_log_correction_id и active state;
- Ledger по Project, participant, entry_type, currency/unit и occurred_at; индексирование balance_type определяется только после решения, хранится ли он в LedgerEntry или вычисляется по версионируемому mapping;
- Governance по decision, round_no, electorate и status.

Индексы уточняются после Physical ER и representative query plans. Не создавать дублирующие индексы без подтверждённой необходимости.

## 10. Аудит текущих SQLite-артефактов

В исходной ветке существуют db/migrations/0001–0004 и db/seeds/0001_self_pilot_bootstrap.sql. Они относятся к SQLite и не могут применяться как MySQL migrations.

- PRAGMA, strftime, INSERT OR IGNORE и SQLite JSON functions в этих файлах нельзя механически переносить.
- Файлы остаются историческими артефактами до отдельного решения о перемещении в archive/ или удалении.
- Новая MySQL migration lineage должна иметь собственный каталог/нумерацию и таблицу учёта миграций.
- До MySQL baseline нужно определить, существуют ли базы, созданные по SQLite-миграциям, и требуется ли перенос данных.
- Логическое расхождение старой миграции 0003 должно быть устранено: связь ContributionInput с AgreementContributionRule nullable, сырой факт разрешён, downstream-операции блокируются до появления применимого правила.

## 11. Открытые решения до DDL

Актуальный полный перечень находится в [Реестре решений физической модели](CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md) и в разделе 7 матрицы целостности. Он разделяет:
- предметные решения, влияющие на состав/смысл колонок (balance_type, LedgerEntry формы, applied_weight, AgreementTerm.value, интервалы);
- технические решения (UUID, DECIMAL, JSON schema, lock registry, коды, Evidence, audit, deployment и migration runner).

Реестр содержит рабочие рекомендации, но не подменяет подтверждение пользователя. Эти решения закрываются до production DDL. Подготовка Physical ER может продолжаться.

## 12. План

1. Собрать полный каталог таблиц, атрибутов и ограничений логической модели.
2. Проверить SQLite-миграции как исторический прототип; не переносить их синтаксис в MySQL.
3. Подготовить Physical ER MySQL: таблицы, типы, PK/FK, UNIQUE, CHECK, индексы, generated columns, триггеры и транзакционные инварианты.
4. Разработать транзакционные алгоритмы correction/review, acceptance, recognition, valuation, ledger correction и governance.
5. Подготовить MySQL DDL и forward-only migrations.
6. Написать интеграционные тесты на ограничения, транзакции, конкуренцию и историю.
7. После успешных тестов согласовать применение к средам.

## 13. Текущий статус

- Целевая СУБД изменена с SQLite на MySQL.
- Рабочая проектная цель — MySQL 8.4 LTS + InnoDB.
- SQLite-черновик не включён в эту ветку; действующая физическая спецификация разрабатывается для MySQL.
- SQLite migrations 0001–0004 не применимы к MySQL и не изменялись.
- MySQL DDL и миграции пока не создавались.
- Логическая ER синхронизирована с согласованными решениями: P-01 ContributionSource allocation, P-02 GovernancePolicy.approved_by_decision_id, P-09 BalanceType/balance_type_id, PD-02 Ledger value XOR, PD-09 mixed-source valuation, P-12 GovernanceVote.vote_value и другие утверждённые уточнения. Это изменения логической модели, не только физического отображения.
- Следующий этап — полный Physical ER и матрица ограничений, не генерация непроверенного DDL.


---

## 14. Документы физического проектирования

Поколоночная детализация вынесена в отдельные документы по предметным группам:

1. [Каталог всех таблиц физической ER](CLM_PHYSICAL_ER_CATALOG_MYSQL.md).
2. [Identity, Workspace, Project и ACL](CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md).
3. [Agreements, ContributionInput и Measurement](CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md).
4. [WorkLog, WorkLogCorrection и downstream review](CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md).
5. [Verification, Acceptance, Contribution и Ledger](CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md).
6. [Project Decisions, Process Profiles, Evidence и Governance](CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md).
7. [Матрица физической целостности и межтабличных ограничений](CLM_PHYSICAL_INTEGRITY_MATRIX_MYSQL.md).
8. [Реестр решений перед утверждением Physical ER](CLM_PHYSICAL_DECISION_REGISTER_MYSQL.md).
9. [Результат аудита Physical ER](CLM_PHYSICAL_ER_AUDIT_MYSQL.md).

### Прогресс

- Каталог охватывает 52 предметные MVP-таблицы после добавления WorkLogCorrectionReviewerAssignment; supporting reference table balance_types и техническая lock registry учитываются отдельно. Balance в MVP — SQL VIEW.
- Поколоночные спецификации подготовлены для всех групп предметной модели; все 52 предметных имени сопоставлены с поколоночными разделами, дубликатов headings не обнаружено.
- Выполнена документальная сверка Identity/ACL, Agreements/Input/Measurement, Project Decisions/Evidence/Governance, Recognition/Ledger и WorkLog/Review. Обнаруженные cross-project FK gaps, open typed locks, AgreementTerm mapping и DECIMAL/catalog details зафиксированы в аудите.
- Реестр PD-01…PD-11 и PT-01…PT-10 отражает согласованные решения и параметры, остающиеся PENDING. Согласованные решения не должны повторно показываться как открытые.
- Для review locks согласован гибрид: краткоживущий Project serialization anchor + persistent resource locks с typed FK. Resource whitelist и deterministic lock order утверждены; полнота dependency closure и DDL feasibility остаются открытыми.
- Открытые типы, длины, каталоги кодов, точности DECIMAL, интервальные правила и оставшиеся вопросы перечислены в матрице целостности и поколоночных документах.
- DDL и MySQL migrations пока не создавались. Static design validator и design-level unit tests расширены под versioned ACL manifest; runtime authorization tests ещё не созданы.
- SQLite migrations 0001–0004 остаются историческими и не переносятся механически.
- Логическая ER дополнена WorkLogCorrectionReviewerAssignment по утверждённому решению REV-01; изменения синхронизируются с каталогом и поколоночной спецификацией.

### Следующий этап

PD-11 по межпроектной целостности простых association tables принят и синхронизирован в физических спецификациях и матрице; supporting project_id не меняет логическую ER. Следующий проход: проверить составные candidate keys/FK PD-11 на полноту, подтвердить физическое отображение AgreementTerm.value, определить whitelist typed locks, затем завершить DECIMAL/code catalogs/JSON schemas, проверить утверждённый lock whitelist на полном dependency closure и провести независимую повторную проверку всех 52 таблиц и supporting tables. После этого представить Physical ER на явное утверждение. DDL и MySQL migrations не создавать до этого утверждения.


## 9. Global transaction lock order — PT-03 and Reviewer lifecycle

The complete global order is defined in `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md` §7.6 and the ACL manifest. In short:

`PROJECT` → PT-03 typed resource order (`CONTRIBUTION_INPUT`, `CONTRIBUTION_INPUT_VALUE`, `WORK_LOG`, `MEASUREMENT_RECORD`, `VERIFICATION_RECORD`, `ACCEPTANCE`, `CONTRIBUTION`, `CONTRIBUTION_VALUATION`, `LEDGER_ENTRY`) → `WORK_LOG_CORRECTION` → `WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT` → `WORK_LOG_CORRECTION_REVIEW_ITEM` → `REVIEW_LOCK_REGISTRY` → `PROJECT_PARTICIPANT` → `PROJECT_ROLE_ASSIGNMENT`.

All Project-scoped write commands take Project anchor first. A command may skip unused classes, but may not acquire a resource from an earlier class after acquiring a later one. Cross-Project commands acquire Project anchors sorted by binary project_id before any child locks. Role/membership termination discovers affected Correction IDs only after anchor acquisition, then locks Correction/assignment rows before Participant/Role rows. Any command that both changes downstream resources and Reviewer lifecycle locks PT-03 resources first.
