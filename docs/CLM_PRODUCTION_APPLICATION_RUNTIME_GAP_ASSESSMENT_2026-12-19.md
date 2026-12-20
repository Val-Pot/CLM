# CLM Production Application Runtime — Gap Assessment and Implementation Boundary

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** Persistence-neutral Stage A completed; SQLite CI request/response serialization boundary tests passed through the official MCP SDK. Production-runtime stages are deferred and outside the current work scope.  
**Basis:** Current repository tree and CI reference implementations

## 1. Purpose

This document records the concrete gap between the existing CI/reference Command Layer, Query Layer and MCP adapter tests, and a production application runtime backed by MySQL 8.4.

It is not a claim that the current Python code is production-ready. It does not select an HTTP framework, MySQL driver, dependency-injection container, OAuth provider, deployment topology or production MCP tool catalogue. It authorizes no schema or migration changes.

## 2. Verified repository baseline

The current branch contains:

- `tools/command_layer/core.py`: CI reference command pipeline, SQLiteUnitOfWork, ActorContext, authorization guard, lock plan/coordinator, command registry/dispatcher/endpoint.
- `tools/command_layer/query.py`: CI reference query registry/dispatcher/endpoint, SQLite read-only session and read repository.
- `tools/command_layer/repositories.py`: CI reference repository wrappers over SQLiteUnitOfWork.
- `tools/command_layer/adapters.py`: in-process Web/MCP adapter fixtures.
- `tools/mcp_server/ci_server.py`: CI-only official-SDK MCP and ASGI authentication fixtures.
- MySQL 8.4 SQL migrations/patches and service-backed test fixtures.
- Contract documents for MCP/application binding, transport boundary, identity boundary, and the CI command/query catalogue.

The existing CI workflow has passing protocol and application contract tests. Those tests establish reference behavior only; they do not prove MySQL runtime behavior.

## 3. Concrete blockers in current interfaces

### 3.1 Command path is coupled to SQLite

The current `CommandExecutionPipeline.execute(...)` accepts a `sqlite3.Connection` and creates `SQLiteUnitOfWork` itself. `CommandDispatcher.dispatch(...)` also accepts that connection. The endpoint retains the connection.

Consequences:

- A MySQL implementation cannot be injected by supplying a different Unit of Work.
- Transaction creation and completion are coupled to the SQLite implementation.
- Production lock operations cannot be substituted cleanly at the application boundary.
- The current design's use of SQLite `BEGIN IMMEDIATE` is not a valid implementation of the required InnoDB locking contract.

Required direction: introduce a persistence-neutral Unit of Work / transaction-runner contract and make the command pipeline depend on that contract. The SQLite implementation remains a CI adapter. A MySQL implementation must own begin/commit/rollback and connection cleanup, and must be the only component able to complete the transaction.

### 3.2 Query path is coupled to a SQLite file path

The current `QueryDispatcher` accepts a filesystem database path and opens `SQLiteReadOnlySession` for each dispatch.

Consequences:

- There is no injectable production read-session factory.
- Read-only enforcement is implemented using SQLite URI mode and SQLite authorizer actions.
- This does not prove or enforce MySQL read-only privileges.

Required direction: inject a query-session/repository factory. Production query execution must use a dedicated MySQL read-only principal and a restricted repository capability. The database account's grants, not Python naming conventions, must enforce the read-only boundary.

### 3.3 Existing repository wrappers are not a production persistence abstraction

`ReadRepository` and `WriteRepository` currently expose SQL statement execution against SQLiteUnitOfWork. They are useful CI fixtures but do not define domain-level repository operations or MySQL mapping behavior.

Required direction: do not port these wrappers mechanically and call them production repositories. Define repository interfaces around the operations required by each approved command/query, then implement MySQL adapters with parameter binding, row mapping, explicit locking and error translation.

### 3.4 Command definitions and business operation catalogue are not production-ready

The current registries provide useful fixed-name dispatch and deny-by-default behavior. The CI catalogue explicitly distinguishes READY_FOR_CI_CONTRACT from production readiness and contains conditional, blocked and read-policy-gap operations.

