# CLM — Реестр корректировок для переноса в MySQL

**Назначение:** единый журнал всех отклонений, уточнений и ограничений, обнаруженных при построении и проверке производной SQLite-схемы. При возврате к MySQL этот файл используется как обязательный migration checklist, чтобы не повторять аудит с нуля.

**Ветка фиксации:** `physical/mysql-design`  
**Базовый HEAD при создании:** `6f30b110c81cfde0ad432fb9047b6e71ab027d5b`  
**Статус:** ACTIVE / INCOMPLETE. Реестр не означает, что Physical ER утверждена или MySQL DDL готов.

## 1. Правила ведения

1. Каждая найденная корректировка получает постоянный ID (например, `COR-REV-001`).
2. Запись содержит источник требования, обнаруженную проблему, фактическое изменение SQLite, тестовое доказательство и точное действие для MySQL.
3. Разделять:
   - **DDL** — PK, UNIQUE, FK, CHECK, generated columns, индексы;
   - **COMMAND** — межтабличные/межстрочные проверки, транзакционные правила и ACL;
   - **RUNTIME** — конкурентность, блокировки, retry/deadlock;
   - **OPEN** — требование или решение ещё не определено.
4. Указывать уровень доказательства: `REPO_SQLITE`, `MODEL_ONLY`, `TEST_ONLY`, `PROPOSED`, `NOT_VERIFIED`.
5. Успех SQLite-теста не считать доказательством MySQL 8.4 совместимости. Для MySQL-кандидатов отдельно написать DDL и выполнить positive/negative tests на MySQL 8.4.
6. Не изменять Physical Model молча. Если спецификация неоднозначна, записать вопрос как OPEN и не придумывать ограничение.
7. При возврате к MySQL закрывать записи только после проверки реализации и теста на MySQL, а не после переноса текста или SQLite CHECK.
8. Любое последующее изменение SQLite schema/tests должно добавлять или обновлять запись здесь и ссылаться на commit/CI run.

## 2. Реестр подтверждённых корректировок

