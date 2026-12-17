# GovernanceDecision, Electorate, Vote and RandomDraw — MySQL 8.4 test plan

**Branch:** `physical/mysql-design`  
**Status:** PLAN ONLY until executed against the declared MySQL 8.4 patch version.  
**Approved model decisions:** GD-01 through GD-05.

## 1. DDL acceptance

1. Create all Governance tables on the target MySQL 8.4 patch version.
2. Verify `status` accepts only DRAFT / OPEN / CLOSED and the approved lifecycle CHECK/trigger rules.
3. Verify options JSON v1: object root, integer schema_version=1, non-empty options array, object entries, non-empty key/label and unique keys.
4. Verify result JSON v1: CLOSED requires WINNER + option_key or NO_WINNER without option_key.
5. Verify electorate eligibility accepts only ELIGIBLE / NOT_ELIGIBLE.
6. Verify JSON functions and CHECK enforcement on the exact server patch; do not infer from SQLite.
7. Verify decision lifecycle and original options are immutable as specified.

## 2. Transactional command tests

Use independent InnoDB connections and explicit transactions. Every command must acquire the GovernanceDecision anchor first, then the electorate/vote/draw rows in the documented global lock order.

| ID | Scenario | Expected result |
|---|---|---|
| GD-M01 | DRAFT → OPEN with complete electorate snapshot | Decision and all snapshot rows commit together |
| GD-M02 | Inject failure during snapshot creation | Decision remains DRAFT; no snapshot rows persist |
| GD-M03 | Participant eligibility/weight differs from policy-effective source | Open rejected; no partial snapshot |
| GD-M04 | NOT_ELIGIBLE with no effective weight assignment | Snapshot row remains, applied_weight exactly zero |
| GD-M05 | Vote by NOT_ELIGIBLE participant | Rejected |
| GD-M06 | Vote applied_weight differs from frozen snapshot | Rejected |
| GD-M07 | Vote after deadline or after CLOSED | Rejected |
| GD-M08 | Vote change / withdrawal | Previous version closes and next contiguous version is inserted atomically |
| GD-M09 | Version gap, overlap or duplicate current version | Rejected |
| GD-M10 | Vote uses an option removed by a prior draw | Rejected |
| GD-M11 | Draw selected_candidate absent from canonical candidate set | Rejected |
| GD-M12 | Commitment or deterministic replay mismatch | Rejected; no state transition |
| GD-M13 | More-than-two-way maximum tie before final round | One ELIMINATE_OPTION draw, close old round, create next round with bounded deadline and update Decision mirror atomically |
| GD-M17 | Round 10 multi-way maximum tie | TIE_WINNER draw closes Decision; no round 11 |
| GD-M18 | Attempt to mutate historical round dates or exceed overall hard deadline | Rejected; no partial state change |
| GD-M14 | Two-way maximum tie | TIE_WINNER draw closes Decision with winner |
| GD-M15 | Quorum not reached by current round deadline | CLOSED with explicit NO_WINNER result |
| GD-M16 | AuditEvent failure during open, vote, draw or close | Entire command transaction rolls back |

## 3. Concurrency and recovery tests

Run each race repeatedly with two or more independent connections:

- two simultaneous vote changes for one participant/round: one serialized version chain, exactly one current row;
- vote change vs close: either vote commits before close or is rejected after close; never both inconsistent states;
- vote change vs draw/tally: draw uses one consistent current-round snapshot;
- draw vs close: no partial draw and no stale round transition;
- simultaneous open commands: one snapshot only;
- concurrent weight assignment change vs open: snapshot reflects one serializable point-in-time state;
- force deadlock and lock timeout: retry the whole idempotent command transaction, never only the final statement.

Record exact server version, isolation level, SQL statements, lock order, connection timelines, transaction outcomes and before/after rows.

## 4. Non-goals of SQLite probes

