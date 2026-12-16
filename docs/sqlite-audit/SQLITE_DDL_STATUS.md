# SQLite DDL — статус и правила отображения

**Файл:** `db/sqlite/schema.sql`  
**Ветка:** `physical/mysql-design`  
**Исходная модель:** MySQL Physical Model и пять поколоночных спецификаций.  
**Статус:** DRAFT / MODEL_DERIVED. Это первый исполняемый каркас DDL, не утверждение о полной эквивалентности MySQL.

## Отображение типов

| MySQL physical type | SQLite representation | Примечание |
|---|---|---|
| BINARY(16) UUIDv7 | BLOB | CHECK длины 16 байт; canonical RFC byte order должен соблюдать codec приложения |
| DATETIME(6) UTC | TEXT | Хранить единый канонический UTC формат; SQLite не обеспечивает timezone semantics |
| DATE | TEXT | ISO-8601 `YYYY-MM-DD` |
| DECIMAL(p,s) | TEXT | Точное десятичное представление без IEEE-754 потерь; SQL-арифметика требует decimal-aware слоя |
| JSON object | TEXT + json_valid/json_type CHECK | Требуется SQLite JSON1; проверка объекта в DDL |
| VARCHAR/CHAR | TEXT | Длина отражена CHECK; collation BINARY для кодов должна быть подтверждена в итоговой версии |
| INT | INTEGER | UNSIGNED ограничивается CHECK |
| BOOLEAN | INTEGER | CHECK 0/1 |

## Что уже включено

- Таблицы из пяти текущих поколоночных физических спецификаций, включая supporting `balance_types` и технический Review Lock Registry.
- Колонки и nullability из спецификаций.
- PK, простые UNIQUE и явно записанные candidate UNIQUE.
- Простые FK и составные FK, явно указанные в строках колонок.
- CHECK для длины UUID BLOB, JSON object, BOOLEAN, unsigned integer и предварительных VARCHAR/CHAR limits.

## Что не следует считать реализованным одним DDL

1. Межстрочные и транзакционные правила: active membership, интервалы, lock order, ACL/delegation, самоприёмка, allocation totals, profile/rule compatibility, Ledger correction lifecycle.
2. Полные каталоги кодов и seed mappings: они остаются отдельными seed artifacts.
3. Индексы производительности: нужно перенести только после проверки точных access paths из спецификаций.
4. Append-only enforcement и triggers: требуют отдельного набора SQLite triggers и тестов.
5. Все FK, которые в исходнике обозначены только как command-level validation, намеренно не превращены в выдуманные FK.
6. SQLite JSON functions availability зависит от сборки SQLite.
7. DECIMAL TEXT сохраняет точность, но не обеспечивает числовое сравнение/суммирование обычными SQLite операторами.

## Обязательная следующая проверка

- Выполнить `sqlite3 :memory: < db/sqlite/schema.sql` на целевой SQLite runtime.
- Проверить число созданных таблиц, `PRAGMA foreign_key_check`, `PRAGMA integrity_check`.
- Добавить тесты валидных/невалидных BLOB UUID и JSON.
- Отдельно составить список пропущенных composite FK/candidate keys и индексов.
- Не маркировать SQLite PASS как MySQL 8.4 compatibility.
