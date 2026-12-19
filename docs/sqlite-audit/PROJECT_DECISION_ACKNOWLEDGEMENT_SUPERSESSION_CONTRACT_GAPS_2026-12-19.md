# ProjectDecision acknowledgement and supersession — contract gap register

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** evidence register; no domain decisions are made by this document  
**Purpose:** isolate the exact decisions required before implementing state-changing ProjectDecision commands in the Python CI reference.

## 1. Confirmed source facts

1. `ProjectDecisionParticipant.acknowledgement_status` has four stored values: `NOT_REQUIRED`, `PENDING`, `ACKNOWLEDGED`, `DISAGREED`.
2. `acknowledged_at` must be non-NULL for `ACKNOWLEDGED` and `DISAGREED`, and NULL for `NOT_REQUIRED` and `PENDING`.
3. The ACL matrix permits `project.decision.acknowledge` only against the acting user's own `ProjectDecisionParticipant` row. It is not a vote, must not change `decision_text`, and must not change another participant's status. An AuditEvent is required.
4. The ACL matrix says the participant list is a snapshot created with the ProjectDecision. Arbitrary post-creation changes to the list are not allowed in MVP.
5. A ProjectDecision is an ordinary recorded decision, not a GovernanceDecision and not a voting procedure.
6. Supersession creates a new record with `supersedes_decision_id`; the old decision text is not edited. Self-supersession is prohibited. The physical specification describes `UNIQUE(supersedes_decision_id)` only conditionally, if a single linear successor chain is confirmed.
7. The current SQLite schema enforces the status value set and timestamp/nullability relationship. These checks do not define legal state transitions.
8. The current ProjectDecision and ProjectDecisionParticipant table definitions do not themselves define a command retry token or idempotency key. The generic command idempotency policy remains a separate contract question.

## 2. Acknowledgement decisions still required

| ID | Decision required | Why it blocks implementation |
|---|---|---|
| ACK-01 | Is the only allowed state-changing transition `PENDING → ACKNOWLEDGED` or `PENDING → DISAGREED`? | The enum permits four values but does not specify the transition graph. |
| ACK-02 | Are `NOT_REQUIRED` rows permanently non-actionable, or can an authorized process move them to `PENDING`? | No command or transition rule is defined for this case. |
| ACK-03 | Can a participant change `ACKNOWLEDGED` to `DISAGREED`, or vice versa? If yes, under what condition and with what history? | The ACL says “fixes” acknowledgement/disagreement but does not define reversibility. |
| ACK-04 | What does a repeated request with the same outcome mean: return success without a new write/audit event, or reject as already recorded? | Retry and audit behavior are unspecified. |
| ACK-05 | What does a repeated request with the opposite outcome mean? | Conflict behavior and stable error code are unspecified. |
| ACK-06 | Is `comment` optional for both outcomes? Is it replaced, appended, or immutable after the first response? | The column is nullable, but command semantics are absent. |
| ACK-07 | Is `acknowledged_at` set once on first response, or refreshed on an allowed change? | Timestamp semantics depend on ACK-03 and retry policy. |
| ACK-08 | What is the AuditEvent action code and result for first response, same-outcome retry, rejected opposite outcome, and any permitted change? | “AuditEvent required” does not define event taxonomy or retry event policy. |
| ACK-09 | What is the command idempotency identity and retention scope, if retries must be deduplicated across process restarts? | A request-level deduplication contract is not defined by the participant row. |

## 3. Supersession decisions still required

| ID | Decision required | Why it blocks implementation |
|---|---|---|
| SUP-01 | Can one ProjectDecision have only one immediate successor, or can it have multiple competing successors? | The physical unique-successor constraint is explicitly conditional, not approved. |
| SUP-02 | If multiple successors are allowed, how is the effective/current decision identified? | The status field alone does not define conflict resolution. |
| SUP-03 | Must the predecessor be `RECORDED` when superseded? | The allowed source state is not stated. |
| SUP-04 | Does superseding a decision also supersede/copy/replace its participant snapshot, or does the new decision independently snapshot current Project participants? | The ACL says participant lists are created with a decision, but does not define successor snapshot rules. |
| SUP-05 | What is the cycle-prevention rule for a multi-record supersession chain under concurrent commands? | The schema's self-FK and self-link check do not prevent longer cycles. |
| SUP-06 | What is the exact AuditEvent action code and context for supersession? | Audit is required, but event taxonomy is not specified here. |

## 4. Safe CI boundary until decisions are approved

- Keep the existing create/read CI slice and own-subject authorization test.
- Do not implement acknowledgement mutation, even if the enum values appear obvious.
- Do not add `UNIQUE(supersedes_decision_id)` or assume a linear chain.
- Do not infer a retry/idempotency policy from generic command transaction behavior.
- Do not change SQLite or MySQL DDL, migrations, ACL grants, or role seed as part of resolving these questions.
- Once decisions are approved, add positive, negative, same-request retry, conflicting retry, and transaction/audit atomicity tests as applicable. Any concurrency-sensitive uniqueness/cycle guarantee must later be verified on MySQL 8.4 with multiple sessions.

## 5. Source documents

- `docs/CLM_ACL_COMMAND_MATRIX_MVP.md`, sections 2.15–2.16 (ProjectDecision and ProjectDecisionParticipant).
- `docs/CLM_MVP_COMMAND_QUERY_CATALOG_CI_2026-12-19.md`, §5.3 and CI progress notes.
- `docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md`, §§2–3 and §16.
- `db/sqlite/schema.sql`, `project_decisions`, `project_decision_participants`, and `audit_events`.

This document records evidence and unresolved decisions only. It is not an approved domain contract and does not authorize implementation.
