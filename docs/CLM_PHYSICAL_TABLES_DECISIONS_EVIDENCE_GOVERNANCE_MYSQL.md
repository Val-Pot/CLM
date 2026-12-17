# CLM — Поколоночная физическая спецификация: Project Decisions, Profiles, Evidence и Governance

**Статус:** рабочая редакция 0.3  
**СУБД:** MySQL 8.4 LTS / InnoDB  
**Основание:** CLM_ER_MODEL.md §§3.1.1–3.1.3, 6.3.2, 6.6–6.9, 10 и ограничения 14.10–14.11.  
**Граница:** обычные решения Project, версии профиля процесса, связи доказательств и Governance. DDL не создаётся.

## 1. Общие соглашения

- UUID PK/FK — UUIDv7 в BINARY(16), canonical RFC byte order, без time-part swapping; до DDL зафиксировать codec и golden vectors. Системные timestamps — DATETIME(6) UTC.
- Опубликованные Policy/Profile/Agreement и исторические голосования неизменяемы по содержанию.
- Кодовые значения хранятся VARCHAR с ASCII/binary collation и явными каталогами, не MySQL ENUM.
- JSON применяется только для структурированных правил/вариантов, не заменяет реляционные связи.
- Любой объект GovernanceDecision, GovernancePolicy и VotingWeightAssignment должен быть связан с тем же Project.
- Версии и интервалы проверяются транзакционно с блокировкой стабильной anchor row.

## 2. PROJECT_DECISIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_decision_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| title | VARCHAR(200) | NO | |
| decision_text | LONGTEXT | NO | Неизменяемый текст решения |
| rationale | TEXT | YES | |
| recorded_by_user_id | BINARY(16) | NO | FK → users |
| recorded_at | DATETIME(6) | NO | UTC |
| status | VARCHAR(16) ASCII | NO | RECORDED или SUPERSEDED |
| supersedes_decision_id | BINARY(16) | YES | Composite self-FK (project_id, supersedes_decision_id) → project_decisions(project_id, project_decision_id) |

Ограничения:
- UNIQUE(project_id, project_decision_id) — candidate key.
- Изменение решения оформляется новой строкой с supersedes_decision_id; исходный текст не обновляется.
- UNIQUE(supersedes_decision_id) исключает двух непосредственных преемников, если одна линейная цепочка подтверждена как правило.
- Новая и предыдущая запись принадлежат одному Project; composite self-FK обеспечивает принадлежность, CHECK/command запрещает самоссылку.
- Решение, изменяющее Agreement, не заменяет AgreementVersion.
- ProjectDecision не является GovernanceDecision и не использует голоса/кворум.

## 3. PROJECT_DECISION_PARTICIPANTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_decision_participant_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; не новый логический атрибут |
| project_decision_id | BINARY(16) | NO | Composite FK (project_id, project_decision_id) → project_decisions(project_id, project_decision_id) |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id) |
| participation_role | VARCHAR(32) ASCII | NO | AUTHOR, DISCUSSANT, APPROVER, INFORMED и расширяемый каталог |
| acknowledgement_status | VARCHAR(24) ASCII | NO | NOT_REQUIRED, PENDING, ACKNOWLEDGED, DISAGREED |
| acknowledged_at | DATETIME(6) | YES | UTC |
| comment | TEXT | YES | |

Ограничения:
- UNIQUE(project_decision_id, project_participant_id).
- UNIQUE(project_id, project_decision_participant_id) — candidate key для scoped references при необходимости. Два composite FK гарантируют общий Project; project_id копируется из ProjectDecision в команде создания и не изменяется отдельно.
- acknowledged_at обязателен при ACKNOWLEDGED/DISAGREED и NULL до ответа; точные переходы статуса проверяются командой.
- Acknowledgement фиксирует ознакомление/позицию, не является голосом или результатом Governance.

