# GovernanceDecision, Electorate, Vote and RandomDraw — audit stage 1

**Branch:** `physical/mysql-design`  
**Scope:** static comparison of ER Model §§10.3–10.7, MySQL Physical Model §§11–14, SQLite DDL and semantic smoke probes, and Governance command test matrix §§7–8.  
**Boundary:** no MySQL 8.4 execution is claimed. This stage records source consistency and test gaps before changing status/catalogue rules.

## 1. Evidence baseline

| Area | Existing evidence | Status |
|---|---|---|
| GovernanceDecision row shape | PK/FK, current_round_no range/default, deadline ordering | PARTIAL PASS |
| Electorate uniqueness/scope | one participant per decision; same-Project composite FKs | ROW-LEVEL PASS |
| Snapshot immutability | SQLite UPDATE/DELETE triggers exist | STRUCTURAL PASS; snapshot creation and weight capture not tested |
| GovernanceVote row shape | current-row partial UNIQUE, status/value pairing, positive interval | PARTIAL PASS |
| Vote version lifecycle | interval continuity/non-overlap, snapshot weight equality, eligibility and deadline | NOT TESTED |
| GovernanceRandomDraw row shape | candidates array, seed commitment length, purpose and per-round uniqueness | ROW-LEVEL PASS |
| RandomDraw cryptographic replay | commitment, canonical candidate membership, seed reveal, selection replay | NOT TESTED |
| Decision round transitions | atomic draw + round increment + same snapshot/deadline | NOT TESTED |
| MySQL 8.4 transactions/concurrency | no Governance runtime command implementation/engine test | NOT TESTED |

## 2. Confirmed rules that are internally consistent

1. Every GovernanceDecision references one exact GovernancePolicy version and one Project.
2. Opening a Decision freezes an electorate snapshot. The snapshot contains eligible and not-eligible participants; one row per participant per Decision.
3. applied_weight is copied from the applicable VotingWeightAssignment at opening. A NOT_ELIGIBLE participant without an assignment receives zero. Votes use the frozen snapshot weight, not a live assignment.
4. All rounds reuse the same electorate snapshot and original voting_deadline.
5. Votes are versioned by (Decision, round, participant); at most one current version exists. Prior versions remain history.
6. Only ELIGIBLE snapshot participants may vote. Vote changes/withdrawals are permitted only while the Decision is OPEN and before voting_deadline.
7. ACTIVE vote requires an option key or ABSTAIN; WITHDRAWN requires NULL vote_value.
8. Original options are immutable. A completed ELIMINATE_OPTION draw removes one option from subsequent rounds without rewriting the original options.
9. A TIE_WINNER draw selects a winner for a two-option tie. For more than two options tied at the maximum, one is removed and a new round starts.
10. A new round increments current_round_no atomically, reuses the same snapshot/deadline, and ignores all prior-round votes.
11. A Decision closes without a winner if the current round has not met quorum by that round's deadline.
12. Random draws are immutable and intended to be independently reproducible from the committed seed, context, algorithm/version and canonical candidate order.

## 3. Static findings and open design details

### GD-01 — GovernanceDecision status catalogue is undefined
The MySQL physical spec says the status catalogue remains to be clarified; SQLite accepts arbitrary printable ASCII status strings. The ER model defines lifecycle behavior but not the exact code list.

Minimal candidate:
- DRAFT — editable, not yet open for voting;
- OPEN — voting is active;
- CLOSED — terminal, whether a winner exists or not.

No CANCELLED/REJECTED status is proposed yet: no separate cancellation workflow or permission is specified. A no-quorum close is represented as CLOSED with a structured no-winner result and close_reason.

### GD-02 — OPEN/CLOSED row invariants are not enforced
Current row CHECK only verifies voting_deadline > opened_at when both values exist. It does not enforce:
- OPEN ⇒ opened_at and voting_deadline are non-NULL;
- DRAFT ⇒ closed_at is NULL;
- CLOSED ⇒ closed_at is non-NULL and the close result/reason follows the selected outcome;
- opened_at is fixed once the Decision opens;
- closed_at and result are fixed once closed.

