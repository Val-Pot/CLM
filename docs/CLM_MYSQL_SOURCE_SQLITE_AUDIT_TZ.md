# ТЗ: аудит исходной MySQL-схемы и создание дополнительной SQLite-копии

**Статус:** рабочее задание; исполнение начинается с инвентаризации.  
**Репозиторий:** Val-Pot/CLM  
**Ветка:** physical/mysql-design  
**Эталон:** фактическая исходная схема MySQL 8.4 и её исходный DDL.  
**Роль SQLite:** дополнительная производная тестовая среда, никогда не источник истины.

## 0. Главный принцип и иерархия источников

MySQL 8.4 и исходный DDL — единственный эталон физической схемы. SQLite-копия создаётся только для предварительных структурных и функциональных проверок. Успех SQLite-тестов не подтверждает совместимость с MySQL 8.4, корректность InnoDB, конкурентное поведение или production readiness.

Иерархия источников:
1. Фактическая схема исходной MySQL-базы, полученная read-only запросами.
2. Исходный DDL от владельца/провайдера или из репозитория, с происхождением и SHA-256.
3. Миграции и seed-файлы репозитория — только в пределах подтверждённого статуса.
4. Logical Domain Model, ER Model, Physical Model и документация — спецификации и пояснения, но не доказательство фактической структуры.

Расхождения не исправлять молча и не выбирать удобный вариант. Сначала фиксировать их с доказательствами, датами и предлагаемым решением.

## 1. Жёсткие ограничения безопасности и сохранности

### 1.1. Исходная MySQL база — строго read-only

Исходная база:
- Host: sql.z1q.ru
- Port: 3306
- Database: valpotapov
- User: valpotapov_usr
- Charset: utf8mb4

Использовать предоставленные отдельно credentials и CA-сертификат. Пароль не включать в документ, код, командную строку, Git, логи или отчёты. Соединение должно использовать TLS с проверкой CA. Проверить имя сервера в сертификате; если identity verification не проходит, не отключать проверку, а выяснить правильное DNS-имя у провайдера.

В исходной базе разрешены только подключение, чтение server/session metadata, SELECT из системных каталогов, SHOW CREATE TABLE, SHOW INDEX, SHOW TRIGGERS, SHOW PROCEDURE/FUNCTION STATUS, SHOW EVENTS и чтение определений объектов.

Запрещены любые DDL/DML и изменения состояния:
- CREATE, ALTER, DROP, TRUNCATE;
- INSERT, UPDATE, DELETE, REPLACE;
- LOCK TABLES, SET GLOBAL, изменение grants, переменных сервера или схемы;
- запуск миграций, seed-скриптов и любых процедур/тестов с возможной записью;
- создание SQLite или тестовых таблиц в исходной базе.

Если есть сомнение, может ли запрос менять данные или состояние, не выполнять его до проверки. Если возможно, использовать отдельную read-only учётную запись. Наличие у текущего пользователя прав записи не разрешает их использовать.

### 1.2. Защита репозитория

- Не менять исходные MySQL DDL, миграции, SQLite migrations, seeds и бизнес-документы на этапе инвентаризации.
- Не удалять и не переименовывать существующие файлы.
- Не добавлять реальные данные, персональные сведения, пароли, токены, закрытые ключи, CA private keys или дампы с данными в Git.
- Не коммитить SQLite-файл с реальными данными.
- Не создавать PR/merge и не делать push в другие ветки без отдельного разрешения.
- До генерации зафиксировать HEAD и SHA-256 исходных SQL-файлов; после инвентаризации проверить, что исходные файлы не изменились.

## 2. Область и предварительные факты

Ожидаемое число таблиц — 51. Это ориентир пользователя, а не установленный факт. Фактическое число установить по MySQL и отдельно указать количество BASE TABLE и VIEW.

В репозитории CLM уже есть SQLite migrations db/migrations/0001_bootstrap.sql–0004_json_parameters.sql и seed db/seeds/0001_self_pilot_bootstrap.sql. Это исторические SQLite-артефакты проекта, не MySQL DDL. Ветка physical/sqlite-design содержит архивную заметку о том, что SQLite не является целевой СУБД CLM. Это решение не отменяется: данное ТЗ вводит SQLite только как дополнительную тестовую копию внешней/исходной MySQL-схемы.

Не считать таблицы старых SQLite migrations эквивалентными 51 таблицам исходной MySQL базы. Состав сверить отдельно.

## 3. Этап 0 — фиксация исходного состояния

