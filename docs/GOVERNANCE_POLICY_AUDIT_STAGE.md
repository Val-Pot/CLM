# GovernancePolicy — audit stage 1

**Branch:** `physical/mysql-design`  
**Scope:** static cross-check of Domain Model, ER Model, MySQL Physical table specification, SQLite schema/semantic probes, and Governance command test matrix.  
**Boundary:** this report records static findings only. It does not claim a completed SQLite runtime run or a MySQL 8.4 engine test.

## 1. Current evidence by level

| Evidence level | Current evidence | Result |
|---|---|---|
| Static specification review | ER Model §10.1; MySQL physical table spec §9; command test matrix §6; correction register COR-CMD-023 / PD-08 | PARTIAL; gaps listed below |
| SQLite row/logic probes | `tests/sqlite_semantic_smoke.py` and `tests/governance_policy_command_smoke.py`; GitHub Actions #157 | PASS for the implemented SQLite command probe cases; concurrency is not proven |
| MySQL 8.4 engine | Existing engine suite is Reviewer Assignment only | NOT TESTED for GovernancePolicy |

## 2. Confirmed consistent rules

1. GovernancePolicy is project-scoped and versioned; `UNIQUE(project_id, version_no)`.
2. Policy validity uses half-open intervals `[valid_from, valid_to)`; intervals in one Project must not overlap and at most one policy may be active at a time.
3. A new version is approved by a closed positive GovernanceDecision under the previously active policy, never by the version being approved.
4. The approval decision must belong to the same Project and may approve at most one new Policy version.
5. Future `valid_from` is supported. At publication, the previous version closes at the new version's `valid_from`.
6. A published/approved version is immutable; edits require a new version.
7. Each GovernanceDecision stores the exact GovernancePolicy version used.
8. Permission `governance.policy.manage` and the corresponding AuditEvent must be checked/written atomically.
9. `decision_rules` is a JSON object with mandatory `schema_version`; validation and backward-compatible readers are required.

## 3. Findings and unresolved design details

### GP-01 — Lifecycle status catalogue is undefined
The MySQL physical specification explicitly leaves the status catalogue to be clarified. The current row-level tests accept a status value but do not establish the allowed transition graph.

Required before implementation:
- define exact states (at minimum distinguish draft, approved/scheduled, and published/effective; decide whether expired/withdrawn is a stored state or derived);
- define legal transitions and the actor/permission for each;
- state whether approval is a distinct state transition from publication;
- define treatment of a rejected approval decision and resubmission.

**Evidence:** static design gap. No runtime behavior inferred.

### GP-02 — Approval and publication metadata is incomplete
The physical candidate has `approved_by_decision_id`, but no explicit `approved_at`, `published_at`, or `published_by_user_id`. `valid_from` is the effective-from date and must not be silently reused as the actual publication timestamp, especially for future scheduling.

Decision required: whether audit events alone are authoritative for approval/publication timestamps and actors, or whether the Policy row also stores them. Do not add columns without that decision.

### GP-03 — Approval lineage requires command-level validation
A same-Project composite FK is necessary but insufficient. Publication must additionally prove that the referenced decision:
- is CLOSED and has a positive/approved result;
- references the previously active Policy version;
- is not the policy's own approval decision;
- has not already been consumed by another Policy version;
- is within the same Project;
- is consistent with the candidate's version sequence and activation schedule.

These checks must execute in one transaction with publication and AuditEvent creation.

### GP-04 — Future scheduling and current-policy closure must be one atomic operation
The command must lock a stable Project anchor before reading active/scheduled Policy versions. Under that lock it must:
1. re-read candidate status and approval lineage;
2. check version uniqueness and the complete half-open interval set;
3. ensure no other scheduled version conflicts;
4. close the preceding Policy at the new `valid_from` where applicable;
5. publish the candidate and write its audit event;
6. commit all changes together.

A check-then-insert without the common Project lock is race-prone. A row lock on only the candidate Policy is not sufficient when two different candidate rows can be published concurrently.

### GP-05 — Draft interval semantics need explicit treatment
The physical row currently requires `valid_from` even while status may be DRAFT. Confirm whether drafts receive a planned effective date at creation, or whether the date is only mandatory at publication. The overlap predicate must consider only versions that participate in the published/scheduled timeline; drafts should not block each other unless explicitly intended.

### GP-06 — SQLite probe boundary
The current SQLite helper tests same-Project overlap rejection, cross-Project isolation, and half-open adjacency. It is a predicate probe, not a transaction-safe publisher. It does not prove concurrent serialization, approval lineage, immutable published rows, or atomic AuditEvent behavior.

