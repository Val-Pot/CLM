# CLM — Поколоночная физическая спецификация: Agreements, ContributionInput и Measurement

**Статус:** рабочая редакция 0.3  
**СУБД:** MySQL 8.4 LTS / InnoDB  
**Основание:** CLM_ER_MODEL.md §§4–6, CLM_DOMAIN_MODEL.md, CLM_PROCESS_DEPTH_SPEC.md.  
**Граница:** договорённости, правила вкладов, регистрация фактов, типизированные сведения, методики и измерения. DDL не создаётся.

## 1. Общие правила этой группы

- UUID PK/FK: BINARY(16), UUIDv7, canonical RFC byte order, без time-part swapping (PT-01). До DDL зафиксировать codec implementation и golden test vectors.
- Системные моменты: DATETIME(6), UTC.
- JSON object: нативный MySQL JSON, NOT NULL с приложением, передающим пустой объект при отсутствии параметров.
- Числа, влияющие на расчёты: DECIMAL(p,s), не FLOAT/DOUBLE. p/s задаются после анализа диапазонов и единиц.
- Кодовые значения: VARCHAR с ASCII/binary collation и явным каталогом допустимых кодов; MySQL ENUM не вводить автоматически.
- Ссылки между Project-scoped сущностями должны по возможности включать project_id в составной FK.
- Ни одна запись исторической версии/результата не должна перезаписываться при пересмотре.

## 2. AGREEMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| agreement_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| agreement_type | VARCHAR(64) ASCII | NO | Каталог типов уточнить |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| created_at | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |

Agreement принадлежит одному Project. UNIQUE(project_id, agreement_id) — обязательный candidate key для составных FK от project-scoped children.

## 3. AGREEMENT_PARTIES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| agreement_party_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; не новый логический атрибут |
| agreement_id | BINARY(16) | NO | Composite FK (project_id, agreement_id) → agreements(project_id, agreement_id) |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id) |
| party_role | VARCHAR(64) ASCII | NO | Каталог ролей стороны уточнить |

UNIQUE(agreement_id, project_participant_id, party_role). Supporting project_id обеспечивает два составных FK и гарантирует на уровне БД, что Agreement и ProjectParticipant принадлежат одному Project. project_id — физический integrity column, его значение берётся из Agreement в команде создания и не редактируется отдельно. В MVP сторона — физическое лицо через ProjectParticipant; LegalEntity не добавлять.

## 4. AGREEMENT_VERSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| agreement_version_id | BINARY(16) | NO | PK |
| agreement_id | BINARY(16) | NO | FK → agreements |
| version_no | INT UNSIGNED | NO | UNIQUE(agreement_id, version_no), > 0 |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| valid_from | DATE | NO | Явно согласованная календарная дата начала действия |
| valid_to | DATE | YES | Явно согласованная календарная дата окончания; не вычислять из текста |
| raw_agreed_text | LONGTEXT | NO | Полный исходный текст |
| parameterized_agreed_text | LONGTEXT | NO | Полный текст с согласованными значениями |
| raw_text_hash | VARBINARY(64) | YES | Алгоритм/формат хеша уточнить |
| parameterized_text_hash | VARBINARY(64) | YES | Алгоритм/формат хеша уточнить |
| created_at | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |
| change_reason | TEXT | YES | Основание изменения |

Правила:
- UNIQUE(agreement_id, version_no).
- Оба текста обязательны и хранятся в БД.
- valid_from/valid_to — явно согласованные сторонами значения. CLM не вычисляет период из текста или других событий.
- Если valid_to задан, он должен быть не раньше valid_from; точный CHECK зависит от выбранного временного типа.
- После вступления версии в силу содержимое не переписывается; изменения оформляются новой AgreementVersion.
- Для candidate key составных связей: UNIQUE(agreement_id, agreement_version_id).