До подключения:
1. Получить текущий HEAD ветки physical/mysql-design.
2. Составить список всех SQL-файлов репозитория и их SHA-256.
3. Отдельно отметить SQLite migrations/seeds, MySQL physical-design документы, SQL fixtures и тесты.
4. Проверить наличие генераторов, тестовых баз, schema snapshots, миграционных инструментов и соглашений об именовании.
5. Не создавать SQLite-файл и не запускать преобразование.

Артефакт: docs/sqlite-audit/SQLITE_AUDIT_BASELINE.md.

## 4. Этап 1 — read-only инвентаризация исходной MySQL

Подключиться к sql.z1q.ru:3306 с TLS и проверкой CA. Использовать уже предоставленные credentials и CA из защищённого расположения. Не включать секреты в историю команд или логи.

Сначала прочитать и сохранить:
- SELECT VERSION();
- @@version_comment;
- @@sql_mode;
- @@character_set_server и @@collation_server;
- @@character_set_connection и @@collation_connection;
- @@time_zone и @@system_time_zone;
- @@foreign_key_checks;
- SHOW STATUS LIKE 'Ssl_cipher';
- текущую базу, пользователя и доступные grants без раскрытия пароля.

Если фактическая СУБД не MySQL 8.4, не называть её MySQL 8.4 и не делать выводов о совместимости. Можно закончить только инвентаризацию с указанием фактической версии и блокировкой последующих compatibility tests до решения владельца.

Собрать полный перечень:
- BASE TABLE и VIEW отдельно;
- столбцы: ordinal position, тип, длина/precision/scale, unsigned, NULL, default, extra, generation expression, charset/collation, comment;
- PRIMARY KEY, UNIQUE и обычные индексы с порядком колонок, prefix length, uniqueness и visibility;
- FOREIGN KEY с точным порядком пар колонок, referenced table/columns, ON UPDATE и ON DELETE;
- CHECK constraints и статус enforcement;
- AUTO_INCREMENT;
- generated columns (VIRTUAL/STORED);
- ENUM/SET и JSON;
- triggers с timing/event/body;
- procedures/functions с параметрами и телами;
- events;
- views с определениями;
- partitioning, если есть;
- таблицы миграций и служебные объекты, если есть.

Для каждого объекта сохранять SHOW CREATE, если он доступен. Не ограничиваться INFORMATION_SCHEMA.

Результаты:
- docs/sqlite-audit/SQLITE_SOURCE_INVENTORY.md;
- docs/sqlite-audit/SOURCE_OBJECTS.csv;
- tests/sqlite/source_snapshot/ — только обезличенные структурные метаданные/DDL без данных и секретов, если политика проекта допускает хранение DDL.

Зафиксировать фактическое число BASE TABLE, VIEW, triggers, routines, events, indexes, FK и CHECK. Объяснить расхождение с ориентиром 51.

## 5. Этап 2 — сопоставление источников и аудит дрейфа

Сопоставить:
1. Фактическую MySQL схему.
2. DDL/SQL из репозитория.
3. SQLite migrations/seeds.
4. Logical ER и MySQL Physical Model.

Для каждой таблицы, колонки и ограничения указывать происхождение:
- MYSQL_LIVE — подтверждено фактической схемой;
- MYSQL_DDL — присутствует в исходном DDL;
- REPO_SQLITE — существует только в SQLite migrations;
- MODEL_ONLY — описано только в модели/документации;
- CONFLICT — источники расходятся;
- UNVERIFIED — источник или статус не установлен.

Не объявлять объект отсутствующим, пока не проверены релевантные источники и права чтения. Неполный доступ фиксировать как BLOCKED, а не как отсутствие объекта.

Артефакт: docs/sqlite-audit/SQLITE_SOURCE_DRIFT.md.

## 6. Контрольная точка A — согласование до генерации

До создания SQLite DB или генератора представить владельцу:
- фактический сервер и версию;
- число BASE TABLE и VIEW;
- полный перечень таблиц;
- перечень столбцов и ограничений;
- сравнение с ориентиром 51;
- исходные файлы и SHA-256;
- расхождения MySQL ↔ repo DDL ↔ SQLite migrations ↔ модели;
- объекты, которые не удалось прочитать;
- предварительную карту MySQL → SQLite;
- неэквивалентные и неподдерживаемые механизмы.

