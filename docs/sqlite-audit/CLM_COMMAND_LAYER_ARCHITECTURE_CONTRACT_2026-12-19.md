# CLM Command Layer — architecture contract

**Date:** 2026-12-19  
**Status:** ARCHITECTURE BASELINE / PROPOSAL — not runtime implementation and not Physical ER approval  
**Scope:** server-side command boundary, transaction ownership, authorization, Project serialization, domain invariants, audit and delivery adapters.

## 1. Purpose and placement

The Command Layer is the only permitted application write boundary for CLM business state. HTTP/Web, MCP, messaging and future clients are delivery adapters; they authenticate/parse requests and call named commands. They do not contain business rules, write SQL directly, or independently implement transaction/locking logic.

Proposed logical path:

`Web / MCP / other adapter → Application Command Handler → Authorization Guard → Unit of Work / Transaction → Project Serialization + PT-03 Lock Coordinator → Domain Command Logic → Repositories → AuditEvent → Commit`

This is a logical responsibility map, not a commitment to a specific framework, language, deployment topology or package layout.

## 2. Responsibilities

### 2.1 Delivery adapters
- Authenticate the caller or validate a trusted service identity.
- Parse and validate transport shape and size limits.
- Pass a typed command request plus authenticated actor context.
- Return a stable command result/error envelope.
- Never accept caller-supplied actor identity as authoritative.
- Never write business tables or call repositories directly.

### 2.2 Command handler
- One named business operation per handler.
- Own the orchestration of authorization, transaction, lock acquisition, invariant checks, writes and audit.
- Be the only entry point exposed to adapters.
- Call shared services; no handler-specific alternative transaction/lock path.
- Keep read/query operations separate from write commands.

### 2.3 Authorization guard
- Resolve actor User, active ProjectParticipant, active membership/role assignments and valid delegation from server-side state.
- Evaluate the exact permission code and scope from the versioned ACL manifest.
- Apply conflict/self-action guards at command execution time, not only when assigning work.
- Deny by default for unknown permissions, missing scope, expired/revoked delegation or inconsistent actor identity.
- Do not infer permission from UI visibility or a client-provided role.
- Allocation-specific permissions are not invented here. Until the ACL matrix defines them, Allocation mutation authorization remains an explicit unresolved design item; it must not silently inherit an unrelated permission.

### 2.4 Unit of Work / transaction manager
- One command owns one database transaction unless a documented multi-Project operation explicitly requires a different protocol.
- Repositories receive the active transaction/connection; they do not start, commit or independently retry transactions.
- Any failure before commit rolls back all business rows, audit rows and idempotency result state.
- Deadlock/lock timeout retry, if enabled, retries the complete command from transaction start with bounded attempts and fresh reads. Never retry an individual statement.
- External network calls, notifications and file operations do not occur inside a retryable transaction. Use an outbox only after its contract is designed and admitted.

### 2.5 Project serialization and lock coordinator
- Every Project-scoped write command acquires the Project row using `SELECT ... FOR UPDATE` as its first business lock.
- Cross-Project commands acquire all Project anchors in ascending canonical BINARY(16) project_id order before child locks.
- Acquire any additional typed resources in the established global order: ContributionInput → ContributionInputValue → WorkLog → MeasurementRecord → VerificationRecord → Acceptance → Contribution → ContributionValuation → LedgerEntry, sorted by canonical BINARY(16) within each type.
- A command may skip unused resource classes but may not later acquire an earlier class after a later class has been acquired.
- The coordinator gathers/deduplicates the complete lock set before acquiring locks of a given type. Do not interleave same-type locks in a way that violates sorted order.
- After locks, use current/locking reads for mutable predicates and aggregate totals. Do not base a concurrency-sensitive decision on a stale consistent snapshot opened before the Project anchor.
- Check persistent WorkLogCorrection locks after the Project anchor and relevant typed locks, before mutation.
- Allocation and AllocationLine are not added to persistent typed lock resources. Their writes and aggregate checks serialize through Project anchor and exact existing Input/InputValue locks.

