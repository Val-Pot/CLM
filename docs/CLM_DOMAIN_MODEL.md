# CLM — Концептуальная модель предметной области

**Статус:** проектная редакция  
**Связанный документ:** [CLM_PLATFORM_TZ.md](CLM_PLATFORM_TZ.md)  
**Назначение:** определить основные сущности, их ответственность, связи и кардинальности до проектирования физической БД.

---

## 1. Основные принципы модели

1. Пользователь платформы, член Workspace, участник Project и сторона Agreement — разные роли одного или нескольких предметных отношений. Их нельзя сводить к одной записи.
2. Project принадлежит одному Workspace. В Project может участвовать несколько фаундеров и других участников.
3. Условия участия фиксируются не непосредственно в ProjectParticipant, а в Agreement и его версиях.
4. Измерение вклада, проверка, приёмка, оценка и отражение в учёте — отдельные операции.
5. Contribution представляет признанный платформой вклад. Само по себе наличие MeasurementRecord ещё не означает, что вклад принят.
6. Ledger хранит историю учётных изменений. Текущий баланс является производным представлением, а не первичным источником истории.
7. Методика и условия должны быть воспроизводимы на дату регистрации результата.
8. В модели не задаются универсальные юридические или финансовые правила.

## 2. Слои предметной модели

- **Идентичность и доступ:** User, Workspace, WorkspaceMember, WorkspaceRole, WorkspaceRoleAssignment.
- **Проекты и участие:** Project, ProjectParticipant, ProjectRole, ProjectRoleAssignment, Permission, Delegation.
- **Договорённости:** Agreement, AgreementParty, AgreementVersion, AgreementTerm, AgreementContributionRule.
- **Регистрация фактов:** ContributionInput, ContributionInputValue, ResourceProvision, IPProvision, Evidence, ContributionInputEvidence.
- **Измерение и признание:** WorkItem, WorkLog, MeasurementMethod, MethodVersion, MeasurementRecord, Acceptance, Contribution, ContributionSource.
- **Оценка и учёт:** ContributionValuation, ContributionLedgerEntry, Balance, AuditEvent.

SettlementPolicy, Settlement, Conversion и ProjectValuation остаются будущим контуром.

## 3. Сущности и ответственность

### 3.1. Идентичность и рабочие пространства

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| User | Учётная запись физического лица | id, status, created_at |
| Workspace | Контур владения и администрирования данных | id, name, status, created_at |
| WorkspaceMember | Членство User в Workspace | id, workspace_id, user_id, status, joined_at, left_at |

Ограничения:
- User существует независимо от Workspace.
- Один User может иметь членство во многих Workspace.
- В одном Workspace один User представлен не более чем одной активной записью членства.
- WorkspaceMember не означает автоматического участия во всех проектах Workspace.

### 3.2. Проекты и участники

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Project | Самостоятельный проект в Workspace | id, workspace_id, name, description, status, created_at |
| ProjectParticipant | Факт участия User в Project | id, project_id, user_id, status, joined_at, left_at |
| ProjectRole | Справочник ролей в контексте проекта | id, code, name, description |
| ProjectRoleAssignment | Назначение роли участнику на период | id, project_participant_id, project_role_id, valid_from, valid_to |

Ограничения и смысл:
- Каждый Project относится ровно к одному Workspace.
- ProjectParticipant связывает User и Project; один User не должен иметь несколько параллельных записей участия в одном Project.
- Роли назначаются участнику проекта, а не глобально пользователю.
- Наличие роли Founder не ограничивается одним участником.
- Роль и участие имеют собственные периоды действия.
- Выход участника из проекта не удаляет историю его участия и вкладов.

### 3.3. Договорённости

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Agreement | Самостоятельная договорённость в рамках Project | id, project_id, agreement_type, status, created_at |
| AgreementParty | Участник-сторона договорённости | id, agreement_id, project_participant_id, party_role |
| AgreementVersion | Зафиксированная редакция условий | id, agreement_id, version_no, status, valid_from, valid_to, created_at |
| AgreementTerm | Структурированное условие редакции | id, agreement_version_id, term_type, value, unit, parameters |

Назначение:
- Agreement объединяет стороны и предмет договорённости.
- AgreementParty определяет, кто участвует в конкретной договорённости и в каком качестве.
- AgreementVersion хранит редакцию условий, действовавшую в определённый период.
- AgreementTerm содержит отдельные условия: тип вклада, методику, порядок подтверждения, оценку и другие согласованные параметры.

