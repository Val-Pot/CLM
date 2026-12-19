# CLM Production Boundary — Command and Query Access Contract

**Date:** 2026-12-19  
**Status:** HISTORICAL DESIGN NOTE — production topology is deferred; CI-first validation is the current development strategy  
**Branch:** physical/mysql-design

## 1. Purpose

Define how Web, MCP and future delivery adapters access CLM application capabilities without acquiring business persistence privileges or duplicating authorization, transaction, locking or domain rules.

This document complements `CLM_COMMAND_LAYER_ARCHITECTURE_CONTRACT_2026-12-19.md`. It does not approve a PHP framework, deployment topology, MySQL grants, schema changes or public API names.

Repository state at the time of drafting: no PHP runtime/backend files are present. The contracts below are therefore production design requirements, not claims about existing executable code.

## 2. Production topology — deferred

The modular-monolith option below is not the agreed starting point and must not be treated as an approved recommendation. The project starts with executable validation in GitHub Actions. Production language, process topology, service boundaries and deployment model remain undecided until the CI reference contracts and tests provide sufficient evidence.

```text
Web HTTP Adapter ─────┐
MCP Adapter ──────────┼──> Authentication / Principal Resolver
Other Adapter ────────┘                 |
                                        v
                              Application Boundary
                              /                 \
                      Command API             Query API
                          |                       |
                  Command Dispatcher        Query Dispatcher
                          |                       |
                Authorization Guard        Query Access Guard
                          |                       |
                Unit of Work / Locks       Read-only DB session
                          |
                   Domain Operations
                          |
                      Repositories
                          |
                   MySQL 8.4 (canonical)
```

This diagram is retained only as a future logical responsibility map. It does not prescribe the first implementation environment or deployment topology. The current implementation environment is GitHub Actions with a Python CI reference implementation.

## 3. Application interfaces

### 3.1 Command API

Adapters submit a transport-independent request:

- command name from a server-maintained allow-list;
- validated payload;
- trusted actor context created by authentication/principal resolution;
- correlation metadata;
- idempotency token only where the specific command contract defines one.

The adapter must not choose or override:
- permission code;
- effective role;
- delegation validity;
- ProjectParticipant identity;
- lock set;
- transaction or retry policy;
- audit actor.

The Command Dispatcher resolves the registered command definition and executes the shared lifecycle defined in the Command Layer architecture contract.

A command result is a stable application result, not a raw database row or SQL exception. HTTP and MCP adapters map that result to their own transport envelope without changing its meaning.

### 3.2 Query API

Queries are separate named application operations. They:
- accept validated filters, pagination and a trusted actor context;
- apply disclosure/access rules for the requested Project and objects;
- return explicit read models/DTOs, not database connections or repository objects;
- cannot invoke write repositories or mutate business state;
- do not reuse command permissions by assumption. Each query must specify its own access rule and disclosure behavior.

Query execution does not acquire Command Layer write locks. If a read must provide a consistent multi-row snapshot, its isolation/consistency requirement is specified by that query contract. Do not claim that an ordinary query result is a transactionally current command precondition.

### 3.3 No generic SQL endpoint

There is no adapter-facing endpoint that accepts arbitrary SQL, table names, repository names, stored procedure names or generic CRUD instructions. All externally reachable operations are named commands or named queries.

## 4. Actor identity and adapter trust

### Web
- Authenticate the session/token at the Web boundary.
- Resolve the authenticated subject to a CLM User using server-side identity mapping.
- Pass the resolved trusted actor context into the application boundary.
- Never accept `actor_user_id`, role, ProjectParticipant ID or permission from a request body as authoritative.

### MCP
- Authenticate the MCP client/service identity independently of the end-user identity.
- Resolve the end-user actor through a trusted, server-controlled binding or an explicitly approved service-actor policy.
- Preserve both service identity and effective CLM actor in security/audit context where the integration model requires it.
- Do not let an MCP payload impersonate an arbitrary CLM User.
- Delegation remains governed by the existing DEL-01 allowlist and server-side current-state checks; MCP is not a delegation bypass.

### Future adapters
Any new adapter must implement the same trusted-principal contract. A new transport does not create a new authorization model.

## 5. Database connection and principal boundary

Proposed production privilege separation:

| Principal | Intended access | Must not have |
|---|---|---|
| Delivery adapter | No direct DB connection | Any business-table DML or general DB credentials |
| Command runtime | Required SELECT plus controlled business DML for command operations | DDL/admin privileges; unrestricted schema maintenance |
| Query runtime | SELECT only, limited to required objects | INSERT/UPDATE/DELETE/DDL |
| Migration/maintenance | Explicitly controlled schema/data maintenance access | Use by ordinary request-serving processes |

If Command and Query run in one PHP process, use distinct connection configurations/pools and credentials for their persistence adapters. A shared process must not silently turn the Query API into a write-capable component.

Command runtime credentials must not be exposed to Web/MCP adapter code. Query credentials must not be exposed to delivery adapters either; the Query API owns its connection.

