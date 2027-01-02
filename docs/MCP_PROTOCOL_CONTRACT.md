# CLM MCP Protocol Contract

**Status:** Normative repository contract for the deployed SQLite MCP pilot and its test clients.
**Applies to:** `/mcp`, MCP authentication middleware, MCP tool registry, SDK transport adapter, and CI smoke clients.
**Related contracts:** `MCP_SERVER_TRANSPORT_AND_APPLICATION_BOUNDARY_CONTRACT_2026-12-19.md`, `MCP_CLM_APPLICATION_BINDING_CONTRACT_2026-12-19.md`, `mcp_tool_catalog.v1.json`, `operation_dto_contracts.py`.

> This document records the implemented pilot behavior, not future production authorization. Where behavior is not implemented or not established by tests, it is marked as a limitation rather than inferred.

## 1. Normative rules

1. The official Python MCP SDK owns MCP framing, JSON-RPC, protocol negotiation, Streamable HTTP transport, session handling and tool protocol encoding. CLM code must not reimplement these.
2. The remote transport is Streamable HTTP over HTTPS. The MCP endpoint is `POST /mcp` (the SDK also handles protocol-defined HTTP methods).
3. Every HTTP request is independently authenticated. A session identifier is transport state only, never identity or authorization.
4. Bearer credentials are accepted only in the HTTP `Authorization: Bearer <token>` header. Query-string and tool-argument credentials are forbidden.
5. Authentication establishes a verified external identity and a fresh request-scoped CLM actor. It does not grant Project membership, role, permission or ACL access.
6. MCP transport scopes and CLM application ACL are separate gates.
7. Tool names, schemas and dispatch targets are server-owned. Clients cannot select arbitrary commands, queries, handlers, permissions or repositories.
8. Default tool exposure is deny. The production allow-list remains empty unless separately approved.
9. Any implementation change affecting externally observable MCP behavior must update this document, machine-readable schemas/catalogue where applicable, and contract tests in the same change.

## 2. Implemented pilot deployment profile

| Item | Contract |
|---|---|
| Public endpoint | `https://<configured-host>/mcp` |
| Transport | MCP Streamable HTTP |
| Authentication | HTTP Bearer token |
| MCP transport scope | `clm:mcp` |
| Registration endpoint | `POST /registration/project` (separate HTTP application route, not an MCP tool) |
| Registration scope | `clm:register` |
| Invitation claim scope | `clm:onboarding` |
| Identity mapping | Verified issuer + subject resolved by CLM SQLite identity mapping |
| Actor context | Fresh per authenticated request |
| Business tool exposure | Deny by default; production allow-list empty in catalogue |
| Database in current pilot | SQLite |
| Server implementation | Official Python MCP SDK, pinned by deployment requirements/lock |
| Business authorization | CLM CommandEndpoint / QueryEndpoint and server-side ACL |

The actual deployed host is configuration, not part of the protocol contract. Do not put credentials in URLs.

## 3. HTTP authentication contract

### 3.1 Request

Protected MCP requests carry exactly one Authorization header:

`Authorization: Bearer <access-token>`

The token is verified by the configured verifier. The verified principal contains:
- exact issuer;
- exact subject;
- verified scopes;
- optional profile attributes only when supplied by the trusted verifier.

The identity key is the exact issuer/subject pair. Do not lowercase, trim, recast or derive it from email/display name.

### 3.2 Outcomes

| Condition | HTTP status | Safe error |
|---|---:|---|
| Missing, duplicate, malformed or invalid bearer credential | 401 | `invalid_token` |
| Valid token lacks `clm:mcp` | 403 | `insufficient_scope` |
| Verified identity has no eligible CLM mapping | 403 | `access_denied` |
| Identity/authentication service cannot complete safely | 503 | `server_error` |
| Valid identity and scope | Continue to MCP SDK app | — |

The implementation must fail closed. Tokens must not be logged. The middleware resolves the actor for each HTTP request and places it in request-local ASGI state; no shared mutable current-user field is allowed.

### 3.3 Registration bootstrap route