Внешний договор или иной документ не тождественен Agreement. В дальнейшем может быть добавлена сущность Document / AgreementEvidence для хранения файла и сведений о подписании.

### 3.4. Типы вкладов, исходные факты и методики

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| ContributionType | Классификация вкладов | id, code, name, description |
| AgreementContributionRule | Правила обработки типа вклада в версии Agreement | id, agreement_version_id, contribution_type_id, method_version_id, measurement_required, acceptance_required, valuation_required |
| ContributionInput | Зарегистрированный факт/заявление о вкладе | id, project_id, project_participant_id, agreement_contribution_rule_id, contribution_type_id, input_kind, description, occurred_at, submitted_at, submitted_by_user_id, status |
| ContributionInputValue | Исходная величина факта | id, contribution_input_id, value, unit, value_role, currency_code |
| MeasurementMethod / MethodVersion | Методика и её версия | id, code, version_no, definition, valid_from, valid_to |
| MeasurementRecord | Результат применения методики | id, contribution_input_id, method_version_id, measured_value, unit, measured_at, recorded_at, created_by_user_id, status |

ContributionInput является первичной регистрацией факта и существует независимо от измерения. MeasurementRecord создаётся только при необходимости применения методики; один ContributionInput может иметь 0..N результатов измерения. Исходные величины и результаты измерения не подменяют друг друга.

### 3.5. Работы, типизированные сведения и подтверждения

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| WorkItem | Работа/задача проекта | id, project_id, title, description, status |
| WorkLog | Запись о выполненной работе | id, work_item_id, project_participant_id, started_at, ended_at, quantity, unit |
| ResourceProvision | Типизированные сведения о ресурсе | id, contribution_input_id, resource_description, provision_mode, valid_from, valid_to, return_expected, terms_reference |
| IPProvision | Результат ИС и режим предоставления прав | id, contribution_input_id, result_name, result_version, result_description, rights_mode, rights_scope, rights_start_date, rights_end_date, rights_terms_reference |
| Evidence | Подтверждающий материал | id, project_id, owner_user_id, evidence_type, uri, description, created_at |
| ContributionInputEvidence | Связь подтверждения с фактом | id, contribution_input_id, evidence_id, relation_description |

WorkItem может иметь несколько WorkLog. Evidence подтверждает исходный факт через ContributionInputEvidence или результат измерения через MeasurementEvidence. Доступ к метаданным и содержимому Evidence проверяется отдельно. ResourceProvision различает пользование и передачу ресурса; IPProvision фиксирует согласованный режим предоставления прав, не устанавливая юридическую квалификацию автоматически.

### 3.6. Проверка и приёмка

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Acceptance | Решение о признании ContributionInput | id, contribution_input_id, decision, decided_by_participant_id, decided_by_user_id, decided_at, comment, supersedes_acceptance_id |

Acceptance относится к ContributionInput, а не к MeasurementRecord. История решений сохраняется. Самоприёмка запрещена: принимающий ProjectParticipant не может совпадать с участником, которому принадлежит ContributionInput. Совмещение Contributor и Reviewer допустимо для приёмки вкладов других участников.

### 3.7. Признанный вклад и оценка

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Contribution | Признанный вклад | id, project_id, project_participant_id, contribution_type_id, recognized_at, status |
| ContributionSource | Основание признанного вклада | id, contribution_id, contribution_input_id, allocated_value, unit, source_role |
| ContributionValuation | Отдельная оценка | id, contribution_id, amount, currency_or_unit, valuation_basis, valued_at, agreement_version_id |

Contribution создаётся на основании принятого ContributionInput или другого основания, прямо предусмотренного Agreement. Один ContributionInput может быть основанием нескольких Contribution при частичном признании; один Contribution может иметь несколько ContributionInput как основания. Исходная величина хранится в ContributionInputValue, распределённая признанная величина — в ContributionSource, отдельная оценка — в ContributionValuation. Для денежного поступления исходная сумма и валюта являются фактом, а не оценкой. История оценок сохраняется.