## 4. PROJECT_PROCESS_PROFILE_VERSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_process_profile_version_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| version_no | INT UNSIGNED | NO | > 0 |
| profile_code | VARCHAR(16) ASCII | NO | BASIC, EXTENDED, FULL |
| specification_revision | VARCHAR(32) ASCII | NO | Версия CLM_PROCESS_DEPTH_SPEC |
| valid_from | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |
| created_at | DATETIME(6) | NO | UTC |
| reason | TEXT | NO | Основание изменения/публикации |

Ограничения:
- UNIQUE(project_id, version_no) и UNIQUE(project_id, project_process_profile_version_id) для составных FK.
- Project может существовать без ProfileVersion, но до первого ContributionInput должна быть опубликована хотя бы одна.
- Опубликованная версия неизменяема; изменение создаёт новую версию.
- Периоды действия версий одного Project не должны быть неоднозначными. Если отдельный valid_to не предусмотрен логической моделью, окончание определяется valid_from следующей опубликованной версии; не добавлять valid_to без необходимости.
- Новая версия не переводит автоматически существующие ContributionInput на новый профиль.
- Правила профиля BASIC/EXTENDED/FULL проверяются при публикации AgreementContributionRule и создании downstream records.

## 5. CONTRIBUTION_INPUT_PROFILE_ASSIGNMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_input_profile_assignment_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; не новый логический атрибут |
| contribution_input_id | BINARY(16) | NO | Composite FK (project_id, contribution_input_id) → contribution_inputs(project_id, contribution_input_id) |
| project_process_profile_version_id | BINARY(16) | NO | Composite FK (project_id, project_process_profile_version_id) → project_process_profile_versions(project_id, project_process_profile_version_id) |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC; > valid_from |
| assigned_by_user_id | BINARY(16) | NO | FK → users |
| reason | TEXT | NO | Основание назначения/перевода |

Ограничения:
- UNIQUE(project_id, contribution_input_profile_assignment_id) — candidate key для scoped references. Два composite FK гарантируют один Project; project_id копируется из ContributionInput в транзакции создания/перевода и отдельно не редактируется.
- Для одного ContributionInput допускается не более одной текущей строки valid_to IS NULL.
- Интервалы одной привязки не пересекаются и образуют непрерывную последовательность при переводе.
- При создании ContributionInput начальная assignment создаётся атомарно с ним и фиксирует версию профиля, действовавшую в этот момент.
- Перевод процесса — явная аудируемая операция; предыдущая строка закрывается и новая создаётся с общей временной границей в одной транзакции.
- Изменение Project ProfileVersion не меняет уже начатые процессы автоматически.
- UNIQUE нельзя использовать для запрета произвольных интервалов; anchor ContributionInput блокируется перед проверкой и изменением истории.

## 6. EVIDENCE

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| evidence_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| owner_user_id | BINARY(16) | NO | FK → users |
| evidence_type | VARCHAR(64) ASCII | NO | Каталог типов уточнить |
| storage_provider | VARCHAR(64) ASCII | NO | Каталог провайдеров |
| uri_or_storage_key | TEXT | NO | Защищённый URI/key, не bearer permission |
| filename | VARCHAR(255) | YES | |
| mime_type | VARCHAR(127) ASCII | YES | |
| size_bytes | BIGINT UNSIGNED | YES | Неотрицательное |
| description | TEXT | YES | |
| created_at | DATETIME(6) | NO | UTC |
| checksum | BINARY(32) | YES | SHA-256 digest в бинарном виде (PT-07) |

Ограничения:
- Evidence относится к одному Project.
- Бинарный файл в MVP хранится во внешнем защищённом хранилище; в БД только метаданные и URI/key.
- URI/key не даёт права чтения. Авторизация отдельно проверяется при выдаче метаданных и содержимого.
- Проверить размер и MIME на уровне upload service; не считать клиентские значения доверенными.
- Если checksum задан, хранится 32-байтовый бинарный SHA-256 digest; hex-строка не хранится в этом поле.
- Evidence не удаляется, пока используется связями; удаление/отзыв доступа к содержимому — отдельная аудируемая операция.

