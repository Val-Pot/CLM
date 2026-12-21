# CLM — Поколоночная физическая спецификация: Verification, Acceptance, Contribution и Ledger

**Статус:** рабочая редакция 0.2  
**СУБД:** MySQL 8.4 LTS / InnoDB  
**Основание:** CLM_ER_MODEL.md §§7–9 и ER-05—ER-16, ER-19—ER-20.  
**Граница:** проверка, приёмка, признание, оценка, учёт и Balance. DDL не создаётся.

## 1. Общие соглашения

- UUID PK/FK: UUIDv7 в BINARY(16), canonical RFC byte order, без time-part swapping (PT-01); до DDL зафиксировать codec и golden vectors.
- Моменты: DATETIME(6) UTC.
- Денежные и количественные значения: DECIMAL(p,s); точность отдельно по смыслу и единице.
- Валюта и unit хранятся отдельно от числа.
- Исторические результаты append-only по содержанию. Новый результат — новая строка с supersedes FK.
- Для всех project-scoped связей проверяется совпадение project_id составными FK там, где это практически возможно.
- Статус жизненного цикла записи не означает approval/acceptance, если это прямо не определено логической моделью.

## 2. VERIFICATION_RECORDS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| verification_record_id | BINARY(16) | NO | PK |
| contribution_input_id | BINARY(16) | NO | FK → contribution_inputs |
| result | VARCHAR(32) ASCII | NO | VERIFIED, NOT_VERIFIED, NEEDS_CLARIFICATION |
| record_status | VARCHAR(16) ASCII | NO | CURRENT или SUPERSEDED |
| verified_by_participant_id | BINARY(16) | NO | FK → project_participants |
| verified_by_user_id | BINARY(16) | NO | FK → users |
| verified_at | DATETIME(6) | NO | UTC |
| comment | TEXT | YES | |
| supersedes_verification_id | BINARY(16) | YES | Composite self-FK (contribution_input_id, supersedes_verification_id) → verification_records(contribution_input_id, verification_record_id) |

Ограничения:
- verified_by_participant_id относится к тому же Project, что и ContributionInput.
- verified_by_user_id соответствует User этого ProjectParticipant.
- UNIQUE(contribution_input_id, verification_record_id) — candidate key; повторная проверка — новая запись, ссылающаяся на предыдущую через composite self-FK, поэтому обе записи относятся к одному ContributionInput.
- UNIQUE(supersedes_verification_id) исключает разветвление линейной истории.
- Самоссылка запрещена CHECK; identity/Project и циклы контролируются серверной транзакцией.
- Проверка не является Acceptance и не создаёт Contribution.
- Самопроверка не запрещена универсально этой моделью; самоприёмка запрещена отдельно.
- После фиксации результат и основание не переписываются.

Индексы: (contribution_input_id, verified_at), (verified_by_participant_id, verified_at), UNIQUE(supersedes_verification_id).

## 3. ACCEPTANCES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| acceptance_id | BINARY(16) | NO | PK |
| contribution_input_id | BINARY(16) | NO | FK → contribution_inputs |
| decision | VARCHAR(24) ASCII | NO | Каталог решений уточнить |
| record_status | VARCHAR(16) ASCII | NO | CURRENT или SUPERSEDED |
| decided_by_participant_id | BINARY(16) | NO | FK → project_participants |
| decided_by_user_id | BINARY(16) | NO | FK → users |
| decided_at | DATETIME(6) | NO | UTC |
| comment | TEXT | YES | |
| supersedes_acceptance_id | BINARY(16) | YES | Composite self-FK (contribution_input_id, supersedes_acceptance_id) → acceptances(contribution_input_id, acceptance_id) |
| parameters_json | JSON | NO | JSON object; пустой объект при отсутствии параметров |

