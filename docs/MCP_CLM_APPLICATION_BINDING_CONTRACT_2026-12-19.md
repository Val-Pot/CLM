# CLM MCP ↔ Command/Query Application Binding Contract

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** Integration contract / CI design baseline  
**Related contract:** `docs/MCP_SERVER_TRANSPORT_AND_APPLICATION_BOUNDARY_CONTRACT_2026-12-19.md`

## 1. Purpose and scope

This document makes the MCP-to-CLM application call boundary explicit against the current
CI reference interfaces. It is a companion to the transport/application boundary contract,
not a replacement for it.

The key rule is:

> MCP translates a protocol tool invocation into one fixed application operation. It does
> not implement CLM business logic, authorization, transactions, persistence, or audit.

This contract describes the adapter boundary and the work still required to move from CI
fixtures to a production-capable application runtime. It does not authorize production tool
exposure, database changes, or a production runtime choice.

## 2. Current repository baseline

The following interfaces exist in the current branch:

| Component | Current location | Responsibility |
|---|---|---|
| `ActorContext` | `tools/command_layer/core.py` | Trusted internal actor; currently wraps canonical UUIDv7 bytes |
| `CommandRequest` | `tools/command_layer/core.py` | Transport-independent command name, Project ID and payload |
| `CommandDefinition` / `CommandRegistry` | `tools/command_layer/core.py` | Server-owned permission, lock resolver, handler and delegation policy |
| `CommandDispatcher` | `tools/command_layer/core.py` | Resolves registered command and runs the shared command pipeline |
| `CommandEndpoint` | `tools/command_layer/core.py` | Delivery-facing command façade |
| `QueryRequest` | `tools/command_layer/query.py` | Transport-independent query name, Project ID and filters |
| `QueryDefinition` / `QueryRegistry` | `tools/command_layer/query.py` | Server-owned query access resolver and read handler |
| `QueryDispatcher` | `tools/command_layer/query.py` | Independently authorizes and executes a named read query |
| `QueryEndpoint` | `tools/command_layer/query.py` | Delivery-facing query façade |
| CI MCP adapter | `tools/mcp_server/ci_server.py` | Official SDK server and CI-only endpoint bridge |

These are current CI/reference implementations. They are not evidence that production MySQL
persistence, production authorization adapters, or production MCP business tools exist.

## 3. Canonical call signatures

### 3.1 Commands

The application-facing call is:

```python
CommandEndpoint.handle(
    request: CommandRequest,
    actor: ActorContext,
) -> result
```

The MCP adapter constructs the request from validated tool arguments:

```python
CommandRequest(
    command_name=<fixed-by-server-tool-registration>,
    project_id=<validated UUIDv7>,
    payload=<validated operation-specific payload>,
)
```

The `ActorContext` is obtained only from the trusted per-request authentication context.
It is passed separately from `CommandRequest`; it is never populated from tool arguments.

The application layer, not MCP, resolves the command definition. The registered definition
owns the permission code, lock-plan resolver, handler, own-subject/object resolvers and
delegation policy. The client cannot select a permission or handler.

### 3.2 Queries

The application-facing call is:

```python
QueryEndpoint.handle(
    request: QueryRequest,
    actor: ActorContext,
) -> ReadModel
```

The MCP adapter constructs:

```python
QueryRequest(
    query_name=<fixed-by-server-tool-registration>,
    project_id=<validated UUIDv7>,
    filters=<validated operation-specific filters>,
)
```

Query authorization is independent of command authorization. The query definition owns its
access resolver and read handler. The handler receives a read-only repository capability and
returns a `ReadModel`; it must not return raw database rows, ORM entities, arbitrary file
paths, or unrestricted persistence objects.

## 4. Required MCP adapter design

### 4.1 One MCP tool per application operation

Production registration must be explicit and static. Each tool binds to exactly one known
command or query name.

Example shape (illustrative, not a new public tool approval):