These are lifecycle command rules; some may be expressed with SQLite transition triggers, but the command must still own the atomic snapshot/decision transition.

### GD-03 — Options JSON contract is ambiguous between source documents
ER model calls options the original full option set. MySQL Physical says object/array according to schema, while SQLite requires a JSON object and current fixtures use:
`{"schema_version":1,"options":["APPROVE","REJECT"]}`.

The current SQLite DDL checks only that the root is an object; it does not check schema_version or that $.options is an array. A versioned JSON schema must specify stable option keys, labels, uniqueness, canonical ordering and backward-compatible readers.

### GD-04 — Electorate eligibility and weight capture are command-only
SQLite enforces same-Project scope and one participant per Decision, and protects snapshot rows from UPDATE/DELETE. It does not prove that:
- snapshot creation is atomic with DRAFT → OPEN;
- every in-scope ProjectParticipant appears exactly once;
- eligibility is computed from the exact Policy version;
- applied_weight equals the assignment effective at opened_at;
- NOT_ELIGIBLE without an assignment stores exactly zero;
- no participant is silently added/removed after opening.

The eligibility status catalogue is also not constrained to exactly ELIGIBLE / NOT_ELIGIBLE.

### GD-05 — GovernanceVote version invariants are incomplete
Current DDL provides:
- unique version number per (Decision, round, participant);
- one current row via partial UNIQUE index;
- positive valid_to interval;
- ACTIVE/WITHDRAWN value pairing;
- FK to the participant's electorate entry.

It does not enforce:
- applied_weight equals the corresponding frozen electorate weight;
- eligibility_status is ELIGIBLE;
- vote interval continuity and no overlap across historical versions;
- version_no increments exactly by one;
- valid_from of the new version equals previous valid_to;
- immutable historical content except one-time closure of valid_to;
- OPEN status and now < voting_deadline;
- option key belongs to the current available option set after completed draws.

### GD-06 — RandomDraw shape is stronger than its semantic validation
SQLite checks candidates is an array, commitment is 32 bytes, draw_purpose is in the allowed set, and one draw exists per Decision/round. It does not prove:
- selected_candidate belongs to candidates;
- candidate list is canonical, unique and in the expected order;
- candidate list is the actual tie set from the completed vote tally;
- TIE_WINNER is used only for exactly two tied options;
- ELIMINATE_OPTION is used only for more than two tied maximum options;
- commitment matches the revealed seed and domain-separated context;
- algorithm_id/version replay produces selected_candidate;
- revealed_seed is absent before safe completion and immutable afterward.

### GD-07 — Round transition must be one command transaction
For ELIMINATE_OPTION, the Draw insert, current_round_no increment, Decision transition, audit event and any state needed to expose the new round must commit together. A failure must leave the Decision in its previous round and must not leave a partial Draw. The same electorate snapshot and original deadline must remain unchanged.

### GD-08 — Concurrency requires a stable Decision anchor
Vote/change/withdraw/count/draw/close commands must serialize under the GovernanceDecision row (or another stable Decision anchor) using one canonical lock order. Concurrent vote changes must leave exactly one current version. A draw must not race a vote update or Decision close. SQLite's single-connection smoke tests cannot prove this.

## 4. Next SQLite command-level probes