| ID | Область | Корректировка / причина | SQLite evidence | MySQL действие | Статус |
|---|---|---|---|---|---|
| COR-REV-001 | ReviewItem / REVISED | Исправлена группировка CHECK: source и replacement обязательны одновременно для REVISED на каждой стадии; прежняя группировка фактически ограничивала replacement только Ledger-веткой. | `REPO_SQLITE`; semantic smoke: REVISED positive/negative cases; CI run `49836219002`. | Перенести эквивалентный stage-aware CHECK; отдельно проверить каждую из шести стадий и replacement FK. | PORT_REQUIRED |
| COR-REV-002 | ReviewItem / rationale | `NO_CHANGE_REQUIRED` и `NOT_APPLICABLE` требуют непустой rationale согласно принятой проверке. | `REPO_SQLITE`; negative/positive smoke; CI run `49837909017`. | MySQL CHECK на decision/rationale; определить критерий непустоты (NULL и пустая строка; whitespace policy отдельно). | PORT_REQUIRED |
| COR-REV-003 | ReviewItem / pending | Item без decision не может содержать replacement; `NO_EXISTING_RESULT` допускает отсутствие source/replacement. | `REPO_SQLITE`; semantic smoke; CI run `49837909017`. | Перенести CHECK по decision/source/replacement; не спутать с command-level проверкой исходных сущностей. | PORT_REQUIRED |
| COR-REV-004 | ReviewItem / stage identity | Один source identity на correction/stage и не более одного stage-level item на correction/stage. Для SQLite проверена stage-level уникальность; MySQL physical spec предлагает шесть UNIQUE по source FK и generated nullable stage-level key. | `REPO_SQLITE`; duplicate fixture был исправлен разными correction_id; CI run `49837909017`. | Реализовать candidate: шесть UNIQUE(correction_id, source_<stage>_id) + generated stage-level key + UNIQUE(correction_id, generated key). Проверить поведение NULL/generated columns на MySQL 8.4. | PORT_REQUIRED / MYSQL_DDL_TEST |
| COR-REV-005 | ReviewItem / reviewer timestamps | Спецификация формулирует reviewed_by/reviewed_at как обязательные при decision != NULL и взаимно связанные. Семантическое правило «тогда и только тогда» требует подтвердить окончательную workflow-команду. | `MODEL_ONLY`; SQLite smoke этого полного lifecycle не доказывает. | Не усиливать CHECK до подтверждения; зафиксировать решение по парности timestamp/reviewer и pending state. | OPEN |
| COR-REV-006 | ReviewLockRegistry / active uniqueness | Второй активный lock на тот же typed resource запрещён; после release ресурс можно захватить повторно. | `REPO_SQLITE`; positive/negative smoke; CI run `49836219002`. | Перенести active-key uniqueness с учётом MySQL nullable UNIQUE semantics (вероятно generated active resource key/active marker); проверить конкурентный acquire/release на InnoDB. | PORT_REQUIRED / RUNTIME |
| COR-REV-007 | ReviewLockRegistry / type identity | `resource_type` должен соответствовать ровно своей typed resource ID колонке; несовпадение отклоняется. | `REPO_SQLITE`; negative smoke; CI run `49836219002`. | Перенести whitelist и взаимоисключающие typed-column CHECK; проверить MySQL CHECK и NULL semantics. | PORT_REQUIRED |
| COR-REV-008 | LedgerEntry / measurement shape | В LedgerEntry ровно одна форма: (quantity, unit) XOR (amount, currency); смешанная, частичная и пустая формы запрещены. | `REPO_SQLITE`; positive/negative smoke; CI run `49836219002`. | Перенести CHECK с явной проверкой обеих пар и NULL; отдельно определить decimal scale/range и code validation. | PORT_REQUIRED |
| COR-REV-009 | LedgerCorrection / leg identity | Source, reversal и optional replacement leg не могут совпадать между собой; каждая leg не может повторно участвовать в другой correction по соответствующей роли; replacement может стать source следующей correction. | `REPO_SQLITE`; positive/negative smoke; GitHub Actions run `49874464060` SUCCESS on `0f5b3532c85dce706ab81d594eb1bf824c12b5e0`. | Перенести distinct-ID CHECK и отдельные UNIQUE(source_entry_id), UNIQUE(reversal_entry_id), UNIQUE(replacement_entry_id); проверить nullable replacement в MySQL. | PORT_REQUIRED |
| COR-REV-010 | AgreementVersion | version_no > 0; valid_to не раньше valid_from, равные даты разрешены текущей спецификацией. | `REPO_SQLITE`; boundary smoke; CI run `49838162889`. | Перенести CHECK(version_no > 0, valid_to IS NULL OR valid_to >= valid_from); подтвердить на MySQL 8.4. | PORT_REQUIRED |
| COR-REV-011 | MethodVersion | version_no > 0; UNIQUE(measurement_method_id, version_no); valid_to строго позже valid_from, интервал полуоткрытый [valid_from, valid_to). | `REPO_SQLITE`; boundary/unique smoke; CI run `49838162889`. | Перенести CHECK/UNIQUE; отдельный тест равных границ и NULL valid_to. | PORT_REQUIRED |
| COR-REV-012 | MeasurementRecord / supersedes | Candidate key (contribution_input_id, measurement_record_id); composite self-FK ограничивает supersedes тем же ContributionInput; self-link запрещён; у predecessor не более одного непосредственного successor. | `REPO_SQLITE`; row-level identity tests run `49838162889`; same-Input/same-Project composite FK, valid multi-step chain and cross-Input rejection run `49874955622` SUCCESS. | Перенести composite UNIQUE/FK, self-reference CHECK и UNIQUE(supersedes_measurement_record_id); проверить NULL и InnoDB FK/index requirements. | PORT_REQUIRED |
| COR-REV-013 | WorkLogCorrection / correction shape and review metadata | Source и replacement WorkLog участвуют не более чем в одной correction по своей роли; REPLACE требует replacement, CANCEL запрещает его; status ограничен согласованным набором; reviewer/time парны, закрытые статусы требуют их заполнения, NOT_APPLICABLE не допускает reviewer/time. | `REPO_SQLITE`; positive/negative INSERT smoke; GitHub Actions run `49874541373` SUCCESS on `b62c2c33480c4684f7a0569be1a5bc17a31e4ce8`. | Перенести UNIQUE(source_work_log_id), UNIQUE(replacement_work_log_id) и CHECK на MySQL 8.4; проверить NULL semantics, точный status inventory и согласованность с review close command. | PORT_REQUIRED |
| COR-REV-014 | ReviewerAssignment / active uniqueness and revocation tuple | Не более одного active assignment на Correction; revoked_at/revoked_by/revocation_reason — все NULL или все NOT NULL; revoked_at > assigned_at; после отзыва допускается новое active assignment. SQLite partial UNIQUE index уже присутствовал до этой итерации. | `REPO_SQLITE`; positive/negative INSERT/UPDATE smoke; GitHub Actions run `49874202472` SUCCESS on `3c51c8f4c009a948f46fbb974792e0be16c62658`. | Для MySQL 8.4 использовать согласованный generated active_correction_id + UNIQUE; проверить generated-column/index feasibility и concurrency race. | PORT_REQUIRED / MYSQL_DDL_TEST / RUNTIME |


