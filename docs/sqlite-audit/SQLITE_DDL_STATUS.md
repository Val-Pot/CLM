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

- 53 таблицы из пяти текущих поколоночных физических спецификаций, включая supporting `balance_types`; дополнительно создана техническая `review_lock_registry`. Всего в SQLite DDL — 54 таблицы.
- Отдельные `work_log_measurements` и `work_log_correction_reviewer_assignments`, ранее ошибочно не выделенные при первом извлечении, теперь включены.
- Простые FK направлены на PK родительских таблиц, а не на одноимённые колонки дочерних таблиц.
- Колонки и nullability из спецификаций.
- PK, простые UNIQUE и явно записанные candidate UNIQUE.
- Простые FK и составные FK, явно указанные в строках колонок.
- CHECK для длины UUID BLOB, JSON object, BOOLEAN, unsigned integer и предварительных VARCHAR/CHAR limits.

## Что не следует считать реализованным одним DDL

1. Межстрочные и транзакционные правила: active membership, интервалы, lock order, ACL/delegation, самоприёмка, allocation totals, profile/rule compatibility, Ledger correction lifecycle.
2. Полные каталоги кодов и seed mappings: они остаются отдельными seed artifacts.
3. Индексы производительности: нужно перенести только после проверки точных access paths из спецификаций.
4. Append-only enforcement: реализованы узкие SQLite triggers для пяти строго неизменяемых таблиц; остальные lifecycle/versioned records требуют отдельной проверки.
5. Все FK, которые в исходнике обозначены только как command-level validation, намеренно не превращены в выдуманные FK.
6. SQLite JSON functions availability зависит от сборки SQLite.
7. DECIMAL TEXT сохраняет точность, но не обеспечивает числовое сравнение/суммирование обычными SQLite операторами.

## Обязательная следующая проверка

- Выполнить `sqlite3 :memory: < db/sqlite/schema.sql` на целевой SQLite runtime.
- Проверить число созданных таблиц, `PRAGMA foreign_key_check`, `PRAGMA integrity_check`.
- Добавить тесты валидных/невалидных BLOB UUID и JSON.
- Отдельно составить список пропущенных composite FK/candidate keys и индексов.
- Не маркировать SQLite PASS как MySQL 8.4 compatibility.


## Текущее состояние проверки

- DDL пересобран после исправления извлечения вложенных секций спецификации и разрешения FK на родительские PK.
- Добавлен GitHub Actions workflow `.github/workflows/sqlite-schema-check.yml` для запуска DDL в SQLite in-memory и выполнения `integrity_check` / `foreign_key_check`; ожидаемое количество таблиц — 54.
- GitHub Actions run #8 завершился SUCCESS на commit `1d064d4210ebe91cb38a2549b5b1e324b03dd41`: SQLite исполнила весь DDL; создано 54 таблицы; `integrity_check=ok`; `foreign_key_check` не выявил ошибок.
- Файл остаётся DRAFT / MODEL_DERIVED: успешный синтаксический/runtime smoke не подтверждает все бизнес-инварианты, полноту индексов или эквивалентность MySQL. Нельзя считать его готовой или полностью эквивалентной MySQL схемой.

## Семантический smoke — 16.12.2026

В tests/sqlite_semantic_smoke.py добавлены тесты на реальные INSERT/UPDATE в in-memory SQLite:

- UUID: короткий BLOB отклоняется, 16-байтовый BLOB принимается.
- JSON: массив отклоняется, JSON object принимается.
- FK: ссылка на отсутствующий Workspace отклоняется при включённом PRAGMA foreign_keys.
- WorkLogCorrection ReviewItem: REVISED требует одновременно source и replacement; NO_EXISTING_RESULT допускает отсутствие source.
- ReviewLockRegistry: второй активный lock на тот же typed resource отклоняется; после release повторное получение допускается; несовпадение resource_type и typed ID отклоняется.
- LedgerEntry: допускается quantity/unit XOR amount/currency; смешанная, неполная и пустая формы отклоняются.

В ходе тестирования исправлены два дефекта схемы:
1. Скобки в REVISED CHECK были расставлены так, что обязательность replacement фактически относилась только к Ledger source. Теперь source и replacement проверяются как две обязательные группы для всех стадий.
2. В contribution_ledger_entries отсутствовал согласованный PD-02 CHECK для XOR двух форм измерения. Ограничение добавлено.

GitHub Actions run #49836219002 завершился SUCCESS на commit cab8875e65452daa03353e69e278198956f9a7b4:
- DDL execution PASS; 54 таблицы.
- integrity_check=ok.
- foreign_key_check=PASS.
- Semantic smoke PASS по перечисленным сценариям.

Это ограниченный набор row-level smoke tests, а не исчерпывающая проверка всех CHECK/FK/индексов и не доказательство MySQL 8.4 совместимости. В частности, LedgerCorrection sign/dimension consistency, decimal precision/arithmetic, complete code catalogs, full stage/source semantics, transactional invariants, append-only behavior и concurrent lock protocol остаются за пределами данного набора. SQLite schema остаётся DRAFT / MODEL_DERIVED.


## Дополнительные семантические проверки — LedgerCorrection и ReviewItem

В SQLite DDL уточнены ограничения, прямо зафиксированные в физических спецификациях:

- LedgerCorrection: source, reversal и optional replacement legs не могут повторять ID друг друга.
- Каждая source leg может быть источником только одной непосредственной LedgerCorrection; reversal и replacement legs также не могут повторно использоваться в других corrections.
- ReviewItem: NOT_APPLICABLE, как и NO_CHANGE_REQUIRED, требует rationale.
- ReviewItem без принятого decision не может содержать replacement leg.

Добавлены INSERT-negative/positive сценарии для этих условий в tests/sqlite_semantic_smoke.py. При проверке stage-level ReviewItem тесты разделены по correction_id: уникальность одного stage-level item на correction/stage является ожидаемым ограничением, а не дефектом схемы.

GitHub Actions run #49837909017 завершился SUCCESS на commit 12cc1e58138cf12cf639f1789b410a09667d429f. Проверка DDL, 54 таблиц, integrity_check, foreign_key_check и все семантические smoke cases прошли.

Граница проверки: полное равенство source/reversal по сумме и знаку, совпадение participant/balance_type/unit/currency, проверка source как текущей эффективной записи и запрет повторного исправления неактуальной replacement leg остаются транзакционными правилами и не доказываются этими row-level тестами. Не добавлялись фиктивные SQL CHECK для этих межстрочных условий. Schema остаётся DRAFT / MODEL_DERIVED.


## AgreementVersion и MeasurementRecord — семантические проверки

По сверке с physical specs дополнена производная SQLite схема:

- AgreementVersion: version_no строго положительный; valid_to не может быть раньше valid_from (равные даты допустимы по текущей спецификации).
- MethodVersion: version_no строго положительный; UNIQUE(measurement_method_id, version_no); valid_to строго позже valid_from, что соответствует полуоткрытому интервалу [valid_from, valid_to).
- MeasurementRecord: добавлен candidate key (contribution_input_id, measurement_record_id), composite self-FK для supersedes в пределах одного ContributionInput, запрет самоссылки и UNIQUE(supersedes_measurement_record_id), исключающий двух непосредственных преемников.

Добавлены положительные и отрицательные INSERT tests для границ интервалов, нулевого version_no, уникальности MethodVersion и цепочки supersedes.

GitHub Actions run #49838162889 завершился SUCCESS на commit b2a0b03a4aafaa5341f8b8d957108fd54c076674. DDL smoke и семантический набор прошли.

