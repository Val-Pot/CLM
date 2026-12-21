# CLM — Identity / ACL / Delegation / Governance: command-level acceptance matrix

**Статус:** TEST PLAN / NOT EXECUTED  
**Основание:** docs/sqlite-audit/IDENTITY_ACL_KEY_FK_AUDIT.md IDA-01…IDA-07; docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md §§4–17; docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md §§9–17.  
**Граница:** command, seed/configuration and runtime acceptance. Не утверждает недостающие business rules и не создаёт MySQL DDL.

## 1. Row-level SQLite evidence

Run 49878021519 SUCCESS:
- AuditEvent same Workspace/Project accepted; mismatched pair rejected; Project-only and Workspace-only shapes accepted.
- GovernanceVote requires a participant in the electorate snapshot through composite FK.

Run 49878123764 SUCCESS:
- Permission scope limited to WORKSPACE / PROJECT / BOTH.
- WorkspaceRoleAssignment, ProjectRoleAssignment and VotingWeightAssignment positive interval checks.
- Delegation object_type/object_id pairing, valid_to > valid_from and revoked_at >= created_at.
- AuditEvent delegation_id requires project_id.
- GovernancePolicy version_no > 0, valid interval and approval Decision uniqueness per Project.
- GovernanceDecision current_round_no >= 1 and voting_deadline > opened_at when both exist.
- GovernanceElectorateEntry unique participant per Decision and scoped candidate key.
- GovernanceVote version/round positivity, version identity, one current version, status/value pairing and interval.
- GovernanceRandomDraw one row per Decision/round, allowed purpose, candidates array, 32-byte seed commitment and bounded revealed seed.

These are REPO_SQLITE tests only. They do not establish MySQL 8.4 compatibility or command-level behavior.

GitHub Actions run #169 (`49906284116`), commit `d4b2fff40190f171cad61937558267accf310ef1`, SUCCESS for DDL, physical parity, UUID vectors, semantic smoke, GovernancePolicy command probes and ACL tests.

GovernanceDecision/Options approved row-level contract (SQLite probes): status is exactly DRAFT/OPEN/CLOSED; DRAFT has no open/close timestamps or result; OPEN requires opened_at and voting_deadline and has no close result; CLOSED requires closed_at and a versioned WINNER/NO_WINNER result. Options are versioned object JSON with a non-empty array of unique `{key,label}` objects. Electorate eligibility is exactly ELIGIBLE/NOT_ELIGIBLE. Command-level snapshot capture, weight equality, vote lifecycle, draw replay and concurrency remain separate gates.

## 2. IDA-01 — AuditEvent / Delegation provenance

For every delegated command, atomically validate:
1. AuditEvent.project_id is NOT NULL when delegation_id is set.
2. Delegation belongs to the same Project as the command and AuditEvent.
3. actor_user_id equals Delegation.delegate_user_id.
4. action_code maps to the exact Delegation.permission_code.
5. occurred_at is within [valid_from, valid_to) and before revocation.
6. object_type/object_id match the delegated object scope; unscoped delegation behavior follows explicit ACL rules.
7. AuditEvent is inserted in the same transaction as the successful or denied operation, with actual actor and delegation provenance.

Global AuditEvent with both workspace_id and project_id NULL remains a policy question; do not prohibit or allow it by inference.

**Status:** NOT EXECUTED. Composite Workspace/Project FK and project-required-for-delegation are SQLite row-level PASS; cross-table provenance is not.

## 3. IDA-02 / IDA-03 — Membership and role assignment lifecycle

Required scenarios:
- Active WorkspaceMember uniqueness for (workspace_id,user_id).
- Active ProjectParticipant uniqueness for (project_id,user_id).
- Historical re-entry creates a new row; old membership/participation row cannot be reactivated.
- Assignment requires active parent membership/participation.
- Assigning actor has required permission; self-escalation is rejected.
- Same role intervals cannot overlap for one member/participant.
- Leave/termination closes dependent active role assignments atomically.
- Concurrent assignments for overlapping intervals: at most one transaction commits.

**Blocking decisions:** exact ACTIVE definition (status vs left_at) and MySQL active-key mechanism remain open. Do not add a partial unique rule until those definitions are confirmed.

**Status:** NOT EXECUTED / DESIGN GATE OPEN.

## 4. IDA-04 — Delegation authority, lifecycle and scope