До закрытия контрольной точки A запрещено создавать SQLite-копию, писать генератор преобразования или тестовые фикстуры. Разрешены только инвентаризация, чтение, анализ и документы этапов 0–2. Вопросы, влияющие на смысл схемы, внести в docs/sqlite-audit/OPEN_QUESTIONS.md.

## 7. Этап 3 — правила MySQL → SQLite (только после контрольной точки A)

Создать MYSQL_SQLITE_TYPE_MAPPING.md и формальную таблицу преобразования. Для каждого поля/конструкции указать исходный MySQL тип/выражение, SQLite представление, сохранённые свойства, утраченные свойства, тест и статус:

- EXACT — семантика, существенная для проекта, сохранена и проверена;
- APPROXIMATE — сохранена только часть семантики;
- UNSUPPORTED — средствами SQLite не воспроизводится;
- MANUAL_REVIEW — требуется решение владельца/разработчика.

EXACT нельзя назначать только по внешнему сходству типов. Нужны граничные и отрицательные тесты.

Обязательные темы:
- целочисленные типы, SIGNED/UNSIGNED и диапазоны;
- DECIMAL(p,s): запрещено безусловно заменять на REAL; выбрать точное представление и проверить арифметику, сравнение, границы и округление;
- FLOAT/DOUBLE;
- CHAR/VARCHAR/TEXT и длины;
- BINARY/VARBINARY/BLOB, UUID и BINARY(16);
- DATE/TIME/DATETIME/TIMESTAMP, часовые пояса, defaults и точность;
- JSON, JSON path, функции и валидность;
- ENUM/SET;
- BOOLEAN/TINYINT(1);
- AUTO_INCREMENT;
- generated columns;
- PK, составные PK, UNIQUE и NULL semantics;
- FK и составные FK, MATCH semantics, ON UPDATE/DELETE;
- CHECK и enforcement;
- collations, case/accent sensitivity, trailing spaces;
- expression/prefix/partial/functional indexes;
- views, triggers, routines, events, partitioning;
- MySQL-specific defaults, functions и SQL modes.

Каждый объект MySQL должен иметь строку в mapping/diff. Неподдерживаемые конструкции нельзя скрывать.

## 8. Этап 4 — генератор и отдельная SQLite-копия (после контрольной точки A)

Реализация воспроизводима и идемпотентна. Исходные MySQL файлы и база не меняются.

Предлагаемая структура:
- tests/sqlite/build_sqlite.py;
- tests/sqlite/type_mapping.json;
- tests/sqlite/schema.sqlite — локальный генерируемый файл, исключённый из Git;
- tests/sqlite/fixtures/ — синтетические данные;
- tests/sqlite/test_*.py;
- tests/sqlite/reports/ — локальные результаты без секретов/данных;
- docs/sqlite-audit/ — документы и отчёты.

SQLite schema должна быть производной только от зафиксированного snapshot MySQL. Генератор не должен писать в MySQL. Безопаснее отделить read-only extractor от генератора SQLite. Фиксировать snapshot ID/hash и версию mapping.

Обязательные условия:
- PRAGMA foreign_keys = ON на каждом соединении;
- PRAGMA foreign_key_check и PRAGMA integrity_check;
- сравнение sqlite_master, table_info/table_xinfo, foreign_key_list, index_list/index_xinfo;
- сохранение порядка колонок составных ключей;
- ни одно ограничение не опускается без записи в diff;
- только синтетические данные;
- SQLite-специфичные решения не переносить обратно в MySQL модель;
- schema.sqlite не является production-артефактом и не коммитится.

Если ограничение нельзя воспроизвести, допустима дополнительная проверка на уровне приложения, но она должна быть отмечена APPROXIMATE/UNSUPPORTED, а не database-enforced equivalent.

## 9. Этап 5 — сверка MySQL ↔ SQLite

Для каждой таблицы сравнить:
- существование;
- число, порядок и имена колонок;
- тип и affinity;
- длину, precision/scale и signedness;
- NULL/default/generated expression;
- PK и candidate keys;
- FK и действия;
- UNIQUE/NULL semantics;
- CHECK и enforcement;
- индексы и порядок колонок;
- triggers/views/routines/events;
- collations и сравнение строк.

Каждое отличие занести в MYSQL_SQLITE_SCHEMA_DIFF.md с исходным объектом, SQLite-представлением, последствием и статусом. Не считать отсутствующее ограничение несущественным из-за ограничений SQLite.

## 10. Этап 6 — SQLite тесты

Использовать только синтетические фикстуры. Сначала проверить все таблицы и связи, затем CRUD и бизнес-сценарии.

