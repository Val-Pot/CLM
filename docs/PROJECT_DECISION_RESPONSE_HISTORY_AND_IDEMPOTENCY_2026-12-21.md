# ProjectDecision Response History and Request Idempotency — SQLite Design Decision

**Status:** Proposed canonical design for the next SQLite implementation tranche  
**Date:** 2026-12-21  
**Scope:** SQLite CI reference only. No MySQL DDL, migrations, production concurrency or transport behavior is authorized by this document.

## 1. Decision

Persist participant responses as an append-only history, while retaining `project_decision_participants` as the current-state projection. Persist request idempotency separately as a command receipt containing a canonical request fingerprint and the exact terminal application response.

These records represent different facts and must not be combined:
- **Response history** records a domain fact: a participant expressed an outcome for a ProjectDecision at a particular time.
- **Idempotency receipt** records a command protocol fact: a caller-scoped request key was consumed for a specific command and its terminal result is replayable.

The current-state projection update, response-history insert, audit event and idempotency receipt must commit or roll back in the same SQLite UnitOfWork.

## 2. Retain the current-state projection

`project_decision_participants` remains the fast current-state projection and stable subject for own-row authorization.

- `acknowledgement_status` remains the current outcome.
- `acknowledged_at` remains the **first response timestamp**. Never reinterpret it as last-modified time.
- `comment` remains the current/latest comment projection, not the history record.

A change from ACKNOWLEDGED to DISAGREED updates current state/comment, preserves `acknowledged_at`, and appends a new history event.

## 3. New canonical records

### 3.1 `project_decision_participant_responses`

Append-only response events with these logical fields:

| Field | Meaning |
|---|---|
| `response_id` | UUIDv7 primary identifier |
| `project_id` | Project scope, repeated for composite FK/isolation |
| `project_decision_id` | Decision whose response is recorded |
| `project_decision_participant_id` | Exact participant snapshot row being answered |
| `outcome` | ACKNOWLEDGED or DISAGREED |
| `comment` | Nullable; mandatory and non-blank for DISAGREED |
| `responded_by_user_id` | Authenticated actor derived by the server |
| `occurred_at` | Server-controlled UTC timestamp |
| `supersedes_response_id` | Nullable prior event for this same participant row |

Rules:
1. Each accepted change in current outcome creates exactly one history row.
2. A same-outcome retry creates no history row.
3. An outcome change appends a new row linked to the immediately previous event by `supersedes_response_id`.
4. The first event has a null supersedes pointer.
5. The participant row pins the decision and participant; Project/decision/participant consistency is enforced by composite foreign keys and repository validation.
6. NOT_REQUIRED is terminal and cannot acquire a response.
7. No update/delete API is exposed. Correction is another event, not mutation of history.
8. Current projection, history insert and audit append share one transaction.

Use a uniqueness constraint/index so a history event has at most one direct successor. The adapter and contracts must ensure the predecessor belongs to the same participant row. Cross-row invariants not expressible as SQLite CHECK constraints belong in repository transaction logic (optional triggers only where they clarify rather than duplicate domain policy).

### 3.2 `command_idempotency_receipts`

Append-only successful-command receipts with these logical fields:

| Field | Meaning |
|---|---|
| `receipt_id` | UUIDv7 primary identifier |
| `project_id` | Project scope |
| `actor_user_id` | Authenticated actor, never payload-supplied |
| `command_name` | Exact allow-listed command name |
| `idempotency_key` | Opaque caller key, normalized and length-bounded |
| `request_hash` | SHA-256 of canonical semantic request |
| `state` | Initially only COMPLETED |
| `response_json` | Canonical serialized terminal application result |
| `created_at` | Server-controlled UTC timestamp |
| `completed_at` | Server-controlled UTC timestamp |

Unique scope: **(project_id, actor_user_id, command_name, idempotency_key)**. Do not use a globally unique key. The same caller key may be used independently by another actor, Project or command without collision or disclosure.

Request hash includes normalized business payload and Project scope. It excludes transport-only metadata, the idempotency key, access token, client timestamp and network details. Canonicalization must define stable object-key ordering, explicit nulls, canonical UUID encoding and prohibit ambiguous floating-point values.

Receipt behavior:
- No receipt + valid request: run command; write business state, history, audit and COMPLETED receipt atomically.
- Existing receipt + identical hash: return the stored result exactly; no business mutation, response event or audit append.
- Existing receipt + different hash: reject with `IDEMPOTENCY_KEY_REUSED`; do not disclose the stored result.
- Receipt lookup is scoped to Project + trusted actor + exact command + key.
- Validation, authorization, NOT_FOUND and retryable state failures are not cached in the first tranche. Write receipts only for successful terminal results.
- Unexpected exceptions roll back the business mutation, history, audit and receipt together.
- Receipt replay must happen only after trusted identity resolution and current permission/own-subject authorization. It must never bypass revoked access.

The first SQLite implementation relies on its existing single-writer transaction semantics. It must not claim distributed production locking or MySQL behavior.

## 4. Command boundary contract