Индексы: (project_id, created_at), (owner_user_id, created_at), (evidence_type, created_at). Candidate key UNIQUE(project_id, evidence_id) для project-scoped Evidence links.

## 7. CONTRIBUTION_INPUT_EVIDENCE

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_input_evidence_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; не новый логический атрибут |
| contribution_input_id | BINARY(16) | NO | Composite FK (project_id, contribution_input_id) → contribution_inputs(project_id, contribution_input_id) |
| evidence_id | BINARY(16) | NO | Composite FK (project_id, evidence_id) → evidence(project_id, evidence_id) |
| relation_description | TEXT | YES | |

Ограничения:
- UNIQUE(contribution_input_id, evidence_id).
- UNIQUE(project_id, contribution_input_evidence_id) — candidate key при необходимости scoped references. Два composite FK гарантируют общий Project; project_id копируется из ContributionInput в команде создания.
- M:N связь подтверждает исходный факт, не измерение.

## 8. MEASUREMENT_EVIDENCE

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| measurement_evidence_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; не новый логический атрибут |
| measurement_record_id | BINARY(16) | NO | Composite FK (project_id, measurement_record_id) → measurement_records(project_id, measurement_record_id) |
| evidence_id | BINARY(16) | NO | Composite FK (project_id, evidence_id) → evidence(project_id, evidence_id) |
| relation_description | TEXT | YES | |

Ограничения:
- UNIQUE(measurement_record_id, evidence_id).
- UNIQUE(project_id, measurement_evidence_id) — candidate key при необходимости scoped references. Два composite FK гарантируют общий Project; project_id копируется из MeasurementRecord в команде создания.
- M:N связь подтверждает именно результат измерения и не заменяет ContributionInputEvidence.

## 9. GOVERNANCE_POLICIES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_policy_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| version_no | INT UNSIGNED | NO | > 0; UNIQUE(project_id, version_no) |
| status | VARCHAR(24) ASCII | NO | CHECK IN (DRAFT, APPROVED, PUBLISHED, REJECTED, WITHDRAWN) |
| valid_from | DATETIME(6) | YES | UTC; NULL только для DRAFT; дата вступления в силу |
| valid_to | DATETIME(6) | YES | UTC; > valid_from |
| decision_rules | JSON | NO | Корень object; schema/version обязателен |
| created_at | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |
| approved_by_decision_id | BINARY(16) | YES | Composite FK (project_id, approved_by_decision_id) → governance_decisions(project_id, governance_decision_id); NULL до одобрения |

Ограничения:
- Статусы: DRAFT, APPROVED, PUBLISHED, REJECTED, WITHDRAWN. Переходы: DRAFT → APPROVED → PUBLISHED; DRAFT → REJECTED/WITHDRAWN. Статус PUBLISHED включает будущую публикацию по valid_from; отдельный статус SCHEDULED не вводится.
- valid_from может быть NULL только в DRAFT; при одобрении/публикации обязателен. Это дата начала действия, не timestamp операции.
- Время и автор одобрения/публикации фиксируются в AuditEvent; отдельные approved_at, published_at и published_by_user_id в GovernancePolicy не добавляются.
- После APPROVED содержание версии неизменяемо; разрешённый переход APPROVED → PUBLISHED меняет только status. Для PUBLISHED разрешено только однократное закрытие valid_to при публикации следующей версии. REJECTED/WITHDRAWN терминальны; удаление непустого жизненного цикла запрещено.
- Версия неизменяема после одобрения/публикации; изменение создаёт новую версию.
- approved_by_decision_id обязателен при публикации; ссылка указывает на закрытое GovernanceDecision с положительным результатом и того же Project. Решение должно быть принято по ранее действовавшей Policy, не по утверждаемой версии. До одобрения ссылка NULL.
- Проект новой версии требует permission governance.policy.manage.
- Пользователь согласовал планирование будущей версии: интервалы `[valid_from, valid_to)` не пересекаются в пределах Project; одновременно действует не более одной Policy. Новая версия одобряется по ранее действующей Policy, а её valid_from может быть будущим. При публикации предыдущая версия закрывается на новой valid_from. GovernanceDecision сохраняет ссылку на конкретную версию Policy.
- Policy и все связанные GovernanceDecision должны относиться к одному Project.
- Кворум не обязателен для каждой категории; категории, допуск, варианты, кворум и пороги задаются decision_rules.
- Победитель — вариант с наибольшей суммой базового веса среди вариантов (относительное большинство); требование >50% всего электората не вводится.
- При равенстве двух вариантов максимального веса применяется случайный выбор победителя; если более двух вариантов делят максимум, один снимается жеребьёвкой и проводится новый раунд.
- JSON не заменяет отдельные ссылки, version_no, даты и статус.
- Нужна версия JSON-схемы и серверный валидатор при публикации; изменение schema требует явной совместимости.