### 2.6 Domain logic and repositories
- Domain logic expresses named predicates and state transitions without transport concerns.
- Repositories perform parameterized persistence through the active Unit of Work.
- Repositories are not public adapter APIs and must not be called without an authorized command context.
- Direct SQL writes by application principals are prohibited. Production database grants must restrict business-table DML to the command service principal or a tightly controlled migration/maintenance principal. Exact MySQL grants are a later deployment/DDL artifact and are not asserted here.

### 2.7 Audit
- Required AuditEvent is appended in the same transaction as the business mutation.
- Actor comes from authenticated server context, not request body.
- Audit object, project, action, result and correlation references are generated/validated by command logic.
- Failed commands do not leave success audit events.
- Existing append-only AuditEvent semantics are preserved.

## 3. Standard command lifecycle

1. Validate transport-independent request shape, required fields and canonical identifiers.
2. Establish trusted actor context.
3. Begin transaction.
4. Acquire Project anchor(s) first.
5. Resolve actor membership/role/delegation and evaluate exact permission/scope; re-check conflict guards.
6. Gather complete typed resource lock set and acquire locks in canonical order.
7. Check active persistent review locks and command-specific review context.
8. Read current state and evaluate all local, cross-row, aggregate, lifecycle and provenance invariants.
9. Apply state changes through repositories.
10. Append mandatory AuditEvent and persist idempotency outcome if the command contract requires it.
11. Commit.
12. Map domain/constraint/conflict failures to stable external error codes without exposing SQL internals.

Authorization reads that require Project-scoped consistency happen after Project anchor. Authentication itself necessarily precedes database transaction; authenticated actor identity is carried into the command and then resolved against current database authorization state.

## 4. Idempotency and retry contract

- Idempotency is command-specific; do not add a universal idempotency table without a product decision.
- Where an existing request token is defined, its uniqueness scope, retention and payload-equivalence fields must be specified by that command.
- A repeated identical request returns the prior committed result; the same token with a different semantic payload is a conflict.
- An uncommitted attempt leaves no durable success marker.
- Retryable infrastructure failures restart the entire transaction and all authorization/lock/current-read checks.
- Business conflicts, permission denial, stale expected version and invariant failures are not automatically retried.

## 5. Error taxonomy (stable external contract)

| Code family | Meaning | Retry |
|---|---|---|
| INVALID_REQUEST | Malformed/missing/invalid canonical input | No |
| NOT_FOUND | Object not found or not visible under the applicable disclosure policy | No |
| FORBIDDEN | Permission, scope, actor or conflict guard denied | No |
| STATE_CONFLICT | Stale version, illegal lifecycle transition, idempotency payload conflict | No |
| DOMAIN_INVARIANT | P1/P2/P3, provenance, same-Project, agreement or review predicate failed | No |
| REVIEW_LOCKED | Active WorkLogCorrection lock prevents ordinary mutation | No, unless user resolves review |
| CONCURRENCY_RETRY_EXHAUSTED | Bounded whole-command retries exhausted | Caller may retry later |
| INTERNAL_ERROR | Unexpected failure; internal SQL details stay in server logs | Policy-specific |

Exact response body, HTTP mapping and MCP error representation are adapter contracts and remain to be specified.

## 6. Initial command catalogue and ownership

This table records command responsibilities without inventing permissions or unresolved business rules.