Не проверены этим набором: запрет UPDATE использованной MethodVersion/MeasurementRecord, отсутствие циклов в supersedes chain, фактическая применимость MethodVersion к AgreementContributionRule и MeasurementRequired, непересечение AgreementVersion intervals (оно остаётся открытым бизнес-решением). Эти правила требуют command-level транзакционных проверок и/или отдельного тестового сценария с полноценными parent fixtures. Статус схемы остаётся DRAFT / MODEL_DERIVED.


## WorkLogCorrection и ReviewerAssignment — семантическое покрытие

Сверка физической спецификации с актуальной SQLite-схемой выявила два разных случая:
- ReviewerAssignment: partial UNIQUE index `ux_reviewer_assignment_active_correction` уже существовал; добавлены отдельные positive/negative тесты его поведения и revoke lifecycle.
- WorkLogCorrection: отсутствовали UNIQUE(source_work_log_id), UNIQUE(replacement_work_log_id), CHECK связи correction_type/replacement и проверки review status/reviewer metadata; эти row-level ограничения добавлены в производную SQLite schema.

Добавлены positive/negative INSERT/UPDATE tests:
- WorkLogCorrection: REPLACE требует replacement, CANCEL запрещает replacement; source и replacement legs уникальны по роли; неизвестный review status отклоняется; закрытый review требует reviewer/time; reviewer и timestamp парны; NOT_APPLICABLE не допускает reviewer/time.
- ReviewerAssignment: только одно активное назначение на Correction; revoke metadata — все три поля NULL либо все NOT NULL; revoked_at строго позже assigned_at; после отзыва допускается новое активное назначение.

**Граница доказательства:** `REPO_SQLITE`, row-level only. Same-Project FK behavior в этом блоке не тестировался; также не проверены source WorkLog ACTIVE/downstream lock, identity автора, активность Reviewer/роль, права назначающего, CO-02, атомарность назначения/замены/отзыва, role-loss и конкурентные гонки. SQLite partial UNIQUE не доказывает MySQL 8.4 generated-column feasibility.


Повторный GitHub Actions run **49874202472** завершился **SUCCESS** на commit `3c51c8f4c009a948f46fbb974792e0be16c62658` (push, ветка `physical/mysql-design`): DDL execution PASS, 54 таблицы, `integrity_check=ok`, `foreign_key_check=PASS`, semantic smoke PASS, включая новые WorkLogCorrection и ReviewerAssignment сценарии. Это SQLite row-level evidence; MySQL 8.4 DDL и транзакционные/конкурентные проверки не выполнялись.


## LedgerCorrection — расширение row-level identity tests

По §9 и §9.1 Recognition/Ledger specification расширены проверки leg identity:
- replacement_entry_id остаётся необязательным;
- replacement leg одной correction может стать source следующей correction;
- одна replacement leg не может повторно использоваться в роли replacement;
- ранее проверенные запреты повторного source/reversal и совпадения legs в одной correction сохранены.

Тесты ограничены UNIQUE/CHECK semantics. Они не доказывают, что source является текущей effective entry, что reversal полностью компенсирует source, что совпадают participant/balance_type/unit/currency, либо что знаки совместимы с entry_type. Эти правила остаются COR-CMD-006/007 и требуют транзакционного command layer; точная формула знака остаётся OPEN.


LedgerCorrection expanded semantic smoke — GitHub Actions run **49874464060**: **SUCCESS** on test commit `0f5b3532c85dce706ab81d594eb1bf824c12b5e0`. DDL execution, 54 tables, integrity/FK checks and semantic smoke all passed. Covered optional replacement, replacement-as-next-source and duplicate replacement role. This remains row-level SQLite evidence only; current-effective-source, full reversal dimensions/signs and atomic transaction remain unverified.


Повторный полный прогон после устранения ошибок тестовых фикстур: GitHub Actions run **49874541373** завершился **SUCCESS** на commit `b62c2c33480c4684f7a0569be1a5bc17a31e4ce8`. DDL execution PASS, 54 таблицы, integrity_check=ok, foreign_key_check=PASS, semantic smoke PASS. Отдельный schema-only run **49874517443** также SUCCESS на commit `88d9694d2c0ae479750b79a6b0912d2f824d17bf`.

SQLite evidence не закрывает MySQL 8.4 DDL feasibility, same-Project command paths, Reviewer role/permission/CO-02, WorkLog source state, atomic lifecycle transitions и concurrent assignment/revocation races.

## MeasurementRecord / MethodVersion — FK и lifecycle enforcement audit

Физические спецификации и integrity matrix сверены:
- MeasurementRecord имеет same-Project composite FK на ContributionInput и composite self-FK, ограничивающий predecessor тем же ContributionInput.
- Candidate key и UNIQUE(predecessor) обеспечивают одну непосредственную successor-запись; self-link запрещён.
- После фиксации MeasurementRecord неизменяемы измеренный результат и основание; lifecycle status может меняться на SUPERSEDED.
- Использованная MethodVersion должна оставаться доступной, а её definition после использования неизменяема.
- Supersedes chain должна быть линейной и без циклов; cycle detection — транзакционная команда.
- Применимость MethodVersion зависит от ContributionInput profile и AgreementContributionRule/MeasurementRequired и проверяется при создании MeasurementRecord.

Добавлен отдельный in-memory SQLite fixture с включёнными FK: проверены валидная цепочка supersedes в пределах одного Input, отказ cross-Input predecessor, отказ mismatched Project/Input и запрет удаления MethodVersion, на которую ссылается MeasurementRecord.

**Не реализовано/не доказано:** UPDATE immutability для MeasurementRecord payload; запрет изменения MethodVersion.definition после использования; отсутствие циклов длиной более одного ребра; applicability к Rule/Profile/measurement_required. Не добавлялись triggers: единый enforcement approach для append-only ещё не утверждён. Эти пункты остаются command/trigger design gates, а не row-level PASS.


## WorkLogCorrection / ReviewerAssignment — same-Project composite FK tests

Добавлен отдельный in-memory SQLite fixture с включённым `PRAGMA foreign_keys=ON` после row-level smoke-блока. Проверено:
- валидные WorkLogCorrection source/replacement внутри одного Project;
- отказ Correction с source WorkLog из другого Project;
- отказ Correction с replacement WorkLog из другого Project;
- валидный ReviewerAssignment с Correction, Reviewer и assigner из одного Project;
- отказ cross-Project Reviewer, assigner и revoker.

GitHub Actions run **49874974873** завершился **SUCCESS** на commit `ebed1741fbaae17c653888dc1551b7fbbbd7b43b`: DDL execution PASS, 54 таблицы, integrity_check=ok, foreign_key_check=PASS, semantic smoke PASS.

Это доказывает только физические same-Project composite FK. Активность ProjectParticipant, роль REVIEWER, права assigner, CO-02, связь corrected_by с автором WorkLog, downstream lock, атомарность correction/reviewer lifecycle и конкурентные гонки остаются command-level NOT_VERIFIED.


## ReviewItem — полный row-level stage CHECK coverage

Расширен `tests/sqlite_semantic_smoke.py` для всех шести стадий: MEASUREMENT, VERIFICATION, ACCEPTANCE, CONTRIBUTION, VALUATION и LEDGER. Для каждой стадии проверена допустимая пара source/replacement. Дополнительно проверены отрицательные случаи: source из другой стадии, replacement из другой стадии, несколько source identities, неизвестный stage, отсутствие replacement для REVISED, replacement при NO_CHANGE_REQUIRED, source при NOT_APPLICABLE, отсутствие rationale для NO_CHANGE_REQUIRED и отсутствие reviewer/timestamp при принятом decision. Проверены уникальность source identity и stage-level item в рамках Correction, а также допустимость pending stage-level item.