Индексы: UNIQUE(project_id, version_no), UNIQUE(project_id, governance_policy_id), UNIQUE(project_id, approved_by_decision_id), (project_id, status, valid_from).

## 10. VOTING_WEIGHT_ASSIGNMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| voting_weight_assignment_id | BINARY(16) | NO | PK |
| project_participant_id | BINARY(16) | NO | FK → project_participants |
| weight | DECIMAL(p,s) | NO | Положительное значение; p/s уточнить |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC; > valid_from |
| assigned_by_user_id | BINARY(16) | NO | FK → users |
| reason | TEXT | NO | Основание назначения/изменения |
| created_at | DATETIME(6) | NO | UTC |

Ограничения:
- Project контекст задаётся через ProjectParticipant; отдельный project_id не нужен, если это не требуется для составных FK.
- Для одного ProjectParticipant не должно быть неоднозначных одновременно действующих назначений веса.
- Изменение веса закрывает предыдущую запись и создаёт новую; исторические назначения сохраняются.
- Вес не выводится автоматически из Contribution, Valuation, Ledger, долей или роли.
- Назначение/отзыв требует permission и AuditEvent.
- Пересечение интервалов блокируется транзакционно через ProjectParticipant anchor.

## 11. GOVERNANCE_DECISIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_decision_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| governance_policy_id | BINARY(16) | NO | Composite FK (project_id, governance_policy_id) → governance_policies(project_id, governance_policy_id) |
| decision_type | VARCHAR(64) ASCII | NO | Код категории |
| subject | VARCHAR(200) | NO | |
| description | LONGTEXT | YES | |
| options | JSON | NO | Object: `schema_version=1`, непустой `options` array; каждый элемент `{key,label}`, key уникален и стабилен, label непустой |
| current_round_no | TINYINT UNSIGNED | NO | 1–10; default 1 |
| status | VARCHAR(32) ASCII | NO | `DRAFT` / `OPEN` / `CLOSED`; переходы DRAFT→OPEN→CLOSED, без CANCELLED в MVP |
| opened_at | DATETIME(6) | YES | UTC; обязателен при открытии |
| voting_deadline | DATETIME(6) | YES | UTC; срок текущего раунда, обязателен при OPEN |
| overall_voting_deadline | DATETIME(6) | YES | UTC; общий жёсткий предел процедуры, фиксируется при открытии |
| closed_at | DATETIME(6) | YES | UTC |
| result | JSON | YES | NULL до CLOSED; при CLOSED обязателен object `schema_version=1`, outcome WINNER + option_key либо NO_WINNER без option_key |
| close_reason | TEXT | YES | |
| created_by_user_id | BINARY(16) | NO | FK → users |
| closed_by_user_id | BINARY(16) | YES | FK → users; NULL для автоматического закрытия системой |