## 4. Required test cases for the next pass

| ID | Scenario | Expected result | Evidence level |
|---|---|---|---|
| GP-T01 | Version number duplicate in one Project | Reject | SQLite + MySQL |
| GP-T02 | Same version number in different Projects | Allow | SQLite + MySQL |
| GP-T03 | Overlapping published/scheduled intervals in one Project | Reject | SQLite + MySQL |
| GP-T04 | Adjacent half-open intervals | Allow | SQLite + MySQL |
| GP-T05 | Candidate approved by OPEN decision | Reject | SQLite command + MySQL |
| GP-T06 | Candidate approved by CLOSED negative decision | Reject | SQLite command + MySQL |
| GP-T07 | Approval decision belongs to another Project | Reject | SQLite + MySQL |
| GP-T08 | Approval decision references candidate policy itself | Reject | SQLite command + MySQL |
| GP-T09 | Same approval decision reused for a second policy version | Reject | SQLite + MySQL |
| GP-T10 | Future-dated valid_from after valid approval | Allow; prior policy remains effective until boundary | SQLite command + MySQL |
| GP-T11 | Publication and prior-policy closure | Both persist or neither persists | SQLite transaction probe + MySQL |
| GP-T12 | Update/delete of approved or published Policy | Reject | SQLite triggers + MySQL |
| GP-T13 | Missing governance.policy.manage | Reject; no Policy/AuditEvent mutation | command tests + MySQL |
| GP-T14 | AuditEvent insert fails | Entire publication rolls back | transaction test + MySQL |
| GP-T15 | Two publishers concurrently publish overlapping versions for one Project | At most one commits; second re-reads and rejects/retries safely | MySQL 8.4 multi-connection |
| GP-T16 | Two publishers concurrently publish adjacent versions for one Project | Serialized; final intervals are adjacent and non-overlapping | MySQL 8.4 multi-connection |
| GP-T17 | Two publishers operate on different Projects | No unnecessary cross-Project blocking | MySQL 8.4 multi-connection |
| GP-T18 | JSON schema_version unknown or malformed rules | Reject publication; preserve draft | SQLite + MySQL/application validator |

## 5. Required lock and transaction contract

Canonical lock order for this command family:
1. Project anchor row (`projects`);
2. relevant GovernancePolicy rows in deterministic `version_no, governance_policy_id` order;
3. approval GovernanceDecision row;
4. AuditEvent write within the same transaction.

All publication paths, including scheduled publication workers, must use the same Project anchor and order. If a scheduled activation worker is used, it must be idempotent and must not independently create overlapping intervals. Deadlock/lock-timeout handling must retry the whole transaction, not only the failed statement.

## 6. Status

- Static consistency of the core versioning/approval rule: **PASS with unresolved implementation details**.
- SQLite interval predicate: **PARTIAL PASS**, based on existing probes; not a transaction or concurrency proof.
- SQLite approval/publication lifecycle: **NOT TESTED**.
- MySQL 8.4 GovernancePolicy engine behavior: **NOT TESTED**.
- Physical DDL/migrations: **not changed by this audit**.

Next action: resolve GP-01, GP-02 and GP-05 as explicit model decisions; then implement GP-T05–GP-T14 as SQLite command-level probes, followed by GP-T15–GP-T17 on real MySQL 8.4.

## 7. User decisions and implementation progress

The user approved all three proposed model decisions:
- GP-01: status catalogue is DRAFT, APPROVED, PUBLISHED, REJECTED, WITHDRAWN; DRAFT → APPROVED → PUBLISHED and DRAFT → REJECTED/WITHDRAWN. A future-dated version is PUBLISHED, not a separate SCHEDULED state.
- GP-02: approval/publication timestamps and actors are recorded through GovernanceDecision/AuditEvent; no duplicate approved_at, published_at or published_by_user_id columns are added to GovernancePolicy.
- GP-05: valid_from may be NULL only while DRAFT; it is required for approval/publication and represents effective-from time.

Implemented on this branch:
- SQLite GovernancePolicy status CHECK and draft-only NULL valid_from rule.
- SQLite lifecycle triggers: allowed status transition graph, approval preconditions, approved/published content immutability, controlled APPROVED → PUBLISHED transition, one-time published predecessor valid_to closure, and delete protection outside DRAFT.
- New executable command-level probe: `tests/governance_policy_command_smoke.py`.
- Workflow step added for the new probe.
- MySQL correction register entry COR-CMD-029 added.

**Execution status:** GitHub Actions result has not yet been verified. No MySQL 8.4 runtime or concurrency result is claimed.
