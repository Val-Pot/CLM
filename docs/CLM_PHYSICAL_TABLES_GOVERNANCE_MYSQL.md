# CLM — Поколоночная физическая спецификация: Project Decisions, Process Profiles и Governance

**Статус:** рабочая редакция 0.1  
**СУБД:** MySQL 8.4 LTS / InnoDB  
**Основание:** CLM_ER_MODEL.md §§3.1.1–3.1.3, 6.3.2, 10; CLM_PROCESS_DEPTH_SPEC.md; CLM_SCENARIO_VALIDATION.md §14.  
**Граница:** обычные решения, версии профиля, GovernancePolicy, electorate snapshot, голосование и random draw. DDL не создаётся.

## 1. Общие соглашения

- UUID PK/FK — BINARY(16), единый byte order после отдельного решения.
- Моменты времени — DATETIME(6) UTC.
- Календарные даты — DATE только там, где семантика именно календарная дата.
- Веса и доли — DECIMAL(p,s), не FLOAT/DOUBLE; точность не выбрана.
- Кодовые значения — VARCHAR с ASCII/binary collation и явными каталогами.
- JSON используется для versioned decision rules/options/candidates, но не заменяет FK, голосовые версии и снимки электората.
- Версии policy/profile/vote и результаты жеребьёвок исторические; опубликованное содержимое не переписывается.

## 2. PROJECT_DECISIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_decision_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| title | VARCHAR(200) | NO | |
| decision_text | LONGTEXT | NO | Зафиксированное содержание |
| rationale | LONGTEXT | YES | Обоснование |
| recorded_by_user_id | BINARY(16) | NO | FK → users |
| recorded_at | DATETIME(6) | NO | UTC |
| status | VARCHAR(16) ASCII | NO | RECORDED или SUPERSEDED |
| supersedes_decision_id | BINARY(16) | YES | Self-FK |

Ограничения:
- Обычное решение не является GovernanceDecision и не использует голосование/кворум.
- После фиксации содержимое неизменяемо; изменение/отмена — новая связанная запись.
- UNIQUE(supersedes_decision_id) исключает разветвление, если цепочка линейна.
- Самоссылка запрещена CHECK.
- Проектный контекст предыдущего решения проверяется составным FK или транзакционной командой.
- Если решение меняет Agreement, отдельно создаётся AgreementVersion.

## 3. PROJECT_DECISION_PARTICIPANTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_decision_participant_id | BINARY(16) | NO | PK |
| project_decision_id | BINARY(16) | NO | FK → project_decisions |
| project_participant_id | BINARY(16) | NO | FK → project_participants |
| participation_role | VARCHAR(32) ASCII | NO | AUTHOR, DISCUSSANT, APPROVER, INFORMED — подтвердить каталог |
| acknowledgement_status | VARCHAR(24) ASCII | NO | NOT_REQUIRED, PENDING, ACKNOWLEDGED, DISAGREED |
| acknowledged_at | DATETIME(6) | YES | UTC |
| comment | TEXT | YES | |

Ограничения:
- UNIQUE(project_decision_id, project_participant_id).
- ProjectDecision и ProjectParticipant принадлежат одному Project.
- Acknowledgement фиксирует ознакомление/позицию, не голос.
- acknowledged_at должен быть согласован с acknowledgement_status; конкретные CHECK определить после фиксации правил переходов.

## 4. PROJECT_PROCESS_PROFILE_VERSIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| project_process_profile_version_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| version_no | INT UNSIGNED | NO | UNIQUE(project_id, version_no), > 0 |
| profile_code | VARCHAR(16) ASCII | NO | BASIC, EXTENDED, FULL |
| specification_revision | VARCHAR(32) ASCII | NO | Редакция CLM_PROCESS_DEPTH_SPEC |
| valid_from | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |
| created_at | DATETIME(6) | NO | UTC |
| reason | TEXT | NO | Причина версии |

Ограничения:
- Project может быть создан без версии профиля.
- До первого ContributionInput должна быть опубликована применимая версия.
- UNIQUE(project_id, version_no).
- profile_code CHECK: BASIC, EXTENDED, FULL.
- Опубликованная версия неизменяема.
- Периоды действия версий одного Project не должны быть неоднозначными; изменение версии не меняет уже начатые процессы.
- Для выбора действующей версии по valid_from нужна транзакционная команда, блокирующая Project anchor и гарантирующая единственную применимую версию на момент регистрации ContributionInput.

## 5. CONTRIBUTION_INPUT_PROFILE_ASSIGNMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| contribution_input_profile_assignment_id | BINARY(16) | NO | PK |
| contribution_input_id | BINARY(16) | NO | FK → contribution_inputs |
| project_process_profile_version_id | BINARY(16) | NO | FK → project_process_profile_versions |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC |
| assigned_by_user_id | BINARY(16) | NO | FK → users |
| reason | TEXT | NO | Обязательное основание |