| COR-REV-015 | VerificationRecord / supersedes lineage | Candidate key (contribution_input_id, verification_record_id), composite self-FK, UNIQUE predecessor, запрет self-link; закрытый result/status catalog. | SQLite positive/negative tests for same-Input chain, cross-Input rejection, branch, self-link and result code: run 49876876147 SUCCESS on 231d85c7c341b19106faeab54b65febc8f23cd59. | Перенести candidate key, composite self-FK, UNIQUE(supersedes_verification_id), CHECK self-link/result/record_status; проверить MySQL 8.4. | PORT_REQUIRED |
| COR-REV-016 | Acceptance / supersedes lineage | Candidate key (contribution_input_id, acceptance_id), composite self-FK, UNIQUE predecessor, запрет self-link; record_status CURRENT/SUPERSEDED. | SQLite positive/negative same-Input chain, cross-Input rejection, branch and self-link: run 49876876147 SUCCESS. | Перенести candidate key, composite self-FK, UNIQUE(supersedes_acceptance_id), CHECK self-link/status; проверить MySQL 8.4. | PORT_REQUIRED |
| COR-REV-017 | Contribution / supersedes identity | Candidate key (project_id, project_participant_id, contribution_type_id, contribution_id), composite self-FK, UNIQUE predecessor, запрет self-link; status ACTIVE/SUPERSEDED/WITHDRAWN. | SQLite positive/negative same-identity chain, branch, cross-Participant, cross-Type, self-link and status: run 49876876147 SUCCESS. | Перенести composite candidate key/FK, UNIQUE(supersedes_contribution_id), CHECK self-link/status; проверить MySQL FK/index compatibility. | PORT_REQUIRED |
| COR-REV-018 | ContributionSource / typed InputValue identity | Composite FK (contribution_input_id, contribution_input_value_id) → contribution_input_values; allocation value/unit либо оба заданы вместе с InputValue ID, либо все NULL. | SQLite valid quantitative/qualitative source, cross-InputValue rejection and incomplete allocation negatives: run 49876876147 SUCCESS. | Перенести composite FK и CHECK allocation tuple; MySQL nullable composite FK semantics проверить positive/negative DDL tests. | PORT_REQUIRED |
| COR-REV-019 | ContributionValuation / supersedes lineage | Self-FK, UNIQUE predecessor, запрет self-link; status ACTIVE/SUPERSEDED/WITHDRAWN. | SQLite positive/negative root/successor, branch, self-link and status: run 49876876147 SUCCESS. | Перенести self-FK, UNIQUE(supersedes_valuation_id), CHECK self-link/status; проверить MySQL 8.4. Same/previous Contribution relation remains command-level. | PORT_REQUIRED |

## 3. Правила, обнаруженные, но не доказанные row-level SQLite тестами