```python
@server.tool(name="clm.project.decision.create")
def create_project_decision(project_id: str, ... , ctx: Context):
    actor = actor_from_verified_request(ctx)
    request = CommandRequest(
        command_name="project.decision.create",
        project_id=parse_uuid7(project_id),
        payload=validated_payload(...),
    )
    return serialize_command_result(command_endpoint.handle(request, actor))
```

The operation name is fixed in server code. A caller must not submit a generic
`command_name` or `query_name` to choose an application handler.

The current `ci_test.command` and `ci_test.query` tools intentionally accept operation names
as test probes. They are CI-only integration fixtures and MUST NOT be copied into the
production tool registry.

### 4.2 Input contract

For each exposed tool, define an operation-specific JSON Schema with:

- required fields and exact types;
- UUIDv7 validation for identifiers represented as strings at the MCP boundary;
- explicit length, range, enum and collection limits;
- rejection of unknown fields where the operation contract is strict;
- rejection of reserved trusted-context fields, including actor/user/role/permission/
  delegation identity fields;
- no SQL, repository, handler, permission, or arbitrary query selectors.

The adapter must validate the tool input before constructing the application request.
The application layer must still validate domain invariants and authorization; adapter
validation is not a substitute for those checks.

### 4.3 Trusted actor context

The actor flow is:

1. HTTP authentication middleware verifies the bearer credential.
2. A trusted identity mapper resolves verified issuer + subject to an internal CLM User.
3. The request receives a fresh `ActorContext` in request-local state.
4. The MCP tool handler obtains that actor from the SDK request context.
5. The handler passes the actor out-of-band to `CommandEndpoint` or `QueryEndpoint`.

Never accept an actor from a tool argument, MCP session, request body, custom user header,
model-generated content, or a previous request. Never keep a mutable global current-user
variable in the MCP server.

OAuth transport scopes protect access to the MCP resource. They do not grant Project roles,
CLM permissions, membership, object access, or Delegation.

### 4.4 Application-owned authorization and execution

For commands, the existing application pipeline remains authoritative:

1. Resolve the fixed `CommandDefinition`.
2. Resolve the lock plan from server-side definition logic.
3. Begin the application transaction.
4. Acquire Project anchor locks before authorization reads.
5. Resolve current User, ProjectParticipant, grant and eligible Delegation facts.
6. Apply deny-by-default authorization using the fixed permission code.
7. Acquire remaining typed resource locks in the canonical order.
8. Execute the command handler.
9. Write AuditEvent in the same transaction.
10. Commit once; rollback on failure.

The MCP adapter must not reproduce any of these steps.

For queries:

1. Resolve the fixed `QueryDefinition`.
2. Resolve current query access facts independently.
3. Apply the query access guard.
4. Execute using a read-only repository/session.
5. Return only the declared minimized `ReadModel`.

A query tool must never call a command endpoint, write repository, or mutation-capable
Unit of Work.

## 5. Result and error mapping

The MCP adapter serializes only stable application result DTOs.

For command and query application errors, preserve the stable error code and safe message
inside the MCP tool result with the tool error indicator set. Do not expose stack traces,
SQL/database errors, table or column names, authorization fact records, secrets, or hidden
cross-Project object identifiers.

Minimum mapping:

| Application condition | MCP behavior |
|---|---|
| Invalid tool input / invalid UUID | Tool error: `INVALID_REQUEST` |
| Unknown fixed application operation | Tool error; operation is not registered |
| Missing Project/object or hidden cross-Project object | Safe `NOT_FOUND` or `FORBIDDEN` per application contract |
| Application ACL denial | Tool error: `FORBIDDEN` |
| State/domain conflict | Preserve stable `STATE_CONFLICT`, `DOMAIN_INVARIANT`, `REVIEW_LOCKED` or other declared code |
| Exhausted concurrency retry | Preserve `CONCURRENCY_RETRY_EXHAUSTED`; do not retry automatically at MCP layer |
| Unexpected internal failure | Safe `INTERNAL_ERROR`; details only in protected server logs |

Authentication failures occur before MCP tool dispatch and remain HTTP 401/403 at the
transport boundary. They must not be converted into an application command result.

## 6. Transaction, retry and idempotency boundary

