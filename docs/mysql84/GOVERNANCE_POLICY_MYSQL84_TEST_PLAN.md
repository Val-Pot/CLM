# GovernancePolicy — MySQL 8.4 transaction and concurrency test plan

**Status:** PLAN ONLY / NOT EXECUTED  
**Branch:** `physical/mysql-design`  
**Precondition:** production GovernancePolicy DDL and the application publish command do not yet exist. This plan must not be mistaken for an engine test.

## 1. Required command contract

A single publish command must run in one InnoDB transaction and perform, in order:

1. Lock the stable `projects` anchor row with `SELECT ... FOR UPDATE`.
2. Re-read the candidate Policy and require DRAFT.
3. Re-read the approval GovernanceDecision; require CLOSED, positive result, same Project, and reference to the Policy effective at the candidate `valid_from`.
4. Require the approval decision has not already been consumed.
5. Lock/re-read relevant Policy versions in deterministic `version_no, governance_policy_id` order.
6. Validate version order and half-open interval non-overlap.
7. Close the previous Policy at the candidate `valid_from`, if it has no `valid_to`.
8. Transition candidate DRAFT → APPROVED → PUBLISHED.
9. Insert AuditEvent in the same transaction.
10. Commit; on any error, roll back all mutations.

Every publisher, including any future scheduled activation worker, must acquire the same Project anchor first. A row lock on the candidate Policy alone is not sufficient.

## 2. Multi-connection scenarios

| ID | Setup | Concurrent operations | Required result |
|---|---|---|---|
| MYSQL-GP-01 | One Project, one current Policy, two DRAFT successors with overlapping effective intervals | Two sessions publish simultaneously | Exactly one commits; the other re-reads and rejects/retries; no overlapping published intervals |
| MYSQL-GP-02 | One Project, one current Policy, two DRAFT successors with adjacent intervals | Two sessions publish simultaneously | Operations serialize; final half-open intervals are adjacent, not overlapping |
| MYSQL-GP-03 | Two Projects with independent policies | Publish one successor in each Project simultaneously | Both may commit without cross-Project serialization |
| MYSQL-GP-04 | One candidate and one approval Decision | Two sessions attempt to consume the same approval Decision | At most one succeeds; UNIQUE/project scope and command checks agree |
| MYSQL-GP-05 | Publication closes predecessor, approves candidate and writes AuditEvent | Force AuditEvent insert failure | Candidate remains DRAFT; predecessor remains open; no partial approval/publication |
| MYSQL-GP-06 | One Project, concurrent publish and draft edit | Publish locks Project anchor; draft edit follows command contract | No stale candidate content is published; edit is rejected or publication sees the committed latest draft |
| MYSQL-GP-07 | Inject deadlock/lock timeout during publication | Retry full command transaction | No partial state; retry is idempotent and does not duplicate AuditEvent |

## 3. Assertions after each test

- No overlapping `[valid_from, valid_to)` intervals among APPROVED/PUBLISHED timeline entries.
- At most one Policy is effective at any timestamp in a Project.
- Each approved_by_decision_id is used at most once per Project.
- Every published Policy has a same-Project, CLOSED, positive approval Decision under its effective predecessor.
- The candidate's valid_from is non-NULL after approval.
- Approved/published content is immutable except one-time predecessor valid_to closure.
- AuditEvent and Policy state are atomic.
- A failed command leaves all rows and audit history unchanged.
- Repeated command delivery is idempotent or rejected without duplicate effects.

## 4. Evidence to record

For every scenario retain:
- exact MySQL 8.4 patch version and InnoDB settings;
- isolation level and transaction statements;
- connection/session identifiers;
- statement/transaction timeline;
- lock wait and deadlock diagnostics where relevant;
- before/after Policy and GovernanceDecision rows;
- AuditEvent rows;
- expected versus actual result.

SQLite command probes are useful for deterministic rule checks but do not prove InnoDB locking, isolation, deadlock handling or multi-session behavior.