Required direction: production composition must register only explicitly approved operations whose domain semantics, ACL, input/output DTOs, persistence behavior, audit event and MySQL concurrency tests are complete. Default production registries remain empty.

### 3.5 Authentication remains a separate prerequisite

The current middleware and identity mapper are CI fixtures. Production token verification, issuer policy, identity mapping store, client registration and operational security remain unresolved.

Required direction: composition root accepts a production identity adapter through a narrow interface. It must not silently substitute the CI verifier or create users on first login. No provider-specific code is authorized by this assessment.

## 4. Target runtime composition

The production runtime should be composed from explicit dependencies, with no implicit global state:

```text
HTTP / MCP delivery adapter
        |
        v
Verified request identity adapter
        |
        v
per-request ActorContext
        |
        +------------------------------+
        |                              |
        v                              v
CommandEndpoint                  QueryEndpoint
        |                              |
CommandDispatcher                QueryDispatcher
        |                              |
Command execution pipeline       Query access pipeline
        |                              |
MySQL Unit of Work               MySQL read-only session factory
        |                              |
Command repositories             Query repositories
        |                              |
        +---------- MySQL 8.4 --------+
```

The diagram expresses dependency boundaries, not a decision to deploy a particular number of processes.

### 4.1 Composition root responsibilities

The composition root is responsible for:

1. Load and validate typed configuration.
2. Construct MySQL write and read-only connection factories.
3. Construct persistence-neutral transaction/session adapters.
4. Construct server-side authorization, lock, audit and repository adapters.
5. Construct command/query registries from an explicit production allow-list.
6. Freeze registries before accepting traffic.
7. Construct CommandEndpoint and QueryEndpoint.
8. Construct the selected identity adapter and MCP/HTTP delivery adapter.
9. Run startup checks and fail closed if any required dependency is missing or invalid.
10. Own lifecycle shutdown and resource cleanup.

The composition root must not contain business rules, SQL command handlers, token cryptography, or tool-specific authorization shortcuts.

### 4.2 Startup fail-closed requirements

Startup must fail if:

- required configuration is missing or malformed;
- write/read database roles cannot be distinguished;
- the configured read-only identity is not the designated read-only principal;
- required schema/migration compatibility checks fail;
- the production identity adapter is absent;
- a CI/test adapter is selected in production mode;
- any production command/query registry is unexpectedly populated from an unapproved source;
- any operation lacks its approved contract metadata.

An empty operation allow-list is a valid safe startup state. It is not a usable business service, but it prevents accidental exposure.

## 5. Persistence-neutral contracts to implement

Before implementing concrete MySQL adapters, refactor the application boundary around contracts equivalent to the following. Names are descriptive and are not yet approved public API names.

### 5.1 Command transaction boundary

- `UnitOfWorkFactory.begin()` creates one transaction-scoped Unit of Work.
- Unit of Work exposes only controlled statement/repository capabilities.
- Pipeline owns commit and rollback.
- Repositories and handlers cannot commit, rollback, or open an independent transaction.
- Exceptions before commit cause rollback.
- Connection is returned to the pool only after transaction completion and cleanup.
- A failed rollback/cleanup marks the connection unusable and it must not return to the pool.

### 5.2 Lock boundary

- The lock plan is fully resolved and canonicalized before acquiring typed resource locks.
- Project anchor rows are locked first, in sorted UUID order.
- Typed resources are locked in the documented global resource order and sorted identifier order.
- MySQL implementation uses explicit InnoDB row locks (normally `SELECT ... FOR UPDATE`) inside the command transaction.
- Missing-row and absent-object race protection must be defined per command; locking a row that does not exist is not assumed to protect its future insertion.
- Deadlock and lock-timeout errors are translated to stable application errors under an explicit retry policy.
- No transport-level retry of a command is allowed.

### 5.3 Query boundary