Add idempotency metadata to the trusted CommandRequest envelope, not the business payload. The transport supplies only the opaque key; the server derives actor and Project. Actor ID, role and permission are never accepted from client fields.

For `project.decision.acknowledge`:
1. Validate exact business payload shape/types.
2. Resolve trusted actor and apply current command permission.
3. Resolve participant row and apply the own-subject guard.
4. Compute canonical semantic request hash.
5. Look up receipt in the active UnitOfWork.
6. On matching receipt, return the stored result without handler side effects.
7. Otherwise run the handler; append response history when outcome changes; append audit; persist receipt before commit.

Implement receipt handling as a Command Layer pipeline capability after this vertical slice proves the contract. Do not copy receipt SQL into handlers. Retain the handler's same-state no-op as a domain safeguard, but distinguish it from request-key idempotency.

## 5. Domain ports

Extend `ProjectDecisionRepository` with narrowly named methods to append a response event, fetch the latest response event for one participant row, and read history scoped to a participant row/ProjectDecision.

Introduce a separate `CommandIdempotencyRepository` port with only `find_receipt(Project, actor, command, key)` and `append_completed_receipt(record)`. No update/delete methods.

Read-only history projections use a read repository interface and read-only session. Both write-side ports are available only through the transaction-bound write bundle. Application code must not issue SQL, consume driver rows or own receipt serialization.

## 6. Error and response semantics

| Condition | Result |
|---|---|
| First accepted acknowledgement | State change + history + audit + receipt |
| Same key and same semantic request | Stored result; no additional events/audit |
| Same key and different semantic request | `IDEMPOTENCY_KEY_REUSED` |
| New key and same outcome | Domain no-op; receipt only |
| New key and opposite outcome | New linked history event; projection update; audit + receipt |
| DISAGREED without non-blank comment | `INVALID_REQUEST`; no receipt |
| NOT_REQUIRED participant | `STATE_CONFLICT`; no receipt |
| Actor is not subject of participant row | `FORBIDDEN`; no receipt |
| Receipt outside current actor/Project/command scope | Not found in this scope; no disclosure |

Persist only stable application response data. Never store exceptions, stack traces, HTTP headers, tokens or secrets.

## 7. Schema constraints and indexes

SQLite implementation must provide:
- primary keys for response and receipt IDs;
- foreign keys keeping response Project, decision and participant row consistent;
- index on `(project_decision_participant_id, occurred_at, response_id)`;
- unique index on `(project_id, actor_user_id, command_name, idempotency_key)`;
- length bounds for key and command name;
- CHECK constraints for outcomes and receipt state;
- RESTRICT semantics for deletion of referenced decisions, participant rows and actors; no cascading deletion of accepted history/receipts.

For composite foreign keys, add/verify matching UNIQUE keys on referenced parent column combinations.

## 8. Acceptance tests

Implement one coherent SQLite contract suite covering:
1. First response creates one history event, changes projection, appends one audit event and stores one receipt.
2. Same key + same payload returns a canonically identical stored result and changes no row counts.
3. Same key + changed outcome/comment returns `IDEMPOTENCY_KEY_REUSED` and changes no row counts.
4. New key + same outcome writes a receipt but no new history/audit event.
5. New key + opposite outcome creates a second linked event and preserves first-response timestamp.
6. History has deterministic ordering and exposes actor, outcome, comment and time.
7. History cannot be attached to another participant row, decision or Project.
8. NOT_REQUIRED, inactive/left participant and non-own subject cannot create response events.
9. Permission revocation after original command prevents replay bypass.
10. A receipt is not visible across actors, Projects or command names.
11. Reusing a key with a different semantic request is rejected.
12. Injected failure at each write boundary rolls back business mutation, history, audit and receipt.
13. SQLite retry/concurrency contract produces one accepted response event and one receipt.
14. Existing create/list and supersession contracts remain green.

## 9. Additive migration sequence

1. Add SQLite DDL for both records and indexes; preserve existing tables/columns.
2. Add repository ports and SQLite write/read adapter implementations.
3. Add CommandRequest envelope metadata and canonical request hashing.
4. Integrate acknowledgement with the receipt boundary.
5. Run new contracts and the complete SQLite validation workflow.
6. Verify canonical schema/fixture parity; no TEMP table may be needed.
7. Record the scope limitation: SQLite CI only; no MySQL work.

All tables are additive. Existing current-state participant rows remain readable without backfill. Do not fabricate pre-feature history from current-state values; history begins with the first response mutation processed by the new command.

## 10. Explicit non-goals

- MySQL DDL, migrations, adapter, engine or concurrency tests.
- Production idempotency guarantees across distributed workers/services.
- Receipt expiry/deletion in the initial tranche.
- Caching validation or authorization failures.
- Generalizing idempotency to every command before this vertical slice is proven.
- Editing historical events or reconstructing unavailable history.
- Changing the meaning of `acknowledged_at`.

## 11. Completion definition

Complete only when the canonical SQLite schema contains both durable records; Command Layer receipt lookup/write uses the same UnitOfWork; acknowledgement updates current projection and appends history atomically; all acceptance tests pass; and the complete SQLite validation workflow passes. Until then this is a design target, not implemented functionality.