- One MCP command invocation maps to one application command invocation.
- The application command owns one transaction and its AuditEvent.
- MCP must not open a second transaction or commit/rollback application work.
- MCP must not automatically retry a command after timeout, connection reset or ambiguous
  response. The command may have committed even if the client did not receive the response.
- Retry is allowed only where the application command contract defines an idempotency key
  and repeat semantics.
- Query retries may be considered separately, subject to bounded execution and safe read
  semantics.
- MCP session lifecycle is not a transaction boundary and cannot retain authorization facts.

## 7. Persistence and runtime boundary

The current reference code is SQLite-specific:

- `CommandEndpoint` is currently constructed around a `sqlite3.Connection`.
- `CommandExecutionPipeline` uses `SQLiteUnitOfWork`.
- `QueryDispatcher` opens `SQLiteReadOnlySession` from a database path.

These implementations are CI/reference fixtures. They must not be presented as the production
persistence adapter or used to claim MySQL 8.4 transaction/locking correctness.

Before production binding, a separate application composition root must provide production
CommandEndpoint and QueryEndpoint instances backed by the approved persistence adapters.
The MCP adapter should depend on the endpoint interfaces, not on SQLite connections, database
paths, repositories, or schema details.

No production DB adapter, MySQL DDL/migration, runtime topology or ORM choice is selected by
this contract.

## 8. CI integration test requirements

The following tests are required before any MCP business tool can be considered for exposure.

### 8.1 Command bridge

- A fixed MCP tool reaches only its fixed CommandEndpoint operation.
- A caller cannot select another command by adding/changing a payload field.
- The authenticated ActorContext reaches the endpoint unchanged.
- Client-supplied actor/user/role/permission/delegation fields are rejected.
- Project ID and all object IDs are validated before request construction.
- Application ACL denial is preserved as a safe tool error.
- Successful command result contains only the approved result DTO.
- AuditEvent and business write are atomic; failure of audit rolls back the command.
- An MCP timeout or transport retry does not cause a hidden duplicate command.

### 8.2 Query bridge

- A fixed MCP query tool reaches only its fixed QueryEndpoint operation.
- Query authorization is checked independently of command permissions.
- A query handler cannot write through its repository capability.
- Cross-Project and object-level visibility rules are enforced by the application query.
- ReadModel output is schema-validated/minimized before serialization.
- No raw row, SQL detail, secret or protected storage URL leaks.

### 8.3 Isolation and concurrency

- Alternating and concurrent requests from different users never share ActorContext.
- A request cannot inherit identity or ACL facts from a previous MCP request/session.
- Authorization is re-evaluated by the application for every operation.
- A permission revoked between requests is not retained in an MCP session cache.
- Command execution preserves application lock order and transaction ownership.
- MySQL 8.4 multi-session tests are required before any InnoDB concurrency claim.

### 8.4 Tool registry

- Default/production MCP server starts with an empty allow-list until owner-approved tools
  are explicitly registered.
- Every registered production tool has a catalogue entry, approved ACL/read policy,
  production persistence implementation, input/output schemas, tests and owner approval.
- CI-only `ci_test.*` probes are absent from the production registry.

## 9. Current implementation status and gaps

### Proven in CI reference fixtures

- Official Python MCP SDK server and Streamable HTTP ASGI app can be constructed.
- CI bearer middleware calls an injected test verifier on each HTTP request.
- Missing/invalid bearer credentials are rejected before protocol dispatch.
- Required transport scope is checked.
- Verified issuer/subject test assertions map to an internal `ActorContext`.
- Actor context is stored per ASGI request and alternating-user isolation is tested.
- CI-only MCP probes can call the current CommandEndpoint and QueryEndpoint.
- The default MCP server advertises zero business tools.

### Not yet proven / not implemented as production behavior

- Cryptographic JWT validation, real issuer/audience/resource checks, JWKS rotation,
  revocation/introspection and OAuth metadata/discovery.
- Production identity mapping and lifecycle.
- Production MySQL-backed command/query endpoints and transaction/lock adapters.
- Production tool-specific schemas and approved business tool registry.
- Production operational deployment, TLS/proxy trust, secret management and monitoring.
- Full production MCP protocol/security conformance.