- Query access is resolved independently from command access.
- Query session factory opens a connection under a dedicated read-only database principal.
- Query repositories expose only approved reads and bounded result mapping.
- The production database account has no DML/DDL/transaction-administration privileges.
- Query handlers cannot obtain the command Unit of Work or write repository.
- Field-level disclosure is enforced by the named query and its DTO mapping.

### 5.4 Repository boundary

- Repository interfaces are domain-operation-specific, not arbitrary SQL passthrough APIs.
- SQL is parameterized.
- Row mapping validates expected types/nullability and does not leak driver objects.
- Database exceptions are translated at the adapter boundary; raw SQL, schema names and driver diagnostics do not reach clients.
- Audit writes occur in the same transaction as the command's business effect.

## 6. Implementation sequence and acceptance gates

### Stage A — Persistence-neutral application contracts

<badge color="success">Implemented and CI verified</badge>

1. Added `tools/command_layer/persistence.py` with runtime-checkable `UnitOfWork`, `UnitOfWorkFactory`, `ReadOnlySession` and `ReadOnlySessionFactory` protocols, plus `CallableUnitOfWorkFactory`.
2. Refactored `CommandExecutionPipeline` and `CommandDispatcher`: command execution no longer accepts or imports `sqlite3.Connection`; the pipeline obtains its Unit of Work from the injected factory.
3. Refactored `QueryDispatcher`: it accepts a read-only session factory, opens a session per query and no longer accepts a database path.
4. Moved concrete SQLite transaction and read-only session implementations to `tools/command_layer/sqlite_adapters.py`.
5. Updated domain repositories to depend on the neutral Unit of Work contract.
6. Migrated existing command/query, ProjectDecision, ACL, Delegation and MCP CI fixtures to explicit SQLite factories/adapters.
7. Added executable `unittest` persistence contract tests asserting protocol conformance, absence of SQLite imports/concrete types in application modules, neutral dispatcher/endpoint signatures, SQLite Unit of Work commit/rollback behavior, inactive Unit of Work rejection, and read-only session behavior.
8. Corrected the CI test entry point: the contract test file is executed as a normal Python script, so tests are not silently skipped as they were when written only as pytest-style functions.

**Gate A:** passed and re-verified. Workflow run #522 succeeded after the persistence contract tests were converted to executable `unittest` tests: all 27 workflow steps passed, including the persistence-neutral contract tests and application/adapter boundary checks. https://github.com/Val-Pot/CLM/actions/runs/50545482555

Run #518 is not used as evidence for the persistence contract tests because their test functions were not actually executed by that earlier script invocation. Run #521 exposed this test-runner mismatch; the fix is included in commit `cdcb4f8a50c8a4299361dc20389a2a3266783232`, and #522 verifies the corrected test execution.

**Scope note:** the SQLite command fixture deliberately uses caller-owned connections, while the SQLite read-only factory owns and closes its per-query connection. Production connection-pool ownership and cleanup semantics remain part of the MySQL adapter contract in Stage B; this CI run does not establish MySQL transaction or concurrency behavior.

### Stage A follow-on — transaction and request boundary hardening

After the initial Stage A gate, the CI reference contracts were tightened further:

1. `TransactionalUnitOfWork` is distinct from the statement-only `UnitOfWork` capability. Command handlers and repositories receive `UnitOfWorkAccess`, which exposes neither commit nor rollback.
2. The Command Layer sanitizes unexpected failures across the full pipeline call, including Unit of Work acquisition and context-manager cleanup.
3. Tests cover rollback when audit writing fails, as well as sanitized Unit of Work acquisition, commit and cleanup failures.
4. Actor and request Project identifiers are normalized to canonical UUIDv7 bytes at construction.
5. Command payload and query filter mappings are detached from caller-owned mappings and exposed as read-only top-level mappings. LockPlan resource mappings are read-only.
6. Query execution sanitizes unexpected resolver/handler failures and checks access before opening the read-only session.