| ID | Scenario | Expected result |
|---|---|---|
| GD-T01 | DRAFT → OPEN without opened_at or deadline | Reject |
| GD-T02 | OPEN with deadline <= opened_at | Reject |
| GD-T03 | Open Decision and snapshot insert | Atomic: all snapshot rows and OPEN state persist or none |
| GD-T04 | Duplicate participant in snapshot | Reject |
| GD-T05 | Snapshot UPDATE/DELETE after opening | Reject |
| GD-T06 | applied_weight differs from effective assignment | Reject |
| GD-T07 | NOT_ELIGIBLE without assignment and non-zero weight | Reject |
| GD-T08 | Vote by NOT_ELIGIBLE participant | Reject |
| GD-T09 | Vote applied_weight differs from snapshot | Reject |
| GD-T10 | Vote after deadline or after close | Reject |
| GD-T11 | Vote change/withdraw | Close previous version and create next contiguous version atomically |
| GD-T12 | Overlapping/gapped vote version intervals | Reject |
| GD-T13 | Vote option absent from original options or removed by Draw | Reject |
| GD-T14 | Invalid Draw candidate/selected_candidate pairing | Reject |
| GD-T15 | Draw commitment mismatch / replay mismatch | Reject |
| GD-T16 | More-than-two-way tie | One ELIMINATE_OPTION Draw and round increment atomically |
| GD-T17 | Two-way tie | TIE_WINNER Draw closes Decision with selected winner |
| GD-T18 | New round | Same snapshot and deadline; prior-round votes excluded |
| GD-T19 | No quorum at common deadline | CLOSED without winner |
| GD-T20 | Concurrent vote updates for one participant | Exactly one current version |
| GD-T21 | Concurrent vote update and close/draw | Serialized; no vote accepted after close/deadline |
| GD-T22 | AuditEvent failure during open/close/draw | Entire command transaction rolls back |

## 5. MySQL 8.4 test plan requirements

After status/JSON decisions and SQLite command probes:
- Project/Decision anchor lock order must be explicit and common to every Governance command.
- Use separate InnoDB connections to race vote updates, vote-vs-close, draw-vs-vote and draw-vs-close.
- Verify interval continuity, no-overlap and one-current-version constraints under concurrent updates.
- Force AuditEvent failures and deadlocks; retry the whole command transaction.
- Preserve the exact MySQL patch version, isolation level, transaction timeline and before/after rows.

## 6. Questions requiring model approval before DDL changes

1. **GD-01 status catalogue:** accept DRAFT / OPEN / CLOSED as the complete status list, with no CANCELLED state for MVP?
2. **GD-03 options JSON:** accept a versioned object root with `schema_version` and an `options` array of unique stable option keys and labels?
3. **GD-04 eligibility codes:** confirm exactly ELIGIBLE / NOT_ELIGIBLE?
4. **GD-02 closed result:** require a structured result for every CLOSED Decision, including an explicit NO_WINNER outcome when quorum is not reached?

No schema changes for GovernanceDecision/Vote/Draw are made until these points are confirmed.


## 7. Approved decisions and SQLite implementation — stage 2

The user approved all four proposals GD-01…GD-04.

### GD-01 — status catalogue
- Complete MVP catalogue: `DRAFT`, `OPEN`, `CLOSED`.
- Allowed lifecycle: `DRAFT → OPEN → CLOSED`.
- No separate `CANCELLED` status in MVP; no-quorum closure is represented by `CLOSED` plus an explicit `NO_WINNER` result.

### GD-02 — lifecycle/result invariants
- `DRAFT`: `opened_at`, `closed_at`, and `result` are NULL.
- `OPEN`: `opened_at` and `voting_deadline` are required; deadline is later than opened_at; `closed_at` and `result` are NULL.
- `CLOSED`: `closed_at` and a structured result are required.
- A CLOSED decision is terminal. Once set, opened_at and voting_deadline cannot be changed.
- Result schema v1: `WINNER` requires a non-empty `option_key`; `NO_WINNER` has no option_key.

### GD-03 — options JSON
- Root is an object with `schema_version=1`.
- `options` is a non-empty array.
- Each entry is an object with non-empty `key` and `label`.
- Keys are unique and stable. Original options cannot be updated after insert.

### GD-04 — electorate eligibility
- Closed catalogue: `ELIGIBLE` / `NOT_ELIGIBLE`.