Ограничения:
- Принимающий ProjectParticipant относится к тому же Project, что и ContributionInput.
- Самоприёмка запрещена: decided_by_participant_id не совпадает с project_participant_id исходного ContributionInput.
- decided_by_user_id соответствует User принимающего ProjectParticipant.
- Делегирование приёмки в MVP не поддерживается.
- UNIQUE(contribution_input_id, acceptance_id) — candidate key; пересмотр — новая Acceptance с composite supersedes ссылкой, поэтому обе записи относятся к одному ContributionInput. UNIQUE(supersedes_acceptance_id) исключает разветвление.
- Обе записи относятся к одному ContributionInput; прежняя получает SUPERSEDED.
- parameters_json хранит параметры процедуры/группировки, не заменяет отдельные решения по каждому ContributionInput и не превращает голосование в Acceptance.
- Создание/замена Acceptance и фиксация review item REVISED выполняются атомарно, когда операция вызвана WorkLogCorrection review.

## 4. CONTRIBUTIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id) |
| contribution_type_id | BINARY(16) | NO | FK → contribution_types |
| recognized_at | DATETIME(6) | NO | UTC |
| status | VARCHAR(16) ASCII | NO | ACTIVE, SUPERSEDED, WITHDRAWN |
| created_at | DATETIME(6) | NO | UTC |
| supersedes_contribution_id | BINARY(16) | YES | Composite self-FK (project_id, project_participant_id, contribution_type_id, supersedes_contribution_id) → contributions(project_id, project_participant_id, contribution_type_id, contribution_id) |

Ограничения:
- ProjectParticipant относится к project_id.
- Contribution не объединяет разные Project, ProjectParticipant или ContributionType.
- Частичное признание и основания хранятся в ContributionSource.
- Candidate key UNIQUE(project_id, project_participant_id, contribution_type_id, contribution_id) поддерживает composite self-FK; пересмотр создаёт новую Contribution того же Project, ProjectParticipant и ContributionType.
- UNIQUE(supersedes_contribution_id) исключает ветвление.
- Предыдущая версия получает SUPERSEDED; WITHDRAWN — отдельный отзыв с основанием и аудитом.
- Contribution создаётся только при наличии применимого AgreementContributionRule и принятого основания согласно соответствующим правилам.
- Acceptance должна существовать и быть положительной, если acceptance_required = TRUE; если FALSE, отсутствие Acceptance само по себе не блокирует признание. Проверка выполняется в транзакционной recognition command.
- Contribution нельзя физически удалить или переписывать после фиксации.

Индексы: (project_id, project_participant_id, recognized_at), (project_id, contribution_type_id, status), UNIQUE(supersedes_contribution_id). Candidate key UNIQUE(project_id, contribution_id) для составных FK.

## 5. CONTRIBUTION_SOURCES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_source_id | BINARY(16) | NO | PK |
| contribution_id | BINARY(16) | NO | FK → contributions |
| contribution_input_id | BINARY(16) | NO | FK → contribution_inputs |
| contribution_input_value_id | BINARY(16) | YES | Nullable; составной FK с contribution_input_id на contribution_input_values(contribution_input_id, contribution_input_value_id) |
| allocated_value | DECIMAL(p,s) | YES | NULL для неколичественных фактов; иначе доля выбранной исходной величины |
| unit | VARCHAR(64) ASCII | YES | Совпадает с исходной величиной |
| source_role | VARCHAR(64) ASCII | NO | Каталог роли основания уточнить |
| shared_result_allocation_line_id | BINARY(16) | YES | Nullable FK → shared_result_allocation_lines; обязательна для источника, основанного на распределённом общем результате |