`POST /onboarding/claim` is an independent invitation-claim route, not MCP protocol traffic. It requires `clm:onboarding` and creates only a pending join request; it never activates membership. Founder approval remains mandatory.\n\n`POST /registration/project` is an independent registration route, not MCP protocol traffic. It requires `clm:register`, an `Idempotency-Key`, and the registration JSON contract defined by `tools/mcp_server/project_registration.py`. Its purpose is project/identity onboarding. A successful registration does not imply membership in another user's Project and does not prove Contributor ACL within that Project.

## 4. MCP protocol lifecycle

The SDK owns wire-level behavior. A conforming client must:
1. Open the Streamable HTTP transport to the configured `/mcp` endpoint.
2. Send the SDK-generated `initialize` request using a protocol version supported by the pinned SDK/server.
3. Complete the SDK-defined initialization handshake (including the initialized notification where required by the SDK).
4. Use the established client session to call `tools/list`.
5. Invoke a tool only if it is present in the returned server catalogue and its documented input schema is satisfied.
6. Treat tool-level application failures according to the SDK result's error indicator and the stable CLM error contract; do not infer success from HTTP 200 alone.

Do not handcraft JSON-RPC requests in ordinary smoke tests. Use the SDK client and transport APIs. A low-level raw HTTP protocol test is allowed only as a dedicated conformance test with literal messages tied to the selected MCP specification version.

The exact SDK Python API is version-dependent. Client scripts must use the API shape from the exact pinned dependency version. They must not pass guessed keyword arguments or assume tuple arity. The SDK pin and client API compatibility check are part of CI.

## 5. Tool catalogue and schemas

The source of truth for operation exposure and operation identifiers is:
- `docs/mcp_tool_catalog.v1.json` — machine-readable operation catalogue and exposure status;
- `tools/mcp_server/operation_dto_contracts.py` — typed candidate DTO contracts;
- server registration code — actual registered tool names and dispatch wiring;
- MCP SDK-generated `tools/list` — runtime-visible tool names and JSON schemas.

These sources serve different purposes and must agree. A catalogue entry marked blocked or not approved must not appear in the production tool registry. Runtime tools/list must not advertise undocumented tools.

For each exposed tool, record:
- stable tool name and description;
- exact input JSON Schema, required/optional fields and constraints;
- output structured-content schema and content behavior;
- command/query endpoint and fixed operation identifier;
- transport scope and CLM permission code;
- Project/object scope rules;
- side-effect/idempotency semantics;
- stable application error codes and safe messages;
- approval status and tests.

Do not treat a tool's name or description as an ACL grant.

## 6. Application authorization boundary

For each tool invocation:
1. SDK validates and dispatches the MCP request.
2. HTTP middleware authenticates the bearer token and resolves a fresh actor.
3. Server resolves the exact registered tool name to its fixed operation.
4. Input is validated against the tool schema.
5. The fixed CommandEndpoint or QueryEndpoint is invoked with the trusted actor out-of-band.
6. The application layer resolves current user status, Project membership, permission, object scope, delegation and business invariants.
7. Only the approved DTO is serialized.

Client-provided actor IDs, user IDs, roles, grants, permissions, delegation facts and ownership assertions are never authoritative. A Project ID is an untrusted selector and must be checked against current ACL.

Command tools perform one application command under its transaction and audit policy. Query tools use read-only query paths and independent query authorization. MCP transport must not automatically retry non-idempotent commands.

### 6.1 Private PPAM application adapter (not an MCP tool surface)

The production PPAM application gateway and its signed HTTP client are internal
application adapters, not production MCP tool registrations. The CI-only
integration harness is a separate test composition on the shared CLM MCP SDK
runtime. It registers only the fixed test tools `ppam.matching.run` and
`ppam.ranking.run` in addition to the existing negotiation/draft test tools.
Those two operations call the fixed PPAM `matching/run` and `ranking/run`
private HTTP routes; their MCP arguments contain source identifiers and a
versioned ranking policy, never a caller-supplied MatchingResult, score or
actor assertion. The workflow seeds only persisted source snapshots and
disclosure consent, then creates MatchingRun and RankingRun through the actual
MCP client/server path. This CI registration is not imported by the production
server, does not modify the production catalogue/allow-list, and grants no
production exposure approval.


The CLM PPAM application gateway and its signed HTTP client are internal
application adapters, not MCP protocol endpoints or tool registrations. They
consume only the verified identity stored in request-local authentication
state and call a fixed PPAM private HTTP route. They do not accept identity,
actor or principal assertions from MCP tool arguments.