Exact MySQL grants, views, stored procedures, table-level restrictions and deployment secret handling are deferred to a separately reviewed deployment artifact. No grant SQL is generated by this proposal.

## 6. Transaction and side-effect boundary

- The command application owns one Unit of Work per command attempt.
- Repositories receive only the active Unit of Work and never own transaction lifecycle.
- Project anchor and typed lock order remain as defined in the Command Layer architecture contract.
- Authorization facts that must be current for a Project-scoped mutation are re-read inside the command transaction after Project serialization.
- A whole-command retry starts a fresh transaction and repeats authorization, lock and invariant checks.
- Email, messaging, MCP callbacks, file storage and other network I/O are not performed inside a retryable DB transaction.
- If reliable post-commit delivery is required, design a transactional outbox as a separate decision. Do not assume it exists or introduce it implicitly.

## 7. Error and transport mapping

Application error codes remain transport-independent:
`INVALID_REQUEST`, `NOT_FOUND`, `FORBIDDEN`, `STATE_CONFLICT`, `DOMAIN_INVARIANT`, `REVIEW_LOCKED`, `CONCURRENCY_RETRY_EXHAUSTED`, `INTERNAL_ERROR`.

Adapters may map these to HTTP status codes or MCP error objects, but:
- must not expose SQL, table names, stack traces, credentials or internal exception text;
- must not convert authorization denial into success-shaped empty data;
- must preserve correlation identifiers for diagnostics;
- must not retry business conflicts or permission failures automatically.

The exact HTTP status mapping and MCP envelope are not set in this document.

## 8. Packaging options — no selection

| Option | Advantages | Costs / risks | Status |
|---|---|---|---|
| Modular monolith | Low operational overhead; clear modules | Requires strict dependency and DB-credential boundaries | Not selected |
| Separate Command and Query services | Stronger process and credential isolation; independent scaling | More deployment, authentication, tracing and operational complexity | Not selected |
| Separate service per command/domain | Independent deployment and scaling | Distributed transaction/consistency complexity; higher operational overhead | Not selected |

No production packaging option is selected. This is intentionally deferred until CI validation has exercised the application contracts and the owner makes an explicit deployment decision.

## 9. Required verification before production readiness

### Application boundary
- Web/MCP adapters can call only named command/query interfaces.
- Unknown command/query names are rejected.
- Payload cannot override trusted actor, permission or scope.
- Forged actor identity and service identity are rejected.
- Command handlers cannot be reached through a bypass route.
- Query operations cannot access write repositories.

### Database boundary
- Delivery runtime has no database credentials.
- Query principal cannot perform DML or DDL.
- Command principal has no schema administration privileges.
- Migration credentials are isolated from request-serving runtime.
- Direct business-table DML through any unintended principal is denied.

### Behavior
- Denied commands leave no business or success-audit side effects.
- Business and audit writes commit or roll back together.
- Lock order and whole-command retry rules are tested against MySQL 8.4.
- Multi-session tests verify actual InnoDB behavior; SQLite results are not substituted.
- Query disclosure rules are tested for Project membership, own-scope and object visibility as applicable.

## 10. Decisions still requiring owner approval

1. Production language and deployment topology remain deferred until CI reference contracts and tests provide sufficient evidence.
2. When transport integration is authorized, decide whether Web and MCP adapters run in the same or separate process; CI currently uses in-process adapter fixtures only.
3. Define MCP identity binding: which authenticated MCP principal may act for which CLM User, and under what consent/session model.
4. When a production runtime is later selected, decide and verify separate Command and Query database principals/connections; no production account decision is made in the CI phase.
5. Define the public HTTP and MCP request/result envelopes after command catalogue and query catalogue are approved.
6. Define the initial Query catalogue and per-query disclosure rules.
7. Decide whether post-commit notifications require an outbox in MVP.

## 11. Current development strategy: CI-first

The agreed initial implementation environment is GitHub Actions, not a PHP monolith or deployed service.

1. Keep Python as a CI reference implementation only; it is not the production runtime decision.
2. Implement and test Command Layer contracts in small increments: transaction ownership, lock planning/order, authorization, command registry/dispatcher, repository capabilities, command access boundary, audit and error mapping.
3. Add Query-side contracts and tests separately: named query registry, trusted actor context, disclosure/access guard, read-model DTOs, and read-only repository capability. Do not introduce generic SQL/CRUD endpoints.
4. Exercise adapter contracts in CI with fake/in-process Web and MCP adapter fixtures. Verify trusted identity is supplied out-of-band and caller payload cannot override actor, permission, scope or command definition. These fixtures do not constitute real Web/MCP integration.
5. Use SQLite only for fast deterministic contract/integration tests. It does not prove InnoDB locking or concurrency behavior.
6. Add a MySQL 8.4 service-backed CI job for transaction semantics, constraints and two-session concurrency when the CI harness is ready and the owner authorizes it. Do not claim race safety before those tests pass.
7. Keep production language, deployment topology, MySQL runtime grants and public transport envelopes undecided until the evidence and explicit owner decisions justify them.
8. No DDL/migration changes without the separate Physical ER approval gate.

