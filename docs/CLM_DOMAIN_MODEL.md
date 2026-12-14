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

Модель разделена на шесть логических слоёв:

- **Идентичность и доступ:** User, Workspace, WorkspaceMember.
- **Проекты и участие:** Project, ProjectParticipant, ProjectRoleAssignment.
- **Договорённости:** Agreement, AgreementParty, AgreementVersion, AgreementTerm.
- **Измерение:** ContributionType, MeasurementMethod, MethodVersion, WorkItem, WorkLog, MeasurementRecord, Evidence.
- **Признание и учёт:** Acceptance, Contribution, ContributionValuation, ContributionLedgerEntry, Balance.
- **Будущие расчёты:** SettlementPolicy, Settlement, Conversion, ProjectValuation.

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

### 3.4. Типы вкладов и методики

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| ContributionType | Классификация вкладов | id, code, name, description |
| MeasurementMethod | Методика измерения | id, code, name, description |
| MethodVersion | Конкретная версия методики | id, measurement_method_id, version_no, status, definition, valid_from, valid_to |
| MeasurementRecord | Результат применения методики или регистрации факта | id, project_id, project_participant_id, agreement_version_id, method_version_id, measured_value, unit, measured_at, status |

Ограничения:
- ContributionType задаёт вид вклада, но не формулу его оценки.
- MeasurementMethod задаёт способ измерения; MethodVersion фиксирует конкретные правила.
- MeasurementRecord хранит результат и ссылку на применённую версию методики.
- Для вклада, которому измерительная методика не нужна, допускается регистрация факта с соответствующим способом фиксации.
- Нельзя менять смысл ранее зарегистрированного MeasurementRecord заменой текущей версии методики.

### 3.5. Работы и подтверждающие материалы

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| WorkItem | Работа, задача или этап проекта | id, project_id, title, description, status, created_at |
| WorkLog | Запись о выполненной работе | id, work_item_id, project_participant_id, started_at, ended_at, quantity, unit, description |
| Evidence | Подтверждающий материал | id, project_id, owner_user_id, evidence_type, uri, description, created_at |

Связи:
- WorkItem может иметь несколько WorkLog.
- WorkLog относится к одному участнику проекта.
- MeasurementRecord может ссылаться на один или несколько WorkLog и Evidence.
- Evidence может подтверждать не только труд, но и другой вид вклада.
- Вклад не обязан иметь WorkItem или WorkLog.

### 3.6. Проверка и приёмка

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Acceptance | Решение по результату измерения или факту вклада | id, measurement_record_id, decision, decided_by_participant_id, decided_at, comment |

Правила:
- Для одного MeasurementRecord может существовать несколько решений, если это допускается процессом пересмотра; история решений сохраняется.
- Последнее действующее решение определяется по правилам процесса, а не удалением предыдущего.
- Приёмка должна фиксировать лицо, принятое решение, дату и основание.
- Право принимать решение определяется настройками доступа и договорённостью.

### 3.7. Признанный вклад и оценка

| Сущность | Ответственность | Основные атрибуты |
|---|---|---|
| Contribution | Признанный вклад в проекте | id, project_id, project_participant_id, measurement_record_id, contribution_type_id, recognized_at, status |
| ContributionValuation | Оценка признанного вклада | id, contribution_id, amount, currency_or_unit, valuation_basis, valued_at, agreement_version_id |

Правила:
- Contribution создаётся на основании принятого результата либо другого предусмотренного договорённостью основания.
- Contribution не хранит вместо MeasurementRecord исходные измерения.
- Денежная оценка необязательна: некоторые вклады могут учитываться в натуральных единицах или без денежной оценки.
- Для одного Contribution допускается история нескольких оценок, если условия менялись или оценка пересматривалась. Старые оценки сохраняются.
- Признание вклада не означает автоматического возникновения обязанности немедленно выплатить деньги.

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
| ProjectRole | назначается через | ProjectRoleAssignment | 1 : 0..N |
| Project | имеет | Agreement | 1 : 0..N |
| Agreement | имеет стороны | AgreementParty | 1 : 1..N |
| ProjectParticipant | выступает стороной | AgreementParty | 1 : 0..N |
| Agreement | имеет редакции | AgreementVersion | 1 : 1..N |
| AgreementVersion | содержит | AgreementTerm | 1 : 0..N |
| MeasurementMethod | имеет версии | MethodVersion | 1 : 1..N |
| ProjectParticipant | регистрирует | MeasurementRecord | 1 : 0..N |
| AgreementVersion | задаёт условия для | MeasurementRecord | 1 : 0..N |
| MethodVersion | применяется в | MeasurementRecord | 1 : 0..N |
| WorkItem | включает | WorkLog | 1 : 0..N |
| MeasurementRecord | подтверждается | Evidence | M : N |
| MeasurementRecord | имеет решения | Acceptance | 1 : 0..N |
| MeasurementRecord | становится основанием | Contribution | 1 : 0..1 или 0..N* |
| Contribution | имеет оценки | ContributionValuation | 1 : 0..N |
| Contribution | отражается в | ContributionLedgerEntry | 1 : 0..N |

*Кардинальность MeasurementRecord → Contribution требует проверки на реальных сценариях: одна запись измерения может быть признана целиком, частично или разделена на несколько признанных вкладов. До выбора правила физическое ограничение не фиксировать.*

## 5. Упрощённая логическая последовательность

```text
User
 ├── WorkspaceMember ── Workspace ── Project
 └── ProjectParticipant ───────────── Project
                                  │
                                  ├── ProjectRoleAssignment
                                  │
                                  ├── Agreement
                                  │    ├── AgreementParty
                                  │    └── AgreementVersion
                                  │         └── AgreementTerm
                                  │
                                  ├── MeasurementRecord
                                  │    ├── MethodVersion
                                  │    ├── WorkLog
                                  │    ├── Evidence
                                  │    └── Acceptance
                                  │
                                  └── Contribution
                                       ├── ContributionValuation
                                       └── ContributionLedgerEntry
```

Схема показывает логические группы, а не полную диаграмму внешних ключей.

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

## 9. Следующий этап

На основе этой модели следует подготовить:
1. Диаграмму ER с PK/FK и точными кардинальностями.
2. Полный перечень атрибутов и ограничений уникальности.
3. Матрицу доступа по Workspace, Project и Agreement.
4. Сценарии жизненного цикла для нескольких видов вкладов.
5. Физическую модель БД — только после фиксации предметных решений.