| ID | Область | Требуемая проверка | Класс реализации | MySQL migration action | Статус |
|---|---|---|---|---|---|
| COR-CMD-001 | WorkLogCorrection | Source WorkLog должна быть ACTIVE и downstream-locked; source/replacement/project/participant/contribution_input согласованы; corrected_by совпадает с автором source. Row-level correction_type/replacement pairing и review-status/reviewer-time checks уже есть в SQLite schema. | SQLite row-level checks PASS; same-Project source/replacement composite FK positive/negative smoke PASS, run `49874974873`. Source state/identity/lock semantics остаются command-level NOT_VERIFIED. | Реализовать атомарную correction command под Project anchor; проверить source state, identity и отсутствие обходного UPDATE. | NOT_VERIFIED |
| COR-CMD-002 | WorkLogCorrection | При наличии contribution_input correction и review/items создаются атомарно; без input — NOT_APPLICABLE, без items и reviewer/time. | COMMAND | Транзакционный тест rollback/commit для обоих сценариев. | NOT_VERIFIED |
| COR-CMD-003 | ReviewerAssignment | Не более одного active assignment на correction; revoked_at/revoked_by/revocation_reason либо все NULL, либо все NOT NULL; revoked_at > assigned_at. | SQLite positive/negative INSERT/UPDATE smoke PASS; active uniqueness/revoke lifecycle run `49874202472`; MySQL feasibility не проверялась. | MySQL DDL test: STORED generated active_correction_id + UNIQUE; CHECK парности revoke-полей и временной границы; затем InnoDB concurrent assign/revoke tests. SQLite partial UNIQUE не является доказательством MySQL feasibility. | MYSQL_DDL_TEST / RUNTIME |
| COR-CMD-004 | ReviewerAssignment | Correction, reviewer, assigner и revoker принадлежат одному Project; назначенный участник активен и имеет Reviewer role; CO-02 исключает автора correction и владельца source WorkLog. | Same-Project composite FK positive/negative tests PASS, run `49874974873`; active membership, Reviewer role, assigner permission and CO-02 не проверены. | Composite FK для scope; проверка роли/активности/CO-02 внутри команды под locks. Добавить permission negative tests. | PARTIAL / NOT_VERIFIED |
| COR-CMD-005 | ReviewItem | stage_code соответствует ровно одной source FK; replacement FK разрешён только для соответствующей стадии; для LEDGER source_ledger_entry_id совпадает с LedgerCorrection.source_entry_id. | SQLite row-level CHECK/UNIQUE positive/negative tests for all six stages, source/replacement mapping and per-correction uniqueness: run `49875559130` SUCCESS on `70c969eafcb84ae68d91b02796ac8f1ec45026ad`. Cross-table source/ledger-correction identity is not covered. | Перенести stage-aware CHECK; межтабличное соответствие source/replacement сущностей, особенно LedgerCorrection.source_entry_id, проверять транзакционной командой или обоснованным trigger. | PARTIAL: ROW_LEVEL_PASS / COMMAND_NOT_VERIFIED |
| COR-CMD-006 | LedgerCorrection | Source — текущая effective entry, не уже superseded/corrected; повторное исправление допускается только для текущей replacement leg. | SQLite row-level identity/role uniqueness tests exist (runs `49874464060` / `49874541373`); same-Project FK tests for all three legs run `49875835432` SUCCESS. Current-effective lineage and stale-source rejection remain untested. | Проверять effective-chain под Project anchor и lock source/current leg; тестировать повторное и устаревшее исправление. См. `docs/LEDGER_CORRECTION_COMMAND_TEST_MATRIX.md`. | NOT_VERIFIED |
| COR-CMD-007 | LedgerCorrection | Reversal полностью компенсирует source в той же форме и с теми же Project, Participant, balance_type, unit/currency; replacement optional, но при наличии сохраняет dimensions. | Same-Project FK for all legs: SQLite run `49875835432` SUCCESS. Participant, balance_type, unit/currency equality and full compensation are not tested. Reversal sign/entry_type formula remains explicitly OPEN. | Транзакционно проверить все dimensions и полную компенсацию только после утверждения entry_type/sign matrix; не задавать знак/формулу предположением. См. `docs/LEDGER_CORRECTION_COMMAND_TEST_MATRIX.md`. | OPEN |
| COR-CMD-008 | MeasurementRecord | После фиксации measured result и basis неизменяемы; lifecycle status может перейти в SUPERSEDED; физическое удаление запрещено. | SQLite same-Input/same-Project FK and chain tests run `49874955622` SUCCESS; FK blocks deletion when referenced; payload UPDATE guard and leaf DELETE guard not implemented. | Выбрать единый append-only enforcement; acceptance: payload UPDATE rejected, ACTIVE→SUPERSEDED accepted, DELETE rejected even for leaf; transaction/concurrency tests. См. `docs/MEASUREMENT_METHOD_COMMAND_TEST_MATRIX.md`. | NOT_VERIFIED |
| COR-CMD-009 | MethodVersion | После использования definition неизменяема; версия должна оставаться доступной. | SQLite FK test confirms DELETE blocked while MeasurementRecord references version (run `49874955622`); UPDATE definition guard not implemented. | Координировать создание MeasurementRecord и изменение definition; acceptance: used definition UPDATE rejected, unused version policy must first be defined, DELETE of referenced version rejected; concurrency race test. См. `docs/MEASUREMENT_METHOD_COMMAND_TEST_MATRIX.md`. | NOT_VERIFIED |
| COR-CMD-010 | Supersedes chain | Запрет циклов длиной более одного ребра; self-link CHECK и один immediate successor не исключают более длинный цикл. | SQLite valid multi-step chain and cross-Input FK rejection tested (run `49874955622` SUCCESS); cycle > 1 remains unguarded by row-level DDL. | Проверять достижимость под ContributionInput anchor; acceptance: A→B→C→A rejected and concurrent chain updates serialized. См. `docs/MEASUREMENT_METHOD_COMMAND_TEST_MATRIX.md`. | NOT_VERIFIED |
| COR-CMD-011 | Method applicability | MethodVersion должен быть допустим для AgreementContributionRule / MeasurementRequired и соответствующего MeasurementRecord; BASIC forbids MeasurementRecord, EXTENDED/FULL allow it only when measurement_required and applicable method are present. | `MODEL_ONLY`; no command/API tests. | При создании MeasurementRecord current-read historical ProfileAssignment and AgreementContributionRule; test BASIC, EXTENDED/FULL, measurement_required, method mismatch and exact version binding. AGI-03 remains a specification question. См. `docs/MEASUREMENT_METHOD_COMMAND_TEST_MATRIX.md`. | NOT_VERIFIED |