The Query Layer CI contract and sequential Command/Query cross-boundary tests are implemented and included in GitHub Actions. The next development step is adapter-boundary verification using in-process Web/MCP fixtures; it must not introduce production runtime code or choose a deployment topology.



## 12. Query Layer CI reference implementation

The CI reference now includes `tools/command_layer/query.py` and `tests/command_layer_query_contract_test.py`.

- `QueryRequest` carries a named query, Project ID and filters. Trusted `ActorContext` is supplied separately by the dispatcher call; request filters cannot set actor identity or permission.
- `QueryRegistry` is an explicit allow-list, rejects duplicate names and is frozen before execution.
- `QueryDefinition` binds a server-owned access-facts resolver and handler to the registered query name.
- `QueryAccessGuard` denies by default unless the current User and ProjectParticipant are active, match the trusted actor and requested Project, and the server-resolved query access decision is positive.
- `SQLiteReadOnlySession` opens a file-backed SQLite database with URI `mode=ro` and installs an authorizer denying DML, DDL, transaction control, attachment and PRAGMA operations.
- `ReadOnlyQueryRepository` exposes only fetch methods. Query handlers return an immutable `ReadModel` envelope, not a connection or repository.
- `QueryEndpoint` exposes only named query handling.

Tests cover registry allow-list/freeze, unknown-query rejection, membership and Project-scope denial before handler execution, trusted actor separation, immutable read-model envelope, endpoint surface and attempted DML/DDL/PRAGMA/ATTACH denial.

This is a Python/SQLite CI reference only. The authorizer and private-member conventions are not a production security boundary. Production read-only enforcement still requires a dedicated read-only database principal and a controlled query adapter. SQLite tests do not prove MySQL grants, InnoDB isolation or production disclosure correctness. No business query catalogue, production adapter, PHP runtime, MySQL grant, DDL or migration is introduced by this stage.


## 13. Command / Query cross-boundary CI tests

The cross-boundary test suite is `tests/command_query_boundary_contract_test.py`. It exercises both application boundaries against the same file-backed SQLite test database:

- A successful Command transaction commits an update; a subsequent Query observes the committed version and value.
- A Command that writes and then fails rolls back; a subsequent Query observes the original committed state, not the uncommitted update.
- Query handlers receive a `ReadOnlyQueryRepository` without Command `WriteRepository` mutation methods.
- Query access is independently resolved. A valid Command grant does not imply Query disclosure permission.
- Project-scope mismatch is denied before the Query handler runs, even if the actor has a valid Command grant for the requested Project.

The suite is a deterministic sequential visibility/rollback test. It does not establish concurrent snapshot guarantees, cross-process isolation behavior under load, MySQL transaction isolation, or InnoDB race safety. Those require later MySQL 8.4 service-backed and multi-session tests. Python object encapsulation remains a CI convention, not hostile-code isolation.

The workflow runs this suite as a separate step after the Query Layer contract tests. No production runtime, transport adapter, business Query catalogue, MySQL grant, DDL or migration is introduced.


## 14. Web / MCP adapter boundary CI fixtures

The CI-only adapter fixtures are implemented in `tools/command_layer/adapters.py` and tested by `tests/command_layer_adapter_boundary_test.py`.

- `PrincipalResolver` resolves a trusted `ResolvedPrincipal` from an out-of-band credential. Transport payloads do not construct or supply the actor context.
- `WebAdapterFixture` and `MCPAdapterFixture` accept strict command/query envelope shapes and route only to the existing `CommandEndpoint` and `QueryEndpoint`.
- Command permission codes and Query access decisions remain server-owned by their registered application definitions. The adapters expose no database, repository, dispatcher or endpoint handles.
- Actor, role, permission and scope override fields at the transport envelope level are rejected. An actor-like value inside a business payload is not used as authentication identity; command authorization receives the separately resolved ActorContext.
- Unknown command/query names are rejected by the application registries. Access denials retain the stable application error code; unexpected adapter failures are mapped to INTERNAL_ERROR without exposing internal exception text.
- Both fixtures exercise the same application endpoints. The MCP fixture does not implement MCP protocol negotiation, service authentication, end-user consent or production identity binding. The Web fixture does not implement HTTP, cookies, sessions, CSRF or token verification.

Tests cover both adapter paths for Command and Query, trusted principal resolution, actor spoof attempts, strict envelope validation, invalid credentials, independent Query denial, unknown names and absence of exposed persistence handles.

These fixtures validate routing and application-boundary conventions only. They are not real Web/MCP integrations or hostile-code isolation. Python private attributes are not a security boundary. Production must separately implement and review authentication, service-to-user identity binding, transport protections, process boundaries and database privileges. No production adapter, runtime, database grant, DDL or migration is introduced.


No PHP implementation, production DB grants, DDL, migrations or deployment resources are authorized by this document.