GitHub Actions run **49875559130** завершился **SUCCESS** на commit `70c969eafcb84ae68d91b02796ac8f1ec45026ad`: DDL execution PASS, 54 таблицы, integrity_check=ok, foreign_key_check=PASS, semantic smoke PASS. Следующий commit обновляет только метку набора CASES и не меняет тестовую логику; его CI будет проверен отдельно.

Граница доказательства: это SQLite row-level CHECK/UNIQUE evidence. Совпадение source/replacement объектов с WorkLogCorrection и конкретными downstream сущностями, включая равенство `source_ledger_entry_id` и `LedgerCorrection.source_entry_id`, остаётся command-level NOT_VERIFIED. MySQL 8.4 CHECK/generated-column/UNIQUE semantics не проверены.


## LedgerCorrection — same-Project composite FK coverage

В FK-enabled SQLite fixture добавлены LedgerEntry для двух Project и проверены:
- допустимая LedgerCorrection, у которой source, reversal и replacement принадлежат одному Project;
- отказ при source leg из другого Project;
- отказ при reversal leg из другого Project;
- отказ при replacement leg из другого Project.

GitHub Actions run **49875835432** завершился **SUCCESS** на commit `2f0f969fdbb4d035f38133a06dea1e771ed5609c`: DDL execution PASS, 54 таблицы, integrity_check=ok, foreign_key_check=PASS, semantic smoke PASS.

Это подтверждает только same-Project composite FK. Совпадение ProjectParticipant, balance_type и unit/currency между legs, full reversal, current-effective source, атомарность создания legs и Correction, повторное исправление только актуальной replacement leg и конкурентная гонка не проверялись. Формула reversal/entry_type остаётся OPEN; нельзя трактовать этот FK smoke как доказательство финансовой корректности сторно.


## Command-level test plans — LedgerCorrection и MeasurementRecord/MethodVersion

Подготовлены два acceptance matrix документа:
- `docs/LEDGER_CORRECTION_COMMAND_TEST_MATRIX.md` — LC-CMD-001…020: effective lineage, dimensions, full reversal, atomicity, Review Lock integration, ACL и InnoDB concurrency. Все command-level cases остаются NOT EXECUTED; sign/entry_type matrix остаётся OPEN.
- `docs/MEASUREMENT_METHOD_COMMAND_TEST_MATRIX.md` — MR-CMD-001…020: profile/rule applicability, append-only lifecycle, supersedes cycle detection, MethodVersion immutability и concurrency. Все command-level cases остаются NOT EXECUTED; AGI-03 и единый append-only enforcement остаются открытыми.

Эти документы — планы приёмки, не результаты тестирования. Текущий репозиторий не содержит подтверждённого production command service для выполнения таких сценариев. Не подменять эти проверки прямыми INSERT/UPDATE в SQLite.

Последний полный SQLite semantic smoke с добавленными ReviewItem stage checks и LedgerCorrection same-Project FK tests: run **49875944157**, commit `319828cc3b764d78646b6da367d807cf34cf16fe`, **SUCCESS**. Последующие коммиты в этой ветке затрагивали только документацию; это не означает, что command-level планы исполнены.


## Verification / Acceptance / Contribution / ContributionSource / Valuation — lineage and typed-source constraints

Статическая сверка с physical specifications выявила отсутствующие в производной SQLite schema ограничения. Добавлены:
- VerificationRecord: candidate key по (contribution_input_id, verification_record_id), composite self-FK по тому же Input, UNIQUE predecessor, запрет self-link, CHECK result и record_status.
- Acceptance: candidate key по (contribution_input_id, acceptance_id), composite self-FK по тому же Input, UNIQUE predecessor, запрет self-link, CHECK record_status.
- Contribution: candidate key по (project_id, project_participant_id, contribution_type_id, contribution_id), composite self-FK, UNIQUE predecessor, запрет self-link и CHECK status.
- ContributionSource: composite FK (contribution_input_id, contribution_input_value_id) на точное значение того же Input; allocated_value и unit должны быть заполнены вместе с value ID или все три поля NULL.
- ContributionValuation: self-FK, UNIQUE predecessor, запрет self-link и CHECK status.

Добавлены positive/negative tests: допустимая same-Input lineage и отказ cross-Input/branch/self-link для Verification и Acceptance; same-identity lineage и отказ branch/cross-Participant/cross-Type/self-link для Contribution; valid/invalid InputValue association и allocation shape для ContributionSource; linear/non-self lineage и status для Valuation.

GitHub Actions run **49876876147** завершился **SUCCESS** на commit `231d85c7c341b19106faeab54b65febc8f23cd59`. DDL execution и semantic smoke прошли. Следующий commit меняет только список CASES в итоговой строке; его CI проверяется отдельно.

Граница: SQLite row-level evidence. Циклы длиной более одного ребра, неизменяемость/DELETE guards, Project/Participant/ContributionType согласованность ContributionSource, source allocation суммарные пределы, self-acceptance запрет, reviewer/user identity, Acceptance/Contribution recognition conditions и FULL-only Valuation остаются command-level. MySQL 8.4 DDL не проверялся.

## Статическая инвентаризация индексов SQLite DDL — 16.12.2026

Повторно разобран текущий `db/sqlite/schema.sql` на ветке `physical/mysql-design` без изменения DDL.

Результат машинной инвентаризации:
- таблиц: **54**;
- деклараций FOREIGN KEY: **148**;
- явных деклараций `CREATE INDEX` / `CREATE UNIQUE INDEX`: **46** (41 secondary access-path + 5 partial/expression UNIQUE).

Следствие: в производной схеме есть 5 явно созданных partial/expression UNIQUE indexes и 41 secondary access-path index; необходимость и оптимальность secondary indexes требуют query-plan review. Наличие 148 FK само по себе не означает, что для каждого FK нужен отдельный индекс: составные индексы могут покрывать несколько запросов, а порядок колонок имеет значение.

**Статус: OPEN — INDEX ACCESS-PATH AUDIT.** Не добавлять автоматически по одному индексу на каждый FK. Следующий шаг — извлечь из пяти исходных поколоночных спецификаций и command/query requirements конкретные access paths (WHERE, JOIN, ORDER BY, pagination, uniqueness/active-row lookup), сопоставить их с PK/UNIQUE и уже существующими индексами, затем сформировать обоснованный минимальный набор индексов. До этой сверки отсутствие индексов зафиксировано как пробел производной схемы, но не как 148 доказанных дефектов.

Граница доказательства: это структурная инвентаризация текста SQLite DDL. Она не подтверждает полноту индексов относительно исходной MySQL Physical Model, не оценивает планы запросов и не является тестом MySQL 8.4.


## Уточнение инвентаризации индексов — исправление результата парсинга

Первичная автоматическая проверка ошибочно не распознала форму `CREATE UNIQUE INDEX IF NOT EXISTS`. Повторная проверка по фактическим строкам DDL исправляет результат: в SQLite schema **5 явных UNIQUE indexes**, а не 0:

1. `ux_review_item_stage_level` — уникальность stage-level ReviewItem через expression index.
2. `ux_reviewer_assignment_active_correction` — не более одного активного ReviewerAssignment на Correction (partial unique).
3. `ux_review_lock_active_resource` — не более одной активной блокировки на resource (partial unique).
4. `ux_governance_vote_current` — не более одного текущего голоса участника в решении/раунде (partial unique).

Дополнительные UNIQUE candidate keys заданы непосредственно в CREATE TABLE constraints; они не учитываются в числе пяти явных UNIQUE индексов. В частности, текущий DDL содержит scoped candidate keys для ContributionInput, WorkLog, WorkLogCorrection, Evidence, GovernancePolicy/Decision/Electorate, VerificationRecord, Contribution, LedgerEntry и других таблиц.

## Сопоставление индексных требований пяти Physical Table specifications

Выполнена первичная сверка индексных разделов пяти документов `CLM_PHYSICAL_TABLES_*_MYSQL.md` с текущими SQLite таблицами и явными индексами.

Подтверждены следующие группы **не реализованных как отдельные secondary indexes** (это индексные кандидаты из спецификаций, не утверждение о том, что каждый из них обязателен без проверки запросов):

- Identity/ACL: `workspace_members(user_id, workspace_id)`; `workspace_role_assignments(workspace_member_id, valid_from)`, `(workspace_role_id, valid_from)`; `project_participants(user_id, project_id)`.
- ContributionInput: `(project_id, submitted_at)`, `(project_participant_id, occurred_at)`, `(agreement_contribution_rule_id)`, `(contribution_type_id, status)`.
- Evidence: `(project_id, created_at)`, `(owner_user_id, created_at)`, `(evidence_type, created_at)`.
- WorkLog/review: `work_logs(project_participant_id, started_at)`, `(contribution_input_id)`, `(work_item_id)`, `(created_by_user_id, created_at)`, `(status, created_at)`; `work_log_revisions(work_log_id, changed_at)`, `(changed_by_user_id, changed_at)`; `work_log_measurements(measurement_record_id, work_log_id)`; `work_log_corrections(downstream_review_status, corrected_at)`; ReviewItem `(work_log_correction_id, stage_code, decision)`.
- Recognition/ledger: `verification_records(contribution_input_id, verified_at)`, `(verified_by_participant_id, verified_at)`; `contributions(project_id, project_participant_id, recognized_at)`, `(project_id, contribution_type_id, status)`; `contribution_sources(contribution_id)`, `(contribution_input_id)`; `contribution_valuations(contribution_id, status, valued_at)`, `(agreement_version_id)`; LedgerEntry `(project_id, project_participant_id, occurred_at)`, `(contribution_id, occurred_at)`, `(project_id, entry_type, occurred_at)`, `(source_reference)`; LedgerCorrection `(project_id, created_at)`.
- Governance: Policy `(project_id, status, valid_from)`; Decision `(project_id, status, voting_deadline)`, `(governance_policy_id)`, `(created_by_user_id, opened_at)`; Electorate `(governance_decision_id, eligibility_status)`, `(project_participant_id)`; voting round/validity lookup indexes described in the source specification.

Перед добавлением каждого индекса нужно проверить, не покрывается ли он уже PK/UNIQUE или левым префиксом другого индекса, а также подтвердить соответствующий SELECT/UPDATE path. Для MySQL generated/partial uniqueness механизмы не переносить механически в SQLite: в SQLite используются expression/partial indexes, а в MySQL 8.4 — отдельно согласованные generated-column конструкции.

**Выполнение:** таблица access-path → query shape → existing key/index → candidate index → decision оформлена в `INDEX_ACCESS_PATH_MATRIX.md`; 41 secondary candidate index добавлен и проверен через `PRAGMA index_list/index_info`. Representative MySQL EXPLAIN и MySQL 8.4 DDL/concurrency tests остаются отдельным этапом.


## Индексный access-path audit — реализация 41 кандидата

В `db/sqlite/schema.sql` добавлены 41 secondary index по кандидатам из пяти поколоночных спецификаций. В `tests/sqlite_semantic_smoke.py` добавлена проверка наличия каждого индекса и точного порядка колонок через `PRAGMA index_list/index_info`.

Подробная матрица таблица → индекс → предполагаемый access path находится в `docs/sqlite-audit/INDEX_ACCESS_PATH_MATRIX.md`. Access paths выведены из физических требований и назначения сущностей; фактические production SELECT и планы выполнения в этой итерации не исследовались.

Статус: **структурное покрытие кандидатов реализовано в SQLite; оптимальность и необходимость индексов не доказаны**. Финальная консолидация и EXPLAIN остаются для representative SQL и MySQL 8.4.


### CI после добавления 41 secondary indexes

- Schema commit: `ca6d697896fe5ef00bc401394229b2d6438dcc37` — SQLite schema validation run **#46**, conclusion `success`.
- Test commit: `a1320e112100df7e476249ec27448900fb68deb9` — run **#47**, conclusion `success`.
- В run #47 успешно завершились оба шага: `Validate SQLite DDL` и `Run semantic constraint smoke tests`. Последний включает проверку всех 41 индексов через PRAGMA.
- Документационные commits после этих запусков не меняли DDL или тесты.


## Identity / ACL / Governance — row-level integrity additions

В производную SQLite schema добавлены ограничения, прямо предусмотренные physical specifications:
- WorkspaceRoleAssignment, ProjectRoleAssignment и VotingWeightAssignment: valid_to строго позже valid_from, если задан.
- Permission.scope_type ограничен WORKSPACE / PROJECT / BOTH.
- Delegation: object_type и object_id либо оба NULL, либо оба заданы; valid_to > valid_from; revoked_at не раньше created_at.
- Project: candidate key (workspace_id, project_id). AuditEvent: composite FK workspace/project и запрет delegation_id без project_id.
- GovernancePolicy: version_no > 0, положительный интервал и уникальность approval Decision в Project.
- GovernanceDecision: current_round_no >= 1 и deadline позже opened_at, если обе даты заданы.
- GovernanceElectorateEntry: UNIQUE(project_id, entry_id) и UNIQUE(decision_id, participant_id).
- GovernanceVote: version_no/round_no положительны, UNIQUE версии, composite FK в electorate snapshot, один текущий vote per decision/round/participant, valid interval и status/value pairing.
- GovernanceRandomDraw: одна запись на Decision/round, только TIE_WINNER/ELIMINATE_OPTION, candidates — JSON array, seed_commitment — BLOB ровно 32 bytes, revealed_seed — BLOB до 128 bytes.

Positive/negative row-level и FK tests завершились успешно: run **49878123764** (commit `3b389cce1e56f7a3b7476e59f7f510497f3975c3`) и run **49878021519** (commit `c6e83052cc72a8a6231d127d4ef04840d85dc537`). DDL execution PASS, 54 tables, integrity_check=ok, foreign_key_check=PASS, semantic smoke PASS.

Не закрыты: active membership uniqueness (IDA-02), role assignment interval overlap/lifecycle (IDA-03), delegation permission transfer/subdelegation/scope/time/actor checks (IDA-01/04), AuditEvent provenance и global scope policy (IDA-01/06), role-permission seed scope validation (IDA-07), WorkspaceRoleAssignment assigned_by nullability (IDA-05), GovernancePolicy non-overlap/publication approval, electorate immutability, applied_weight equality, vote interval continuity/deadline/option validity, random draw commitment replay and seed reveal rules. Это command/seed/runtime gates, не доказанные row-level smoke.


## Статическая сверка колонок и NULLability — 16.12.2026

