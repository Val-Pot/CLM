# ProjectDecision acknowledgement and supersession — approved domain contract

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** USER_APPROVED — accepted by the project owner on 2026-12-19  
**Scope:** Domain semantics for acknowledgement/disagreement and supersession. This approval does not authorize production adapters, MySQL DDL/migrations, or claims of concurrency safety.

## 1. Acknowledgement and disagreement

### 1.1 Actors and scope

- Permission: `project.decision.acknowledge`.
- The command may act only on the acting user's own `ProjectDecisionParticipant` row.
- It does not constitute a vote, alter `ProjectDecision.decision_text`, or alter another participant's row.
- Project scope, active membership and trusted actor checks remain mandatory.

### 1.2 Status transitions

Stored statuses remain `NOT_REQUIRED`, `PENDING`, `ACKNOWLEDGED`, `DISAGREED`.

- `NOT_REQUIRED` is terminal and non-actionable.
- The first response is allowed only from `PENDING`, producing either `ACKNOWLEDGED` or `DISAGREED`.
- A participant may subsequently change their position to the opposite terminal outcome. This is a new historical action; it must not erase the previous response from the audit history.
- Repeating the currently recorded outcome is an idempotent success and creates no duplicate business write or AuditEvent.
- A request for the opposite outcome is not treated as a duplicate. It is a new position-change action and must be recorded with history.
- No transition to `PENDING` is supported in MVP.

The initial transition rule and the later-change rule are intentionally distinct: the first response is one-way out of `PENDING`; a subsequent change is an explicit new action, not a retry or an edit of the prior historical event.

### 1.3 Comment

- A comment is mandatory for `DISAGREED`.
- A comment is optional for `ACKNOWLEDGED`.
- A comment belongs to the individual response action. It must not overwrite the comment/history of an earlier action.
- The existing nullable participant-level comment field is not, by itself, sufficient to represent an unlimited history of response comments. The CI reference must preserve action history in its event/test model; any additional physical history structure requires a separate physical-design change.

### 1.4 Timestamps

- `acknowledged_at` is set when the participant first leaves `PENDING` for either `ACKNOWLEDGED` or `DISAGREED`.
- Same-outcome retries do not change it.
- A later change of position does not reset it. The time of each subsequent action is represented by that action's history/audit record.
- Existing nullability invariant remains: non-NULL for `ACKNOWLEDGED`/`DISAGREED`; NULL for `NOT_REQUIRED`/`PENDING`.

### 1.5 Audit and idempotency

- First `ACKNOWLEDGED` action: `PROJECT_DECISION_ACKNOWLEDGED`.
- First `DISAGREED` action: `PROJECT_DECISION_DISAGREED`.
- A later change to either outcome emits the corresponding outcome event and preserves the previous event.
- A same-outcome retry emits no additional AuditEvent.
- Each accepted action and its business effect are atomic in one command transaction.
- Request-level idempotency key is required to deduplicate delivery/retry of the same request across process restarts. The key is scoped to actor, command and target ProjectDecisionParticipant. Reuse with a different request payload must be rejected as an idempotency conflict.
- Exact key retention duration and storage implementation remain implementation-level details to be specified before a real adapter/runtime is built; they do not change the approved domain behavior.

## 2. Supersession

### 2.1 Successor cardinality and current decision

- A ProjectDecision may have at most one immediate successor.
- Supersession therefore forms a linear chain, e.g. `D1 → D2 → D3`; branching is prohibited.
- The effective/current decision is the terminal decision in the chain: a decision that has no successor.
- Currentness is derived from the chain, not from creation timestamp, maximum ID, or a separately mutable `is_current` flag.

### 2.2 Eligible predecessor

- Only the current/effective ProjectDecision may be superseded.
- Acknowledgement status does not prevent supersession. Pending, acknowledged or disagreed participant responses do not by themselves block creation of a successor.
- A new decision is created; the predecessor's content and participant snapshot remain immutable.

### 2.3 Participant snapshot

- The successor receives a new participant snapshot based on the active Project participants at the time the successor is created.
- The predecessor's snapshot is not copied, edited, or retroactively synchronized.
- The new snapshot is created atomically with the successor ProjectDecision.

### 2.4 Chain integrity

- Self-supersession is prohibited.
- A successor must refer to an existing predecessor in the same Project.
- The new link must not create a cycle or a second successor for the same predecessor.
- Validation must inspect the chain, not merely compare the two IDs.
- The Project serialization anchor is used by the command contract to serialize concurrent supersession attempts. The final uniqueness/cycle guarantee must later be verified with multi-session MySQL 8.4 tests.
- The accepted single-successor rule makes a unique-successor constraint a valid future physical-design requirement. It does not authorize adding DDL in this CI phase.

### 2.5 Audit

- Supersession is recorded by the AuditEvent for creation of the successor, with the predecessor ID in the event context.
- No separate mutation event is emitted against the predecessor because the predecessor is not modified.
- Successor creation, participant snapshot and audit record are atomic.

## 3. CI implementation boundary

The approved semantics may now be translated into Python CI reference contracts and tests. The first increment should cover:

1. acknowledgement: initial ACK and DISAGREED, NOT_REQUIRED denial, own-row authorization, required disagreement comment, same-outcome retry, opposite-outcome change with preserved event history, timestamp invariants, idempotency conflict and transaction/audit atomicity;
2. supersession: linear successor creation, second successor rejection, non-current predecessor rejection, cross-Project/self/cycle rejection, new participant snapshot, immutable predecessor and atomic audit;
3. deterministic SQLite tests for functional contracts, followed by MySQL 8.4 multi-session tests for concurrent successor uniqueness and other InnoDB-sensitive guarantees.

The CI reference must not be described as production runtime or as proof of MySQL concurrency safety.

## 4. Explicit non-authorization

This approval does not authorize:
- MySQL DDL, migrations, or changes to the canonical physical model;
- production Web/MCP adapters or authentication implementation;
- role/permission seed changes;
- claims that SQLite proves InnoDB locking or concurrency behavior.

## 5. Decision provenance

The project owner explicitly accepted all proposed Acknowledgement (A-01…A-09) and Supersession (S-01…S-06) recommendations in the conversation dated 2026-12-19. Where the initial-transition rule and later position-change rule might appear inconsistent, §1.2 defines their combined interpretation: first response exits PENDING; a later opposite response is a separately recorded action.
