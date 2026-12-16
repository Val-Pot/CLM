# CLM — PK/FK и integrity audit: Agreements, ContributionInput, Measurement

**Статус:** статический аудит группы завершён; часть межсущностных гарантий намеренно остаётся на transactional command layer.  
**Ветка:** `physical/mysql-design`  
**Источники:** `CLM_ER_MODEL.md`, `CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md`, `CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md`, `CLM_PHYSICAL_ER_CATALOG_MYSQL.md`, `CLM_PHYSICAL_INTEGRITY_MATRIX_MYSQL.md`.  
**Граница:** анализ проектных документов; DDL и runtime MySQL не проверялись.

## 1. Объём

Проверены 12 основных таблиц группы:
- agreements, agreement_parties, agreement_versions, agreement_terms;
- contribution_types, agreement_contribution_rules;
- contribution_inputs, contribution_input_values;
- measurement_methods, method_versions, measurement_records;
- contribution_input_profile_assignments, contribution_input_evidence, measurement_evidence — как связанные PD-11 association/scope structures.

## 2. Сводная матрица ключей и ограничений

| Объект | Ключи и FK | Проверяемая гарантия | Статус |
|---|---|---|---|
| agreements | PK agreement_id; UNIQUE(project_id, agreement_id); FK project_id → projects | Agreement имеет один Project; candidate key для scoped children | MODEL_ONLY: согласовано |
| agreement_parties | PK; composite FK (project_id, agreement_id) и (project_id, project_participant_id); UNIQUE(agreement_id, participant_id, party_role) | Agreement и Participant принадлежат одному Project | STRUCTURALLY SOUND; уникальность роли требует уточнения см. AGI-01 |
| agreement_versions | PK; UNIQUE(agreement_id, version_no); UNIQUE(agreement_id, agreement_version_id); FK agreement_id | Нумерация версий в Agreement; candidate key для scoped references | PARTIAL: допустимость пересекающихся периодов остаётся открытой |
| agreement_terms | PK; FK agreement_version_id | Term относится к версии Agreement; PD-04 CHECK связывает term_type с typed value fields | PARTIAL: p/s и полный term catalog открыты |
| contribution_types | PK; UNIQUE(code) | Стабильный расширяемый каталог | MODEL_ONLY; status catalog открыт |
| agreement_contribution_rules | PK; UNIQUE(agreement_version_id, contribution_type_id); FK version/type/optional method | Одно правило на тип в версии Agreement; method_required local CHECK | PARTIAL: project/type/method compatibility — command validation |
| contribution_inputs | PK; UNIQUE(project_id, input_id); UNIQUE(project_participant_id, input_id); composite FK (project_id, participant_id); nullable FK rule; FK type/user | Participant того же Project; WorkLog candidate key; raw fact допустим | PARTIAL: rule Project/type consistency требует команды |
| contribution_input_values | PK; UNIQUE(input_id, value_id); FK input | Source allocation может ссылаться на конкретную величину того же Input | STRUCTURALLY SOUND; value domain/precision открыты |
| measurement_methods | PK; UNIQUE(code) | Справочник методик | MODEL_ONLY; status catalog открыт |
| method_versions | PK; UNIQUE(method_id, version_no); FK method | Версия принадлежит методике | PARTIAL: интервалы и совместимость фиксируются командами |
| measurement_records | PK; UNIQUE(project_id, record_id); UNIQUE(input_id, record_id); UNIQUE(supersedes_record_id); composite FK project+input; composite self-FK input+predecessor | Same Project, same Input lineage, один непосредственный successor | STRUCTURALLY SOUND CANDIDATE; generated/check/runtime tests pending |
| contribution_input_profile_assignments | PK; UNIQUE(project_id, assignment_id); два composite FK | Input и ProfileVersion одного Project; одна текущая assignment | STRUCTURALLY SOUND CANDIDATE; interval/current uniqueness DDL pending |
| contribution_input_evidence / measurement_evidence | PK; UNIQUE(parent,evidence); supporting project_id и два composite FK | Association связывает только объекты одного Project | STRUCTURALLY SOUND CANDIDATE |

## 3. Подтверждённые корректные решения