| Command family | Named operation | Permission source | Transaction / invariant ownership |
|---|---|---|---|
| Project lifecycle | Existing Project transition operations | Existing Project lifecycle ACL and guards | Project anchor; transition graph; decision basis; append-only transition/audit |
| Allocation | Create DRAFT, mutate DRAFT lines, confirm, supersede, withdraw | **OPEN** — ACL matrix must define exact permission/actor rules | Project anchor; Input/InputValue locks; P1; correction review exclusion/remediation |
| Contribution recognition | Recognize new Contribution, replace with successor, withdraw | Existing `contribution.recognize` | Project anchor; Input/InputValue then later typed locks; rule/Acceptance/provenance; P2+P3; audit |
| Contribution status | Activate/supersede/withdraw as part of recognition lifecycle | Existing `contribution.recognize` where applicable; exact operation semantics to confirm | Recompute active P2/P3 totals atomically |
| WorkLogCorrection | Open review, assign/reassign Reviewer, record decisions, remediate allocation impact, close | Existing review permissions and CO-02/assignment guards | Project anchor; full PT-03 closure; persistent locks; immutable audit; atomic close |
| Valuation | Create/revise/withdraw valuation | Existing `valuation.create` | Project anchor; Contribution/Valuation order; FULL profile and rule consistency |

No new permission code is established by this architecture document. Allocation ACL remains an explicit gap.

## 7. PD-12 command decomposition

### Allocation
- `allocation.create_draft`: validate WorkItem/AgreementVersion/Rule scope, enabled rule, role and unit/currency, positive total and version identity.
- `allocation.draft_line.add|replace|remove`: only while parent is DRAFT; exact InputValue binding and P1 checked against the proposed complete line set.
- `allocation.confirm`: repeat every predicate under locks; check P1 and optional equality; ensure no active Correction review locks; confirm atomically.
- `allocation.supersede` / `allocation.withdraw`: preserve old version; enforce same Project/WorkItem lineage; correction-linked remediation requires the exact prior impact_detected decision.

These are internal operation names for design discussion, not approved public API names or permission codes.

### Contribution recognition
- `contribution.recognize`: accept one complete immutable Contribution + ContributionSource set as a single command.
- `contribution.replace`: create successor Contribution and full new Source set, then supersede predecessor atomically.
- `contribution.withdraw`: withdraw with mandatory reason and audit.
- The command must validate source Input/Participant/Project/Type, exact InputValue, exact AllocationLine when present, source role/unit/currency and Acceptance/rule gates.
- P2 and P3 are independent and must be checked together after all relevant locks using active Contribution membership and exact decimal arithmetic.

No partial Source-set writes are exposed as independent commands.

## 8. Atomicity, consistency and concurrency requirements

- Allocation version status transition and successor creation/confirmation are atomic where the operation is a replacement.
- Contribution successor creation, complete Source set insertion, predecessor status change and AuditEvent are atomic.
- P2/P3 must be evaluated from the same transaction state under the shared Project anchor.
- WorkLogCorrection discovery, decision, remediation and close use the same Project serialization anchor as ordinary Allocation/recognition writes.
- A correction remediation exception is narrow and tied to the same open Correction and discovered line with an impact_detected decision.
- Direct DML bypass is a production security defect, not a supported alternate write path.
- MySQL 8.4 two-session tests are required before claiming race safety. SQLite BEGIN IMMEDIATE or predicate tests do not prove InnoDB behavior.

## 9. Explicit unresolved design questions

1. Allocation command ACL: exact permission code(s), allowed roles/actor, approval/party-confirmation semantics, delegation and audit actions. Do not infer from `contribution.recognize`.
2. Allocation draft ownership/edit rights and whether a draft is visible to all Agreement parties.
3. Exact Allocation idempotency keys and retry scope.
4. Whether command service is a module inside the existing PHP monolith, a separate service, or another deployment unit. The architecture contract is deployment-neutral.
5. Runtime language/driver implementation of BINARY(16) UUID codec and exact decimal type.
6. Database principals/grants and deployment model needed to enforce no direct writes.
7. Outbox/notification delivery requirements and whether any command emits external side effects.
8. Stable public API/MCP command names and error envelope.

## 10. Implementation and verification sequence

