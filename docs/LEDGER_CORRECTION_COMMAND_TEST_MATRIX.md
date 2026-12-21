# CLM — LedgerCorrection: матрица command-level тестирования

**Статус:** TEST PLAN / NOT EXECUTED  
**Основание:** `docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md` §§8–9, 9.1, 11.3; `docs/CLM_PHYSICAL_INTEGRITY_MATRIX_MYSQL.md` §3.6.1; migration register COR-CMD-006/007.  
**Граница:** транзакционная команда исправления Ledger. Документ не утверждает новую финансовую формулу и не меняет Physical Model.

## 1. Уже подтверждено на уровне SQLite

| Инвариант | Доказательство | Что это не доказывает |
|---|---|---|
| Quantity/unit XOR amount/currency для LedgerEntry | SQLite positive/negative row-level smoke | Допустимые знаки и значения для entry_type |
| Source, reversal и optional replacement имеют разные ID | SQLite CHECK/UNIQUE smoke | Совпадение экономических dimensions |
| Одна source leg не используется в нескольких corrections | SQLite UNIQUE smoke | Что source является текущей effective |
| Одна reversal leg не используется повторно | SQLite UNIQUE smoke | Полная компенсация source |
| Одна replacement leg не повторяется в роли replacement | SQLite UNIQUE smoke | Корректность replacement по смыслу |
| Replacement может стать source следующей correction | SQLite row-level lineage smoke | Что любая устаревшая leg отвергается |
| Все три legs принадлежат Project из Correction | SQLite composite FK tests, run `49875835432` SUCCESS | Participant, balance_type, unit/currency и transaction semantics |

Все перечисленные проверки — `REPO_SQLITE`. MySQL 8.4 не запускался.

## 2. Обязательные предусловия команды

1. Начать транзакцию и первой блокировать Project serialization anchor через `SELECT ... FOR UPDATE`.
2. Source LedgerEntry читать после anchor как locking/current read.
3. Проверить effective lineage: запись не исправлялась ранее как source и не является reversal leg. Replacement предыдущей correction может стать source следующей операции, пока сама остаётся effective.
4. Проверить отсутствие активного Review Lock на source. Обычная коррекция при открытом WorkLogCorrection review запрещена; review-путь требует соответствующего review context и владения lock.
5. Проверить ACL вызывающего участника/пользователя по утверждённому ACL inventory; документ не вводит новое permission name.
6. Создать обязательную reversal leg, optional replacement и LedgerCorrection атомарно. UPDATE/DELETE существующего LedgerEntry запрещены.

## 3. Проверки dimensions

Source, reversal и optional replacement должны иметь одинаковые:
- Project;
- ProjectParticipant;
- `balance_type_id`;
- форму измерения: quantity + unit либо amount + currency;
- unit в quantity-form либо currency в amount-form.

Нельзя смешивать quantity-form и amount-form между legs. Replacement сохраняет перечисленные dimensions, но его величина может отличаться от source, поскольку отражает исправленный результат.

Reversal полностью компенсирует source. **Числовая формула, знак и допустимые сочетания `entry_type` остаются OPEN.** До утверждения отдельной матрицы нельзя предполагать простое отрицание quantity/amount или конкретный REVERSAL entry_type.

## 4. Матрица command-level сценариев