Ограничения:
- Contribution и ContributionInput должны иметь одинаковые Project, ProjectParticipant и ContributionType. По PD-11 это сложная цепочка без дополнительных supporting columns: согласованность обязательно проверяется recognition command под Project serialization anchor; прямые записи в обход команды запрещены. См. матрицу §3.6.1.
- Для количественного/денежного распределения contribution_input_value_id обязателен и идентифицирует точное исходное ContributionInputValue; для качественного основания он NULL. contribution_input_id остаётся обязательным и всегда указывает на исходный факт.
- Составной FK гарантирует, что выбранное ContributionInputValue принадлежит тому же ContributionInput. Для поддержки FK добавить UNIQUE(contribution_input_id, contribution_input_value_id) в contribution_input_values, сохранив PK по contribution_input_value_id.
- Если contribution_input_value_id IS NOT NULL, allocated_value и unit обязательны; unit должен совпадать с ContributionInputValue.unit, а currency_code наследуется через FK на выбранный ContributionInputValue и не дублируется в ContributionSource. Если FK NULL, allocated_value и unit также NULL.
- Сумма allocated_value по ContributionSource, чьи родительские Contribution имеют status=ACTIVE, для одного ContributionInputValue не превышает исходный value. Исторические источники SUPERSEDED/WITHDRAWN Contribution сохраняются, но не входят в текущую сумму. Проверка выполняется транзакционной командой: сначала блокируется Project serialization anchor, затем InputValue; сумма читается locking/current read. Создание/замена Contribution, изменение allocations и смена статуса Contribution используют тот же anchor. Обычный CHECK не может проверить межстрочную сумму.
- Один ContributionInput может быть основанием нескольких Contribution при частичном признании.
- Один Contribution может иметь несколько ContributionInput как основания.
- Для источника, возникшего из PD-12 allocation, `shared_result_allocation_line_id` обязателен; для обычного самостоятельного источника он NULL. AllocationLine и ContributionSource должны относиться к одному ProjectParticipant и одному ContributionInput. Contribution, ContributionInput и AllocationLine должны быть согласованы по Project; эти межсущностные условия проверяются recognition command под Project serialization anchor, если candidate composite FK не покрывает их без дублирования supporting columns.
- Единица/валюта и семантическая value role ContributionSource должны совпадать с выбранной AllocationLine и её ContributionInputValue. Нельзя складывать разные units, currencies или value roles.
- Сумма allocated_value активных ContributionSource, ссылающихся на одну AllocationLine, не превышает AllocationLine.allocated_value. Источники SUPERSEDED/WITHDRAWN не входят в текущую сумму. Это отдельный cap от ограничения по ContributionInputValue; оба проверяются в одной сериализованной recognition command.
- Ссылка на AllocationLine не отменяет существующую проверку: сумма активного признания из ContributionInputValue не превышает исходное value. Если source связан с AllocationLine, обе проверки обязательны.
- allocated_value отражает признанную долю, не повторяет исходное значение.
- Запрещать агрегирование разных unit, currency_code или value_role; value_role определяется выбранной строкой ContributionInputValue, а не копируется в ContributionSource.

Индексы: (contribution_id), (contribution_input_id), возможно UNIQUE(contribution_id, contribution_input_id, source_role) после проверки, допускаются ли несколько allocations одной пары/роли.

## 6. CONTRIBUTION_VALUATIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_valuation_id | BINARY(16) | NO | PK |
| contribution_id | BINARY(16) | NO | FK → contributions |
| amount | DECIMAL(p,s) | NO | Точность и знак уточнить |
| currency_or_unit | VARCHAR(64) ASCII | NO | Код валюты или единицы; длина согласована с unit catalogs |
| valuation_basis | VARCHAR(64) ASCII или TEXT | NO | Форма кода/описания уточнить |
| valued_at | DATETIME(6) | NO | UTC |
| agreement_version_id | BINARY(16) | YES | FK → agreement_versions |
| created_by_user_id | BINARY(16) | NO | FK → users |
| status | VARCHAR(16) ASCII | NO | ACTIVE, SUPERSEDED, WITHDRAWN |
| supersedes_valuation_id | BINARY(16) | YES | Self-FK |