The CI token verifier is a static test double. It must never be described as OAuth
implementation or production authentication.

## 10. Delivery sequence

1. Keep current CI endpoint contracts stable; do not rewrite Command/Query core in the MCP
   transport work.
2. Define typed endpoint protocols only if needed to decouple the MCP adapter from concrete
   SQLite classes; avoid speculative abstractions without a production adapter.
3. Add a production composition root only after the production persistence adapter and runtime
   have been selected.
4. Implement fixed operation-specific MCP tool registrations over endpoint interfaces.
5. Add command/query bridge tests, negative tests and actor-isolation tests.
6. Keep the production allow-list empty until each operation passes all release gates.
7. Integrate the OAuth provider verifier as a transport identity adapter; it must not own
   application ACL decisions.

## 11. Explicit non-goals

This contract does not:
- implement OAuth or select Clerk/Auth0;
- approve any CLM command/query for production MCP exposure;
- grant or change ACL permissions;
- make the CI SQLite reference code production-ready;
- define MySQL DDL, migrations, stored procedures or ORM models;
- select a production host, deployment topology or secrets manager;
- change domain semantics, command permissions, query visibility or idempotency policy.


## 12. CI implementation correction — MCP tool error signaling

The first endpoint bridge returned application failures as ordinary successful tool data
(`{"ok": false, "error": ...}`). That shape is misleading to MCP clients: a denied or
failed operation must not look like a successful tool execution.

The CI bridge now raises the official Python SDK `ToolError` for every expected
`CommandError` from either endpoint. The SDK consequently returns a tool result with
`isError=true`, safe error text containing the stable application error code, and no
success `structuredContent`. Successful invocations retain the existing
`{"ok": true, "data": ...}` envelope.

Covered negative cases include:
- Project/ACL denial for command and query calls;
- missing Project membership;
- unknown command and unknown query;
- client attempts to inject trusted actor/permission fields;
- Query repository write attempt, which is rejected by the read-only session.

This is a correction to the CI adapter's error semantics; it does not change Command/Query
application contracts or authorize any production tool. The SDK error behavior follows the
official Python SDK v2 `ToolError` contract:
https://py.sdk.modelcontextprotocol.io/servers/handling-errors/

CI evidence for the error-signaling correction:
- Run #447: https://github.com/Val-Pot/CLM/actions/runs/50541118239 — SUCCESS.
- Run #448: https://github.com/Val-Pot/CLM/actions/runs/50541133822 — SUCCESS.
- Run #448 MCP SDK/HTTP suite: 23 tests passed; full ACL test discovery: 129 tests passed.
- Run #450: https://github.com/Val-Pot/CLM/actions/runs/50541181387 — SUCCESS.
- Run #450 MCP SDK/HTTP suite: 24 tests passed; full ACL test discovery: 130 tests passed.
- Run #450 includes the Query write-attempt-through-MCP integration test; the attempted
  INSERT is rejected and the stored fixture row remains unchanged.


## 13. CI validation — concurrent request identity isolation

The request-local ActorContext test now also sends 20 simultaneous HTTP requests through
the same ASGI application, alternating two verified test principals. Every response must
contain the actor mapped from that request's own bearer token; the expected sequence is
compared against all 20 responses.

Evidence:
- GitHub Actions Run #451: https://github.com/Val-Pot/CLM/actions/runs/50541288444 — SUCCESS.
- MCP SDK/HTTP suite: 24 tests passed.
- Full ACL test discovery: 130 tests passed.

This proves request-scope isolation in the CI ASGI fixture under concurrent requests. It
does not prove production JWT verification, production IdP behavior, distributed deployment
isolation, or MySQL concurrency safety.


## 14. CI fixtures for fixed MCP operation bindings

The CI endpoint test server now includes two fixed-operation examples in addition to the
generic test probes:

- `ci_test.record_fixed` always dispatches to the registered `ci_test.record` command.
- `ci_test.whoami_fixed` always dispatches to the registered `ci_test.whoami` query.