### 3.8. Исторический реестр

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| ContributionLedgerEntry | Неизменяемая по смыслу учётная запись | id, project_id, project_participant_id, contribution_id, entry_type, quantity, unit, amount, currency, occurred_at, recorded_at, source_reference, reason |
| Balance | Производное представление накопленного состояния | project_id, project_participant_id, unit_or_currency, calculated_value, calculated_at |

Правила:
- LedgerEntry отражает факт включения вклада, корректировки или иного предусмотренного учётного события.
- Исправление ранее внесённой записи выполняется новой компенсирующей или корректирующей записью.
- Balance рассчитывается по реестру и не заменяет его.
- Разные единицы измерения нельзя без отдельного правила суммировать в один баланс.
- LedgerEntry должен иметь ссылку на основание: Contribution, Adjustment или иной допустимый источник.
- Изменения реестра должны быть аудируемыми.

### 3.9. Будущие расчёты

SettlementPolicy, Settlement, Conversion и ProjectValuation остаются отдельным будущим контуром. Их детальная модель не определяется в этой редакции. Они не должны влиять на смысл MeasurementRecord, Acceptance, Contribution и Ledger.

## 4. Связи и кардинальности

| Родитель | Связь | Дочерний объект | Кардинальность |
|---|---|---|---|
| User | состоит в | WorkspaceMember | 1 : 0..N |
| Workspace | имеет участников | WorkspaceMember | 1 : 0..N |
| Workspace | содержит | Project | 1 : 0..N |
| User | участвует через | ProjectParticipant | 1 : 0..N |
| Project | имеет участников | ProjectParticipant | 1 : 0..N |
| ProjectParticipant | получает | ProjectRoleAssignment | 1 : 0..N |
| Project | имеет | Agreement | 1 : 0..N |
| Agreement | имеет стороны/версии | AgreementParty / AgreementVersion | 1 : 1..N |
| AgreementVersion | задаёт | AgreementContributionRule | 1 : 0..N |
| ProjectParticipant | регистрирует | ContributionInput | 1 : 0..N |
| ContributionInput | содержит величины | ContributionInputValue | 1 : 0..N |
| ContributionInput | имеет измерения | MeasurementRecord | 1 : 0..N |
| ContributionInput | подтверждается | Evidence через ContributionInputEvidence | M : N |
| ContributionInput | имеет решения | Acceptance | 1 : 0..N |
| ContributionInput | основание | Contribution через ContributionSource | M : N |
| Contribution | имеет оценки | ContributionValuation | 1 : 0..N |
| Contribution | отражается в | ContributionLedgerEntry | 1 : 0..N |

ProjectParticipant может существовать без WorkspaceMember. В одном Project могут быть несколько Founder.

## 5. Упрощённая логическая последовательность

```text
User
 ├── WorkspaceMember ── Workspace ── Project
 └── ProjectParticipant ───────────── Project
                                  ├── ProjectRoleAssignment / Delegation
                                  ├── Agreement ── AgreementVersion ── AgreementContributionRule
                                  ├── ContributionInput
                                  │    ├── ContributionInputValue
                                  │    ├── ResourceProvision / IPProvision
                                  │    ├── Evidence
                                  │    ├── MeasurementRecord (optional)
                                  │    └── Acceptance (if required)
                                  └── Contribution
                                       ├── ContributionSource
                                       ├── ContributionValuation (optional)
                                       └── ContributionLedgerEntry
```

Схема показывает логические группы, а не все внешние ключи.

## 6. Требования к идентификаторам и целостности

1. Каждая сущность имеет устойчивый первичный идентификатор.
2. Во всех проектных сущностях контекст Project должен быть однозначно определим.
3. Для данных Workspace должна проверяться принадлежность Project соответствующему Workspace.
4. Нельзя связать AgreementParty с участником другого Project.
5. Нельзя применить AgreementVersion к MeasurementRecord другого Project.
6. Нельзя применить MethodVersion, не соответствующую выбранной методике.
7. Удаление участника не должно каскадно удалять его историю.
8. Закрытие Workspace или Project не должно уничтожать реестр и основания учёта.
9. Даты действия версий и назначений должны позволять определить применимые условия на момент события.
10. Критичные изменения должны фиксировать автора и время.

## 7. Открытые вопросы модели

Это не вопросы для внешнего согласования. Они отмечают места, где модель пока намеренно не закрепляет единственный вариант.