Ограничения:
- ContributionValuation допускается только для процесса FULL; ProfileAssignment проверяется по каждому source ContributionInput, а не по текущему Project profile. Если valuation_required = TRUE, ContributionValuation обязателен для завершения договорного процесса; если FALSE, автоматическое требование оценки не возникает. Возможность добровольной оценки не должна выводиться физической схемой без отдельного правила.
- PD-09 USER APPROVED: ContributionValuation разрешена только если все source ContributionInput имеют ProfileAssignment FULL. valuation_required определяется согласованными AgreementContributionRule всех источников; конфликт правил блокирует операцию. Проверяется исторический ProfileAssignment каждого source input, не текущий Project profile.
- agreement_version_id, если задан, относится к тому же Project, что и Contribution. По PD-11 это сложная цепочка: проверка выполняется valuation command под Project serialization anchor; supporting project_id в ContributionValuation не добавляется. См. матрицу §3.6.1.
- Содержание оценки неизменяемо; изменение/отзыв — новая запись или статусный переход, предусмотренный логикой.
- При пересмотре новая запись и перевод предыдущей в SUPERSEDED атомарны.
- ACTIVE означает текущую запись, не approval.
- WITHDRAWN — отзыв без замены, причина фиксируется в AuditEvent/согласованном audit context.
- supersedes_valuation_id допускает связь с оценкой того же Contribution либо непосредственно предыдущей версии Contribution.
- При supersedes обе записи имеют одинаковые currency_or_unit и valuation_basis.
- При изменении basis или currency/unit создаётся отдельная серия без supersedes.
- UNIQUE(supersedes_valuation_id) исключает ветвление серии.
- Проверка профиля, Project, basis и unit/currency требует транзакционной команды; часть FK может быть составной.

Индексы: (contribution_id, status, valued_at), (agreement_version_id), UNIQUE(supersedes_valuation_id).

## 7. BALANCE_TYPES — справочник

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| balance_type_id | BINARY(16) | NO | PK |
| code | VARCHAR(64) ASCII | NO | UNIQUE; стабильный код |
| name | VARCHAR(200) | NO | |
| description | TEXT | YES | |
| status | VARCHAR(16) ASCII | NO | ACTIVE / RETIRED; каталог кодов уточнить |

Ограничения:
- Справочник — единственный источник допустимых типов остатка для LedgerEntry.
- code уникален и после использования не переименовывается; устаревшие типы переводятся в RETIRED, но не удаляются.
- Нельзя выводить тип остатка из entry_type.
- Конкретный список кодов и возможность добавления новых типов фиксируются отдельным каталогом до DDL.

## 8. CONTRIBUTION_LEDGER_ENTRIES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| ledger_entry_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id) |
| contribution_id | BINARY(16) | YES | Composite FK (project_id, contribution_id) → contributions(project_id, contribution_id); nullable for entries without direct Contribution |
| entry_type | VARCHAR(32) ASCII | NO | Каталог типов операции уточнить |
| balance_type_id | BINARY(16) | NO | FK → balance_types; явное измерение типа остатка, не выводится через entry_type |
| quantity | DECIMAL(p,s) | YES | Точность/обязательность уточнить |
| unit | VARCHAR(64) ASCII | YES | |
| amount | DECIMAL(p,s) | YES | Точность/обязательность уточнить |
| currency | CHAR(3) ASCII | YES | ISO 4217, если денежная запись |
| occurred_at | DATETIME(6) | NO | UTC |
| recorded_at | DATETIME(6) | NO | UTC |
| source_reference | VARCHAR(255) или TEXT | NO | Формат ссылки уточнить |
| reason | TEXT | YES | Необязательное пояснение; обязательная причина LedgerCorrection хранится отдельно |
| created_by_user_id | BINARY(16) | NO | FK → users |

Ограничения:
- ProjectParticipant и Contribution, если указан, принадлежат project_id.
- contribution_id может быть NULL для допустимой корректирующей записи. source_reference остаётся обязательным атрибутом LedgerEntry; отдельная обязательность reason для такой записи логической ER не установлена.
- Запись после проведения append-only; UPDATE/DELETE запрещены.
- Исправление только через ContributionLedgerCorrection.
- Не добавлять reverses_entry_id: связь сторно/замены хранится только в LedgerCorrection.
- PD-02 USER APPROVED: ровно одна форма записи — `(quantity, unit)` XOR `(amount, currency)`. Обе пары не могут быть заполнены одновременно; каждая пара заполняется целиком. CHECK: `(quantity IS NOT NULL AND unit IS NOT NULL AND amount IS NULL AND currency IS NULL) OR (quantity IS NULL AND unit IS NULL AND amount IS NOT NULL AND currency IS NOT NULL)`. Нулевые/отрицательные значения дополнительно ограничиваются по entry_type.
- Не суммировать разные unit/currency или balance_type без отдельного правила.
- `balance_type_id` является явным атрибутом LedgerEntry по ранее согласованному PD-01; он ссылается на справочник типов баланса и не выводится из entry_type.
- Для каждой записи известны автор, время регистрации, основание и тип операции.
- Допустимые entry_type и сочетания quantity/unit/amount/currency должны быть каталогизированы до DDL.