Выполнена машинная сверка пяти актуальных поколоночных Physical Table specifications с `db/sqlite/schema.sql`.

- 54 таблицы спецификаций сопоставлены с 54 таблицами SQLite.
- Все обычные колонки из спецификаций присутствуют в SQLite; лишних колонок в рассмотренных таблицах не обнаружено.
- Все явные требования NULL / NOT NULL совпадают для обычных колонок.
- Одно различие представления: MySQL candidate `active_correction_id` в ReviewerAssignment — generated STORED + UNIQUE; SQLite использует partial UNIQUE index `ux_reviewer_assignment_active_correction` по `work_log_correction_id WHERE revoked_at IS NULL`. Оба механизма обеспечивают не более одного активного назначения на Correction и допускают историю отозванных назначений. Это намеренное engine-specific представление, не пропущенный атрибут.
- Подробный протокол: `docs/sqlite-audit/COLUMN_NULLABILITY_AUDIT.md`.

**Статус:** table/ordinary-column inventory и NULLability — PASS на уровне статического сравнения. Это не подтверждает типовые домены, precision/scale, unsigned ranges, charset/collation, DEFAULT, PK/UNIQUE, FK action parity, CHECK parity или MySQL 8.4 behavior.

**Следующий этап:** сверка PK, UNIQUE/candidate keys и FK (порядок source/target columns и referential actions). Затем CHECK и отдельный аудит типов/DEFAULT. Неразрешённые решения Physical Model не заполнять предположениями.


Command-level acceptance matrix for Identity / ACL / Delegation / Governance is recorded in `docs/IDENTITY_ACL_GOVERNANCE_COMMAND_TEST_MATRIX.md`. It covers IDA-01…IDA-07, GovernancePolicy publication, electorate snapshot, vote lifecycle and random-draw replay. It is a plan only; command/seed/runtime cases are NOT EXECUTED.

The final test-label-only commit `98e7907a5a48b947f4fcdd83d8ebb477d47e2ca5` also passed GitHub Actions run **49878203431**. It does not change schema or test logic.


## PK / UNIQUE / FK static audit — 16.12.2026

Сопоставлены явные PK, UNIQUE/candidate keys и composite FK пяти поколоночных спецификаций с SQLite DDL.

Исправлены найденные расхождения:
- добавлены шесть явно заданных UNIQUE keys: AgreementParty, AgreementContributionRule, ContributionInput (participant-scoped), ProjectDecisionParticipant, ContributionInputEvidence, MeasurementEvidence;
- добавлен отсутствовавший nullable composite FK WorkLog → ContributionInput по (project_participant_id, contribution_input_id), а также необходимый parent candidate key;
- добавлен локальный CHECK для AgreementContributionRule: measurement_required=FALSE либо method_version_id NOT NULL.

Подробности и границы решений: `docs/sqlite-audit/KEY_FK_AUDIT.md`.

CI run **#51** (49878613052) на schema commit `da39a75ad2abc30faf6ee5bbd87f4bd9825deb96` завершился SUCCESS: DDL validation и существовавший на тот момент semantic smoke прошли. Регрессионные структурные assertions для шести ключей и WorkLog composite FK добавлены следующим commit `cce6616fd6ee388df51d4431b0597ac01f81d53c`; отдельного CI run для него в Actions не найдено. Поэтому именно новые assertions пока имеют статус **COMMITTED / CI NOT CONFIRMED**.

Остаётся завершить полный FK target/action parity и CHECK semantics. MySQL 8.4 execution и concurrency tests не выполнялись.


## Полная структурная проверка FK — 16.12.2026

В `tests/sqlite_semantic_smoke.py` добавлен общий обход всех FK через `PRAGMA foreign_key_list`: проверяются существование родительских колонок, точный ordered PK/UNIQUE target key и действия ON UPDATE / ON DELETE. Все FK должны оставаться NO ACTION (без CASCADE).

CI run **#60** (49879195037), commit `6935582124c317528dafbd7c508750428952ffee`: **SUCCESS**. DDL validation PASS; semantic smoke PASS; `FK_STRUCTURAL_AUDIT=PASS`; проверено **152 FK constraints**. Также исправлен тестовый сценарий ProjectDecisionParticipant: подтверждение участника теперь моделируется UPDATE существующей строки, а не второй INSERT, противоречащий UNIQUE ключу.

Детали и перечень отношений, которые остаются command-/transaction-level или требуют отдельного решения: `docs/sqlite-audit/KEY_FK_AUDIT.md`. Эта проверка подтверждает структурную корректность всех объявленных SQLite FK, но не означает автоматической полноты переноса всех prose-level отношений спецификаций. MySQL 8.4 DDL и concurrency tests не выполнялись.


## CHECK / row-level invariant audit — 16.12.2026

Проведена статическая инвентаризация 383 CHECK выражений в 54 таблицах SQLite относительно пяти физических спецификаций. Создан `docs/sqlite-audit/CHECK_CONSTRAINT_AUDIT.md`: перечислены уже представленные row-local ограничения и отдельно выделены cross-table, cross-row, ACL, lifecycle и transaction invariants, которые CHECK не может надёжно обеспечить.

Новых CHECK/DDL в этом проходе не добавлял: оставшиеся кандидаты зависят от незакрытого каталога статусов GovernancePolicy, точной области append-only защиты или транзакционных правил. В частности, нет триггеров (0); необходимо отдельно определить защиту AuditEvent, LedgerEntry, WorkLogRevision и других исторических таблиц, не блокируя разрешённые статусные переходы.


## PK / UNIQUE / FK candidate-key regression checkpoint

The semantic smoke now checks 32 exact ordered candidate-key tuples from the Physical Integrity Matrix and physical specifications. CI run **49879458442** on commit e27b96337f297827952c2a06d3fc6f04a1dd4f42 completed SUCCESS. The same run includes the global FK structural audit: 152 FK constraints, exact ordered PK/UNIQUE target and NO ACTION actions.

Additional schema constraints recorded in the latest DDL checkpoint:
- ProjectDecision same-Project supersedes FK and self-link/status checks.
- ProjectDecisionParticipant scoped candidate key and acknowledgement metadata pairing.
- ProjectProcessProfileVersion per-Project version uniqueness and profile allowlist.
- ContributionInputProfileAssignment scoped candidate key, valid interval and one-current-row partial UNIQUE.
- Evidence checksum BLOB(32); scoped candidate keys and pair uniqueness for ContributionInputEvidence/MeasurementEvidence.
- PD-04 AgreementTerm typed-value CHECK.
- WorkLog temporal/quantity/status checks and WorkLogRevision change_type allowlist.

The explicit index inventory is now **46**: 41 secondary access-path indexes plus 5 partial/expression UNIQUE indexes. The fifth integrity index is ux_contribution_input_profile_assignment_current. See INDEX_ACCESS_PATH_MATRIX.md.

Remaining: complete semantic review of all unique/prose relationships; type/default/precision parity; MySQL 8.4 clean-install DDL; command, transaction and concurrency tests. The structural SQLite pass does not authorize MySQL production DDL.


## Append-only / immutable-record enforcement — 16.12.2026

Добавлены 10 SQLite triggers (BEFORE UPDATE и BEFORE DELETE) для пяти явно write-once классов: `audit_events`, `contribution_ledger_entries`, `work_log_revisions`, `governance_random_draws`, `governance_electorate_entries`. Lifecycle-сущности с допустимыми UPDATE (GovernanceVote, MeasurementRecord, VerificationRecord, Acceptance, Contribution и др.) намеренно не блокировались. Обоснование и таблица scope: `docs/sqlite-audit/APPEND_ONLY_AUDIT.md`.