Открыто: допустимость открытых/пересекающихся периодов; перечень status; алгоритм/формат хеширования; максимальный размер текста. Тип DATE согласован: даты действия являются календарными датами, прямо согласованными сторонами.

## 5. AGREEMENT_TERMS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| agreement_term_id | BINARY(16) | NO | PK |
| agreement_version_id | BINARY(16) | NO | FK → agreement_versions |
| term_type | VARCHAR(64) ASCII | NO | Код типа условия |
| rate_amount | DECIMAL(p_rate,s_rate) | YES | Для HOURLY_RATE; точность/диапазон уточнить до DDL |
| currency_code | CHAR(3) ASCII | YES | Обязателен для HOURLY_RATE; ISO 4217 |
| risk_coefficient | DECIMAL(p_risk,s_risk) | YES | Для RISK_COEFFICIENT; точность/диапазон уточнить до DDL |
| unit | VARCHAR(64) ASCII | YES | Единица, если применимо |
| parameters | JSON | YES | Дополнительные параметры |
| description | TEXT | YES | Пояснение |

PD-04 USER APPROVED: для MVP используются два term_type: `HOURLY_RATE` и `RISK_COEFFICIENT`.

- `HOURLY_RATE`: `rate_amount` и `currency_code` обязательны; `risk_coefficient` должен быть NULL.
- `RISK_COEFFICIENT`: `risk_coefficient` обязателен; `rate_amount` и `currency_code` должны быть NULL.
- CHECK запрещает частичное или смешанное заполнение. `parameters` — только дополнительные параметры, не источник расчётного значения.
- CHECK-кандидат: `(term_type = 'HOURLY_RATE' AND rate_amount IS NOT NULL AND currency_code IS NOT NULL AND risk_coefficient IS NULL) OR (term_type = 'RISK_COEFFICIENT' AND risk_coefficient IS NOT NULL AND rate_amount IS NULL AND currency_code IS NULL)`. Неизвестный term_type отклоняется до появления отдельного утверждённого mapping.
- Точные DECIMAL p/s, диапазоны и дополнительные правила допустимых значений остаются до DDL.

## 6. CONTRIBUTION_TYPES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_type_id | BINARY(16) | NO | PK |
| code | VARCHAR(64) ASCII | NO | UNIQUE |
| name | VARCHAR(200) | NO | |
| description | TEXT | YES | |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |

Справочник расширяемый. Не задавать закрытый MySQL ENUM.

## 7. AGREEMENT_CONTRIBUTION_RULES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| agreement_contribution_rule_id | BINARY(16) | NO | PK |
| agreement_version_id | BINARY(16) | NO | FK → agreement_versions |
| contribution_type_id | BINARY(16) | NO | FK → contribution_types |
| method_version_id | BINARY(16) | YES | FK → method_versions |
| measurement_required | BOOLEAN | NO | |
| acceptance_required | BOOLEAN | NO | |
| valuation_required | BOOLEAN | NO | |
| shared_result_allocation_required | BOOLEAN | NO | |
| allocation_unit_or_currency | VARCHAR(64) ASCII | YES | Required when allocation enabled |
| allocation_value_role | VARCHAR(64) ASCII | YES | Reuses contribution_input_values.value_role; required when allocation enabled |
| full_allocation_required | BOOLEAN | NO | |
| rule_parameters | JSON | YES | Дополнительные параметры правила |

Ограничения:
- UNIQUE(agreement_version_id, contribution_type_id).
- MethodVersion должна соответствовать типу вклада и правилам Agreement.
- Если measurement_required = TRUE, method_version_id обязателен; это локальный CHECK (measurement_required = FALSE OR method_version_id IS NOT NULL) плюс проверка существования/совместимости FK.
- Если методика не требуется, method_version_id допускает NULL; наличие необязательной MethodVersion допустимо только при явно определённом смысле такого выбора.
- Совместимость этапов проверяется по ProjectProcessProfileVersion, назначенной конкретному ContributionInput через ContributionInputProfileAssignment, а не только по текущему профилю Project. При явном переводе процесса на новую версию проверяется совместимость уже существующих этапов и применимого AgreementContributionRule.
- Сырой ContributionInput без правила разрешён; правило не обязательно для создания факта.
- Проверка соответствия Project, профиля и применимости MethodVersion выполняется серверной командой; составные FK добавляются там, где дают реальную гарантию без дублирования неоднозначного контекста.