1. Owner review of this architecture boundary and unresolved decisions.
2. Resolve Allocation ACL and command actor/approval semantics using the existing ACL/Decision Register process.
3. Select runtime packaging and database transaction adapter; reuse the approved UUID codec and exact decimal rules.
4. Implement transaction/Project-anchor/lock coordinator and unit tests independent of business commands.
5. Implement Allocation commands and P1 tests.
6. Implement Contribution recognition commands and combined P2/P3 tests.
7. Integrate WorkLogCorrection allocation impact and remediation.
8. Add ACL and direct-write-denial tests.
9. Only after explicit authorization, run MySQL 8.4 installation and two-session concurrency tests.
10. Reconcile implementation against Physical ER; no DDL/migration work before explicit Physical ER approval.


## 11. Registered command boundary (CI reference)

The Python CI reference core now includes:
- `CommandRequest`: transport-independent command name, Project ID and payload. Trusted `ActorContext` is supplied separately by the adapter boundary.
- `CommandDefinition`: server-owned command name, fixed permission code, complete lock-plan resolver and handler. The caller cannot select the permission code.
- `CommandRegistry`: explicit allow-list; duplicate names are rejected and registration is frozen before dispatch.
- `CommandDispatcher`: resolves only registered definitions and sends execution through the shared `CommandExecutionPipeline`, supplying the registry-owned permission, lock plan and handler together with shared authorization, lock-backend and audit adapters.

The request payload is untrusted input. Fields that resemble authorization metadata do not change the registered permission or trusted actor. The dispatcher does not expose repositories or a second transaction path.

This reference implementation does not itself enforce production adapter routing or database privileges. Production Web/MCP adapters must be wired exclusively to the dispatcher, and direct-write denial remains a separate deployment/database control. No business command catalogue is registered as production functionality by these tests; test definitions are ephemeral fixtures.



## 12. Repository and Unit of Work contract (CI reference)

The Python CI reference core now enforces a narrow persistence boundary:
- `SQLiteUnitOfWork` owns the single command transaction and exposes only active-transaction statement methods (`execute`, `executemany`) to application code.
- Transaction completion is performed by the command runner/pipeline. The UoW does not expose public `connection`, `commit` or `rollback` methods to handlers or repositories.
- `UnitOfWorkRepository` accepts only an active UoW and delegates parameterized statements through it. It does not open, commit, roll back or retry transactions.
- An inactive UoW is rejected at repository construction and statement execution is rejected after transaction completion.
- Exceptions before command completion cause the UoW to roll back all writes made through repositories, including audit writes performed in the same transaction.

The private Python implementation members are test-reference encapsulation, not a security boundary against hostile in-process code. Production enforcement still depends on module/API boundaries, controlled database connection ownership, and database privileges. The production adapter must not expose the raw connection to handlers or repositories. SQLite tests establish only this application contract, not MySQL/InnoDB lock or transaction behavior.


## 13. Explicit read and write repository contracts (CI reference)

The CI reference implementation separates repository capabilities:
- `ReadRepository` is constructed with an active Unit of Work and exposes read-oriented `fetch_one` / `fetch_all` methods. It has no write convenience methods.
- `WriteRepository` requires a `CommandExecutionContext`, which is created by the shared pipeline only after Project serialization and authorization have succeeded. It exposes `execute_write` / `executemany_write` for parameterized mutations and inherits the read methods.
- Both repository types use the same active Unit of Work. Neither starts, commits, rolls back, retries, nor exposes the raw database connection.
- Repository failures propagate to the command boundary; the command transaction owns rollback. A command must not split business writes and audit writes across separate Unit of Work instances.

The separation is an application contract, not a sandbox against hostile in-process Python: Python code with direct access to the UoW or database connection can still bypass conventions. The production implementation must keep connection ownership inside the transaction adapter, expose repositories only to command handlers, and use database principals/grants to deny direct business-table writes from delivery adapters and unrelated application components. SQL read/write intent is not cryptographically enforced by these CI reference classes.