CI evidence:
- Run #535: transaction boundary hardening — successful.
- Run #537: acquisition/cleanup failure tests — successful.
- Run #538: audit-failure rollback test — successful.
- Runs #539–#542 exposed an integration incompatibility: the CI-only ContributionInput handler required a concrete `dict` payload. The handler was corrected to accept the `Mapping` contract. Those earlier runs remain failed evidence and are not treated as passing.
- Run #543 passed after the compatibility correction. It includes the UUID normalization, immutable request/lock-plan mapping tests and the complete workflow, including ACL and official MCP SDK protocol boundary tests: https://github.com/Val-Pot/CLM/actions/runs/50553646648.

These are SQLite CI reference-contract checks only. They do not establish production database locking or concurrency behavior.

### Deferred production-runtime work (not in current work scope)

No production database adapter work is authorized or being started as part of the current SQLite/CI task. The following items describe a separate future stage and are not the next implementation step.

#### Potential production persistence adapters

1. Select and record the Python MySQL driver/runtime dependency through an explicit project decision.
2. Implement connection pool lifecycle and typed configuration.
3. Implement MySQL Unit of Work and lock backend.
4. Implement read-only query session factory using a separate DB principal.
5. Implement domain repositories only for operations approved for the first production slice.
6. Translate MySQL errors to stable application errors.
7. Add service-backed MySQL 8.4 tests, including two-session concurrency tests.

**Gate B:** transaction, lock, read-only grants, rollback, deadlock/timeout and concurrency tests pass against MySQL 8.4. SQLite success is not a substitute.

### Stage C — Application composition

1. Construct real CommandEndpoint and QueryEndpoint from production adapters.
2. Load a reviewed, explicit operation allow-list.
3. Validate all registered operation metadata and schemas at startup.
4. Prove no CI operation is exposed.
5. Test per-request ActorContext isolation and application error mapping.

**Gate C:** composition integration tests pass with real MySQL adapters and the production registry remains empty until operations are approved.

### Stage D — Identity and delivery

1. Select the identity provider/token profile separately.
2. Implement and test production token verification and external identity mapping.
3. Add Streamable HTTP transport using the official MCP SDK.
4. Add HTTPS/proxy, request-size, rate-limit, timeout, logging and monitoring controls.
5. Add only owner-approved MCP tools mapped one-to-one to application operations.

**Gate D:** security review and end-to-end production-like tests pass. No production exposure before this gate.

## 7. Decisions still required

This assessment intentionally does not decide:

- MySQL Python driver and pool library;
- HTTP framework / process server;
- production deployment host and topology;
- OAuth Authorization Server / IdP and token profile;
- external identity mapping storage and lifecycle;
- first production command/query allow-list;
- first production business workflow and its exact schemas.

These are decision points, not reasons to block the persistence-neutral refactor in Stage A.

## 8. Explicit non-goals

This stage does not:

- replace MySQL 8.4 with SQLite;
- treat SQLite CI tests as concurrency proof;
- introduce a second business-logic layer in MCP;
- implement generic SQL or generic command/query MCP tools;
- infer permissions from OAuth scopes;
- populate the production MCP allow-list;
- modify DDL, migrations, seeds or the physical ER model;
- select an identity provider or deployment platform.

## 9. Next implementation task — SQLite CI contract hardening

Continue only with the existing SQLite CI reference implementation and its automated contract tests. Do not start production database adapters or change the database runtime as part of this work.

The next bounded checks are:
1. Verify transaction lifecycle failures at the application boundary, including failures while opening a Unit of Work and failures during context-manager cleanup.
2. Verify that handler, audit and adapter failures cannot leak driver or infrastructure diagnostics through command/query delivery boundaries.
3. Verify that every persistence contract test is collected and executed by the CI workflow.
4. Keep SQLite-specific behavior explicitly labelled as CI/reference behavior; do not treat it as proof of production locking or concurrency semantics.

No DDL, migrations, seeds, physical ER, production MCP allow-list or production runtime changes are included. Any separate production-runtime work requires a new explicit decision and is not implied by this assessment.

## 10. MCP JSON serialization boundary follow-on