Ограничения:
- GovernancePolicy принадлежит тому же Project; составной FK по (project_id, governance_policy_id) обеспечивает это на уровне БД.
- Открытое решение фиксирует конкретную версию Policy; более поздняя Policy не меняет расчёт.
- DRAFT: opened_at/voting_deadline/overall_voting_deadline/closed_at/result NULL. OPEN: opened_at, текущий voting_deadline и overall_voting_deadline обязательны; deadline > opened_at, voting_deadline <= overall_voting_deadline; closed_at/result NULL. CLOSED: closed_at и структурированный result обязательны; outcome — WINNER или NO_WINNER. Отмена отдельным статусом в MVP не предусмотрена. CLOSED терминален.
- options — исходный набор, не переписывается при переголосовании. Доступные варианты раунда вычисляются вычитанием снятых вариантов из журнала жеребьёвок.
- current_round_no увеличивается только атомарно при переходе к новому раунду.
- Закрытие автоматически выполняется системной командой; closed_by_user_id остаётся NULL. Досрочное закрытие/продление требует отдельного permission, причины и AuditEvent.
- JSON options/result должны иметь версионированную схему и каноническое представление для аудита.

Индексы: (project_id, status, voting_deadline), UNIQUE(project_id, governance_decision_id), (governance_policy_id), (created_by_user_id, opened_at).

## 11.1. GOVERNANCE_DECISION_ROUNDS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_decision_id | BINARY(16) | NO | PK часть; FK → governance_decisions |
| round_no | TINYINT UNSIGNED | NO | PK часть; диапазон 1–10 |
| opened_at | DATETIME(6) | NO | UTC; неизменяемое начало раунда |
| voting_deadline | DATETIME(6) | NO | UTC; > opened_at, неизменяемый срок раунда |
| closed_at | DATETIME(6) | YES | UTC; при закрытии >= opened_at; досрочное закрытие возможно по permission |
| round_status | VARCHAR(16) ASCII | NO | OPEN / CLOSED |

PK(governance_decision_id, round_no); FK → governance_decisions. Даты не обновляются и строки не удаляются. Разрешён только переход OPEN → CLOSED с однократным заполнением closed_at; closed_at >= opened_at. UNIQUE(governance_decision_id) WHERE round_status='OPEN' гарантирует не более одного открытого раунда. Для OPEN Decision существует ровно один OPEN round, и его round_no = current_round_no; у CLOSED Decision все созданные rounds закрыты. Эти межстрочные условия проверяются транзакционной командой под блокировкой Decision anchor.

## 12. GOVERNANCE_ELECTORATE_ENTRIES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_electorate_entry_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | Supporting scope column; не новый логический атрибут |
| governance_decision_id | BINARY(16) | NO | Composite FK (project_id, governance_decision_id) → governance_decisions(project_id, governance_decision_id) |
| project_participant_id | BINARY(16) | NO | Composite FK (project_id, project_participant_id) → project_participants(project_id, project_participant_id) |
| applied_weight | DECIMAL(p,s) | NO | Снимок веса |
| eligibility_status | VARCHAR(24) ASCII | NO | Закрытый код: `ELIGIBLE` / `NOT_ELIGIBLE` |
| eligibility_reason | TEXT | NO | Основание включения/исключения |
| captured_at | DATETIME(6) | NO | UTC |

Ограничения:
- UNIQUE(governance_decision_id, project_participant_id).
- UNIQUE(project_id, governance_electorate_entry_id) — candidate key при необходимости scoped references. Два composite FK гарантируют общий Project; project_id копируется из GovernanceDecision при открытии snapshot и далее неизменяем.
- Snapshot создаётся при открытии и после открытия неизменяем.
- applied_weight фиксирует вес на момент открытия. Для NOT_ELIGIBLE без действующего VotingWeightAssignment сохраняется `0`; запись остаётся в snapshot, но не входит ни в числитель, ни в знаменатель.
- Кворум: denominator — сумма applied_weight ELIGIBLE; numerator — вес участников, чья последняя действующая версия текущего раунда перед закрытием имеет vote_status ACTIVE и vote_value равен option key либо ABSTAIN. ABSTAIN учитывается в участии, но не в вариантах. Это согласованная семантика PD-10/P-12.
- Отсутствие голоса не добавляет вес в numerator. NOT_ELIGIBLE не входит в numerator/denominator.
- Снимок общий для всех раундов одного решения.