The PPAM gateway may read a persisted RankingRun and may start negotiation
only when both the selected RankingRun and MatchingRun identifiers are
provided. PPAM independently verifies project membership, candidate
eligibility and snapshot provenance. A successful CLM authentication does not
grant PPAM project access.

The private transport origin is constrained independently of MCP exposure:
HTTPS is required for non-loopback, non-local deployments. For the initial
same-host Docker Compose deployment, the only permitted plain-HTTP origin is
the fixed internal service endpoint `http://ppam:8080` on the dedicated
private Compose network. Loopback HTTP remains available to isolated tests.
Arbitrary plain-HTTP hosts, URL credentials, non-origin paths, query strings
and fragments are rejected by the CLM client. This exception is not a public
HTTP ingress and does not authorize attaching Caddy or another public service
to the PPAM network.

Changes to this internal adapter do not change the public MCP tool catalogue,
schemas, or allow-list. The private adapter contract and its transport tests
are maintained in `docs/CLM_PPAM_PRODUCTION_INTEGRATION.md` and
`tests/mcp/test_ppam_gateway.py` / `tests/mcp/test_ppam_internal_client.py`.
No PPAM operation is thereby approved for public MCP exposure.

The private PPAM adapter also supports the durable draft-inclusion lifecycle:
`drafts/inclusion/get` is a read-only query, while
`drafts/inclusion/decide` is an idempotent command. The command carries only
the session and draft version, property ID, INCLUDE/EXCLUDE decision, expected
snapshot revision, and optional reason. The PPAM service resolves the verified
identity to its own project membership and remains authoritative for
project-principal authorization, property-level policy, concurrency, immutable
snapshot persistence and idempotent replay. The CLM gateway does not accept or
forward actor, principal, authority or timestamp assertions. These routes do
not become MCP tools and do not create or amend a CLM Agreement.


The signed private PPAM HTTP client applies a bounded response-body budget
before decoding JSON. Its default maximum is 4 MiB, which accommodates the
supported 100-candidate by 100-rule ranking envelope; deployments may configure
a stricter limit. A response exceeding the configured budget is rejected and
is never partially decoded or treated as a successful ranking. The limit is
enforced consistently for initial ranking responses, idempotent replay, and
ranking reads. This is an internal CLM-to-PPAM application transport constraint,
not a change to MCP framing, public tool schemas, or the production allow-list.
The 100-by-100 response-size and replay/read behavior is covered by
`tests/mcp/test_ppam_client_response_budget.py` and the paired bridge
regressions.

### 6.2 Formal Agreement proposal command (CI/pilot business surface)

The fixed CI/pilot business MCP adapter exposes
`clm.agreement.propose_version`, mapped only to the CommandEndpoint operation
`agreement.version.propose`. Its payload contains exactly
`agreement_id` and `agreement_version_id`; Project ID is supplied in the
outer project-scoped request envelope. The command resolves the authenticated
actor to the Founder AgreementParty, verifies that the referenced version is
the latest complete draft amendment on an active Agreement, and freezes it as
`PROPOSED`. The client cannot supply a party role, confirmation, hash, status,
or activation assertion.

The proposal command does not itself accept or publish the Agreement. Each
required AgreementParty must separately confirm the exact proposed snapshot;
publication and activation remain separate guarded lifecycle transitions.
Initial onboarding submission performs its proposal transition inside the same
Command Layer Unit of Work as the OnboardingCase transition to
`AWAITING_ACCEPTANCE`.

This is a fixed business adapter contract for the SQLite pilot and its CI
integration tests. It does not change the empty production MCP allow-list and
does not approve this operation for public production exposure. The exact
registered tool name, payload shape, and fixed dispatch are covered by
`tests/mcp/test_contract_business_server.py`.

## 7. Results and errors

- Successful tools return the operation-specific structured DTO, plus SDK content representation as defined by the server implementation.
- Application errors are returned as tool results marked as errors, with stable safe application codes.
- Unknown tools and invalid protocol parameters are rejected by the SDK/server boundary.
- HTTP authentication failures happen before MCP dispatch and use HTTP status codes.
- Internal exceptions, SQL details, stack traces, tokens, ACL facts and hidden cross-Project object identifiers must not be exposed.
- HTTP 200 does not mean a tool operation succeeded; clients must inspect the MCP tool result error flag.