| COR-CMD-012 | VerificationRecord / Acceptance actor and scope | Verifier/acceptor belongs to the same Project as Input; user ID matches ProjectParticipant; Acceptance cannot be performed by the contributor; self-verification is not universally prohibited; delegation for Acceptance is not supported in MVP. | Row-level supersedes/FK checks only; participant Project scope and user/role identity not yet exercised by command tests. | Add command tests for same/cross Project, user mismatch, self-acceptance, permitted self-verification, and delegation rejection. | NOT_VERIFIED |
| COR-CMD-013 | ContributionSource / recognition allocations | Contribution and Input share Project, Participant and ContributionType; InputValue belongs to Input; quantitative allocation unit/value role/currency match; sum of ACTIVE allocations does not exceed source value. | SQLite composite InputValue FK and allocation tuple CHECK PASS, run 49876876147; multi-entity consistency and allocation sum not tested. | Recognition command under Project anchor + InputValue locks; current-read active allocations; test unit/currency/value_role mismatch and aggregate over-allocation. | PARTIAL / NOT_VERIFIED |
| COR-CMD-014 | Contribution creation eligibility | Contribution requires applicable AgreementContributionRule and accepted basis; positive Acceptance is required only when acceptance_required=TRUE; absence of Acceptance is not a blocker when FALSE. | MODEL_ONLY; no recognition command tests. | Test raw Input/no rule, rule mismatch, acceptance_required true/false, positive/negative Acceptance, atomic Contribution + ContributionSource. | NOT_VERIFIED |
| COR-CMD-015 | ContributionValuation eligibility and consistency | Valuation only for FULL source Inputs; valuation_required across source rules must agree; optional AgreementVersion belongs to same Project; supersedes preserves currency_or_unit and valuation_basis. | SQLite lineage/self-FK/unique/status tests PASS, run 49876876147; eligibility and dimensions not tested. | Valuation command reads historical ProfileAssignment and all source AgreementContributionRules; reject non-FULL, rule conflict and mismatched basis/unit; test atomic supersede. | NOT_VERIFIED |
| COR-CMD-016 | Contribution lineage lifecycle | New Contribution supersedes only the current version with same Project, Participant and ContributionType; no cycles; history is append-only; WITHDRAWN is a separate audited transition. | SQLite composite self-FK and one-successor uniqueness PASS, run 49876876147; cycles, append-only and withdrawal audit not tested. | Add command cycle/effective-chain validation under Project anchor, immutable payload and atomic supersede/withdrawal tests. | NOT_VERIFIED |