### SQLite changes
- `db/sqlite/schema.sql`: added row checks for status/lifecycle/result/options and electorate eligibility; added JSON option-entry validation, unique-key validation, immutable original options and Decision lifecycle transition guard.
- `tests/sqlite_semantic_smoke.py`: positive/negative probes for the approved catalogues, option schema and duplicate keys, OPEN/CLOSED requirements, terminal closure, immutable deadline and vote-option lookup by stable key.
- `tests/governance_policy_command_smoke.py`: existing Policy approval command fixture now uses the approved options/result v1 contract; positive approval is represented by `WINNER` + `option_key=APPROVE`.
- ER Model, MySQL Physical Model, command test matrix and correction register updated. Correction register entry: COR-CMD-030.

### Explicit limits
GitHub Actions run #169 (`49906284116`), commit `d4b2fff40190f171cad61937558267accf310ef1`, completed SUCCESS: SQLite DDL creation, physical parity, UUID vectors, semantic smoke tests, GovernancePolicy command lifecycle probes and ACL validation all passed. They do not validate MySQL 8.4 JSON/CHECK/trigger compatibility. Command-level electorate completeness, weight capture/equality, vote-version continuity, option availability after draws, cryptographic replay, round atomicity, audit rollback and concurrent serialization remain open. No MySQL runtime or concurrency claim is made.


## 8. SQLite command-level probe stage — run #177

**Test file:** `tests/governance_decision_command_smoke.py`  
**CI:** GitHub Actions run #177, ID `49913239402`, commit `60360d21faf34541a8a75602eae10d9ee8142d02` — SUCCESS.

The test harness executes command-shaped transactions (not production service code) and covers:

1. Opening DRAFT → OPEN and writing the full supplied roster snapshot in the same transaction.
2. Eligibility result must cover the complete roster; duplicate/empty roster rejected.
3. Effective VotingWeightAssignment lookup at opened_at: an ELIGIBLE participant must have exactly one effective assignment with positive weight; NOT_ELIGIBLE is frozen at zero even if an assignment exists.
4. Snapshot rows are immutable; an AuditEvent failure rolls back both opening and snapshot.
5. Vote by eligible participant only; frozen snapshot weight is copied to every vote version.
6. A later VotingWeightAssignment change does not rewrite the snapshot or applied_weight of a later vote.
7. Vote option must be in the active option set; version timestamps must increase; each change closes the previous version and inserts the next.
8. Withdrawal creates a WITHDRAWN version with NULL vote_value; repeated withdrawal is rejected.
9. Vote at/after deadline is rejected.
10. At the deadline, tally supports a unique winner, explicit NO_WINNER for a test-supplied unmet quorum, a two-option TIE_WINNER draw and a multi-option ELIMINATE_OPTION round transition.
11. (Historical behavior before GD-05.) Round transition retained the same snapshot and common deadline; this was superseded by the approved round-specific deadline model below.
12. AuditEvent failure during close/draw rolls back Decision state and Draw insertion.

### Important test boundaries

- Eligibility is supplied as the result of a policy evaluator; the JSON schema and executable evaluator for `decision_type` remain undefined.
- Quorum threshold is injected into the test command; it is not yet read from a finalized `decision_rules` schema.
- Draw candidate selection is injected as a deterministic test vector. The stored commitment uses a test-only encoding; production algorithm, canonical encoding, seed source, reveal timing and independent cryptographic replay remain unimplemented.
- The harness is not a production command service. It proves the stated SQLite transaction/command invariants in a single connection only.
- GitHub Actions #177 does not establish MySQL 8.4 behavior, transaction isolation, InnoDB locking, deadlock retry or concurrency.

### Historical model contradiction discovered before GD-05 approval

The current rule says that all rounds retain one common `voting_deadline`, while the multi-option tie procedure starts a new round after tally at/after that deadline. Under the tested command guard (`now < voting_deadline`), the new round cannot accept any further votes. The test records this contradiction explicitly; it does not silently extend the deadline or permit post-deadline voting.

This needs a model decision before the multi-round procedure can be considered operational:
- perform tie elimination and round advancement before the common deadline, leaving time for the next round; or
- assign a new deadline to each subsequent round (with a defined maximum extension); or
- retain one hard deadline but define a non-voting resolution procedure after it.