Their MCP input schemas do not contain `command_name` or `query_name`. The integration
test also places misleading operation-name values inside payload/filter data and confirms
that dispatch remains bound to the server-selected operation.

These remain CI-only tools. The generic `ci_test.command` and `ci_test.query` probes also
remain CI-only; none of these names are part of the production allow-list.

Evidence:
- GitHub Actions Run #453: https://github.com/Val-Pot/CLM/actions/runs/50541404583 — SUCCESS.
- MCP SDK/HTTP suite: 25 tests passed.
- Full ACL test discovery: 131 tests passed.

Run #452 failed because the test's expected tool-name set had not yet been updated for the
two newly registered CI fixtures. The assertion was corrected in the following commit;
Run #453 validates the corrected test and implementation together.


## 15. CI validation — reject client-supplied authorization context

The CI MCP adapter's recursive reserved-field guard now rejects caller-supplied actor,
submitter, role, permission, grant, and delegation context keys, including nested fields.
Negative tests cover actor/submitter IDs, role and role-assignment IDs, permission IDs,
grant IDs/scopes, delegation IDs/scopes, and nested trusted-identity data. Rejected calls
must produce `INVALID_REQUEST` MCP tool errors and must not create business or audit rows.

Evidence:
- GitHub Actions Run #454: https://github.com/Val-Pot/CLM/actions/runs/50541497291 — SUCCESS.
- MCP SDK/HTTP suite: 25 tests passed.
- Full ACL test discovery: 131 tests passed.

This guard is defense-in-depth at the CI transport adapter. The application layer remains
responsible for resolving and validating every business selector and authorization fact
from current server-side records.


## 16. MCP schema and result-contract audit — 2026-12-19

A source-level audit of the current CI adapter and its SDK-discovery tests identified a
remaining gap between fixed operation binding and strict operation-specific input schemas.

The two fixed-operation fixtures are statically bound to their application operations, and
their top-level schemas do not expose `command_name` or `query_name`. However, their
`payload` and `filters` arguments are annotated as `dict[str, object]`. The Python SDK
therefore receives a generic object/dictionary shape rather than a closed, operation-specific
contract. The current tests prove the absence of operation selectors but do not prove
required nested fields, rejection of unknown nested fields, value bounds, or UUID format
constraints at the MCP schema boundary.

The generic `ci_test.command` and `ci_test.query` probes intentionally remain flexible
CI-only dispatch probes. They must not be used as the schema model for production tools.

The result path also has a distinction that must remain explicit:
- Query results are required at runtime to be `ReadModel` instances and are unwrapped to
  `ReadModel.data` before returning.
- Command results are currently returned directly inside the success envelope. The adapter
  does not yet enforce a declared command-result DTO/schema.
- The MCP tool return annotations currently use `dict[str, object]`; they do not by
  themselves establish a closed output schema or prove that arbitrary nested values are
  JSON-safe, bounded, or free of internal fields.

This audit is a finding, not a claim that the gap has been fixed. No production schema,
result DTO, tool allow-list entry, or production behavior is approved by this section.

### Next implementation gate

Before treating fixed-operation fixtures as representative production patterns:
1. Define explicit typed input models for each fixed operation, with required fields,
   UUIDv7 and value constraints, and strict unknown-field behavior.
2. Define operation-specific command result DTOs and declared query ReadModel schemas.
3. Validate and serialize results through a single bounded JSON-safe boundary; reject
   unsupported values and unexpected internal fields without exposing implementation details.
4. Add SDK-discovery tests for required properties, types, additional-properties behavior,
   and result serialization, plus negative invocation tests proving invalid input never
   reaches the endpoint.
5. Keep generic probes CI-only and keep the production allow-list empty.



## 17. CI implementation — strict fixed-tool schemas and result DTOs

The two fixed-operation CI fixtures now use operation-specific Pydantic models rather than
unrestricted nested dictionaries:

- `ci_test.record_fixed` accepts a strict payload containing one required `value`
  string (1–200 characters); unknown fields are forbidden.
- `ci_test.whoami_fixed` accepts only an optional `marker` string (maximum 80
  characters); unknown fields are forbidden.