CI run **#64** (49879685952), commit `113e2bb140d4c4197d992a7b3e03b98b1a79f99f`: **SUCCESS**. DDL validation PASS; semantic smoke PASS; `APPEND_ONLY_AUDIT=PASS`; проверено 10 триггеров и 152 FK. Для каждого из пяти типов записей smoke test подтвердил отказ как UPDATE, так и DELETE.

Это SQLite derivative enforcement, не MySQL migration. Для MySQL отдельно потребуются триггеры/права DB principal и clean-install test на выбранной patch-версии 8.4.


## Column type / NULL / DEFAULT parity audit — 16.12.2026

Сверены 447 обычных колонок из пяти физических спецификаций с SQLite DDL. По NULL/NOT NULL расхождений не найдено. Исправлены два расхождения представления: AgreementVersion hashes `VARBINARY(64)` переведены из TEXT в BLOB с ограничением 64 байта; Evidence.size_bytes сохранён как TEXT для полного диапазона BIGINT UNSIGNED, но теперь CHECK ограничивает значение цифрами от 0 до 18446744073709551615. Добавлен отсутствовавший `DEFAULT 1` для GovernanceDecision.current_round_no. `active_correction_id` в MySQL спецификации является generated column; в SQLite эквивалент обеспечен partial UNIQUE index по work_log_correction_id для строк revoked_at IS NULL.

CI run **#71** (49880155079), commit `ab6f22ddcd513f407af5353f0ed626fdd126986f`: **SUCCESS**. DDL validation PASS; semantic smoke PASS; проверки бинарных hash, диапазона unsigned BIGINT и default round включены.

Подробности: `docs/sqlite-audit/COLUMN_TYPE_NULL_DEFAULT_AUDIT.md`. Точность/scale DECIMAL, charset/collation, temporal semantics и MySQL generated-column behavior остаются отдельными MySQL 8.4 gates.


## Current SQLite derivative snapshot — latest CI

- Tables: 54
- Declared foreign keys: 152; global exact ordered PK/UNIQUE target and NO ACTION audit PASS
- CHECK expressions: 383
- Explicit indexes: 46 (41 secondary access-path + 5 partial/expression UNIQUE)
- Append-only triggers: 10 across 5 explicitly write-once tables
- Candidate-key parity assertions: 32 exact ordered tuples
- Semantic smoke categories: 41

Latest complete run: **49880061785**, commit 88793b0361fdd1626062923b8b70d47094659e0f — **SUCCESS**. It includes binary agreement hash representation, Evidence unsigned-size boundary checks, GovernanceDecision current_round_no default, append-only UPDATE/DELETE guards, FK structural audit and semantic smoke.

Representation notes:
- AgreementVersion hashes use SQLite BLOB with maximum 64 bytes, corresponding to MySQL VARBINARY(64); algorithm/encoding remains OPEN.
- Evidence.size_bytes uses decimal TEXT in SQLite to preserve the entire MySQL BIGINT UNSIGNED range; the application adapter must not coerce it through signed 64-bit or floating-point arithmetic.
- GovernanceDecision.current_round_no defaults to 1.

These are SQLite derivative results only. MySQL 8.4 clean-install, trigger/privilege, binary codec, optimizer and InnoDB concurrency tests remain NOT EXECUTED.


## DECIMAL precision/scale backlog — 16.12.2026

Сформирован перечень 13 полей DECIMAL(p,s), для которых исходные спецификации оставляют точность/scale открытыми. Значения p/s не назначались произвольно. Создан `docs/sqlite-audit/DECIMAL_PRECISION_SCALE_REGISTER.md` с доменами, зависимостями, требованиями к диапазону, округлению, единицам и точности. Это следующий блок решений до фиксации MySQL DDL; SQLite TEXT representation не обеспечивает арифметическую проверку DECIMAL.


## Physical type / domain parity — итерация 1

По пяти поколоночным спецификациям уточнено отображение физических доменов в SQLite:

- 75 ASCII/code fields получили `COLLATE BINARY` и CHECK, исключающий символы вне печатного ASCII. Это сохраняет регистрозависимую семантику кодов и не позволяет скрыто принимать Unicode/control characters.
- Три поля валютного кода (`agreement_terms.currency_code`, `contribution_input_values.currency_code`, `contribution_ledger_entries.currency`) проверяют ровно три заглавные ASCII-буквы. Это проверка формы ISO 4217 code, а не проверка существования кода в актуальном ISO registry.
- 65 полей `DATETIME(6)` проверяют каноническую форму UTC `YYYY-MM-DDTHH:MM:SS.ffffffZ`, включая шесть цифр микросекунд и календарную валидность даты/времени.
- Четыре поля `DATE` проверяют форму `YYYY-MM-DD` и календарную валидность. Они не смешиваются с timestamp semantics.
- Для кода, ASCII и temporal domain добавлены positive/negative smoke cases. Значения времени в фикстурах нормализованы к шести знакам микросекунд.

GitHub Actions run **#82**, run ID **49881179899**, commit `6e6a831e70a8265fcb314d6cfa68ebc54beee71f`: **SUCCESS**. DDL execution PASS, 54 tables, integrity_check=ok, foreign_key_check=PASS, semantic smoke PASS, FK structural audit PASS (152 constraints), append-only audit PASS (10 triggers).

Ограничения:
- SQLite CHECK/strftime не заменяет MySQL 8.4 DATETIME(6) parser и не доказывает timezone/session behavior. Приложение обязано передавать UTC.
- ASCII constraint охватывает печатный ASCII диапазон; Unicode display names и свободный текст не следует автоматически включать в этот домен.
- Три буквенных currency code не подтверждают ISO registry membership.
- Полный аудит точного соответствия каждого VARCHAR length, DECIMAL precision/scale, NULL/NOT NULL и DEFAULT ещё не завершён.


## Physical specification column parity — iteration 1

An automated validator, `tests/sqlite_physical_spec_parity.py`, now compares every field row in the five source physical specifications with the SQLite DDL. It checks source column presence, NULL/NOT NULL, exact VARCHAR/CHAR maximum length, ASCII binary semantics, canonical DATETIME(6), calendar DATE, DECIMAL-as-TEXT and VARBINARY-as-BLOB mappings, currency shape, the explicit `current_round_no DEFAULT 1`, and active ReviewerAssignment uniqueness.

GitHub Actions run **#90**, run ID **49882174526**, commit `0bd01c0e90b42d6cf52e6478666f0ce151546f4f`: **SUCCESS**. Counts: 447/447 fields matched; 447/447 nullability declarations matched; 87 VARCHAR/CHAR limits checked; 75 ASCII fields; 64 DATETIME(6); 4 DATE; 13 DECIMAL; 3 VARBINARY. Semantic smoke, global FK audit (152) and append-only audit (10 triggers) also passed.

The only explicit column default in the current five physical specifications is `governance_decisions.current_round_no DEFAULT 1`; it is present and tested. `created_at` remains application-supplied under the current source wording; no DB default was invented.

Next type-domain pass: BINARY(16)/BINARY(32), BOOLEAN, INT UNSIGNED, JSON/LONGTEXT, BIGINT UNSIGNED and DECIMAL precision/scale boundaries. MySQL 8.4 remains a separate engine-validation stage.


## Binary UUID codec and JSON domain follow-up — 16.12.2026