Индексы: (governance_decision_id, eligibility_status), (project_participant_id).

## 13. GOVERNANCE_VOTES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_vote_id | BINARY(16) | NO | PK версии голоса |
| governance_decision_id | BINARY(16) | NO | FK → governance_decisions |
| round_no | INT UNSIGNED | NO | >= 1 |
| project_participant_id | BINARY(16) | NO | FK → project_participants |
| version_no | INT UNSIGNED | NO | > 0 |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC; > valid_from |
| vote_status | VARCHAR(16) ASCII | NO | ACTIVE или WITHDRAWN |
| vote_value | VARCHAR(128) ASCII | YES | Для ACTIVE обязателен стабильный option_id/key из сохранённого GovernanceDecision.options либо ABSTAIN; для WITHDRAWN — NULL |
| applied_weight | DECIMAL(p,s) | NO | Снимок веса из ElectorateEntry |
| comment | TEXT | YES | |
| created_by_user_id | BINARY(16) | NO | FK → users |
| created_at | DATETIME(6) | NO | UTC |

Ограничения:
- UNIQUE(governance_decision_id, round_no, project_participant_id, version_no).
- Для одной логической записи (decision, round, participant) не более одной текущей версии valid_to IS NULL. Реализовать generated active key либо аналогичный механизм.
- Интервалы полуоткрытые [valid_from, valid_to), не пересекаются и образуют непрерывную последовательность. Новая версия закрывает предыдущую на том же timestamp в одной транзакции.
- ACTIVE требует vote_value, содержащий option_id/key из сохранённого options либо ABSTAIN; WITHDRAWN требует NULL. Значение ACTIVE не кодируется в vote_value. Option key проверяется по неизменяемому snapshot options с учётом завершённых Draw.
- Composite FK (governance_decision_id, project_participant_id) → governance_electorate_entries(governance_decision_id, project_participant_id) гарантирует наличие участника в snapshot. Дополнительно голосующий должен иметь eligibility_status=ELIGIBLE; этот статус и совпадение applied_weight проверяются транзакционной командой/триггером.
- applied_weight должен совпадать с snapshot; повторно текущее назначение веса не читается.
- Голосование/изменение/отзыв разрешены только до voting_deadline и закрытия Decision.
- Новые раунды используют тот же electorate snapshot, но имеют собственные deadline в GovernanceDecisionRound; голоса предыдущих раундов не переносятся и не участвуют в новом подсчёте.
- Отсутствие пересечения/непрерывность проверяются транзакционно под блокировкой Decision anchor.
- vote_value допустимые варианты проверяются по исходному options минус снятые в предыдущих Draw.

Индексы: UNIQUE(decision, round, participant, version_no), (decision, round, valid_to), (participant, decision, round), generated unique active key.

## 14. GOVERNANCE_RANDOM_DRAWS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_random_draw_id | BINARY(16) | NO | PK |
| governance_decision_id | BINARY(16) | NO | FK → governance_decisions |
| round_no | INT UNSIGNED | NO | Завершённый раунд |
| draw_purpose | VARCHAR(32) ASCII | NO | TIE_WINNER или ELIMINATE_OPTION |
| candidates | JSON | NO | Канонический упорядоченный список |
| algorithm_id | VARCHAR(64) ASCII | NO | |
| algorithm_version | VARCHAR(32) ASCII | NO | |
| seed_commitment | BINARY(32) | NO | SHA-256 commitment с domain separation и Project/Decision/round context |
| revealed_seed | VARBINARY(128) | YES | Заполняется после завершения Draw, когда раскрытие безопасно |
| selected_candidate | VARCHAR(128) ASCII | NO | Выбранный вариант |
| drawn_at | DATETIME(6) | NO | UTC |