| ID | Сценарий | Ожидаемый результат | Статус |
|---|---|---|---|
| LC-CMD-001 | Исправление текущей source без replacement | Correction + reversal фиксируются одной транзакцией | NOT EXECUTED |
| LC-CMD-002 | Исправление текущей source с replacement | Correction + reversal + replacement фиксируются одной транзакцией | NOT EXECUTED |
| LC-CMD-003 | Повторная коррекция исходной source | Отказ; source уже исправлена | NOT EXECUTED |
| LC-CMD-004 | Коррекция текущей replacement предыдущей операции | Разрешена как новая correction, если replacement остаётся effective | NOT EXECUTED |
| LC-CMD-005 | Коррекция reversal leg предыдущей операции | Отказ; reversal не является replacement/effective result | NOT EXECUTED |
| LC-CMD-006 | Коррекция устаревшей source из более ранней цепочки | Отказ | NOT EXECUTED |
| LC-CMD-007 | Source/reversal с разными Project или Participant | Отказ до commit | NOT EXECUTED |
| LC-CMD-008 | Source/reversal с разными balance_type | Отказ до commit | NOT EXECUTED |
| LC-CMD-009 | Quantity-form source и amount-form reversal | Отказ до commit | NOT EXECUTED |
| LC-CMD-010 | Разные unit или currency | Отказ до commit | NOT EXECUTED |
| LC-CMD-011 | Replacement с несовпадающими dimensions | Отказ до commit | NOT EXECUTED |
| LC-CMD-012 | Неполная компенсация reversal | Отказ после утверждения entry_type/sign matrix | BLOCKED: ECONOMIC RULE OPEN |
| LC-CMD-013 | Недопустимая комбинация entry_type | Отказ после утверждения entry_type/sign matrix | BLOCKED: ECONOMIC RULE OPEN |
| LC-CMD-014 | Ошибка при вставке leg после начала операции | Полный rollback; нет orphan LedgerEntry и Correction | NOT EXECUTED |
| LC-CMD-015 | Повтор запроса после timeout/неизвестного результата | Идемпотентный исход либо однозначный конфликт; дубль не создаётся | NOT EXECUTED |
| LC-CMD-016 | Два конкурентных запроса исправляют одну source | Ровно один commit; второй перечитывает effective state и отказывает | NOT EXECUTED |
| LC-CMD-017 | Source входит в открытый Review Lock | Обычная команда отклоняется | NOT EXECUTED |
| LC-CMD-018 | Коррекция из разрешённого WorkLogCorrection review context | Source совпадает с ReviewItem; correction и item decision атомарны | NOT EXECUTED |
| LC-CMD-019 | ReviewItem LEDGER ссылается на другую source, чем LedgerCorrection.source_entry_id | Отказ | NOT EXECUTED |
| LC-CMD-020 | Недостаточно прав у Actor | Отказ; Ledger и Correction не меняются | NOT EXECUTED |

## 5. Атомарность и сохранность истории

При отказе после начала транзакции проверить, что:
- reversal leg не осталась;
- replacement leg не осталась;
- LedgerCorrection не осталась;
- source LedgerEntry не изменена и не удалена;
- при review-пути ReviewItem decision не изменён отдельно;
- AuditEvent создаётся в той же транзакции при успешной операции.

При успехе source остаётся неизменной, история представлена отдельными LedgerEntry и LedgerCorrection.

## 6. Конкурентные сценарии InnoDB

1. Два соединения исправляют одну source: Project anchor сериализует команды; вторая после anchor перечитывает effective state и не создаёт вторую correction.
2. Одна команда исправляет replacement, другая одновременно пытается исправить ту же replacement: фиксируется ровно одна операция.
3. Deadlock/lock timeout: rollback всей транзакции; retry начинается с повторного Project anchor и повторной проверки lineage, не с последнего SQL statement.
4. Разные Project: независимые операции не должны блокировать друг друга через чужой Project anchor.

## 7. Блокеры выполнения

- В репозитории сейчас нет подтверждённой production LedgerCorrection command implementation; модель и SQLite DDL smoke сами по себе не являются command layer.
- Требуется утверждённая матрица допустимых `entry_type` и знаков для полного reversal.
- Требуется полный ACL mapping для Ledger operations.
- Для транзакционных и конкурентных тестов требуется MySQL 8.4 test environment.

**Не подменять отсутствующий command layer имитацией тестовых SQL-вставок.** До появления сервиса и утверждения экономической матрицы все command-level результаты остаются NOT VERIFIED.