The CI-only MCP-to-application bridge uses a bounded JSON normalizer for both inbound payloads/filters and outbound command/query results. This follow-on adds end-to-end tests through the official SDK, rather than relying only on unit tests of the normalizer.

Verified behavior:

1. Inbound command payloads exceeding the string limit or nesting-depth limit are rejected before endpoint dispatch.
2. Inbound query filters exceeding the node-count limit are rejected before endpoint dispatch.
3. Outbound command results exceeding the string limit or nesting-depth limit are rejected and surfaced as a sanitized `INTERNAL_ERROR`.
4. Outbound query results exceeding the node-count limit are rejected and surfaced as a sanitized `INTERNAL_ERROR`.
5. Outbound command results exceeding the total serialized-byte limit are rejected and surfaced as a sanitized `INTERNAL_ERROR`.
6. Outbound query results exceeding the node-count limit are rejected and surfaced as a sanitized `INTERNAL_ERROR`.
7. Existing tests continue to verify unsupported Python values, non-finite floats, non-string keys, DTO schema violations, and unexpected endpoint exceptions.

CI evidence:

- Commit `c15e9d635505f78f24b8accd1052370d1b4da926`: end-to-end result string/depth tests; Run #544 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50555303951.
- Commit `65eeaac057512f85c81f5b43db4bfe8ae1053ab5`: end-to-end result node/serialized-byte tests; Run #545 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50599930144.

This evidence is limited to the CI-only MCP bridge and its bounded JSON contract. It does not claim production transport readiness. The in-process Web/MCP adapter fixtures are not HTTP serializers and are not treated as external trust boundaries. Request DTO mappings remain top-level read-only in the application layer; the MCP boundary makes a bounded recursive detached JSON copy before dispatch.

No schema, migration, seed, physical ER, production allow-list, production identity provider, or production runtime change is included.

## 11. Web/MCP CI fixture error mapping

An audit of the in-process Web and MCP adapter fixtures found that they exposed raw `CommandError.message` values, unlike the official-SDK MCP bridge's fixed public error descriptions. The shared fixture mapping now emits fixed descriptions for known public error codes and maps unknown codes to `INTERNAL_ERROR`. Web and MCP fixtures use the same mapping.

Verification:
- Run #546 SUCCESS for the implementation commit `b60234f4031bf2d2fc099fc364175a7387ffbca8`: https://github.com/Val-Pot/CLM/actions/runs/50600236209.
- Run #547 SUCCESS for tests `7311284f516568d1741307e5c2a069bc4fdc7ac8`: https://github.com/Val-Pot/CLM/actions/runs/50600254196.

The tests prove that sensitive-looking error messages and unknown infrastructure codes do not appear in Web/MCP fixture responses. The fixture adapters remain in-process CI test doubles, not HTTP serializers or production security boundaries. Operation-specific output DTO validation remains available only where a fixed MCP tool explicitly binds an approved DTO; generic fixture envelopes are not treated as a production response contract.

No schema, migration, seed, physical ER, production allow-list, or production runtime change is included.

## 12. ProjectDecision read-model completeness audit

The ProjectDecision output audit found that the CI `project.decision.list` reference returned only title, decision text and status. The ACL matrix explicitly permits a Project actor with `project.decision.view` to see the participant list and acknowledgement status for the decision. The read model also omitted the decision rationale, recording actor/time and supersession predecessor.

The CI reference query now returns the full ProjectDecision fields needed to identify its content and history, plus each participant snapshot row's ID, ProjectParticipant ID, participation role, acknowledgement status and acknowledgement timestamp. Participant comments remain excluded because the current ACL read rule does not explicitly define comment visibility. No ACL facts, grants, permission data or unrelated Project records are included.

CI test assertions verify the result fields and participant snapshot. Raw UUIDs remain internal binary values in this reference and still require an explicit transport encoding and approved operation-specific DTO before public binding.

Evidence:
- Commit `1a8cf73c8288d89ded07baa0bd63291efa0f6ae7`.
- GitHub Actions Run #549 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50600965260.
- Full workflow completed, including ProjectDecision Command/Query reference contracts, ACL seed design unit tests and official MCP SDK protocol boundary tests.