## 8. CONTRIBUTION_INPUTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_input_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id) |
| agreement_contribution_rule_id | BINARY(16) | YES | FK → agreement_contribution_rules; nullable для сырого факта |
| contribution_type_id | BINARY(16) | NO | FK → contribution_types |
| input_kind | VARCHAR(64) ASCII | NO | Каталог кодов уточнить |
| description | TEXT | YES | |
| occurred_at | DATETIME(6) | YES | UTC; обязательность отдельно уточнить по сценарию |
| submitted_at | DATETIME(6) | NO | UTC |
| submitted_by_user_id | BINARY(16) | NO | FK → users |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| parameters_json | JSON | NO | Корень — объект; пустой объект при отсутствии параметров |

Ограничения:
- project_participant_id должен относиться к project_id.
- Если agreement_contribution_rule_id задан, его AgreementVersion должен принадлежать тому же Project, а contribution_type_id должен совпадать с типом правила. В текущем наборе колонок связь rule → AgreementVersion → Agreement и совпадение project_id/type не гарантируются одной парой FK; требуется транзакционная проверка/trigger либо дополнительный supporting project_id/candidate key.
- Если правило отсутствует, разрешена только регистрация сырого факта. MeasurementRecord, VerificationRecord, Acceptance и Contribution на его основании запрещены до появления применимого правила.
- После появления правила последующие операции явно ссылаются на применимое правило; автоматическое ретроактивное признание запрещено.
- submitted_by_user_id фиксирует фактического автора. Если он не совпадает с User участника, нужна действующая Delegation с permission contribution_input.create_for_other.
- parameters_json — JSON object; JSON не заменяет нормализованные связи, статусы, даты и ключевые атрибуты.
- Создание ContributionInput требует действующей версии ProjectProcessProfileVersion и атомарного создания начального ContributionInputProfileAssignment.

Индексы-кандидаты: (project_id, submitted_at), (project_participant_id, occurred_at), (agreement_contribution_rule_id), (contribution_type_id, status). Candidate keys: UNIQUE(project_id, contribution_input_id) и UNIQUE(project_participant_id, contribution_input_id); второй ключ нужен для составного FK WorkLog, гарантирующего совпадение участника и Input.

## 9. CONTRIBUTION_INPUT_VALUES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_input_value_id | BINARY(16) | NO | PK |
| contribution_input_id | BINARY(16) | NO | FK → contribution_inputs; UNIQUE(contribution_input_id, contribution_input_value_id) — candidate key для composite FK из contribution_sources |
| value | DECIMAL(p,s) | NO | p/s не выбраны |
| unit | VARCHAR(64) ASCII | NO | Код единицы; каталог/стандарт уточнить |
| value_role | VARCHAR(64) ASCII | NO | Роль величины; каталог уточнить |
| currency_code | CHAR(3) ASCII | YES | ISO 4217, если это валюта |

Один факт может иметь несколько величин. Значения с разными unit или value_role не агрегируются. Candidate key UNIQUE(contribution_input_id, contribution_input_value_id) сохраняет глобальный PK и позволяет составному FK ContributionSource проверить принадлежность выбранной величины тому же ContributionInput. Денежные суммы не хранить в FLOAT/DOUBLE. Для одного ContributionInput могут быть разные значения с разными ролями и единицами; уникальность по тройке input/value_role/unit требует отдельной проверки бизнес-сценариев.

## 10. ResourceProvision и IPProvision — DEFERRED