| № | Вопрос | Предварительная позиция |
|---|---|---|
| M-01 | Может ли один Agreement охватывать несколько участников? | Да, через AgreementParty; каждая сторона явно перечисляется. |
| M-02 | Может ли у одного ProjectParticipant быть несколько Agreement за разные периоды или виды вкладов? | Да. |
| M-03 | Может ли одна запись измерения быть разделена на несколько признанных вкладов? | Пока допускается концептуально; требуется уточнить сценарии. |
| M-04 | Может ли вклад иметь несколько оценок в разных единицах или валютах? | Да, через отдельные записи ContributionValuation; правила сопоставления не задаются. |
| M-05 | Должны ли права принятия определяться только ролью или также Agreement? | Поддержать оба источника ограничений; точное правило — в модели доступа. |
| M-06 | Нужно ли хранить внешние документы и подписи в MVP? | Предусмотреть расширение; обязательность для MVP не установлена. |
| M-07 | Нужен ли глобальный кабинет пользователя со всеми его проектами разных Workspace? | Модель это допускает; доступ к каждому проекту проверяется отдельно. |

## 8. Что не следует включать в ядро

- Единую формулу стоимости часа.
- Обязательную денежную оценку каждого вклада.
- Универсальное правило распределения долей.
- Автоматическую конвертацию баланса в долю проекта.
- Автоматическое возникновение долга из любой записи Contribution.
- Единственную роль Founder на проект.
- Предположение, что все вклады являются трудозатратами.
- Предположение, что все результаты измерения обязательно принимаются.

## 9. Доступ, делегирование и аудит

WorkspaceMember и ProjectParticipant — независимые отношения; ProjectParticipant не требует членства в Workspace. Несколько участников могут иметь роль Founder. Роли назначаются в контексте Workspace или Project и разворачиваются в permission-коды. Делегирование фиксирует делегирующего, исполнителя, действие, объектные ограничения, срок и отзыв. При делегированной регистрации ContributionInput сохраняет участника, которому относится факт, и submitted_by_user_id — фактического автора. Делегирование не передаёт другие права автоматически; субделегирование и делегирование приёмки в MVP не поддерживаются. Самоприёмка запрещена. Значимые действия фиксируются в AuditEvent; техническая роль администратора не даёт автоматического доступа к деловым данным.

## 10. Следующий этап

Закрыть оставшиеся предметные вопросы, проверить сценарии и согласовать модель ролей и permissions с ER. Физическую схему готовить после фиксации логической модели.

## 10. Уточнение: факт вклада и результат измерения

По результатам проверки сквозных сценариев вводится отдельное понятие **ContributionInput** — зарегистрированный факт или заявление участника о внесённом вкладе.

ContributionInput не тождественен MeasurementRecord:
- ContributionInput фиксирует, что именно участник заявил как факт вклада: денежное поступление, работу, предоставление ресурса, результат интеллектуальной деятельности и т.п.
- MeasurementRecord появляется только тогда, когда к факту применяется методика измерения.
- Evidence подтверждает факт или результат измерения.
- Acceptance фиксирует решение о признании факта в соответствии с договорённостью.
- Contribution представляет признанный вклад.
- ContributionValuation содержит отдельную оценку, если она требуется.
- ContributionLedgerEntry отражает учётную операцию.

Для исходного факта предусматривается ContributionInputValue: величина, единица измерения и назначение величины. Это позволяет не смешивать, например, сумму денежного поступления, количество предоставленных ресурсов и денежную оценку результата ИС.

Для отдельных видов фактов допускаются типизированные сведения:
- ResourceProvision — режим и период предоставления ресурса;
- IPProvision — идентификация результата, версия и согласованный режим предоставления прав.

Эти сведения фиксируют договорённость сторон, но не устанавливают юридическую квалификацию автоматически.

## 11. Уточнённая цепочка признания

1. Участник регистрирует ContributionInput.
2. Фиксируются исходные величины и типизированные сведения, если они нужны.
3. Прикладываются Evidence.
4. При необходимости создаётся MeasurementRecord.
5. Если предусмотрено, уполномоченное лицо принимает решение Acceptance.
6. Создаётся Contribution.
7. ContributionSource связывает признанный вклад с исходным ContributionInput.
8. При необходимости создаётся ContributionValuation.
9. Учётная операция отражается в ContributionLedgerEntry.

Не каждый сценарий требует измерения или денежной оценки. Обязательность этапов определяется действующей версией договорённости.