Tests cover active-UoW requirements, command-context requirement for write repositories, read/write capability separation, absence of transaction lifecycle methods, and rollback after repository failure. They do not prove production authorization or MySQL/InnoDB concurrency behavior.


## 14. Command access boundary and query separation (CI reference)

The CI reference adds two explicit boundaries:
- `CommandExecutionContext` carries an internal capability marker issued only by `CommandExecutionPipeline`. `WriteRepository` rejects a context constructed directly by a caller and requires an active pipeline-issued context.
- `CommandEndpoint` is the delivery-facing façade. Its public operation is `handle(request, actor)`; the database connection and dispatcher are retained as private implementation details. Delivery adapters are not given repositories, a Unit of Work or a raw connection.

This marker and Python private-member convention are not security controls against hostile code executing in the same process. Their purpose is to make the intended application path explicit and testable. Production must enforce the boundary through dependency injection/module visibility, connection ownership, service identity and database grants. A delivery process must not possess credentials that allow direct business-table DML.

Read/query operations remain separate from state-changing commands:
- Query endpoints must expose named read operations and read-only result contracts; they must not invoke command handlers as a shortcut or receive write repositories.
- State-changing operations must be registered in the command allow-list and dispatched through the shared pipeline.
- This CI stage does not introduce a query execution framework or claim SQL-level read-only enforcement. A production query adapter and its database read-only principal require a separate design decision and verification.

Tests now reject forged command contexts, demonstrate write access from an authorized pipeline handler, verify rollback on handler failure, and exercise the delivery-facing endpoint without exposing a public connection/dispatcher/repository/UoW attribute. These tests validate application wiring conventions only; they do not prove isolation from hostile in-process code or MySQL privilege enforcement.


**Current implementation status (2026-12-19):** a CI-only Python reference core exists under `tools/command_layer/` with UUIDv7 validation, stable error taxonomy, Unit of Work boundary, explicit read/write repository contracts, ordered lock-plan/coordinator contract, deny-by-default authorization evaluator and shared command execution pipeline. The pipeline orders Project anchors → server-resolved authorization → typed locks → handler → audit → commit; authorization denial and audit failure roll back and prevent later stages. Contract tests run through the repository CI workflow. This is not the production Command Layer and does not prove MySQL/InnoDB concurrency behavior. No MySQL DDL or migrations are created or approved by this work.

## 15. In-transaction target resolution and pipeline error boundary (CI reference)

A review of the ProjectDecision mutation fixture found that the own-subject resolver had been called by the dispatcher before the Unit of Work began. This could make a target identity decision from a read outside the command transaction and before the Project serialization anchor.

The CI reference now routes server-owned subject/object resolvers into the shared CommandExecutionPipeline. Their callbacks receive the active Unit of Work, trusted ActorContext and Project ID. They execute after Project anchor acquisition and before authorization evaluation. The own-subject target is therefore resolved from the same transaction context used by the command, and the guard compares it with the actor's current active ProjectParticipant identity.

Unexpected failures from lock-backend creation/acquisition, subject/object resolution, authorization resolution, handler or audit writer are normalized to INTERNAL_ERROR; an intentional CommandError retains its stable code. The Unit of Work rolls back on either failure path. Tests verify resolver ordering and transaction activity, and that internal adapter exception text is not exposed in the stable error message.

The ProjectDecision CI fixture no longer creates permission grants while invoking a command. Its grant map is populated explicitly by test setup; denial tests remove the relevant grant and verify that the mutation path does not recreate it. This is a fixture-level exact-grant check, not the production role/permission seed validator.

The two temporary tables ci_response_history and ci_request_idempotency remain connection-local CI fixtures. They are not canonical SQLite schema additions, MySQL tables, migration proposals, or decisions about production retention/indexing. They exist to test the approved behavior that requires response history and request-level idempotency. Physical persistence remains a separate design task.