1. **AgreementParty:** supporting project_id имеет однозначный источник — Agreement. Два составных FK не позволяют присоединить ProjectParticipant из другого Project. Это корректная реализация PD-11.
2. **Agreement:** UNIQUE(project_id, agreement_id) предоставляет parent candidate key для AgreementParty.
3. **AgreementVersion:** UNIQUE(agreement_id, agreement_version_id) поддерживает scoped references, не дублируя project_id без необходимости.
4. **ContributionInput:** composite FK (project_id, project_participant_id) исключает участника из другого Project. Два candidate keys обслуживают разные связи: Project scope и WorkLog participant/input consistency.
5. **ContributionInput raw fact:** NULL agreement_contribution_rule_id разрешён намеренно. Само создание факта не означает возможность пройти измерение, проверку, приёмку или признание.
6. **ContributionInputValue:** UNIQUE(contribution_input_id, contribution_input_value_id) позволяет ContributionSource сослаться на величину, принадлежащую ровно этому Input.
7. **MeasurementRecord:** supporting project_id берётся из ContributionInput; composite FK проверяет тот же Project. Self-FK по (contribution_input_id, supersedes_measurement_record_id) исключает пересмотр записи другого Input.
8. **MeasurementRecord lineage:** UNIQUE(supersedes_measurement_record_id) ограничивает одного непосредственного преемника; CHECK запрещает self-reference; cycle/identity validation остаётся transactional.
9. **ProfileAssignment и Evidence links:** supporting project_id + composite FK реализуют ранее согласованный PD-11 для простых association tables. ContributionInputEvidence и MeasurementEvidence остаются разными отношениями и не подменяют друг друга.

## 4. Найденные gaps / открытые проверки

### AGI-01 — AgreementParty uniqueness wording
**Статус:** SEMANTIC AMBIGUITY BEFORE DDL.

Логическая ER формулирует UNIQUE(agreement_id, project_participant_id, party_role) условно: «если одна сторона не может иметь несколько одинаковых ролей». Physical specification задаёт этот UNIQUE без условия. Это не FK-дефект, но физическая схема выбрала более строгую семантику, чем безусловно подтверждено текстом логической ER. До DDL правило нужно либо явно считать обязательным для MVP и синхронизировать ER, либо снять UNIQUE. Автоматически выбирать вариант в рамках аудита нельзя.

### AGI-02 — ContributionInput → AgreementContributionRule scope/type
**Статус:** DOCUMENTED TRANSACTIONAL GUARANTEE; DB-DECLARATIVE GUARANTEE ABSENT.

ContributionInput хранит nullable agreement_contribution_rule_id и contribution_type_id. Rule ведёт к AgreementVersion, а AgreementVersion — к Agreement/Project. Текущая колонная схема не даёт прямого составного FK, одновременно проверяющего:
- правило относится к AgreementVersion этого же Project;
- contribution_type_id Input совпадает с contribution_type_id Rule.

Спецификация прямо требует transactional validation/trigger либо supporting project_id/candidate key. С учётом решения PD-11 не дублировать контекст сложных цепочек, текущий command-layer вариант допустим, но его acceptance tests обязательны. Команда должна проверять всю цепочку Rule → Version → Agreement → Project и тип до записи Input.

### AGI-03 — AgreementContributionRule / MethodVersion compatibility
**Статус:** TRANSACTIONAL; EXACT VERSION BINDING NEEDS EXPLICIT ASSERTION.

Rule содержит method_version_id, а MeasurementRecord также хранит method_version_id. Документы требуют совместимости MethodVersion с ContributionType/Agreement и точного сохранения версии, использованной при измерении. В acceptance contract следует явно закрепить, что MeasurementRecord использует методическую версию, разрешённую правилом, применимым к конкретному Input, а не просто произвольную существующую MethodVersion. Если допускается смена MethodVersion после регистрации Input, она должна быть явной, аудируемой и согласованной с историей/пересмотром. Текущая спецификация не описывает этот вариант достаточно точно.

### AGI-04 — AgreementVersion temporal overlap
**Статус:** OPEN BUSINESS/PHYSICAL RULE.

Тип DATE и явное хранение согласованных дат зафиксированы. Но допустимость открытых и пересекающихся периодов AgreementVersion остаётся открытой. Нельзя автоматически применять к AgreementVersion правило непересечения MethodVersion или GovernancePolicy: источник для AgreementVersion оставляет это отдельным решением. До DDL нужны acceptance cases для публикации/смены версии и выбора применимой версии.

### AGI-05 — AgreementTerm consistency with signed text
**Статус:** COMMAND/PROCESS INVARIANT.