The normative application error mapping is maintained by the application/operation DTO contracts and the transport boundary contract referenced above. When a new error becomes externally observable, update both the mapping and its tests.

## 8. Session, state and request isolation

- MCP session identifiers are not authentication credentials.
- Authentication and actor resolution are performed per HTTP request, including follow-up requests in an established MCP session.
- No actor, Project role, ACL decision or delegation may be cached in session state as authoritative.
- SDK-managed protocol state is allowed only for protocol compatibility.
- Client disconnect, cancellation and timeout behavior follows the pinned SDK and must be covered by transport tests.
- Application idempotency is defined by the command/registration contract, not by MCP transport retries.

## 9. Version and dependency policy

The SDK version is part of the wire/client contract. The exact MCP SDK dependency is pinned to `mcp==2.4.1` in both `requirements-mcp-pilot.txt` and `requirements-server-pilot.txt`. This exact version was observed in the successful deployed authenticated smoke run 52983443808 (2026-12-31), where both Founder and Contributor completed `initialize` and `tools/list`.

Required policy:
1. Keep the exact shared pin `mcp==2.4.1` in both dependency manifests.
2. Install that same exact version for server, protocol tests and smoke client.
3. Upgrade only in a dedicated dependency change.
4. In that change, run protocol conformance and client API compatibility tests before accepting the upgrade.
5. Record the tested SDK version and supported MCP protocol version in this document.
6. No client may depend on unverified function signatures, timeout parameter names, context-manager tuple shapes or return types.

Verified deployed client API evidence: run 52983443808 installed `mcp==2.4.1`; the authenticated smoke client completed the SDK `initialize` handshake and `tools/list` for both Founder and Contributor. The test used the SDK `streamable_http_client` context manager and `ClientSession` interface. This verifies that exact client path, not every optional SDK API.

## 10. Required contract test suite

CI must cover, at minimum:

### Wire/protocol
- initialize and protocol-version negotiation;
- initialized lifecycle;
- tools/list and schema equality;
- tools/call success and tool-level error result;
- unknown tool and invalid arguments;
- supported cancellation/timeout behavior;
- session behavior supported by pinned SDK.

### HTTP/authentication
- absent, malformed, duplicate and invalid bearer token;
- insufficient scope;
- unmapped/ineligible identity;
- per-request actor isolation;
- query-string token rejection;
- auth failure before tool dispatch;
- token and sensitive data redaction.

### Application boundary
- every runtime tool maps to one fixed operation;
- no generic command/query dispatch;
- independent query and command ACL;
- cross-Project and object-level denial;
- disabled/inactive user and participant;
- no actor/role/permission spoofing;
- audit/transaction behavior for side effects.

### Contract drift
- runtime `tools/list` names equal the approved runtime catalogue;
- runtime input schemas equal checked-in schemas;
- blocked/unapproved operations are absent;
- dependency version equals the recorded exact pin;
- documentation/catalogue/schema changes accompany public tool changes.

## 11. Change-management rule (mandatory)

Any PR changing one or more of the following must update this contract and relevant machine-readable sources/tests in the same PR:
- endpoint, transport, HTTP method or middleware order;
- auth header, verifier, scope, issuer/subject mapping or status behavior;
- protocol version, SDK version, transport options or session behavior;
- tool name, description, input/output schema, annotations or registration;
- application operation mapping, ACL boundary or error mapping;
- registration/onboarding HTTP routes that are part of the same deployed surface.

The PR checklist must state:
- which contract section changed;
- whether runtime tools/list or HTTP behavior changed;
- which contract tests cover the change;
- the exact SDK version tested;
- whether any compatibility break exists.

A contract update without implementation/test evidence must be marked proposed, not implemented. An implementation change without its contract update is incomplete and must fail review/CI.

## 12. Known limits and explicit non-claims

- The MCP server pilot's production tool allow-list is empty unless a separately approved deployment catalogue says otherwise.
- Existing CI fixtures and local SDK scaffolds do not prove production OAuth discovery or cryptographic token validation unless those exact paths are exercised by tests.
- SQLite tests do not prove MySQL locking/concurrency behavior.
- A separate Contributor identity registered into its own project proves identity authentication and MCP handshake only. It does not prove membership/role/ACL behavior in the Founder's Project.
- This document does not authorize production tool exposure, new ACL grants, MySQL migrations, production deployment changes or Core Auth changes.

