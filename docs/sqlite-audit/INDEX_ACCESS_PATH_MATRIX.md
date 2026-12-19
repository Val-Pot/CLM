# SQLite secondary index access-path matrix

**Branch:** `physical/mysql-design`  
**Status:** IMPLEMENTED IN SQLITE DERIVATIVE; QUERY-PLAN VALIDATION OPEN  
**Source:** five current `CLM_PHYSICAL_TABLES_*_MYSQL.md` specifications and `CLM_PHYSICAL_MODEL_MYSQL.md`.

## Method

The matrix transcribes the secondary-index candidates stated in the five column-level physical specifications. The representative access paths below are query shapes inferred from the stated index column order and entity purpose; they are not claimed to be captured production SQL statements.

For every candidate, the audit checked that:
1. the target table exists in `db/sqlite/schema.sql`;
2. every indexed column exists;
3. the exact ordered column list was not already covered by a PK, UNIQUE key, or existing index as a leftmost prefix.

All 41 original candidates passed those structural checks and were added as named `ix_*` indexes. A later Project lifecycle addition introduced one further secondary index and one conditional UNIQUE index; see the current reconciliation below. The semantic smoke test asserts their presence and exact column order through `PRAGMA index_list` and `PRAGMA index_info`.

## Index matrix

| Domain | Table | Index columns | Representative access path |
|---|---|---|---|
| Identity/ACL | workspace_members | user_id, workspace_id | Поиск членств пользователя в Workspace |
| Identity/ACL | workspace_role_assignments | workspace_member_id, valid_from | История ролей участника Workspace по времени |
| Identity/ACL | workspace_role_assignments | workspace_role_id, valid_from | Назначения роли и их временная история |
| Identity/ACL | workspace_role_assignments | assigned_by_user_id | Аудит назначений по назначившему |
| Identity/ACL | project_participants | user_id, project_id | Поиск участий пользователя по проектам |
| Input/Measurement | contribution_inputs | project_id, submitted_at | Список входящих фактов проекта по времени подачи |
| Input/Measurement | contribution_inputs | project_participant_id, occurred_at | Факты участника по времени события |
| Input/Measurement | contribution_inputs | agreement_contribution_rule_id | Фильтрация фактов по применённому правилу |
| Input/Measurement | contribution_inputs | contribution_type_id, status | Фильтрация фактов по типу и статусу |
| Evidence/Governance | evidence | project_id, created_at | Evidence проекта по времени создания |
| Evidence/Governance | evidence | owner_user_id, created_at | Evidence владельца по времени создания |
| Evidence/Governance | evidence | evidence_type, created_at | Evidence по типу и времени |
| WorkLog/Review | work_logs | project_participant_id, started_at | WorkLog участника по времени начала |
| WorkLog/Review | work_logs | contribution_input_id | Связанные с исходным ContributionInput WorkLog |
| WorkLog/Review | work_logs | work_item_id | WorkLog по WorkItem |
| WorkLog/Review | work_logs | created_by_user_id, created_at | WorkLog по автору и времени создания |
| WorkLog/Review | work_logs | status, created_at | WorkLog по статусу и времени |
| WorkLog/Review | work_log_revisions | work_log_id, changed_at | История изменений WorkLog |
| WorkLog/Review | work_log_revisions | changed_by_user_id, changed_at | Аудит изменений по автору |
| WorkLog/Review | work_log_measurements | measurement_record_id, work_log_id | Обратный поиск WorkLog для MeasurementRecord |
| WorkLog/Review | work_log_corrections | downstream_review_status, corrected_at | Очередь/история Correction по review status |
| WorkLog/Review | work_log_correction_review_items | work_log_correction_id, stage_code, decision | Состав review по Correction, стадии и решению |
| Recognition/Ledger | verification_records | contribution_input_id, verified_at | История Verification по Input |
| Recognition/Ledger | verification_records | verified_by_participant_id, verified_at | История проверок по Reviewer |
| Recognition/Ledger | contributions | project_id, project_participant_id, recognized_at | Признанные вклады участника проекта по времени |
| Recognition/Ledger | contributions | project_id, contribution_type_id, status | Вклады проекта по типу и статусу |
| Recognition/Ledger | contribution_sources | contribution_id | Источники конкретного Contribution |
| Recognition/Ledger | contribution_sources | contribution_input_id | Contribution, использующие исходный Input |
| Recognition/Ledger | contribution_valuations | contribution_id, status, valued_at | История оценки Contribution по статусу и времени |
| Recognition/Ledger | contribution_valuations | agreement_version_id | Оценки по версии Agreement |
| Recognition/Ledger | contribution_ledger_entries | project_id, project_participant_id, occurred_at | Ledger участника проекта по времени |
| Recognition/Ledger | contribution_ledger_entries | contribution_id, occurred_at | Ledger legs по Contribution |
| Recognition/Ledger | contribution_ledger_entries | project_id, entry_type, occurred_at | Ledger проекта по типу операции и времени |
| Recognition/Ledger | contribution_ledger_entries | source_reference | Поиск Ledger по внешней/исходной ссылке |
| Recognition/Ledger | contribution_ledger_corrections | project_id, created_at | История исправлений Ledger проекта |
| Evidence/Governance | governance_policies | project_id, status, valid_from | Версии Policy проекта по статусу и началу действия |
| Evidence/Governance | governance_decisions | project_id, status, voting_deadline | Решения проекта по статусу и сроку голосования |
| Evidence/Governance | governance_decisions | governance_policy_id | Решения, использующие конкретную Policy |
| Evidence/Governance | governance_decisions | created_by_user_id, opened_at | Решения по автору и времени открытия |
| Evidence/Governance | governance_electorate_entries | governance_decision_id, eligibility_status | Электорат решения по статусу допуска |
| Evidence/Governance | governance_electorate_entries | project_participant_id | Снимки электората по участнику |