Индексы: (project_id, project_participant_id, occurred_at), (contribution_id, occurred_at), (project_id, entry_type, occurred_at), (source_reference). Candidate key UNIQUE(project_id, ledger_entry_id) для проверки принадлежности legs одному Project.

## 9. CONTRIBUTION_LEDGER_CORRECTIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| ledger_correction_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| source_entry_id | BINARY(16) | NO | Composite FK (project_id, source_entry_id) → contribution_ledger_entries(project_id, ledger_entry_id) |
| reversal_entry_id | BINARY(16) | NO | Composite FK (project_id, reversal_entry_id) → contribution_ledger_entries(project_id, ledger_entry_id) |
| replacement_entry_id | BINARY(16) | YES | Composite FK (project_id, replacement_entry_id) → contribution_ledger_entries(project_id, ledger_entry_id) |
| reason | TEXT | NO | Обязательная причина |
| created_by_user_id | BINARY(16) | NO | FK → users |
| created_at | DATETIME(6) | NO | UTC |

Ограничения:
- Одна операция исправления относится к одной исходной записи.
- UNIQUE(source_entry_id) — одна исходная запись не исправляется несколькими непосредственными correction operations; если логическая модель допускает повторное исправление replacement leg, новая correction ссылается на replacement leg как на новый source.
- reversal_entry_id обязателен, replacement_entry_id необязателен.
- source/reversal/replacement относятся к одному Project и совместимым participant, balance_type, unit и currency.
- Сторно компенсирует source; replacement отражает корректный результат при необходимости.
- Исходная запись не изменяется и не удаляется.
- Нельзя использовать исходную запись как reversal или replacement; ID всех legs должны быть различны.
- Проверка сумм/знаков и принадлежности выполняется транзакционной command service под Project serialization anchor; CHECK проверяет только внутристочные условия. Source должен быть текущей эффективной записью и не иметь уже созданной Correction.
- Создание reversal/replacement entries и LedgerCorrection — одна транзакция.

Индексы: UNIQUE(source_entry_id), UNIQUE(reversal_entry_id), UNIQUE(replacement_entry_id), (project_id, created_at).

## 10. BALANCES — VIEW / CACHE, НЕ ПЕРВИЧНЫЙ ЖУРНАЛ

Логический ключ: project_id + project_participant_id + balance_type + unit_or_currency. Значение вычисляется из Ledger.

В MVP не создавать таблицу balances и не вводить cache/snapshot. Любое последующее кеширование требует измеренной потребности, отдельного решения и механизма сверки с полным Ledger.

Если в будущем появится cache, он не может стать источником финансово-учётной истины и должен полностью восстанавливаться из Ledger.

Не закрывать список balance_type до согласования. Разные balance_type, unit и currency не объединяются автоматически.

## 11. Ключевые транзакционные команды

### 11.1. Признание Contribution

В одной транзакции:
1. Заблокировать ContributionInput и применимые Acceptance/правило.
2. Проверить применимость AgreementContributionRule, профиль, принятое основание и ACL.
3. Проверить однородность Project, ProjectParticipant и ContributionType.
4. Создать Contribution и ContributionSource rows.
5. Проверить сумму allocations по каждому ContributionInput в той же unit/value_role.
6. Зафиксировать все записи атомарно.

### 11.2. Пересмотр Contribution / Valuation

- Новая версия создаётся отдельной строкой.
- Проверить supersedes chain, identity, basis и unit/currency.
- Закрытие/статус предыдущей версии и создание новой выполняются атомарно.
- В открытом WorkLogCorrection review обычная команда запрещена; допускается только соответствующая команда review.

### 11.3. LedgerCorrection