## 4. Ранее согласованные MySQL решения, которые нужно перенести отдельно

Это не обязательно дефекты SQLite. Это зафиксированные решения/кандидаты, которые должны попасть в MySQL design checklist:

- **PD-02:** LedgerEntry — взаимоисключающие формы quantity/unit и amount/currency (см. COR-REV-008).
- **PD-04:** AgreementTerm: HOURLY_RATE использует rate_amount + currency_code; RISK_COEFFICIENT использует risk_coefficient; CHECK исключает смешанное/частичное заполнение. DECIMAL precision/range и полный code inventory не закрыты.
- **PD-05:** MethodVersion.valid_from/valid_to — DATE, полуоткрытый интервал [valid_from, valid_to).
- **PD-08:** GovernancePolicy версии не пересекаются; не более одной действующей Policy на Project; новая версия утверждается по действующей ранее Policy; Decision ссылается на конкретную версию.
- **PD-11:** association tables используют supporting project_id и composite FK; сложные цепочки обеспечиваются транзакционными командами под Project anchor.
- **PT-03:** единый lock whitelist/order и dependency closure; runtime concurrency/deadlock/retry ещё не доказаны.
- **PT-04:** JSON object + schema_version, backward-compatible readers; конкретные JSON schemas остаются открытыми.
- **PT-05:** VARCHAR+CHECK для малых закрытых кодов; lookup tables для расширяемых бизнес-каталогов; полный code inventory остаётся открытым.
- **PT-08:** seed commitment хранится до завершения; revealed_seed раскрывается после завершения только если безопасно; replay с сохранённым seed/context подтверждает commitment.
- **PT-11:** Reviewer Assignment — логическая сущность одобрена; generated active key + UNIQUE, nullable composite FK/CHECK feasibility и race tests требуют MySQL-проверки.

## 5. Открытые gates до утверждения MySQL Physical ER / production DDL

- Точные DECIMAL precision, scale, ranges, signs, rounding boundaries.
- Полный inventory status/action/result/role/permission/BalanceType codes, сверенный с ACL seed matrix.
- Конкретные JSON schemas: root, required keys, types, enums, version compatibility.
- UUIDv7 BINARY(16) codec и golden test vectors.
- PT-03 dependency closure по всем write commands.
- Полный column/key/FK/CHECK/index audit для 52 subject tables + supporting `balance_types`; технический `review_lock_registry` учитывать отдельно.
- Ledger entry_type/sign compatibility и формула reversal.
- Operational retention/deployment details.
- Проверка ACL и delegation mapping по операциям.
- MySQL 8.4 DDL compatibility и integration/concurrency tests.

## 6. Подтверждённая база тестирования на момент создания

Последние известные успешные CI результаты (из `docs/sqlite-audit/SQLITE_DDL_STATUS.md`):