Проверять:
- корректные INSERT/UPDATE/DELETE;
- NOT NULL;
- PK/UNIQUE, включая NULL;
- CHECK;
- FK и составные FK;
- ON DELETE/UPDATE;
- диапазоны чисел, DECIMAL и точность;
- даты/время/UTC;
- JSON;
- generated columns;
- triggers, если переносимы;
- rollback;
- повтор операций и идемпотентность;
- интеграцию существующих тестов/сценариев проекта.

Каждый тест: ID, объект, сценарий, фикстура, ожидаемый результат, фактический результат, PASS/FAIL/BLOCKED, примечание о различиях СУБД.

Не выдавать SQLite concurrency tests за тесты InnoDB. SQLite не подтверждает MySQL locking, deadlocks, isolation levels, query plans, optimizer, driver behavior или совместимость MySQL SQL.

## 11. Этап 7 — обязательные проверки непосредственно на MySQL 8.4

Создать отдельный список MySQL-only verification. Минимум:
- применение оригинального MySQL DDL на disposable MySQL 8.4;
- FK/CHECK/generated columns/functional indexes;
- DECIMAL arithmetic and rounding;
- JSON functions and constraints;
- collations;
- triggers/routines/events;
- InnoDB transaction semantics;
- row locks and SELECT ... FOR UPDATE;
- isolation levels;
- concurrent write races;
- deadlocks and retry;
- AUTO_INCREMENT;
- actual query plans;
- application driver/ORM compatibility.

Такие проверки выполнять только на отдельной disposable MySQL 8.4 instance/schema. Если доступна только исходная БД, разрешены только read-only проверки метаданных и чтение данных, без DDL/DML.

Артефакт: MYSQL_84_UNTESTED_FEATURES.md.

## 12. Этап 8 — отчёты

Подготовить:
1. SQLITE_AUDIT_BASELINE.md
2. SQLITE_SOURCE_INVENTORY.md
3. SQLITE_SOURCE_DRIFT.md
4. MYSQL_SQLITE_TYPE_MAPPING.md
5. MYSQL_SQLITE_SCHEMA_DIFF.md
6. SQLITE_TEST_RESULTS.md
7. MYSQL_84_UNTESTED_FEATURES.md
8. OPEN_QUESTIONS.md
9. SQLITE_AUDIT_SUMMARY.md

В итогах указать:
- точную версию MySQL и TLS status;
- фактическое число таблиц/views и остальных объектов;
- источник и SHA-256 исходного DDL/snapshot;
- число полей, PK, FK, UNIQUE, CHECK, индексов, triggers, routines, events;
- EXACT/APPROXIMATE/UNSUPPORTED/MANUAL_REVIEW;
- PASS/FAIL/BLOCKED/NOT RUN;
- критические расхождения;
- что SQLite не проверяет;
- что требует MySQL 8.4;
- подтверждение отсутствия изменений исходной базы и исходных файлов.

## 13. Этапы исполнения и контроль

Этапы 0–2 выполнить автономно, только чтение. Затем представить контрольную точку A. Этапы 3–8 выполнять после её закрытия.

Пользователь разрешил автономную работу в рамках ТЗ, включая создание файлов и тестов после контрольной точки. Это не разрешает менять исходную MySQL схему, исходные DDL/migrations, бизнес-правила или выполнять destructive actions.

После каждого этапа перечислять файлы, фактические результаты, PASS и NOT RUN/BLOCKED, следующий этап.

Не создавать commit, push или PR без отдельного разрешения владельца проекта. Перед коммитом проверить diff и секреты.

## 14. Критерии завершения

Работа завершена только когда:
1. Исходная MySQL схема полностью инвентаризирована.
2. Все источники сопоставлены, конфликты зафиксированы.
3. Все преобразования документированы.
4. SQLite-копия воспроизводима и сверена с MySQL snapshot.
5. Все ограничения учтены; неподдерживаемые явно отмечены.
6. Положительные и отрицательные SQLite тесты выполнены.
7. MySQL-only проверки выделены и выполнены отдельно там, где доступна disposable MySQL 8.4.
8. Отчёты содержат доказательства и точные статусы.
9. Исходная база и исходные MySQL DDL не изменены.
10. Ни один SQLite PASS не представлен как доказательство MySQL 8.4 compatibility.

**Абсолютное правило:** при невозможности подтвердить факт указывать NOT VERIFIED / BLOCKED. Не заменять отсутствие доказательства предположением.