SQLite smoke tests do not establish InnoDB row-lock behavior, isolation semantics, deadlock handling, JSON enforcement parity, generated-column behavior or concurrent correctness. Keep these gates OPEN until the MySQL run evidence is committed.


## 5. Current SQLite command-probe evidence and unresolved precondition

SQLite command-shaped test harness `tests/governance_decision_command_smoke.py` passed in GitHub Actions #177 (`49913239402`), commit `60360d21faf34541a8a75602eae10d9ee8142d02`. The harness covers snapshot creation from effective VotingWeightAssignment rows, vote versioning/withdrawal, deadline enforcement, tally result branches, draw-driven transition, and AuditEvent rollback.

This does not satisfy any MySQL 8.4 gate above. The earlier common-deadline contradiction was resolved by GD-05 (approved Option A): each round now has its own immutable deadline and the Decision stores an overall hard deadline. The MySQL 8.4 implementation and runtime proof remain pending.

The SQLite harness injects the eligibility result, quorum threshold and draw selection. It is not a production command service, policy evaluator, quorum parser or cryptographic draw implementation.


## 6. GD-05 — approved round deadline model

Use a dedicated `GovernanceDecisionRound` table keyed by (governance_decision_id, round_no). Store immutable `opened_at` and `voting_deadline`, plus `round_status` and `closed_at`. The Decision row's `voting_deadline` mirrors the active round only. Add `overall_voting_deadline` to Decision.

MVP bounds:
- Maximum 10 rounds.
- `overall_voting_deadline = initial opened_at + 10 × initial round duration`.
- Each subsequent round gets the initial round duration, capped at the overall hard deadline.
- No next round if the resulting window is empty.
- At round 10, resolve a multi-way maximum tie by TIE_WINNER draw; never create round 11.
- Round history dates are immutable. Round close, draw insertion, next-round insertion, Decision current_round_no/deadline mirror and AuditEvent must commit atomically.

Required additional MySQL tests:
- round 1 closure and round 2 creation with distinct deadline;
- vote accepted in round 2 before its deadline and rejected at/after it;
- historical round dates cannot be changed or deleted;
- exactly one OPEN round per OPEN Decision and its key matches current_round_no;
- overall hard deadline and max-round enforcement;
- duplicate concurrent tally/advance cannot create two rounds;
- vote-vs-round-close race is serialized under Decision anchor;
- final-round tie closes by TIE_WINNER draw.


## 7. SQLite evidence after GD-05 implementation

GitHub Actions #198 (49920812565), commit 2a14d053881a3e337f2e485e5fe72dc6925120c5, SUCCESS for SQLite DDL, physical parity, UUID vectors, semantic smoke, GovernancePolicy command probes, GovernanceDecision command probes and ACL validation. The SQLite harness validates round-specific deadlines and round history, but all MySQL 8.4 DDL, InnoDB transaction and concurrency scenarios in sections 1–6 remain pending.


## 8. GD-05 MySQL 8.4 implementation candidate

Files:
- `db/mysql84/patches/0005_governance_decision_gd05.sql` — MySQL 8.4 patch candidate. It alters the already-existing GovernanceDecision base table and creates GovernanceDecisionRound, including a generated-column UNIQUE key for at most one OPEN round, CHECK constraints and immutable-history triggers.
- `tests/mysql84/fixtures/governance_decision_gd05_base.sql` — intentionally minimal test-only predecessor table, not production schema.
- `tests/mysql84/test_governance_decision_gd05.py` — separate-connection InnoDB command probes.
- `.github/workflows/mysql84-governance-gd05.yml` — runs against the MySQL 8.4 container image.

The fixture is explicit because the repository still has no canonical MySQL DDL for the full GovernanceDecision dependency graph; existing numbered migrations 0001–0004 are SQLite. Passing this test proves MySQL 8.4 syntax/engine behavior for the GD-05 patch contract and the modeled lock protocol, not compatibility with an as-yet-uncreated full production schema.