No option has been selected or implemented.

### Remaining command-level gates

- Formal Policy JSON schema and evaluator for eligibility/quorum by decision_type.
- A clear multi-round deadline rule.
- Production draw algorithm, canonical candidate serialization, seed commitment/reveal protocol and replay verifier.
- Draw/round state invariants against tampering and duplicate commands.
- MySQL 8.4 transaction tests, two-connection races, deadlock and retry behavior.


### GD-05 — decision options (resolved below)

The command probe proves the existing combination is not executable: round N+1 starts after tally at the common deadline, but the same deadline rejects every subsequent vote.

**Option A — deadline per round (recommended).**
- Each round has its own `opened_at` and `voting_deadline`.
- A new round receives a fresh, bounded voting window after the elimination draw.
- Store round history explicitly (candidate `GovernanceDecisionRound` table/entity) rather than overwriting the only Decision deadline.
- Define a maximum round count or overall decision hard deadline to prevent indefinite extension.
- Preserves the approved eliminate-one-and-revote procedure.

**Option B — one hard deadline for the whole Decision.**
- Keep the current single `voting_deadline` immutable across all rounds.
- At the deadline, no further voting is allowed.
- For a multi-option maximum tie, replace eliminate-and-revote with a direct `TIE_WINNER` draw among the tied maximum candidates.
- Avoids new round-deadline storage but changes the approved multi-option tie procedure.

This decision was subsequently approved as Option A; see the implementation and current model below.


### GD-05 — approved: independent bounded deadline per round

Approved decision: each GovernanceDecision round has its own immutable `opened_at` and `voting_deadline`, persisted in `governance_decision_rounds`. The Decision row mirrors the current round deadline for command lookup; the round table is the authoritative history. The electorate snapshot is reused unchanged; prior-round votes remain attached to their original round.

Boundaries adopted for the MVP:
- Maximum 10 rounds per Decision.
- At opening, calculate the overall hard deadline as 10 × the first round duration from the initial opened_at.
- Each subsequent round receives the same duration as round 1, capped at the overall hard deadline.
- No round can open if no positive voting window remains before the hard deadline.
- If round 10 ends with a multi-option maximum tie, resolve it with a final TIE_WINNER draw among tied candidates; do not create round 11.
- Every round's date interval is immutable; only its OPEN → CLOSED status and closed_at are updated.
- AuditEvent, draw, round closure/creation and Decision current-round/deadline update are one transaction.

The 10-round cap and derived hard deadline are MVP safeguards, not a claim that the platform's future policy engine has configurable values. SQLite command probes validate the model; MySQL 8.4 transaction/concurrency gates remain open.


### WorkLog correction review — relational closure probe\n\nA new test, `tests/sqlite_review_closure_relational_smoke.py`, derives the fixed-point dependency closure from actual SQLite derivative tables instead of a synthetic edge list. It exercises ContributionSource sibling expansion, WorkLogMeasurement, LedgerCorrection source/reversal/replacement legs, ContributionInputValue transient anchors, typed persistent lock insertion and overlap rejection. The fixture expects 26 persistent typed resources.\n\nGitHub Actions SQLite schema validation #206, run ID 50005532426, commit 34f13ef4b5e765d18f28fed06eb9dfadce333382: SUCCESS. This is SQLite relational evidence only; it does not establish InnoDB phantom protection, Project-anchor protocol, deadlock retry, or production command atomicity. See COR-CMD-034.\n\n\n### GD-05 — SQLite implementation evidence

Implemented in db/sqlite/schema.sql and tests/governance_decision_command_smoke.py:
- Added governance_decision_rounds with composite PK, immutable round dates, one-open-round partial UNIQUE index and one-way OPEN → CLOSED guard.
- Added overall_voting_deadline to GovernanceDecision; voting_deadline mirrors the current round.
- Enforced a 10-round MVP cap; overall deadline is 10 × first-round duration; subsequent rounds receive the same duration capped by the overall deadline.
- Updated semantic fixtures and GovernancePolicy approval fixture for the new required deadline field.
- Updated logical ER and MySQL physical model, command matrix, MySQL 8.4 test plan and correction register.