Ограничения:
- ContributionInput и ProfileVersion принадлежат одному Project.
- Для одного ContributionInput одновременно действует не более одной assignment.
- Интервалы не пересекаются; valid_to > valid_from, если задано.
- Начальное назначение создаётся атомарно с ContributionInput.
- Перевод процесса на другую версию — отдельная явная операция с автором, временем и причиной; предыдущая строка закрывается, новая создаётся с той же временной границей.
- Уже совершённые операции не удаляются и не переписываются.
- Для смены назначения блокируется ContributionInput anchor, проверяются downstream-результаты и совместимость уже выполненных стадий.

## 6. GOVERNANCE_POLICIES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_policy_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| version_no | INT UNSIGNED | NO | UNIQUE(project_id, version_no), > 0 |
| status | VARCHAR(24) ASCII | NO | Каталог статусов уточнить |
| valid_from | DATETIME(6) | NO | UTC; публикация после одобрения |
| valid_to | DATETIME(6) | YES | UTC |
| decision_rules | JSON | NO | Корневой объект; версия правил |
| created_at | DATETIME(6) | NO | UTC |
| created_by_user_id | BINARY(16) | NO | FK → users |

Ограничения:
- Одна policy принадлежит одному Project.
- GovernanceDecision фиксирует конкретную версию.
- Использованная версия policy не переписывается.
- Новая версия подготавливается уполномоченным участником и одобряется коллективно по действующей policy; после одобрения публикуется с отдельным valid_from.
- decision_rules содержит категории, допуск, варианты голосования, кворум/порог и правила определения результата.
- Универсального автоматического конфликта интересов в ядре нет; специальные ограничения задаются policy.
- JSON Schema/валидатор должен проверять структуру decision_rules по версионированной схеме приложения; MySQL JSON_VALID недостаточен для семантической проверки.

## 7. VOTING_WEIGHT_ASSIGNMENTS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| voting_weight_assignment_id | BINARY(16) | NO | PK |
| project_participant_id | BINARY(16) | NO | FK → project_participants |
| weight | DECIMAL(p,s) | NO | Положительный вес; точность уточнить |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC |
| assigned_by_user_id | BINARY(16) | NO | FK → users |
| reason | TEXT | NO | Основание |
| created_at | DATETIME(6) | NO | UTC |

Ограничения:
- Назначение наследует Project от ProjectParticipant.
- Одновременно не должно быть неоднозначных действующих назначений веса для одного участника.
- Пересекающиеся интервалы блокируются транзакционно через ProjectParticipant anchor.
- Изменение веса создаёт новую assignment; прошлое назначение закрывается.
- Вес не выводится автоматически из Contribution, Valuation, Ledger или Founder role.

## 8. GOVERNANCE_DECISIONS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_decision_id | BINARY(16) | NO | PK |
| project_id | BINARY(16) | NO | FK → projects |
| governance_policy_id | BINARY(16) | NO | FK → governance_policies |
| decision_type | VARCHAR(64) ASCII | NO | Код категории |
| subject | VARCHAR(200) | NO | |
| description | LONGTEXT | YES | |
| options | JSON | NO | Канонический полный набор вариантов |
| current_round_no | INT UNSIGNED | NO | Начинается с 1 |
| status | VARCHAR(24) ASCII | NO | Каталог статусов уточнить |
| opened_at | DATETIME(6) | NO | UTC |
| voting_deadline | DATETIME(6) | NO | UTC; позже opened_at |
| closed_at | DATETIME(6) | YES | UTC |
| result | JSON или VARCHAR | YES | Структура результата уточнить |
| close_reason | TEXT | YES | |
| created_by_user_id | BINARY(16) | NO | FK → users |
| closed_by_user_id | BINARY(16) | YES | FK → users; NULL для автоматического закрытия |

Ограничения:
- GovernancePolicy и GovernanceDecision относятся к одному Project.
- GovernanceDecision фиксирует конкретную policy version; результат не пересчитывается по новой policy.
- opened_at и voting_deadline обязательны; deadline > opened_at.
- Голосование запрещено при now >= voting_deadline и после закрытия.
- Продление возможно только до истечения и закрытия, с отдельным permission и причиной.
- Раунды используют один снимок электората и один общий voting_deadline.
- options хранит исходный полный набор; снятые жеребьёвкой варианты не удаляются и не переписываются.
- Доступные варианты следующего раунда вычисляются как исходный набор минус варианты, снятые предыдущими GovernanceRandomDraw.
- Если к общему deadline кворум текущего раунда не достигнут, решение закрывается без победителя.
- Формат result требует отдельного определения: победивший вариант, итоговые веса, кворум, раунд, причины закрытия.