Логическая ER требует соответствия структурированных AgreementTerm значениям parameterized_agreed_text. Физические CHECK могут проверить только term_type/value fields внутри строки, но не семантическое соответствие полного текста. Процесс публикации/подтверждения AgreementVersion должен валидировать согласованный снимок, а затем запрещать изменение текстов, terms и периода после вступления версии в силу. Доказательство соответствия не следует считать обеспеченным FK/CHECK.

### AGI-06 — ContributionInputProfileAssignment current row and intervals
**Статус:** DOCUMENTED TRANSACTIONAL GUARANTEE; MYSQL MECHANISM PENDING.

Правило «не более одной текущей строки» и непрерывность интервалов заданы. Физическая схема требует блокировки ContributionInput anchor и атомарного закрытия старой/создания новой строки. До DDL требуется выбрать и проверить generated active key + UNIQUE либо эквивалент. Проверить отсутствие overlap, gaps, double-current и race при параллельном переводе.

### AGI-07 — MeasurementRecord method/profile/immutability guards
**Статус:** PARTIAL.

Согласовано: BASIC запрещает MeasurementRecord; EXTENDED/FULL разрешают только по measurement_required и применимой MethodVersion; после фиксации результат и основание неизменяемы, пересмотр — новой строкой. Необходимы acceptance tests на:
- попытку измерения при BASIC;
- отсутствие rule / measurement_required=FALSE;
- несовпадение MethodVersion с применимым Rule;
- смену профиля после создания Input (используется историческая ProfileAssignment, не текущий Project profile);
- попытку UPDATE/DELETE зафиксированного MeasurementRecord;
- supersedes из другого Input, самоссылку, вторую ветвь и цикл.

### AGI-08 — ContributionSource allocation handoff
**Статус:** NEXT-GROUP DEPENDENCY.

InputValue candidate key обеспечивает точную ссылку. Но допустимость ContributionSource требует командной проверки того же Project, Participant, ContributionType, unit/value_role/currency и суммы ACTIVE allocations ≤ исходной величины. Эти инварианты относятся к recognition/ContributionSource, а не к этой группе; должны быть закрыты в следующем audit recognition/ledger. Сериализация — Project anchor + InputValue locks, locking/current read и атомарное изменение allocations/status.

## 5. Индексы и NULL semantics

Кандидаты, перечисленные физической спецификацией, нужно подтвердить representative query plans:
- Agreement: (project_id, agreement_id) UNIQUE; AgreementVersion: (agreement_id, version_no), (agreement_id, valid_from/status);
- AgreementParty: UNIQUE(agreement_id, project_participant_id, party_role), обратный поиск по participant;
- Rule: UNIQUE(agreement_version_id, contribution_type_id), FK indexes;
- ContributionInput: (project_id, submitted_at), (project_participant_id, occurred_at), (agreement_contribution_rule_id), (contribution_type_id, status);
- InputValue: (contribution_input_id, contribution_input_value_id) UNIQUE;
- MeasurementRecord: (project_id, measurement_record_id), (contribution_input_id, measurement_record_id), supersedes FK, method_version_id.

NULL semantics:
- AgreementParty project_id / agreement_id / participant_id / party_role — NOT NULL.
- ContributionInput agreement_contribution_rule_id — nullable только для raw fact; downstream запрещён без применимого rule.
- ContributionInput occurred_at — nullable; обязательность зависит от input_kind и остаётся открытой.
- InputValue.currency_code — nullable для не-денежных величин; нужно запретить противоречивые сочетания currency/unit/value_role через domain validation/каталог.
- AgreementContributionRule.method_version_id — nullable, но если measurement_required=TRUE, обязателен.
- MeasurementRecord supersedes_measurement_record_id — nullable для первой записи; далее lineage должна быть линейной.

## 6. Итог

- Составные FK AgreementParty, ContributionInput, MeasurementRecord и PD-11 association links логически согласованы.
- Candidate keys поддерживают intended composite FK chains.
- Не обнаружено доказанного прямого PK/FK противоречия в рассмотренной группе.
- Зафиксировано 8 уточнений/acceptance gates AGI-01…AGI-08.
- Никакой MySQL DDL не создавался; runtime MySQL 8.4 тесты не выполнялись.
- Physical ER остаётся NOT APPROVED; SQLite checkpoint A не представлен.

## 7. Следующий этап

Следующая группа — ContributionSource, Contribution, VerificationRecord, Acceptance и ContributionValuation: проверить same-Project/Participant/Type consistency, typed source allocations, supersedes lineage, самоприёмку, reviewer identity и правила FULL/valuation_required.