## Interpretation and limitations

- These indexes are carried into SQLite to keep the derivative schema aligned with the current physical specification's stated access-path candidates.
- The matrix does not prove that every index is needed under the actual workload. Some may be consolidated or removed after representative query review.
- No representative SELECT statements or production query plans were available as evidence in this pass. The query shapes are reasoned from the physical specification, not measured workload.
- SQLite `EXPLAIN QUERY PLAN` can be used for derivative-schema checks, but it is not a substitute for MySQL 8.4 `EXPLAIN ANALYZE`.
- MySQL 8.4 generated-column/conditional uniqueness, InnoDB FK indexing, optimizer choices, write amplification, and concurrency behavior remain untested.
- Before final MySQL DDL approval, review each candidate against real command/query SQL, consolidate redundant indexes, and inspect plans on MySQL 8.4.

## Decision

**ADD TO SQLITE DERIVATIVE:** all 41 original explicitly stated index candidates.  
**COVERED:** none of these exact ordered candidate keys was covered by an existing key/index at the time of audit.  
**DEFER:** final MySQL index selection and query-plan tuning until representative SQL and MySQL 8.4 test environment are available.


## Conditional uniqueness indexes (not part of the 41 secondary access-path candidates)

The SQLite derivative also uses five explicit UNIQUE indexes for conditional or expression-based business invariants:

| Index | Columns / predicate | Invariant |
|---|---|---|
| ux_review_item_stage_level | (work_log_correction_id, CASE stage_code when all source IDs are NULL) | At most one stage-level ReviewItem per Correction/stage |
| ux_reviewer_assignment_active_correction | work_log_correction_id WHERE revoked_at IS NULL | At most one active ReviewerAssignment per Correction |
| ux_review_lock_active_resource | (resource_type, resource_id) WHERE released_at IS NULL | At most one active lock per typed resource |
| ux_governance_vote_current | (governance_decision_id, round_no, project_participant_id) WHERE valid_to IS NULL | At most one current vote version per participant/round |
| ux_contribution_input_profile_assignment_current | contribution_input_id WHERE valid_to IS NULL | At most one current ProfileAssignment per ContributionInput |
| ux_governance_decision_round_open | open_decision_id (generated nullable key) | At most one OPEN round per GovernanceDecision |

These are integrity indexes, not additional secondary query-path candidates in the 41-row matrix. GD-05 adds `ux_governance_decision_round_open`, a generated nullable unique key enforcing one OPEN round per GovernanceDecision. The MySQL 8.4 equivalents must be designed and tested separately; SQLite partial/expression UNIQUE syntax is not mechanically portable.

**Current explicit index count at the 2026-12-19 schema inventory:** 42 secondary access-path indexes + 7 conditional/expression/generated-key UNIQUE indexes = 49. The two additions beyond the previous 47 are `ix_project_status_transition_history` (secondary access path) and `uq_project_status_transition_request` (conditional/idempotency uniqueness). The Project lifecycle indexes are not yet backed by representative workload SQL/EXPLAIN evidence. The original 41-row matrix remains the legacy baseline; this updated count is structural reconciliation, not a completed workload review.