- Заблокировать Project serialization anchor первым, затем source LedgerEntry.
- Проверить locking/current read, что source — текущая эффективная запись и ещё не исправлен.
- Создать обязательную reversal leg и необязательную replacement leg.
- Создать LedgerCorrection со ссылками на legs.
- Проверить согласованность project/participant/unit/currency/balance_type и утверждённые правила знаков; точная формула reversal остаётся открытым экономическим решением.
- Зафиксировать в одной транзакции.
- Повторное исправление относится к актуальной replacement leg отдельной операцией.

## 12. Открытые решения до DDL

1. Полные каталоги decision, record_status, contribution.status, valuation_basis, entry_type, balance_type и source_role.
2. DECIMAL(p,s), знак, диапазон и округление для allocated_value, valuation amount, Ledger quantity/amount и voting/balance aggregates.
3. Правило знаков и формулы сторно для разных entry_type.
4. Проверка согласованности Project/Participant/ContributionType между Contribution и ContributionInput в ContributionSource; Project для AgreementVersion в ContributionValuation; same-Project checks для Verification/Acceptance; same-participant/unit/currency/balance_type для LedgerCorrection. Утвердить supporting columns + composite FK либо command-level transactional checks.
5. Как хранить source_reference и какие reference types допустимы.
6. Политика retention/архивации append-only Ledger и audit.
7. Нужна ли отдельная reason сущность для отзыва Valuation или достаточно обязательного AuditEvent.
8. Допускаются ли несколько ContributionSource для одной пары Contribution + ContributionInput + source_role; если нет — включить соответствующий UNIQUE.
9. Каталог BalanceType и правила добавления/устаревания кодов.

## 13. Проверка логических инвариантов

- Verification и Acceptance независимы.
- Самоприёмка запрещена; проверка не создаёт Contribution.
- Contribution связывает только один Project, одного ProjectParticipant и один ContributionType.
- ContributionSource поддерживает M:N и частичное признание.
- ContributionValuation — отдельная историческая оценка; ACTIVE не означает approval.
- Ledger append-only; корректировка всегда через отдельный correction с обязательным сторно.
- Balance производен от Ledger и разделён по participant, balance_type, unit/currency.
- WorkLogCorrection review охватывает Contribution, Valuation и Ledger; замены и сторно фиксируются отдельными записями.


## 9.1. Согласованная политика LedgerCorrection для MVP

Пользователь утвердил **полное сторно**, не partial reversal. Reversal полностью компенсирует source в той же измерительной форме: quantity+unit либо amount+currency. Project, Participant, balance_type и unit/currency должны совпадать. Replacement leg необязательна и создаётся отдельной новой LedgerEntry; source не изменяется. Повторное исправление разрешено только для текущей replacement leg.

Нельзя получать reversal простым отрицанием числа без учёта семантики `entry_type`. До DDL требуется явная матрица допустимых source/reversal/replacement entry_type и знаков; dedicated REVERSAL code не считается автоматически утверждённым.


## 10. Historical result payload immutability — SQLite audit implementation

The following records are immutable by content after insertion. A new result/valuation/contribution is represented by a successor row; the predecessor may receive only its lifecycle status change:

- `verification_records`: `CURRENT → SUPERSEDED` only;
- `acceptances`: `CURRENT → SUPERSEDED` only;
- `contributions`: `ACTIVE → SUPERSEDED` or `ACTIVE → WITHDRAWN` only;
- `contribution_valuations`: `ACTIVE → SUPERSEDED` or `ACTIVE → WITHDRAWN` only.

The SQLite derivative now has BEFORE UPDATE guards that permit only those status-only transitions, plus BEFORE DELETE guards. All payload, identity, actor, timestamp, lineage and measurement/valuation amount fields remain immutable. The command that performs WITHDRAWN must still write the reason and AuditEvent atomically; the row trigger alone cannot prove that cross-table command invariant.

Executable evidence: `tests/sqlite_review_closure_relational_smoke.py`, complete SQLite Actions run **#211**, run ID **50006018998**, commit `0cede04aacb2aed9d59cc77b603e2c414a879269` — **SUCCESS**.

This is SQLite derivative enforcement only. Equivalent MySQL 8.4 triggers/privileges or command-service guards must be designed and tested separately before canonical DDL approval.