Ограничения:
- Каждая жеребьёвка — отдельная неизменяемая запись.
- UNIQUE(governance_decision_id, round_no): логика допускает не более одной жеребьёвки на завершённый раунд. Раунд либо снимает один вариант (ELIMINATE_OPTION), либо выбирает победителя (TIE_WINNER); после снятия начинается следующий round_no.
- candidates хранится в каноническом порядке; selected_candidate входит в candidates.
- До раскрытия проверяется seed_commitment; после безопасного раскрытия независимый пересчёт по algorithm_id/version + revealed_seed + canonical candidates должен дать тот же результат. Seed не хранится открытым до завершения.
- При >2 вариантах, делящих максимум, draw снимает один вариант, Decision переходит к следующему round_no; при равенстве двух вариантов draw выбирает победителя.
- Все раунды используют общий неизменяемый electorate snapshot, но каждый имеет собственный voting_deadline; общий предел хранится в GovernanceDecision.overall_voting_deadline.
- MVP ограничивает число раундов десятью. Overall deadline = opened_at первого раунда + 10 × длительность первого раунда. Каждый следующий раунд получает длительность первого раунда, но не выходит за общий предел. На десятом раунде многовариантная ничья разрешается TIE_WINNER draw.

## 15. Транзакционные команды Governance

### 15.1. Публикация Policy
1. Проверить permission governance.policy.manage.
2. Проверить JSON schema/version и категории decision_rules.
3. Создать новую версию Policy.
4. Получить одобрение по действующей Policy; не разрешать самоодобрение, если оно исключено соответствующей policy.
5. При публикации назначить valid_from; предыдущую версию закрыть.
6. AuditEvent и смена статусов — в согласованной транзакции.

### 15.2. Открытие Decision
1. Проверить Project, Policy, decision_type и permission.
2. Заблокировать Project/Policy anchor.
3. Зафиксировать актуальные VotingWeightAssignment и eligibility по конкретному decision_type.
4. Создать GovernanceDecision и полный GovernanceElectorateEntry snapshot.
5. Установить opened_at, deadline первого раунда, overall_voting_deadline = opened_at + 10 × длительность первого раунда, current_round_no=1; создать GovernanceDecisionRound(1).
6. Commit; snapshot далее неизменяем.

### 15.3. Голос / изменение / отзыв
1. Заблокировать GovernanceDecision.
2. Проверить status OPEN и now < voting_deadline.
3. Проверить ELIGIBLE snapshot.
4. Проверить vote_value по активным вариантам текущего раунда.
5. Закрыть предыдущую vote version и создать новую с тем же applied_weight.
6. Commit атомарно.

### 15.4. Подсчёт / жеребьёвка / следующий раунд
1. Заблокировать GovernanceDecision.
2. Использовать только последнюю действующую версию каждого участника в current_round_no.
3. Рассчитать кворум и веса вариантов по snapshot.
4. При двух вариантах с равным максимумом — протоколируемый draw победителя.
5. При более двух вариантах с равным максимумом до раунда 10 — draw снимает один вариант; закрыть текущий round и атомарно создать следующий с отдельным deadline, сохранив исходный options и electorate. В раунде 10 использовать TIE_WINNER draw.
6. Если к deadline текущего раунда кворум не достигнут — закрыть без победителя.
7. Сохранить result и все draw records; закрыть Decision атомарно.

## 16. Открытые решения до DDL

1. Полные каталоги status/decision_type/participation_role/acknowledgement_status/eligibility_status/vote_value.
2. DECIMAL(p,s) для voting weight и политика округления/минимального шага.
3. JSON schema и канонический формат decision_rules/options/result.
4. Алгоритм жеребьёвки, генератор seed, источник энтропии и требования к независимому повторному вычислению.
5. Формат хранения и валидации снятых вариантов.
6. Точная семантика статусов GovernancePolicy и публикации после одобрения.
7. Допускаются ли пересекающиеся периоды Policy при scheduled future publication.
8. Условия уникальности и хранения versioned votes с generated active key.
9. Сроки хранения AuditEvent и протоколов жеребьёвки.
10. Межпроектная целостность для ProjectDecisionParticipant, ContributionInputProfileAssignment, ContributionInputEvidence, MeasurementEvidence и GovernanceElectorateEntry: определить supporting project_id + composite FK либо обязательную транзакционную проверку/trigger.