По решению P-10 обе сущности исключены из MVP. Их физические таблицы и колонки не входят в текущую Physical ER и не должны создаваться в MySQL DDL. Возврат к ним возможен только после появления подтверждённых требований и отдельного пересмотра MVP.

## 12. MEASUREMENT_METHODS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| measurement_method_id | BINARY(16) | NO | PK |
| code | VARCHAR(64) ASCII | NO | UNIQUE |
| name | VARCHAR(200) | NO | |
| description | TEXT | YES | |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |

## 13. METHOD_VERSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| method_version_id | BINARY(16) | NO | PK |
| measurement_method_id | BINARY(16) | NO | FK → measurement_methods |
| version_no | INT UNSIGNED | NO | > 0 |
| status | VARCHAR(32) ASCII | NO | Каталог статусов уточнить |
| definition | JSON или LONGTEXT | NO | JSON object с `schema_version`, если определение структурировано; документированный DSL/text — если содержит формулу/инструкцию |
| valid_from | DATE | NO | Начало календарного периода, включительно |
| valid_to | DATE | YES | Конец календарного периода, исключительно; NULL = без заданного конца |
| created_at | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |

Ограничения:
- UNIQUE(measurement_method_id, version_no).
- Интервал действия полуоткрытый: [valid_from, valid_to); если valid_to задан, он строго позже valid_from.
- Использованная версия должна оставаться доступной для воспроизведения результата.
- После использования определение версии неизменяемо.
- MethodVersion должна соответствовать ContributionType/AgreementContributionRule; межтабличная совместимость проверяется при публикации правила и создании MeasurementRecord.

## 14. MEASUREMENT_RECORDS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| measurement_record_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; composite FK с contribution_input_id; не новый логический атрибут |
| contribution_input_id | BINARY(16) | NO | Composite FK (project_id, contribution_input_id) → contribution_inputs(project_id, contribution_input_id) |
| method_version_id | BINARY(16) | NO | FK → method_versions |
| measured_value | DECIMAL(p,s) | NO | p/s не выбраны |
| unit | VARCHAR(64) ASCII | NO | Единица измерения |
| measured_at | DATETIME(6) | NO | UTC |
| recorded_at | DATETIME(6) | NO | UTC |
| status | VARCHAR(32) ASCII | NO | Включает ACTIVE и SUPERSEDED |
| created_by_user_id | BINARY(16) | NO | FK → users |
| supersedes_measurement_record_id | BINARY(16) | YES | Composite self-FK (contribution_input_id, supersedes_measurement_record_id) → measurement_records(contribution_input_id, measurement_record_id) |

Ограничения:
- UNIQUE(project_id, measurement_record_id) — candidate key для project-scoped MeasurementEvidence links.
- project_id копируется из ContributionInput в одной команде создания; менять его отдельно запрещено.
- BASIC, EXTENDED и FULL определяются по действующей для конкретного ContributionInput записи ContributionInputProfileAssignment: BASIC запрещает MeasurementRecord; EXTENDED/FULL допускают его только при measurement_required и наличии применимой MethodVersion.
- При пересмотре создаётся новая запись; старая получает SUPERSEDED.
- UNIQUE(contribution_input_id, measurement_record_id) — candidate key для composite self-FK; UNIQUE(supersedes_measurement_record_id) исключает двух непосредственных преемников; MySQL допускает несколько NULL.
- Composite self-FK гарантирует, что новая и предыдущая записи относятся к одному ContributionInput.
- Самоссылка запрещена CHECK; корректность цепочки и циклы — серверная транзакция/триггер.
- После фиксации запись неизменяема по измеренному результату и основанию.

## 15. Открытые решения до DDL