This is a CI reference read-model completeness correction only. It does not add a production handler, public DTO, MCP tool, schema, migration, seed or production runtime behavior.

## 13. ProjectDecision mutation output and historical-read verification

The ProjectDecision CI mutation reference was checked for private audit metadata leakage and stable acknowledgement result semantics. The fixture dispatcher strips the internal `_audit` callback field before returning results. Added assertions confirm that acknowledgement and supersession responses contain no audit callback, actor identity or permission metadata.

Same-outcome acknowledgement with a distinct request key now returns `status`, `changed=false` and the original `first_response_at`, matching the initial result shape. Same-key replay remains idempotent and does not duplicate audit writes. Opposite outcomes retain the first-response timestamp and append a separate response-history/audit event.

The ProjectDecision query reference now has a regression test proving that superseded predecessors remain readable alongside their successors, with the predecessor participant snapshot preserved and the successor's fresh snapshot visible. Participant comments remain excluded because their visibility rule is not explicitly approved in the ACL matrix.

Evidence:
- Run #550 SUCCESS — acknowledgement result consistency and internal-field leakage: https://github.com/Val-Pot/CLM/actions/runs/50601157052.
- Run #551 SUCCESS — ProjectDecision historical visibility and participant snapshot: https://github.com/Val-Pot/CLM/actions/runs/50601173060.

This is SQLite CI reference verification only. No production DTO, MCP allow-list entry, schema, migration, seed or runtime behavior was added.

## 14. ContributionInput profile assignment and remaining read/Evidence gaps

The CI-only `contribution_input.create_for_other` handler previously inserted a ContributionInput without creating the initial ContributionInputProfileAssignment required by the ACL matrix. This is corrected in the SQLite reference:

- Select the latest ProjectProcessProfileVersion effective at `submitted_at`.
- Insert the ContributionInput and initial ProfileAssignment in the same command UnitOfWork.
- Record the trusted submitting Actor and an explicit assignment reason.
- Fail closed when no effective ProjectProcessProfileVersion exists.
- Regression tests cover the persisted assignment, atomic failure, latest-effective selection and exclusion of a future version.

CI evidence:
- Run #553 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601413628.
- Run #554 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601533613.
- Intermediate Run #552 failed because its fixture did not yet seed the now-required profile version; fixture correction followed and the subsequent full runs passed.

The audit also confirms that ContributionInput is not yet a complete vertical slice. Remaining gaps are explicit:
- no separate `contribution_input.create_own` reference handler;
- no ContributionInput Query reference to test own/project visibility, field minimization and access termination after Project exit;
- `parameters_json` is stored, but this handler does not create or validate `ContributionInputValue` rows;
- Evidence upload, Evidence-to-Input attachment, metadata visibility and binary delivery are separate unimplemented CI boundaries; the `create_for_other` Delegation does not authorize attaching Evidence to another participant's Input;
- `ContributionInputCreated` is an internal result with binary UUIDs, not a transport-ready public DTO.

No production DTO, MCP tool, allow-list entry, schema, migration, seed or production runtime behavior was introduced. SQLite remains the CI reference implementation.

## 15. ContributionInputValue CI reference creation

The delegated ContributionInput CI reference now supports optional typed `values` and persists each row in `contribution_input_values` within the same command transaction as ContributionInput, initial ProfileAssignment and success AuditEvent.

The input boundary requires each value item to contain exactly `value`, `value_role`, `unit` and `currency_code`. Decimal input must be a string parseable as finite Python Decimal; floats and non-finite values are rejected. Submitted decimal text is preserved without introducing a precision, scale, sign or range policy that has not been approved. Exactly one of unit/currency is required, and role/dimension compatibility is checked against the approved catalogues. Maximum 100 values per command.

All values are validated before any write. The SQLite schema's FKs and compatibility triggers remain persistence-level guards. Tests cover multiple values, exact text preservation, malformed/unknown/mismatched role and unit combinations, currency shape and unsupported fields.