Required probes:
1. MySQL 8.4 executes the patch and enforces round checks / generated unique OPEN-round key.
2. Two concurrent tally/advance transactions: exactly one advances round 1; the second observes the new deadline and cannot create a duplicate round.
3. Two concurrent votes by one participant serialize on the Decision anchor and create ordered versions 1 and 2, with exactly one active version.
4. Concurrent close and vote at the round deadline: Decision and current round close; no post-deadline vote survives.
5. Round dates cannot be updated, history cannot be deleted, and a second OPEN round is rejected.

This remains a GD-05 patch candidate until reconciled with the canonical MySQL GovernanceDecision base DDL and its real parent keys. It is not yet a numbered production migration.


### GD-05 first MySQL 8.4 execution result

GitHub Actions workflow `MySQL 8.4 GovernanceDecision GD-05`, run **#2** (ID `50000806075`), code commit `b70ca97b64fd537fa99da9b30cf83247ad392e20`: **SUCCESS** on MySQL Server **8.4.13**.

Observed probes:
- `MYSQL84_GD05_DDL=PASS`
- `MYSQL84_GD05_CONCURRENT_ADVANCE=PASS`
- `MYSQL84_GD05_CONCURRENT_VOTE_VERSIONING=PASS`
- `MYSQL84_GD05_CLOSE_VS_POST_DEADLINE_VOTE=PASS`

The expanded run also checked that a second OPEN round is rejected and that closed round dates cannot be changed or deleted. A separate Reviewer MySQL smoke workflow triggered by the same push also passed (run #10, ID `50000806375`).

Scope remains limited to the GD-05 patch against the minimal test predecessor table. It does not certify integration with the full canonical GovernanceDecision base schema, which is not yet present in the numbered MySQL migration set.


### GD-05 trigger lifecycle guard — final verification

The DDL now also requires every new round row to be created as OPEN with `closed_at IS NULL`; a row cannot be inserted directly as CLOSED. GitHub Actions workflow run **#6** (ID `50001368697`), commit `c04f1818111e5588ffab96c2bee446258b2fa8da`, passed on MySQL Server **8.4.13**. The run reports all four probes PASS: DDL, concurrent advance, concurrent vote versioning, and close-vs-post-deadline vote. The test additionally rejects direct CLOSED insertion, a second OPEN round, historical date mutation and history deletion.

Intermediate run #4 exposed a trigger delimiter parsing defect after adding the insert guard; run #5 confirmed it remained. The delimiter was corrected in commit `c04f181`, and run #6 passed. This failure/fix is recorded in COR-CMD-033.


## 9. GD-05 isolated MySQL 8.4 execution evidence

GitHub Actions workflow `.github/workflows/mysql84-governance-gd05.yml`:
- Run #2, ID `50000806075`, tested commit `b70ca97b64fd537fa99da9b30cf83247ad392e20`: SUCCESS.
- MySQL 8.4 accepted the GD-05 patch candidate against the explicit minimal predecessor fixture.
- Concurrent advance: exactly one transaction advances to round 2; the competing transaction is rejected; one OPEN round remains.
- Concurrent vote versioning: same participant's two transactions serialize to versions 1 and 2; exactly one version remains active.
- Close-vs-deadline-vote: close wins at the exact deadline; no vote at/after deadline persists.
- Generated unique OPEN-round key rejects a second OPEN round; triggers reject historical deadline mutation and deletion.

The separate Reviewer MySQL 8.4 workflow also passed on the same commit (run #10, ID `50000806375`); it is unrelated supporting CI and is not counted as GD-05 coverage.

**Scope:** these are real MySQL 8.4 / InnoDB tests using separate connections, but against a minimal test-only predecessor table. They do not certify integration with the full canonical CLM schema, which has not yet been authored as MySQL DDL. Production command service, complete lock dependency order, deadlock retry and audit-failure rollback remain open.