The source specifications explicitly choose UUIDv7 in BINARY(16), canonical RFC byte order, with no time-part swapping. All 211 UUID BINARY(16) columns map to exact 16-byte SQLite BLOB checks; the parity validator now checks this mapping. Added a deterministic reference vector and round-trip test in `tests/uuid_binary_codec_vectors.py`; the workflow runs it. The Python helper is a conformance reference, not yet the production codec shared by application services. Runtime implementation and MySQL round-trip remain release gates. See `UUID_BINARY_CODEC.md`.

JSON audit: nine JSON fields map to SQLite TEXT with JSON validity/root-type checks (eight object roots, one candidates array). Two source-level ambiguities are documented, not guessed away: GovernanceDecision.options says object/array according to schema while SQLite currently enforces object; MethodVersion.definition allows structured JSON object or DSL/LONGTEXT and currently has no representation discriminator. See `JSON_DOMAIN_AUDIT.md`. JSON schema_version/required-key validation remains application-level.

The unsigned/binary physical mapping pass was confirmed by CI run **#106**, run ID **49883043028**, commit `2b8ff2c12e97057f5f56ea0443db4a3c120152f4`: SUCCESS. CI run **#107**, run ID **49883348120**, commit `e7a443cbfd3dc7d806d999503d3ea9921d9ccce0`: **SUCCESS**. UUID canonical-order/no-swap reference vector passed.


## Binary hash / seed / revealed-seed boundary tests — 16.12.2026

Extended semantic smoke to test all VARBINARY field families and BINARY(32) commitment constraints: raw and parameterized agreement hashes reject values over 64 bytes; revealed random-draw seed rejects values over 128 bytes; seed commitment rejects a 31-byte value; Evidence checksum already rejects a 31-byte value and accepts 32 bytes.

CI run **#109**, run ID **49883637660**, commit `ff7c5ff783dbed72afaca37499b12f7dea0feff6`: **SUCCESS**. Full physical parity (447 columns), UUID canonical codec vector, semantic smoke, 152-FK audit and 10 append-only triggers passed.

DECIMAL fields have been grouped by business domain in `DECIMAL_DOMAIN_GROUPING.md`; p/s remains intentionally unassigned pending currency, unit, measurement, voting-weight and rounding rules.


## Charset/collation and temporal audit — 16.12.2026

Created `CHARSET_COLLATION_TEMPORAL_AUDIT.md`.

- 75 ASCII-declared fields are checked by the parity validator for printable ASCII and SQLite BINARY collation. Case-distinct uniqueness is covered by semantic smoke.
- The source specifications establish ASCII/binary semantics for code values, but only some columns spell out a concrete MySQL collation. Human-readable text columns and database/table defaults do not have one globally fixed MySQL charset/collation. Do not rely on server defaults; explicit utf8mb4 and binary-collation policy remains a MySQL DDL decision.
- 64 DATETIME(6) fields use canonical fixed-width UTC microsecond text in SQLite; four DATE fields use canonical calendar-date text. Source conventions specify UTC for absolute instants; DATE fields remain calendar semantics. No TIMESTAMP columns are declared.
- SQLite smoke/parity checks cover temporal shape and calendar validity. MySQL 8.4 timezone/session behavior and exact microsecond round-trip remain engine tests.

No schema change was needed in this audit. See `CHARSET_COLLATION_TEMPORAL_AUDIT.md`.


## Cross-table command-invariant probes — 16.12.2026

Added three command-level predicate test groups to `tests/sqlite_semantic_smoke.py` and documented scope/limitations in `COMMAND_INVARIANT_TEST_AUDIT.md`:

- ContributionSource: Project/Participant/ContributionType identity, source unit equality, and ACTIVE-source allocation ceiling using Python `Decimal`.
- GovernanceVote: current decision round, exact applied-weight snapshot equality and vote option membership in saved decision options.
- LedgerCorrection: same-Project legs (already guaranteed by composite FKs) plus same Participant, balance_type, unit and currency compatibility.

The tests deliberately insert invalid rows that the physical schema alone permits, then verify that the command predicate flags them. This is an executable specification probe, not a production command implementation or concurrency proof.

CI run **#121**, run ID **49885417791**, commit `ee8a4c63a632bc14fac45f247a22a6025ab351b2`: **SUCCESS**. Physical parity 447/447, semantic smoke, 152-FK structural audit and 10 append-only triggers all passed.

Remaining high-priority command probes are WorkLogMeasurement partial/full allocation, ContributionValuation FULL-profile and Project checks, MeasurementRecord profile/rule eligibility, Verification/Acceptance identity and self-acceptance, ACL/delegation and supersession-cycle detection. InnoDB locking/concurrency remains a separate MySQL 8.4 stage.


## WorkLogMeasurement command probes — 16.12.2026

Extended semantic smoke with an isolated, FK-enabled fixture for WorkLogMeasurement. It now tests shared Project/Participant/ContributionInput identity, exact Decimal sum of included_quantity against WorkLog.quantity, and NULL-as-full inclusion exclusivity. Positive cases (4 + 5 of 10; one NULL full inclusion) and negative cases (4 + 5 + 2; NULL mixed with another link; cross-Input MeasurementRecord) pass.

CI run **#122**, run ID **49885662315**, commit `4bc91f9023a5b4a4ff744a09d92a5479cf89f8ff`: **SUCCESS**. Physical parity 447/447, semantic smoke, 152-FK structural audit and 10 append-only triggers passed.

See `COMMAND_INVARIANT_TEST_AUDIT.md`. These remain command-predicate tests, not an application service or InnoDB locking/concurrency proof.


## ContributionValuation and MeasurementRecord command probes — 16.12.2026

Added isolated command-level test fixtures for:
- ContributionValuation: every source Input's historical ProfileAssignment must be FULL; source AgreementContributionRules must agree on `valuation_required`; optional AgreementVersion must belong to the Contribution Project.
- MeasurementRecord: FULL/EXTENDED are allowed when the source rule requires measurement and the exact MethodVersion is selected; BASIC is prohibited; rule/method mismatch is rejected.

Positive and negative cases pass. CI run **#125**, run ID **49886204953**, commit `d83901ea047b7eca6d7052270c4772fcc3409ec1`: **SUCCESS**. Full physical parity, semantic smoke, 152 FK structural checks and 10 append-only triggers passed.

See `COMMAND_INVARIANT_TEST_AUDIT.md`. These tests exercise command predicates only; the production command layer, ACL checks and InnoDB serialization remain separate implementation/engine gates.


## VerificationRecord and Acceptance actor checks — 16.12.2026

Added command-level probes for actor Project membership, Participant-to-User correspondence and self-verification/self-acceptance exclusion. Valid external actor passes; mismatched User/Participant and self-acceptance are detected. Full reviewer/decider ACL remains outside the physical schema.

See `COMMAND_INVARIANT_TEST_AUDIT.md`. CI run #126 passed on commit `d7c67a53741fd94bcc8060006ed9b50f8913c626`; a fresh run is required for the subsequent branch HEAD.


## Supersession cycle probes — 16.12.2026

Added recursive-CTE command-predicate tests for five supersession chains: MeasurementRecord, VerificationRecord, Acceptance, Contribution and ContributionValuation. Each chain is tested acyclic, then changed to a multi-row cycle that remains FK-valid and branch-free; the predicate detects it and the fixture is restored.

This confirms that self-FK + self-link CHECK + UNIQUE(supersedes_id) do not alone prevent longer cycles introduced by UPDATE. Cycle validation remains a transaction/command-layer responsibility per the physical specifications.