Required scenarios:
- Delegator is an active ProjectParticipant in delegation.project_id.
- Delegator has the authority to grant the exact permission_code.
- Permission scope is PROJECT; WORKSPACE-only permissions are rejected.
- Delegate receives no wider authority than delegator can transfer.
- Self-delegation, self-escalation and subdelegation are rejected.
- Object scope is either unscoped (both fields NULL) or both fields set; object belongs to the same Project and matches object_type.
- valid_to is exclusive; revoked_at ends authority immediately.
- Every delegated operation revalidates permission, interval, revocation, Project, action and object scope.
- Duplicate/overlapping delegation policy is not assumed; exact uniqueness semantics remain an open decision.

**Status:** NOT EXECUTED. Row-level pair/date/revocation checks PASS; authority and object ownership remain command-level.

## 5. IDA-05 / IDA-07 — Workspace assignment authorship and role-permission scope

- Resolve whether WorkspaceRoleAssignment.assigned_by_user_id is mandatory or whether a system/initiating actor may be represented another way. Do not change NULLability until source semantics are confirmed.
- Validate seed/configuration: ProjectRolePermission accepts only PROJECT or BOTH; WorkspaceRolePermission accepts only WORKSPACE or BOTH.
- BOTH is not a global grant. Each command still requires a concrete Workspace or Project context.
- Reject any role-permission seed row whose Permission.scope_type is incompatible.
- Validate complete role → permission matrix against the approved Access Model; do not infer permissions from role names.

**Status:** NOT EXECUTED / assigned_by nullability OPEN / seed validator absent.

## 6. GovernancePolicy publication and lifecycle

- version_no starts at 1; versions for a Project do not overlap; at most one Policy is active at a time.
- Status catalogue: DRAFT, APPROVED, PUBLISHED, REJECTED, WITHDRAWN. Transitions: DRAFT → APPROVED → PUBLISHED; DRAFT → REJECTED/WITHDRAWN. PUBLISHED may have a future valid_from; no separate SCHEDULED status.
- valid_from may be NULL only in DRAFT; it is the effective-from date, not approval/publication timestamp.
- Actual approval/publication time and actor are recorded in AuditEvent; no duplicate approved_at/published_at/published_by_user_id columns.
- APPROVED content is immutable; APPROVED → PUBLISHED changes status only. PUBLISHED permits only one valid_to closure by a successor publication. REJECTED/WITHDRAWN are terminal; non-DRAFT rows cannot be deleted.
- New version is approved by a closed positive GovernanceDecision under the previously active Policy, not by itself.
- approved_by_decision_id belongs to the same Project and is used for at most one new Policy version.
- Policy becomes immutable after approval/publication; changes create a new version.
- Future valid_from is supported; previous Policy closes at new valid_from.
- Permission governance.policy.manage and AuditEvent are checked and written atomically.
- decision_rules JSON is validated against a versioned schema; backward compatibility is tested.