- Both fixed tools declare a UUIDv7-formatted `project_id` input constraint. The
  application UUID parser remains authoritative and validates the UUID version.
- The fixed command result is validated against `FixedRecordResult`.
- The fixed query ReadModel is validated against `FixedWhoamiResult`; the adapter
  returns only the declared actor ID, label and marker fields.
- MCP SDK output schemas are generated from the DTO return annotations, and runtime
  result validation rejects missing, malformed or unexpected fields.

The generic `ci_test.command` and `ci_test.query` tools remain deliberately generic
CI-only probes. They are not production schema examples and must not be registered in
the production tool catalogue.

Added integration checks cover generated input/output schemas, strict unknown-field
rejection, empty and malformed inputs, and the absence of business/audit writes when
validation fails. The fixed result tests assert the exact returned field sets.

**Scope limitation:** these are CI fixtures only. They do not establish production tool
schemas, production DTO choices, or a production allow-list. The next verification step
is a full GitHub Actions run against this commit; no CI result is claimed by this section.


## 18. CI verification — strict fixed-tool schemas and result DTOs

The first full CI run after introducing the strict fixed-tool input and output models
(Run #460) exposed two failures in the fixed Query result tests. The Query endpoint
returns the actor identifier in compact UUID hexadecimal form via `ActorContext.hex()`,
while `FixedWhoamiResult.actor_user_id` initially applied the hyphenated UUIDv7 pattern.

The output DTO constraint was corrected to validate the compact UUIDv7 representation.
No application endpoint, ACL rule, query handler, or production tool exposure was changed.

Verification:
- GitHub Actions Run #461: https://github.com/Val-Pot/CLM/actions/runs/50542500846 — SUCCESS.
- Full validation job: 133 tests passed.
- Separate MCP SDK suite: 27 tests passed.
- All workflow steps completed successfully.

This closes the CI verification gate for the current fixed-tool schema and result DTO
fixtures. It does not approve production schemas or populate the production MCP allow-list.

## 19. CI implementation — bounded JSON result boundary

A shared `_bounded_json_value` validator now checks the JSON-safe representation of
each fixed result DTO immediately before the DTO is returned by its MCP tool handler.

The validator:
- accepts only JSON primitives, lists and dictionaries with string keys;
- rejects bytes, Decimal values, arbitrary Python objects and other unsupported types;
- rejects NaN and positive/negative infinity;
- enforces maximum nesting depth, total node count, string/key length and serialized
  UTF-8 byte size;
- creates a detached normalized container representation for validation.

The fixed command and query paths still validate endpoint data against their exact
Pydantic result DTOs first (`extra="forbid"`). The bounded JSON check is then applied
to the DTO's JSON-mode dump. This means undeclared fields are rejected by the DTO,
rather than relying on an invented universal list of internal CLM field names.

The generic `ci_test.command` and `ci_test.query` probes remain unchanged and CI-only.
This bounded serializer is not a production tool approval or a production-wide
serialization policy.

A dedicated unit test module covers accepted JSON structures and negative cases for
unsupported types, non-finite numbers, non-string keys, excessive nesting/node count,
oversized strings and serialized payloads.

**Verification status:** implementation and tests have been committed; the corresponding
GitHub Actions run must complete successfully before this gate is considered closed.

## 20. CI verification — malformed endpoint result rejection

The MCP SDK integration suite now injects deliberately malformed results at the
Application Endpoint boundary and invokes the fixed tools through the official SDK.

Negative cases verify that:
- a command result containing an undeclared internal ACL field is rejected;
- a query ReadModel containing an undeclared internal storage field is rejected;
- a command result containing a non-JSON application value (`Decimal`) is rejected.

The tool returns a safe `INTERNAL_ERROR` tool error in each case. Endpoint result
details are not included in the public error text. These tests complement the
standalone bounded JSON validator tests: the DTO rejects undeclared fields and
unsupported values before serialization, while the bounded validator remains the
common JSON-safety check after DTO validation.

**Verification status:** tests have been committed; the corresponding GitHub Actions
run is pending. The production MCP allow-list remains empty.


## 21. CI implementation — sanitized application errors

The CI MCP adapter no longer forwards `CommandError.message` to MCP clients.
It maps the known public error classes to fixed descriptions and maps unrecognized
application error codes to `INTERNAL_ERROR`. The original exception remains chained
internally for test/debug execution, but its message is not included in the tool response.

A protocol-level negative test injects a deliberately sensitive internal detail into an
`INTERNAL_ERROR` and verifies that the MCP response contains only the safe public code
and description.

Scope remains CI-only. This change does not define the final production error catalogue,
and it does not authorize any production MCP tools.

**Verification status:** implementation and test are committed; the corresponding
GitHub Actions run must complete successfully before this gate is considered closed.


## 22. CI implementation — bounded inbound JSON payloads

The generic CI-only command and query probes now validate and normalize incoming
`payload` and `filters` before constructing application requests or dispatching
to the Command/Query endpoints. The existing JSON boundary limits are applied to
input objects as well as fixed-tool results:

- maximum nesting depth: 8;
- maximum total JSON nodes: 512;
- maximum string and object-key length: 4,096 characters;
- maximum serialized UTF-8 JSON size: 16,384 bytes;
- only JSON primitives, arrays and string-keyed objects are accepted.

Inputs outside these bounds return a safe `INVALID_REQUEST`; endpoint dispatch is
not reached. The transport identity/authorization-field guard still runs after
normalization. This applies to the flexible generic CI probes and does not turn
them into production tools or establish production request-size policy.

Integration tests cover overlong strings, excessive nesting and excessive filter
node counts, including the no-write assertion for rejected command payloads.

**Verification status:** implementation and tests are committed; the corresponding
GitHub Actions run must complete successfully before this gate is considered closed.


## 23. Consolidated MCP boundary hardening — generic endpoint result and exception paths

The generic CI-only command and query probes now apply the bounded JSON validator to
endpoint results before constructing MCP responses. Query results must still be
`ReadModel` instances; their data is copied and bounded before return. This closes
the previously intentional flexibility gap at the generic fixture's output boundary
without treating generic probes as production tool patterns.

Both generic endpoint invocation paths also fail closed for unexpected Python
exceptions. They return a fixed `INTERNAL_ERROR` description and do not forward
exception messages or representations. Known `CommandError` codes continue to use
the fixed public error mapping; unknown codes are mapped to `INTERNAL_ERROR`.

The consolidated protocol tests inject:
- unexpected command and query endpoint exceptions containing deliberately sensitive
  text, and verify that text is absent from MCP responses;
- unsupported `Decimal` values in generic command and query endpoint results, and
  verify safe `INTERNAL_ERROR` responses.

### Consolidated audit status

The current CI boundary suite now has explicit coverage for:
- empty default production MCP registry;
- fixed operation-to-command/query mappings and no client-supplied operation selector
  in fixed tool schemas;
- trusted ActorContext sourced from request-local authenticated HTTP state;
- concurrent request identity isolation;
- independent Command and Query ACL behavior and read-only Query repository;
- recursive rejection of client-supplied actor/role/permission/grant/delegation selectors;
- strict fixed-tool input schemas and minimized fixed output DTOs;
- bounded input payloads and bounded JSON-safe output values;
- malformed endpoint result rejection and sanitized expected/unexpected exception paths.

These results apply to CI fixtures and reference endpoints only. They do not establish
production OAuth/JWT verification, production transport deployment, production MySQL
transaction/concurrency behavior, or a production MCP tool allow-list. The production
allow-list remains empty.

**Verification status:** consolidated changes are committed; the corresponding
GitHub Actions run must complete successfully before this section is considered verified.


## 24. Consolidated audit follow-up — identity mapping failure and release boundary

The CI bearer middleware now distinguishes an unmapped verified identity from an
unexpected identity-mapper infrastructure failure:
- an unmapped identity remains a fail-closed HTTP 403;
- an unexpected mapper exception returns a generic HTTP 503 response and does not
  expose exception details.

A transport integration test injects an internal mapper exception and verifies the
safe 503 response.

### What the consolidated CI audit establishes

The official SDK test suite exercises the current CI/reference implementation across
tool discovery, Streamable HTTP construction, bearer-header handling, request-local
identity mapping, concurrent actor isolation, fixed and generic endpoint bridges,
Command/Query ACL behavior, read-only Query access, bounded JSON input/output,
strict fixed DTOs, and safe error responses.

Run #470 passed all workflow steps. Its MCP SDK suite executed 35 tests successfully.
This verifies the current CI fixtures, not production readiness.

### Remaining production release gates — not implemented by this CI work

The following requirements remain open and must not be inferred from the passing CI:
1. Real OAuth/JWT verification, issuer/audience validation, key rotation, revocation,
   discovery metadata and production identity mapping.
2. HTTPS deployment, trusted proxy configuration, secret management and network policy.
3. HTTP request-body limits, per-principal/client rate limits, concurrency limits and
   execution timeouts at the production transport/runtime boundary. The CI JSON
   argument bounds are not a substitute for these controls.
4. Production MySQL 8.4 repositories, transactions, locking and multi-session tests.
5. Owner-approved production tool catalogue entries, operation-specific schemas,
   production persistence and ACL evidence for each operation.

The default MCP server still advertises zero tools. Generic and fixed `ci_test.*`
tools exist only in the explicit CI endpoint test server. No production allow-list
entry has been added.

**Verification status:** the identity-mapper fail-closed change and its test are
committed; the next GitHub Actions run must pass before this follow-up is closed.

## 25. End-to-end MCP JSON output limit verification

The generic CI-only endpoint bridge now has end-to-end official-SDK tests for all
four output bounds enforced by the bounded JSON validator:

- maximum per-string length and maximum nesting depth (Run #544);
- maximum total JSON node count and maximum serialized UTF-8 byte size (Run #545).

The tests inject oversized/deep command and query endpoint results, then verify that
the MCP tools return sanitized INTERNAL_ERROR responses. The tests exercise the
actual bridge path; they are not limited to direct unit calls of the serializer.

Evidence:
- Commit `c15e9d635505f78f24b8accd1052370d1b4da926`; Run #544 SUCCESS:
  https://github.com/Val-Pot/CLM/actions/runs/50555303951.
- Commit `65eeaac057512f85c81f5b43db4bfe8ae1053ab5`; Run #545 SUCCESS:
  https://github.com/Val-Pot/CLM/actions/runs/50599930144.

This closes the CI test gate for bounded MCP JSON result depth, node count,
per-string length and serialized-byte size. It does not establish HTTP body-size,
rate-limit, timeout, production transport, OAuth/JWT, production database, or
production allow-list readiness. No production MCP tool is approved.

## 26. CI Web/MCP adapter error sanitization

A source audit found that the in-process Web/MCP adapter fixtures returned raw `CommandError.message` text, while the official-SDK MCP bridge already mapped application errors to fixed public descriptions. This could expose infrastructure diagnostics through the fixture adapters and made their error behavior inconsistent.

`tools/command_layer/adapters.py` now maps `FORBIDDEN`, `INVALID_REQUEST`, and `STATE_CONFLICT` to fixed public descriptions. `INTERNAL_ERROR` and every unknown application error code map to the fixed `INTERNAL_ERROR` description. Raw exception messages are not returned. Web and MCP fixture adapters share this mapping.

Tests inject a sensitive-looking internal message and an unknown infrastructure error code, asserting that Web and MCP return identical sanitized results and that the internal detail is absent.

CI evidence:
- Commit `b60234f4031bf2d2fc099fc364175a7387ffbca8`: implementation; Run #546 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50600236209.
- Commit `7311284f516568d1741307e5c2a069bc4fdc7ac8`: tests; Run #547 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50600254196.

This is error sanitization in the in-process CI fixtures only. These fixtures are not HTTP serializers and do not establish production Web/MCP transport security. The generic adapter success envelopes still do not define operation-specific public DTO schemas; fixed MCP SDK tools validate their DTOs separately. No production allow-list or runtime behavior is changed.