- `49836219002` — semantic smoke: UUID, JSON, FK, ReviewItem базовые правила, locks, LedgerEntry XOR.
- `49837909017` — ReviewItem rationale/pending replacement и LedgerCorrection identity.
- `49838162889` — AgreementVersion, MethodVersion, MeasurementRecord supersedes.
- `49838114925` — DDL smoke после изменения схемы.

Эти результаты относятся к соответствующим тестовым commit SHA, а не автоматически к HEAD данного журнала. Перед любым утверждением о текущем CI необходимо проверить GitHub Actions на актуальном HEAD.

## 7. Порядок работы при возврате к MySQL

1. Прочитать Physical Model, все поколоночные спецификации и этот реестр.
2. Сверить каждую запись с актуальными спецификациями: если источник изменился, не переносить устаревшее решение молча.
3. Составить MySQL DDL change plan по ID реестра: конкретные таблицы, ограничения, индексы, generated columns, команды и тесты.
4. Сначала реализовать и проверить MySQL DDL-кандидаты на MySQL 8.4; SQLite использовать только как вспомогательную проверку логики.
5. Затем реализовать command-level транзакционные правила и concurrency tests.
6. Закрывать ID только с указанием MySQL commit, теста и результата.
7. До закрытия всех обязательных gates не объявлять Physical ER/production DDL завершёнными.

## 8. Журнал новых записей

Новые записи добавлять в соответствующий раздел выше, а здесь фиксировать дату/commit и краткую причину обновления.

| Дата | Commit | Изменение |
|---|---|---|
| 2026-12-16 | `6f30b110c81cfde0ad432fb9047b6e71ab027d5b` | Первичная консолидация ранее выявленных SQLite корректировок, MySQL migration actions и непроверенных command-level правил. |
| 2026-12-16 | `b62c2c33480c4684f7a0569be1a5bc17a31e4ce8` | WorkLogCorrection row-level constraints и тесты; ReviewerAssignment lifecycle tests; CI run `49874541373` SUCCESS. SQLite partial UNIQUE для active assignment уже существовал; MySQL перенос остаётся открытым. |
| 2026-12-16 | `282b455dfe15647280867f1e286f174548cc3dac` | COR-REV-009: optional replacement, replacement-as-next-source и duplicate replacement role; CI run `49874464060` SUCCESS. |

| 2026-12-16 | `558a6bba2c3d1b9b709809ffc5d47f127f19e1a9` | MeasurementRecord same-Input/same-Project composite FK and used-MethodVersion reference tests; run `49874955622` SUCCESS. |
| 2026-12-16 | `ebed1741fbaae17c653888dc1551b7fbbbd7b43b` | WorkLogCorrection and ReviewerAssignment cross-Project composite FK tests; run `49874974873` SUCCESS. |

| 2026-12-16 | `70c969eafcb84ae68d91b02796ac8f1ec45026ad` | Полное SQLite row-level покрытие stage/source/replacement CHECK и uniqueness для шести ReviewItem стадий; run `49875559130` SUCCESS. Cross-table command checks остаются открытыми. |

| 2026-12-16 | `2f0f969fdbb4d035f38133a06dea1e771ed5609c` | LedgerCorrection same-Project composite FK tests for source, reversal and optional replacement legs; run `49875835432` SUCCESS. Command-level effective-source/dimension/atomicity rules remain open. |

| 2026-12-16 | `ee08b635d5a95a4d8be8a983659186e81cd31767` | Добавлена command-level acceptance matrix LC-CMD-001…020 для LedgerCorrection. Тесты не запускались: command implementation и entry_type/sign policy отсутствуют/не утверждены. |

| 2026-12-16 | `87dbd5509f80a0c5466ff824b9a148eb4529ef1d` | Подготовлена command-level acceptance matrix MR-CMD-001…020 для MeasurementRecord/MethodVersion. Не исполнена: command service и единый append-only mechanism отсутствуют, AGI-03 требует уточнения. |
| 2026-12-16 | 231d85c7c341b19106faeab54b65febc8f23cd59 | Добавлены SQLite lineage/FK/typed-source ограничения для Verification, Acceptance, Contribution, ContributionSource и ContributionValuation; semantic run 49876876147 SUCCESS. |