1. Разрешённые правила пересечения/смены AgreementVersion; тип DATE зафиксирован как календарная дата.
2. Полный каталог agreement_type, status, party_role, term_type, input_kind, contribution_type status и measurement status.
3. Физическая модель AgreementTerm.value для разных term_type.
4. Алгоритм и физический формат текстовых хешей AgreementVersion.
5. Точные p/s для ContributionInputValue и MeasurementRecord; полный каталог единиц.
6. Семантика occurred_at: обязательно ли для каждого input_kind.
7. MethodVersion.definition: выбран формат по содержанию — versioned JSON object для структурированных параметров либо документированный DSL/text для формулы/инструкции.
8. Точность, знак и допустимый диапазон measured_value; правила округления.
9. Какие поля MeasurementRecord должны быть защищены от UPDATE/DELETE на уровне БД.
10. Гарантия принадлежности AgreementParty, AgreementContributionRule и ContributionInputProfileAssignment одному Project: определить supporting project_id + composite FK либо транзакционную проверку/trigger.

## 16. Проверка логических инвариантов

- ContributionInput без правила разрешён как сырой факт.
- Применимое правило связывает тип вклада, версию Agreement и методику.
- Сырой факт не проходит downstream стадии без правила.
- Профиль процесса назначается каждому новому ContributionInput; профиль не заменяет договорное правило.
- BASIC не создаёт измерение; EXTENDED/FULL допускают его по правилу; FULL — единственный профиль, допускающий ContributionValuation. Применимость всегда определяется по ProfileVersion, назначенной конкретному ContributionInput, а не по текущему Project profile.
- MeasurementRecord хранит точную MethodVersion и историю пересмотра.
- Исходные величины, измеренные значения и оценки остаются разными сущностями.
- Ни один исторический текст, параметр или результат не переписывается при выпуске новой версии.


## 17. MeasurementRecord immutability — audit disposition

The logical/physical rule that a committed measurement result and its basis are not overwritten remains accepted. The exact database-level protected field set and transition mechanism are still OPEN (see §15 item 9). The SQLite derivative currently does not apply the new status-only immutability trigger to `measurement_records`; it remains possible to update measurement payload columns in that derivative. Do not treat this as an approved exception or as proof that such updates are valid in production. Before closing the audit, decide whether the full row is immutable except `ACTIVE → SUPERSEDED`, and whether any additional status transitions are legitimate. A successor MeasurementRecord must retain the same ContributionInput and pass the existing lineage/profile/rule guards.


## PD-12 physical mapping update — rule role and exact source FK

Add allocation_value_role VARCHAR(64) ASCII NULL to agreement_contribution_rules. It is NULL when shared_result_allocation_required=FALSE and mandatory when TRUE. It reuses the existing ContributionInputValue.value_role code domain. When enabled, allocation_value_role and allocation_unit_or_currency each identify the one permitted role and unit/currency for the scalar pool. Add local CHECK consistency for enabled/disabled state, subject to MySQL 8.4 DDL smoke.

In contribution_input_values retain PK contribution_input_value_id and add candidate key UNIQUE(contribution_input_id, contribution_input_value_id) (already required for ContributionSource composite FK). In shared_result_allocation_lines add contribution_input_value_id BINARY(16) NOT NULL and composite FK (contribution_input_id, contribution_input_value_id) to contribution_input_values(contribution_input_id, contribution_input_value_id). Command checks ensure the referenced value_role equals the Allocation's exact AgreementContributionRule.allocation_value_role and unit/currency matches allocation_unit_or_currency. Qualitative-only inputs without a compatible numeric InputValue are excluded from PD-12 MVP.

PT-03 integration: do not add Allocation or AllocationLine to the persistent typed lock whitelist. Every allocation and recognition write first locks the Project serialization anchor; then it locks the exact InputValue in the existing typed order (Project → ContributionInput → ContributionInputValue → …). Confirmed Allocation and lines are immutable; changes create a new Allocation version. Aggregate checks use current/locking reads after these locks. The same Project anchor serializes line-sum, line-recognition and InputValue-recognition caps. Full correction dependency closure for WorkLogCorrection remains open where a correction may affect an allocation's source basis.