**Status:** SQLite row-level and command lifecycle probes PASS (GitHub Actions #159, run ID `49902548196`, commit `71b658a01045248a2de0db8c6343eacda8b4a2d9`). MySQL 8.4 publication, transactional authorization and multi-connection concurrency remain NOT EXECUTED.

## 7. GovernanceDecision / Electorate / Vote

### Open Decision and snapshot
- Decision references exact GovernancePolicy version.
- opened_at and voting_deadline are set for OPEN; deadline > opened_at.
- Electorate snapshot includes eligible and not-eligible participants according to the Policy; snapshot is immutable after opening.
- applied_weight is copied from the applicable VotingWeightAssignment; NOT_ELIGIBLE without assignment stores zero.
- Every participant appears at most once in a Decision snapshot.

### Vote lifecycle
- Only ELIGIBLE snapshot participants may vote.
- applied_weight equals the frozen snapshot, never current weight assignment.
- Vote/withdraw/change only before deadline and while Decision is OPEN.
- Each logical (Decision,round,participant) has one current version; versions have non-overlapping contiguous intervals.
- ACTIVE requires a valid option key or ABSTAIN; WITHDRAWN requires vote_value NULL.
- Option key is validated against immutable options minus options removed by completed Draws.
- New round reuses the immutable electorate snapshot but has its own round-specific deadline; prior-round votes do not count. Round history is retained in GovernanceDecisionRound.
- Concurrent vote updates serialize under Decision anchor; exactly one current version remains.

**Status:** SQLite command harness PASS — GitHub Actions #177 (`49913239402`), commit `60360d21faf34541a8a75602eae10d9ee8142d02`. Covered supplied roster completeness, effective VotingWeightAssignment capture, NOT_ELIGIBLE zero weight, snapshot immutability, vote eligibility, frozen weight, vote version/change/withdrawal, deadline, option availability, winner/no-quorum closure, draw-driven transition and AuditEvent rollback. This is a test harness, not a production command service; eligibility evaluator and quorum rule are injected inputs. MySQL 8.4 and concurrency remain NOT EXECUTED.

## 8. GovernanceRandomDraw

- One Draw per completed Decision/round.
- draw_purpose is TIE_WINNER or ELIMINATE_OPTION; selected_candidate belongs to canonical candidates array.
- Commitment is SHA-256 with domain separation and Project/Decision/round context.
- Before reveal, verify commitment; after safe reveal, independently reproduce selection using algorithm_id/version, revealed_seed and canonical candidate order.
- Seed is not stored openly before completion; reveal occurs only when safe.
- For >2 options tied at maximum, eliminate exactly one and start next round; for two tied options, select winner.
- Draw record is immutable; AuditEvent and Decision transition are atomic.

**Status:** SQLite command harness tests TIE_WINNER and ELIMINATE_OPTION state transitions with injected draw selection. Production cryptographic replay, canonical serialization, seed/reveal policy and MySQL 8.4 execution remain NOT EXECUTED.

### Open round/deadline contradiction

The current model keeps one common voting_deadline for every round, but advances to a new round only after tally at/after that deadline. A new round therefore cannot accept votes under the strict `now < voting_deadline` rule. This is documented in `docs/GOVERNANCE_DECISION_AUDIT_STAGE.md` §8 and requires a model decision before multi-round voting is operational.

## 9. Execution prerequisites

- Approved ACTIVE definition for WorkspaceMember and ProjectParticipant.
- Confirmed WorkspaceRoleAssignment.assigned_by_user_id semantics.
- Full approved role → permission seed matrix and permission scope validator.
- Exact delegation transfer/subdelegation/object-scope rules.
- Explicit policy for global AuditEvent rows.
- Versioned JSON schemas and canonicalization rules.
- Executable command service and MySQL 8.4 multi-connection test environment.

Do not simulate these command tests with isolated INSERT statements. Until the command/seed/runtime layers exist, all scenarios above remain NOT VERIFIED.


## 10. Static ACL design validation CI boundary

The SQLite schema workflow has been extended to run the ACL role-matrix/permission-catalog/manifest validator and the 21 design unit tests under `tests/acl`. This validates cross-artifact design consistency only. It does not implement or execute command-level authorization, delegation provenance, membership lifecycle, transactional revocation, or MySQL concurrency. Sections 2–9 above remain NOT EXECUTED for runtime command behavior until a command/service implementation and its tests exist.


CI run **#131**, run ID **49887673109**, commit `7cf605cdd0df3f93d7bfb31eac4f436fbcc570f4`: **SUCCESS** for static ACL design validation and 21 unit tests. It does not change the NOT EXECUTED status of runtime command scenarios in sections 2–9.


The ACL static design suite now contains **26** passing unit tests, including five negative/fail-closed cases for seed enablement, premature manifest approval, permission scope drift, delegation allowlist expansion and role-assignment allowlist expansion. CI run #134 (run ID `49887878792`) passed. Runtime command scenarios in sections 2–9 remain NOT EXECUTED.


The GovernancePolicy interval-overlap predicate now has SQLite command-level probes for same-Project overlap rejection, cross-Project isolation and half-open adjacency. This does not close the remaining publication/approval semantics or concurrent publisher serialization requirements. CI #143 passed the full current validation workflow.


### GD-05 approved — round-specific deadlines

- Each Decision round stores immutable opened_at and voting_deadline in GovernanceDecisionRound.
- The Decision row's voting_deadline mirrors the current round only; it is not the historical source.
- Maximum 10 rounds. Overall hard deadline = initial round duration × 10; each next round receives the same duration, capped by the hard deadline.
- At round 10, a multi-option maximum tie is resolved by TIE_WINNER draw rather than creating another round.
- SQLite command harness validates independent deadlines, vote acceptance in round 2, rejection at its own deadline, immutable round history and retained electorate snapshot.
- MySQL 8.4 atomicity, lock order, concurrency and deadlock recovery remain NOT EXECUTED.


GD-05 implementation validation: GitHub Actions #198 (49920812565), commit 2a14d053881a3e337f2e485e5fe72dc6925120c5, SUCCESS. SQLite round-specific deadlines, round history, max-round model and dependent fixtures pass. This is not MySQL 8.4 runtime evidence.