## 17. Проверка логических инвариантов

- ProjectDecision — обычное решение, не Governance voting.
- Acknowledgement не является голосом или приёмкой.
- ProfileVersion назначается ContributionInput при создании; перевод явный и исторический.
- Evidence и оба M:N relationship сохраняют Project consistency и раздельную авторизацию метаданных/содержимого.
- GovernanceDecision фиксирует конкретную версию Policy.
- Electorate snapshot и вес не меняются после открытия.
- Голос версии хранится исторически, интервалы непрерывны и не пересекаются.
- Голоса прошлых раундов не учитываются в новых; deadline отдельный для каждого раунда, electorate snapshot общий.
- Случайный выбор воспроизводим и аудируем.
- GovernanceVote не заменяет Acceptance.


## 15.1. Согласованные правила Policy, JSON и random draw

**GovernancePolicy scheduling (PD-08):** интервалы полуоткрытые `[valid_from, valid_to)`; допускается будущая публикация; пересечение интервалов одного Project запрещено; одновременно действует не более одной Policy. Новая версия одобряется по ранее действующей Policy. Существующие GovernanceDecision сохраняют ссылку на конкретную версию Policy.

**JSON (PT-04):** каждый JSON root — object с обязательным `schema_version`; схемы определяют required keys, types, enums и backward compatibility. Читатели поддерживают предыдущие версии; новые записи используют текущую. Исторические JSON автоматически не переписываются.

**Random draw (PT-08):** сохраняются algorithm_id/version, canonical candidate order, seed commitment и результат. Commitment — SHA-256 с domain separation и контекстом Project/Decision/round. Seed раскрывается после завершения, если это безопасно; после раскрытия результат независимо воспроизводится. Seed не хранится открытым до завершения.


## 18. GD-05 MySQL 8.4 DDL candidate status

The GD-05 patch candidate is located at `db/mysql84/patches/0005_governance_decision_gd05.sql`. It adds `overall_voting_deadline`, constrains `current_round_no` to 1–10, creates `governance_decision_rounds`, uses a generated nullable `open_decision_id` plus UNIQUE index to enforce at most one OPEN round, and adds triggers preventing round date mutation/deletion and allowing only OPEN → CLOSED.

The patch assumes the canonical `governance_decisions` table already exists. The repository's current numbered migrations 0001–0004 are SQLite and do not yet provide the canonical MySQL GovernanceDecision table or its full parent dependency graph. Consequently this file is a MySQL 8.4 patch candidate, not an executable production migration sequence. The isolated MySQL fixture and CI test validate the patch mechanics; final integration must reconcile exact parent table names, keys, constraints and current GovernanceDecision DDL.


### GD-05 MySQL 8.4.13 probe evidence

The patch candidate passed GitHub Actions workflow #2 (run ID 50000806075) on MySQL Server 8.4.13, code commit b70ca97b64fd537fa99da9b30cf83247ad392e20. InnoDB concurrency probes passed for duplicate round advancement, same-participant vote versioning, and close-vs-post-deadline vote. The generated unique OPEN-round key and immutable round history guards also passed. This validates the isolated patch contract only; integration with the canonical full GovernanceDecision base DDL remains pending.


Final trigger guard: every new GovernanceDecisionRound row must be inserted in OPEN state with NULL closed_at. GitHub Actions MySQL 8.4.13 run #6 (50001368697), commit c04f1818111e5588ffab96c2bee446258b2fa8da, passed the updated DDL and InnoDB concurrency probes, including rejection of direct CLOSED insertion, second OPEN round, historical date mutation and deletion. The candidate still awaits reconciliation with the canonical full MySQL base schema.