## 13. Authoritative implementation references

- Transport/application boundary: `docs/MCP_SERVER_TRANSPORT_AND_APPLICATION_BOUNDARY_CONTRACT_2026-12-19.md`
- Application binding: `docs/MCP_CLM_APPLICATION_BINDING_CONTRACT_2026-12-19.md`
- Tool catalogue: `docs/mcp_tool_catalog.v1.json`
- Operation DTOs: `tools/mcp_server/operation_dto_contracts.py`
- Auth middleware: `tools/mcp_server/auth.py`
- Server pilot composition: `tools/mcp_server/server_pilot.py`
- MCP runtime: `tools/mcp_server/runtime.py`
- Registration route: `tools/mcp_server/project_registration.py`
- SDK dependency declaration: `requirements-mcp-pilot.txt`
- MCP/HTTP/auth contract tests: `tests/mcp/test_mcp_server_contract.py`, `tests/mcp/test_server_pilot_http_security.py`, `tests/mcp/test_mcp_operation_dto_contracts.py`, `tests/mcp/test_mcp_tool_catalog.py`

External normative reference: https://modelcontextprotocol.io/specification/


## 14. Same-Project onboarding and role-isolation E2E

The workflow `.github/workflows/mcp-same-project-acl-e2e.yml` runs
`scripts/mcp_same_project_acl_emulated_e2e.py`. It uses an in-process Core
Backend emulator and a temporary SQLite database. It does not require pre-issued
Founder/Contributor bearer-token secrets, access the deployed VPS, or mutate a
persistent database.

The emulator authenticates two synthetic Core accounts through the same
`/auth` -> `/token` -> `/user/authorized` exchange used by the Core adapter.
CLM then issues its own short-lived credentials through `POST /auth/core/login`.
Unmapped identities receive only `clm:register`; after public project
registration establishes the exact issuer/subject mapping, the login boundary
issues `clm:mcp`, `clm:register`, and `clm:onboarding`. The Core credentials
are never forwarded to MCP and the emulator does not mint CLM JWTs.

The onboarding scope permits only the one-time invitation-claim boundary. A
claim creates a pending join request and does not grant Project membership,
role permissions, invitation administration, or approval authority. Founder
approval remains the only activation boundary. Contributor ACL and cross-Project
isolation checks remain unchanged.

The scenario verifies:
1. Core-emulator authentication and registration-only token issuance for both identities.
2. Public, idempotent registration of separate Founder and Contributor bootstrap Projects.
3. CLM token issuance after exact external identity mapping.
4. Founder invitation, Contributor claim, pending-state denial and duplicate-claim rejection.
5. Founder review and approval, active ProjectParticipant creation, and post-approval access.
6. Duplicate approval/replay rejection.
7. Contributor denial from Founder-only invitation and join-request administration.
8. Cross-Project denial for Founder attempting to administer the Contributor's separate Project.

The remote deployed-pilot scenario remains a separate concern and is not claimed
by this emulator-backed workflow. This workflow validates the integrated CLM
application, Core login boundary, scopes, SQLite lifecycle, and ACL behavior
without depending on manually provisioned bearer tokens.


## 15. PPAM bilateral negotiation E2E (CI-only)

The PPAM P6.2 integration workflow uses the shared CLM MCP runtime and a
separate CI-only PHP service. The test registry includes
`ppam.negotiation.counterpropose` solely to exercise the PPAM domain's
counterproposal transition through the real MCP client/server path. It is not
part of the production tool catalogue or production allow-list.

The bilateral participation scenario verifies that:
1. A candidate proposes a contractual compensation term.
2. The project principal counterproposes the same property and advances its
   proposal revision.
3. The superseded proposal revision cannot be accepted.
4. The candidate accepts the exact active counterproposal revision.
5. The parties separately agree the weekly-hours term.
6. The session completes only after all contractual properties are AGREED.
7. Idempotent retry does not append a duplicate event, and the resulting PPAM
   draft remains explicitly non-binding.

The CI fixture uses two distinct authenticated identities and PPAM-owned
authorization. It proves the integrated MCP-to-PHP domain path, not production
identity mapping, legal acceptance, CLM Agreement creation, or economic effects.