GitHub Actions #198, run ID 49920812565, commit 2a14d053881a3e337f2e485e5fe72dc6925120c5: SUCCESS. DDL execution, physical specification parity, UUID vectors, semantic smoke, GovernancePolicy command probes, GovernanceDecision command probes and ACL checks all passed.

This is SQLite validation only. MySQL 8.4 DDL compatibility, InnoDB locking, transactional races, concurrent advancement, deadlock recovery and production service implementation remain open.


### GD-05 — MySQL 8.4 candidate stage

A MySQL 8.4 patch candidate and dedicated integration workflow have been added:
- `db/mysql84/patches/0005_governance_decision_gd05.sql`;
- test-only predecessor fixture under `tests/mysql84/fixtures/`;
- separate-connection InnoDB probes for concurrent round advancement, concurrent vote versioning and close-vs-post-deadline vote;
- workflow `.github/workflows/mysql84-governance-gd05.yml`.

Important limitation: current numbered migrations 0001–0004 are SQLite; no canonical MySQL GovernanceDecision base DDL/dependency graph exists yet. The MySQL workflow therefore tests the GD-05 patch against an explicitly minimal predecessor fixture. It can establish MySQL 8.4 syntax and InnoDB locking behavior for the tested contract, but cannot yet certify the future full production schema. See COR-CMD-033.


### GD-05 — MySQL 8.4.13 InnoDB probe result

Dedicated GitHub Actions workflow `MySQL 8.4 GovernanceDecision GD-05`, run #2 / ID `50000806075`, code commit `b70ca97b64fd537fa99da9b30cf83247ad392e20`: SUCCESS on MySQL Server 8.4.13.

Verified:
- MySQL 8.4 executes the GD-05 patch DDL and enforces generated unique OPEN-round key.
- Two concurrent advancement transactions produce exactly one round transition.
- Two concurrent votes by the same participant serialize and produce versions 1 and 2 with one active version.
- Close-vs-vote at the exact round deadline leaves the Decision and round closed, with no post-deadline vote.
- A second OPEN round is rejected; round date updates and deletes are rejected.

This is genuine MySQL/InnoDB runtime evidence, but it is still isolated to the GD-05 patch contract and minimal predecessor fixture. It is not full-schema integration evidence and does not close the canonical MySQL base DDL gate.


### GD-05 — final MySQL 8.4.13 run

After adding a BEFORE INSERT trigger requiring every round to be created OPEN and correcting its SQL delimiter, GitHub Actions workflow run #6 / ID 50001368697, commit c04f1818111e5588ffab96c2bee446258b2fa8da, passed on MySQL 8.4.13. The run confirms DDL, concurrent advance, concurrent vote versioning and close-vs-post-deadline vote. It also exercises second-open-round rejection, direct CLOSED insertion rejection, immutable dates and no-delete history. Earlier runs #4/#5 failed on the delimiter defect; #6 is the corrected pass.


### GD-05 — MySQL 8.4 / InnoDB isolated execution evidence

Dedicated workflow `.github/workflows/mysql84-governance-gd05.yml`, run #2 / ID `50000806075`, tested commit `b70ca97b64fd537fa99da9b30cf83247ad392e20`: SUCCESS.
- Concurrent round advancement is serialized; one of two transactions advances, the other is rejected.
- Concurrent vote versioning creates versions 1 and 2 with one active version.
- Closing at the exact deadline prevents a post-deadline vote from persisting.
- At most one OPEN round is enforced; round date mutation and deletion are rejected.

This is actual MySQL 8.4 / InnoDB execution with independent connections, but it uses a minimal test-only predecessor table. Full canonical GovernanceDecision production DDL integration, production command service, lock dependency closure, deadlock retry and AuditEvent failure rollback are still open. COR-CMD-033 records the boundary.
