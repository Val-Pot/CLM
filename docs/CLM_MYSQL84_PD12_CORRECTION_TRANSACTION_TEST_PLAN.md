# CLM — MySQL 8.4 PD-12 / WorkLogCorrection Transaction Test Plan

Status: DEFERRED — not part of the current SQLite work stage. This document is retained only as a future-stage reference; do not execute or advance it until the user explicitly authorizes the MySQL 8.4 stage.
Target branch: physical/mysql-design.
Canonical engine: MySQL 8.4 LTS / InnoDB.
Related decisions: PD-12 scalar allocation pool; mandatory AllocationLine → exact ContributionInputValue binding; PT-03 Project serialization anchor and existing typed lock whitelist; WorkLogCorrection allocation-impact AuditEvent snapshot.

## 1. Purpose and boundary

Validate the transactional interaction between WorkLogCorrection review and PD-12 manual Allocation. The tests must prove stable discovery of affected AllocationLines, immutable Reviewer decisions, the correction-only remediation exception, atomic review close, and race safety under InnoDB.

This plan does not authorize DDL or runtime implementation. It assumes the candidate Allocation/AllocationLine mapping and command boundary are approved separately. SQLite can validate deterministic set/predicate logic, but cannot establish Project-anchor serialization, InnoDB current reads, deadlock behavior or two-session race safety.

## 2. Fixture

Create one Project with:
- ContributionInput A, owned by Participant A, with numeric ContributionInputValue AV1;
- sibling ContributionInput B, owned by Participant B, with numeric ContributionInputValue BV1;
- one shared Contribution sourced from A and B, so the correction dependency closure reaches both inputs;
- WorkLogs WA and WB linked to A and B respectively;
- one effective CONFIRMED Allocation for a WorkItem, with AllocationLines LA → AV1 and LB → BV1;
- one historical superseded Allocation version where applicable;
- optionally one DRAFT Allocation version to verify exclusion;
- active assigned Reviewer R, distinct from correction author and source WorkLog owner (CO-02).

The affected-line discovery set for a correction of WA is expected to include LA and LB only if both exact InputValues belong to the computed transitive dependency closure and both lines belong to the currently effective CONFIRMED Allocation. Historical and DRAFT lines are excluded.

## 3. Transaction invariants

1. Every command acquires the Project serialization anchor first.
2. PT-03 typed resources are locked in the approved order; within each type, BINARY(16) ascending.
3. No Allocation/AllocationLine persistent typed lock is introduced.
4. Allocation commands against ContributionInputs held by an active WorkLogCorrection review are rejected, except the explicit correction-linked remediation command after an impact_detected decision.
5. Review-open snapshots the effective CONFIRMED AllocationLine set using one system-authored append-only AuditEvent per line with action_code `work_log_correction.allocation_source.discovered`.
6. Reviewer decision events are separate: `...no_impact` or `...impact_detected`. Exactly one immutable decision per Correction/AllocationLine pair.
7. Same-decision retries are idempotent; opposite decisions are rejected.
8. Review close requires one decision per discovery event; every impact_detected source Allocation must be superseded or withdrawn.
9. Correction terminal status, close AuditEvent and review-lock release are atomic.

## 4. Required tests

| ID | Scenario | Expected result |
|---|---|---|
| PD12-WLC-01 | Allocation confirmation commits before review-open | Review-open discovers and snapshots all effective CONFIRMED lines whose exact InputValues belong to the transitive closure. |
| PD12-WLC-02 | Review-open commits before ordinary allocation create/edit/confirm/revise | Allocation command is rejected due to active ContributionInput review lock. |
| PD12-WLC-03 | Two concurrent same Reviewer decisions for one discovered line | One decision event is stored; retry returns idempotent success; no duplicate event. |
| PD12-WLC-04 | Two concurrent opposite decisions for one discovered line | One event wins under Project anchor; the opposite decision is rejected; event history remains unchanged. |
| PD12-WLC-05 | Missing decision for one discovered line | Review close is rejected; Correction remains open and review locks remain active. |
| PD12-WLC-06 | impact_detected but source Allocation remains effective CONFIRMED | Review close is rejected. |
| PD12-WLC-07 | impact_detected followed by correction-linked supersede/withdraw remediation | Remediation succeeds only for same correction and discovered line; close can proceed once all other gates pass. |
| PD12-WLC-08 | Ordinary Allocation command attempts mutation during review after impact_detected | Still rejected; only the explicit remediation command is exempt. |
| PD12-WLC-09 | Allocation supersession/remediation races review close | Project anchor serializes. Close either sees completed remediation and succeeds, or sees unresolved impact and fails. |
| PD12-WLC-10 | Failure after Correction terminal status update but before lock release/audit append | Full transaction rolls back; Correction remains open; all review locks remain active; no close event remains. |
| PD12-WLC-11 | No affected AllocationLine exists | No synthetic discovery/decision events are created; ordinary six-stage ReviewItem completion predicate controls close. |
| PD12-WLC-12 | Historical superseded Allocation and DRAFT Allocation contain matching InputValues | Neither is included in the discovery snapshot. |
| PD12-WLC-13 | Same line appears through multiple ContributionInputs/paths in closure traversal | Deduplication yields one discovery event for the AllocationLine. |
| PD12-WLC-14 | Discovery snapshot and current effective allocation membership differ at close | Close uses immutable discovery events; any impossible mutation outside the remediation path is treated as integrity violation and blocks close. |

## 5. Two-session execution protocol

For race tests, use two independent MySQL connections and explicit barriers.

- Session A begins the first command and acquires Project anchor.
- Session B begins the competing command and attempts the same Project anchor.
- Release A to commit or roll back.
- Verify B proceeds only after A's transaction ends, then re-reads current state and applies the relevant guard.
- Capture transaction outcome, SQLSTATE/error number, final Correction status, active review-lock rows and AuditEvent counts.

Do not use sleeps as the only synchronization mechanism. Use explicit test barriers or observable lock waits. Set bounded lock wait and statement timeouts. Deadlock/timeout must roll back the whole command and retry only through the documented bounded retry path, reacquiring Project anchor and repeating all current reads.

## 6. Assertions

After each scenario, assert:
- exact discovery event count and exact Correction/AllocationLine correlation;
- no duplicate decision for a Correction/line pair;
- decision action code is one of the two allowed Reviewer values;
- no decision event has an actor violating CO-02;
- no ordinary allocation write bypassed an active correction lock;
- remediation is tied to the same Correction and prior impact_detected decision;
- old Allocation versions and old InputValues remain preserved;
- active effective Allocation uniqueness and all three PD-12 aggregate caps remain satisfied;
- close and review-lock release are atomic.

## 7. Out of scope

- Full production schema installation and migration ordering.
- Numeric precision/scale and unit/currency catalogue approval.
- Full Allocation command ACL/role policy beyond the correction-review guard.
- Ledger accounting effects beyond the existing PD-12 recognition caps.
- Runtime implementation, API/MCP integration and frontend behavior.

## 8. Readiness statement

Passing this plan's future MySQL 8.4 tests is required before claiming runtime transactional readiness for the PD-12 / WorkLogCorrection interaction. A SQLite pass alone is insufficient. No test in this plan is claimed as executed.


Discovery event actor: use `actor_user_id = work_log_corrections.corrected_by_user_id`; the event is generated by the command but attributed to the authenticated initiator because AuditEvent requires a real User FK and no synthetic system identity is defined. Reviewer decisions identify the assigned Reviewer.