## 9. GOVERNANCE_ELECTORATE_ENTRIES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_electorate_entry_id | BINARY(16) | NO | PK |
| governance_decision_id | BINARY(16) | NO | FK → governance_decisions |
| project_participant_id | BINARY(16) | NO | FK → project_participants |
| applied_weight | DECIMAL(p,s) | NO | Снимок веса |
| eligibility_status | VARCHAR(24) ASCII | NO | ELIGIBLE / не допущен; каталог уточнить |
| eligibility_reason | TEXT | YES | Причина включения/исключения |
| captured_at | DATETIME(6) | NO | UTC |

Ограничения:
- UNIQUE(governance_decision_id, project_participant_id).
- Один участник на одно решение.
- Снимок создаётся при открытии решения и после открытия неизменяем.
- Все раунды используют один и тот же snapshot.
- applied_weight берётся из действующего VotingWeightAssignment на момент открытия и не перечитывается при подаче голоса.
- Для кворума знаменатель — сумма applied_weight всех ELIGIBLE. Числитель — вес ELIGIBLE участников, последняя версия голоса которых в текущем раунде непосредственно перед закрытием имеет ACTIVE и vote_value ACTIVE или ABSTAIN. Отсутствие голоса не входит в числитель; ABSTAIN входит в участие, но не в сумму вариантов.
- GovernanceDecision и ProjectParticipant должны относиться к одному Project.
- Snapshot append-only.

## 10. GOVERNANCE_VOTES

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_vote_id | BINARY(16) | NO | PK версии голоса |
| governance_decision_id | BINARY(16) | NO | FK → governance_decisions |
| round_no | INT UNSIGNED | NO | Номер раунда |
| project_participant_id | BINARY(16) | NO | FK → project_participants |
| version_no | INT UNSIGNED | NO | Номер версии внутри логического голоса |
| valid_from | DATETIME(6) | NO | UTC |
| valid_to | DATETIME(6) | YES | UTC; NULL у текущей версии |
| vote_status | VARCHAR(16) ASCII | NO | ACTIVE или WITHDRAWN |
| vote_value | VARCHAR(64) ASCII | YES | NULL для WITHDRAWN |
| applied_weight | DECIMAL(p,s) | NO | Снимок веса electorate |
| comment | TEXT | YES | |
| created_by_user_id | BINARY(16) | NO | FK → users |
| created_at | DATETIME(6) | NO | UTC |

Ограничения:
- UNIQUE(governance_decision_id, round_no, project_participant_id, version_no).
- Не более одной версии с valid_to IS NULL для логического голоса (decision, round_no, participant).
- Интервалы полуоткрытые [valid_from, valid_to), не пересекаются и образуют непрерывную последовательность.
- valid_to > valid_from; valid_from новой версии равен valid_to предыдущей.
- ACTIVE требует vote_value; WITHDRAWN требует vote_value IS NULL.
- applied_weight совпадает с GovernanceElectorateEntry.applied_weight.
- Голосующий должен быть ELIGIBLE в snapshot.
- Создание/изменение/отзыв голоса разрешены только до voting_deadline и закрытия решения.
- Новая версия закрывает предыдущую в одной транзакции; время задаёт сервер.
- Голоса прошлых раундов остаются историей, но не учитываются в текущем.
- UNIQUE с generated active key может обеспечивать одну текущую версию; отсутствие пересечений/непрерывность интервалов требует блокировки anchor логического голоса и транзакционной проверки.
- Голосование не заменяет Acceptance и не даёт полномочий Reviewer.

## 11. GOVERNANCE_RANDOM_DRAWS

| Колонка | Тип-кандидат | NULL | Ключ / правило |
|---|---|---:|---|
| governance_random_draw_id | BINARY(16) | NO | PK |
| governance_decision_id | BINARY(16) | NO | FK → governance_decisions |
| round_no | INT UNSIGNED | NO | Завершённый раунд |
| draw_purpose | VARCHAR(64) ASCII | NO | Выбор победителя или снятие одного из связанных вариантов |
| candidates | JSON | NO | Канонически упорядоченный список кандидатов |
| algorithm_id | VARCHAR(64) ASCII | NO | Идентификатор алгоритма |
| algorithm_version | VARCHAR(32) ASCII | NO | Версия алгоритма |
| seed | VARBINARY(128) | NO | Исходное значение генератора; формат уточнить |
| selected_candidate | VARCHAR(128) ASCII или JSON | NO | Выбранный/снятый вариант |
| drawn_at | DATETIME(6) | NO | UTC |