CI run **#130**, run ID **49887224217**, commit `7cc00f6f06649f5923d5e8a516a5251f15384a9b`: **SUCCESS**. Physical parity 447/447, semantic smoke, 152 FK structural checks and 10 append-only triggers passed. See `COMMAND_INVARIANT_TEST_AUDIT.md`.


## ACL static design validation CI — 16.12.2026

Extended `.github/workflows/sqlite-schema-check.yml` to run the ACL role-matrix/permission-catalog/versioned-manifest validator and `tests/acl` design unit tests. CI run **#131**, run ID **49887673109**, commit `7cf605cdd0df3f93d7bfb31eac4f436fbcc570f4`: **SUCCESS**. Results: 57/57 unique permission catalog codes, 57/57 unique role matrix rows, 93 documented ACL test IDs, 57 manifest permissions, 157 candidate mappings, seed generation remains disabled, zero validator errors; all 21 design unit tests passed. This is static design validation, not runtime allow/deny, delegation, or MySQL transaction testing.


ACL static validator regression coverage was expanded with five negative tests (seed enablement, premature approval, permission scope drift, DEL-01 allowlist expansion and FND-01 role-assignment allowlist expansion). CI run **#134**, run ID **49887878792**, commit `d7c8e279394fa44375f464277e433fdd5e2814c0`: **SUCCESS**; all **26** ACL design unit tests passed. Runtime authorization remains unimplemented/unverified.


## Contribution recognition command gate — 16.12.2026

Added a predicate probe for applicable AgreementContributionRule, same Project and ContributionType, and conditional positive Acceptance. Tests cover positive accepted Input, rejected-only Input, optional Acceptance, mismatched ContributionType and AgreementVersion from another Project. The decision catalogue remains open; the test uses existing ACCEPTED/REJECTED fixture values.

CI run **#138**, run ID **49888189793**, commit `ca95d91da63a52eb889805677a25c1e86590fdba`: **SUCCESS**. Full 447-column parity, semantic smoke, 152 FK structural checks, 10 append-only triggers and 26 ACL design tests passed. See `COMMAND_INVARIANT_TEST_AUDIT.md`.


## LedgerCorrection full reversal arithmetic — 16.12.2026

Added exact Python `Decimal` command-predicate checks for full-reversal magnitude in both quantity/unit and amount/currency forms. Valid equal-magnitude pairs pass; mismatched magnitudes (+2/-1 HOUR and +12.50/-12.49 EUR) are detected. The probe checks exact absolute-magnitude equality only. Reversal sign direction and permitted `entry_type` transitions remain open and are not inferred from the full-reversal approval. No DECIMAL precision/scale is assigned; SQLite REAL is not used. The existing dimension guard remains separate.

CI run **#140**, run ID **49888525398**, commit `a1bdbd2e141acc67a2e74f431f6333584adb1a78`: **SUCCESS**. Physical parity 447/447, semantic smoke, 152 FK structural checks, 10 append-only triggers and 26 ACL design tests passed. See `COMMAND_INVARIANT_TEST_AUDIT.md`.


## LedgerCorrection current-source guard — 16.12.2026

Added a command-level check that the source LedgerEntry has not already been used as a reversal. A prior replacement remains eligible as the next correction source. A row using a prior reversal as source passes physical FK/UNIQUE constraints but is rejected by the command predicate.

CI run **#142**, run ID **49888864152**, commit `9715fcdf68551f4de575236fae556e2eeae98216`: **SUCCESS**. Full parity, semantic smoke, 152 FK structural checks, 10 append-only triggers and 26 ACL design tests passed. See `COMMAND_INVARIANT_TEST_AUDIT.md`.


## Focused MySQL 8.4 Reviewer schema engine smoke — 16.12.2026

A separate disposable MySQL 8.4.13 CI workflow now executes the existing Reviewer schema subset DDL, positive seed and negative assertions. Run #1, ID `49889189544`, commit `7f76e0301067333c40eb0036a10effeee6015a2c`: **SUCCESS**. The STORED generated active-assignment key, unique active constraint, CHECK enforcement, revocation metadata/time checks and cross-Project FKs passed. Expected engine errors were 1062, 3819 and 1452.

This is only the six-table Reviewer schema slice, not full CLM MySQL DDL or transaction/concurrency proof. Full scope and limitations: `docs/mysql84/REVIEWER_SCHEMA_SMOKE.md`.


Дополнительно: MySQL 8.4.13 двухсессионный race test (workflow #3, run ID `49889671152`, commit `0ab87a0e2d8717a49d80bb9a6c698a15f7688e9f`) подтвердил, что UNIQUE STORED generated active key не допускает две конкурентные active ReviewerAssignment для одной Correction: одна транзакция фиксируется, вторая получает duplicate-key 1062. Это не заменяет Project-anchor lock-order и более широкие multi-command concurrency tests. См. `docs/mysql84/REVIEWER_SCHEMA_SMOKE.md`.


MySQL 8.4.13 reviewer replacement rollback was also exercised in workflow run **#7**, ID `49890710235`, commit `695c00b7bc76bbbc6c8f800aab97acd7baf82442`: after revoking the active assignment, a deliberately invalid replacement insert caused CHECK failure and the transaction handler rolled back; the original assignment remained active and no replacement row persisted. Marker: `MYSQL84_REVIEWER_REPLACEMENT_ROLLBACK=PASS`. This is a database transaction fixture, not the full application Reviewer command.


## GovernancePolicy interval predicate — 16.12.2026

Added command-level half-open interval checks for same-Project overlap, cross-Project isolation and adjacent non-overlapping intervals. CI run **#143**, run ID **49891661351**, commit `f310a7e6e6ea5a81619516a6d59b3be14d27d5f0`: **SUCCESS**. This is SQLite predicate evidence, not MySQL concurrency/serialization or policy approval verification.


## MySQL 8.4 Reviewer isolated-engine gate — 16.12.2026

A separate real MySQL 8.4.13 GitHub Actions smoke test passed: workflow run #7, ID `49890710235`, commit `695c00b7bc76bbbc6c8f800aab97acd7baf82442`. The isolated six-table WorkLog/Correction/ReviewerAssignment fixture passed DDL, CHECK/generated-column/UNIQUE metadata, positive/negative FK and constraint assertions, two-session duplicate-active-assignment race, and revoke/replacement rollback. This is not full CLM schema verification or runtime ACL proof. Detailed scope and limitations are in `docs/CLM_MYSQL_84_REVIEWER_SCHEMA_SMOKE_TEST_PLAN.md`.


## WorkLogCorrection Review — business-process coverage

SQLite acceptance scope is business-process logic only. It is not a production-engine simulator.

The relational fixture in `tests/sqlite_review_closure_relational_smoke.py` now covers:
- all six downstream review stages for a WorkLogCorrection linked to a ContributionInput;
- record-level ReviewItems for existing current/effective downstream results;
- six stage-level `NO_EXISTING_RESULT` items when the linked input has no downstream results;
- the distinction between `NO_EXISTING_RESULT` and `NOT_APPLICABLE`;
- no downstream ReviewItems or resource locks for a WorkLog without ContributionInput.

Excluded from SQLite acceptance: transaction rollback/atomicity, lock contention, concurrent races, deadlocks, load/performance and MySQL/InnoDB implementation behavior. These are production-engine concerns and will be tested separately on MySQL 8.4 if/when required. SQLite results must not be presented as evidence for those properties.