CI:
- Run #555 SUCCESS — handler implementation: https://github.com/Val-Pot/CLM/actions/runs/50601775792.
- Run #556 SUCCESS — command contract tests: https://github.com/Val-Pot/CLM/actions/runs/50601792046.

Remaining gaps remain unchanged: no own-create handler, no ContributionInput read Query, and no public transport DTO/MCP tool. This change does not alter the schema, migrations, seeds or production runtime. SQLite is still only the CI reference.

## 16. ContributionInput Query visibility CI reference

Added separate CI-only named Query handlers for own and Project ContributionInput reads. The own query selects only records linked to the active ProjectParticipant belonging to the trusted Actor; the Project query selects records in the requested Project and is gated by the distinct `contribution_input.view_project` permission. QueryAccessGuard still requires an active user and active ProjectParticipant. Client filters cannot supply or override Actor/participant identity.

The read model nests each Input's ContributionInputValues and returns their role, exact decimal text, unit and currency. It omits opaque `parameters_json` and internal ACL fields. UUIDs are compact hex strings in this CI reference. Tests cover own/project visibility, exact grants, project scope, access termination after exit, unsupported filters and absence of cross-participant leakage.

CI:
- Run #557 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601925214.
- Run #558 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601969160.

This closes the CI read-reference gap only. The access resolver in tests uses fixture grants; it is not a production authorization implementation. No production DTO, MCP tool, allow-list entry, schema, migration, seed or runtime behavior was added.

## 17. Own ContributionInput creation CI reference

Added a separate `contribution_input.create_own` reference handler. It resolves the target ProjectParticipant from the trusted Actor and Project inside the UnitOfWork; client-supplied participant identity is rejected. The CommandDefinition requires the exact own-create permission and does not permit Delegation. Input, initial profile assignment, typed InputValues and success AuditEvent are written atomically. The audit action is `CONTRIBUTION_INPUT_CREATED` with no delegation reference.

Tests cover own participant binding, attempted target override, missing permission, inactive participation and audit rollback.

CI:
- Run #559 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602125722.
- Run #560 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602172610.

This closes the own-create CI reference gap, not production implementation. The shared command handler and permission resolver remain reference-only. No production DTO, MCP tool, allow-list entry, schema, migration, seed or production runtime change was made.

## 18. Evidence metadata visibility CI reference

Nested Evidence metadata is now returned by the existing own-Input and Project-Input CI Queries, strictly through the visible parent ContributionInput. The read model omits storage provider, URI/key, checksum and binary content links. Own visibility is restricted to the current active ProjectParticipant row; rejoining does not expose Inputs from a previous participation.

Composite Project-scoped FKs and pair uniqueness are covered by tests for cross-Project and duplicate links. Full workflow CI #563 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602729083.

This does not implement upload or content delivery. PT-07 file-size/MIME rules and the protected storage service contract are unresolved. The future upload must validate actual bytes and MIME outside the retryable DB transaction, then register metadata using a trusted storage receipt. Own Evidence attachment, MeasurementEvidence attachment and `evidence.view` content delivery remain unimplemented. No schema, migration, seed or production allow-list changes were made. See `docs/CLM_EVIDENCE_CI_BOUNDARY_AUDIT_2026-12-20.md`.

## 19. Own Evidence attachment CI reference

Implemented a CI-only `evidence.attach_own` handler. It verifies trusted Actor ownership of both ContributionInput and Evidence, active ProjectParticipant status, same-Project scope and absence of an existing link. Delegated attachment is denied. Link insertion and AuditEvent are one transaction; duplicate link is a safe state conflict.

Full CI #566 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602919864.

Remaining Evidence gaps: binary upload/storage service and PT-07 MIME/size policy; separate MeasurementEvidence attachment; binary content retrieval with per-request `evidence.view` and short-lived link; candidate role grants for upload/own attach. No production DTO, MCP tool, allow-list, schema, migration or seed change.