Ограничения:
- Каждая жеребьёвка — отдельная неизменяемая запись.
- Повторное вычисление с тем же seed, algorithm_id/version и canonical candidates должно дать тот же результат.
- Более двух вариантов делят максимальный вес: жеребьёвка снимает один вариант; следующий round_no увеличивается, участники голосуют заново.
- Ровно два варианта делят максимальный вес: жеребьёвка определяет победителя.
- Исходный options не меняется; снятые варианты выводятся из последующих раундов по истории draw.
- GovernanceRandomDraw относится к тому же Project и GovernanceDecision.
- Порядок candidates должен быть каноническим и сохраняться без потери точности/регистра.

## 12. Транзакционные операции

### 12.1. Открытие GovernanceDecision

В одной транзакции:
1. Заблокировать Project и выбранную GovernancePolicy version.
2. Проверить permission, опубликованный статус policy и применимость decision_type.
3. Определить участников и допуск по policy.
4. Получить действующие VotingWeightAssignment.
5. Создать GovernanceDecision и полный GovernanceElectorateEntry snapshot.
6. Проверить уникальность участников snapshot и зафиксировать единый voting_deadline.
7. COMMIT.

Изменение policy/weights после открытия не меняет snapshot.

### 12.2. Подача/изменение голоса

1. Заблокировать GovernanceDecision и логический голос участника.
2. Проверить status, deadline и текущий round_no.
3. Проверить ELIGIBLE в GovernanceElectorateEntry.
4. Взять applied_weight из snapshot.
5. Закрыть текущую vote version и создать новую с общей временной границей.
6. COMMIT.

### 12.3. Закрытие решения и жеребьёвка

- Закрытие блокирует GovernanceDecision и финальный набор голосов текущего раунда.
- Подсчёт производится по последней действующей версии голоса каждого ELIGIBLE участника в текущем раунде.
- Кворум, относительное большинство, ABSTAIN и отсутствие голоса рассчитываются строго по утверждённой логике.
- Random draw выполняется только после фиксации канонического списка кандидатов и алгоритма/версии.
- Draw, увеличение current_round_no или закрытие решения выполняются атомарно.
- При автоматическом закрытии closed_by_user_id = NULL, actor и причина фиксируются в AuditEvent.

## 13. Индексы-кандидаты

- project_decisions: (project_id, recorded_at), UNIQUE(supersedes_decision_id).
- project_decision_participants: UNIQUE(project_decision_id, project_participant_id), (project_participant_id).
- project_process_profile_versions: UNIQUE(project_id, version_no), (project_id, valid_from).
- contribution_input_profile_assignments: (contribution_input_id, valid_from), (project_process_profile_version_id).
- governance_policies: UNIQUE(project_id, version_no), (project_id, status, valid_from).
- voting_weight_assignments: (project_participant_id, valid_from).
- governance_decisions: (project_id, status, voting_deadline), (governance_policy_id).
- governance_electorate_entries: UNIQUE(governance_decision_id, project_participant_id), (project_participant_id).
- governance_votes: UNIQUE(decision_id, round_no, participant_id, version_no), active logical vote key, (decision_id, round_no, participant_id, valid_from).
- governance_random_draws: UNIQUE(decision_id, round_no, draw_purpose) если логика допускает только один draw каждого назначения за раунд; иначе отдельный draw_no.

## 14. Открытые решения до DDL

1. Полные каталоги decision_type, policy status, decision status, vote_value, eligibility_status, participation_role и acknowledgement_status.
2. Схема JSON decision_rules, options, result, candidates и её версионирование.
3. Точность DECIMAL для voting weight и правила округления/сравнения равных сумм.
4. Разрешены ли несколько random draws одного draw_purpose в одном раунде; нужен ли draw_no.
5. Физический тип selected_candidate и канонический формат идентификаторов вариантов.
6. Алгоритм жеребьёвки, криптографические требования к seed и политика доступа к seed.
7. Разрешённые изменения GovernancePolicy после одобрения, но до valid_from.
8. Смысл valid_to policy/profile и правила непересечения периодов.
9. Требуется ли хранить агрегированный итог голосования в result JSON или пересчитывать из snapshot/votes/draws.
10. Как обеспечить согласованную блокировку при одновременной подаче голоса и автоматическом закрытии по deadline.

## 15. Проверка логических инвариантов

- Обычное ProjectDecision не является голосованием.
- Профиль проекта версионируется; каждый ContributionInput получает snapshot assignment.
- GovernanceDecision фиксирует одну версию GovernancePolicy.
- Electorate snapshot и базовые веса неизменяемы на все раунды.
- Голоса версионируются и не переносятся между раундами.
- ABSTAIN и отсутствие голоса различаются при расчёте кворума.
- Жеребьёвка воспроизводима по сохранённым кандидатам, алгоритму и seed.
- Founder не может единолично назначить или снять другого Founder; применяется коллективная процедура.
- GovernanceVote не заменяет Acceptance.
