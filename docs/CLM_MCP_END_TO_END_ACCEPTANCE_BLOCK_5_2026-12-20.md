# CLM MCP End-to-End Acceptance — Block 5

Date: 2026-12-20  
Branch: `physical/mysql-design`  
Status: acceptance suite implemented; GitHub Actions acceptance and SQLite reference runs passed.

## 1. Purpose and boundary

This block verifies the complete **CI/reference** path:

`official MCP SDK client → Streamable HTTP → bearer boundary → CI MCP tool → application bridge → real CommandEndpoint / QueryEndpoint → SQLite CI fixture`

It does not publish production business tools and does not change the production MCP allowlist.

The distinction is material:

- The business operation catalog contains 24 operations (14 commands and 10 queries).
- All 24 catalog entries remain `blocked`; the production allowlist remains empty.
- The CI bridge exposes four test-only tools: `ci_test.command`, `ci_test.query`, `ci_test.record_fixed`, and `ci_test.whoami_fixed`.
- The fixed probes reach the real SQLite-backed CI command/query endpoints. The generic CI probes exercise dispatch and validation boundaries against the fixture's deliberately small CI command/query registry.
- This is **not** an E2E test of all 24 business operations. Those operations do not yet have approved MCP input schemas and bounded public result DTOs, and are not registered as MCP tools.

## 2. Acceptance suite added

File: `tests/mcp/test_mcp_end_to_end_acceptance.py`

The suite uses the official MCP SDK client over the actual Streamable HTTP ASGI application and the existing SQLite CI fixture. It covers:

1. Exact CI tool discovery; no `clm.*` production tools appear.
2. Successful command and query calls through HTTP, authentication, MCP, application composition, Core endpoints and SQLite.
3. Persisted command result and audit row, with the authenticated actor identity.
4. Alice/Bob/Alice actor isolation across separate requests.
5. Core ACL denial for a non-authorized actor and denial of a cross-project query.
6. Missing token, invalid token, insufficient scope and unmapped identity rejection before Core dispatch.
7. Strict input rejection and attempts to smuggle actor/role fields.
8. Unknown operation rejection by the CI registry.
9. Read-only query behavior and bounded/minimized query DTO output.
10. Transaction rollback when audit persistence fails after the command handler has written.
11. Sanitization of internal Core errors at the MCP boundary.
12. Catalog guard: 24 blocked, zero approved, empty production allowlist.

## 3. What this suite can establish

The passing GitHub Actions run establishes that the tested CI/reference composition works for the concrete fixture operations and scenarios above. It can also establish that the catalog's deny-by-default state is preserved.

It cannot establish:

- production OAuth/JWT verification, because the verifier is a deterministic CI fake;
- persistent production issuer/subject-to-CLM-user mapping;
- correctness of MCP schemas and DTOs for the 24 catalog operations;
- production deployment, transport hardening, rate limits, secret management, token revocation, or operational monitoring;
- MySQL persistence behavior or production concurrency behavior.

## 4. Production blockers retained

The following remain explicit blockers and are not waived by this acceptance suite:

1. Approval and implementation of a production identity provider and token-validation profile.
2. Persistent trusted external identity mapping.
3. Strict operation-specific input schemas for each exposed operation.
4. Approved bounded command result DTOs and minimized query DTOs.
5. Production application composition and a separately reviewed production tool allowlist.
6. Deployment and operational security review.

No OAuth provider is selected in this block. No MySQL/DDL/migration work is included.

## 5. Execution record

The initial run #690 exposed a test-harness lifecycle defect: the SDK Streamable HTTP session manager may only be started once per server instance. The acceptance helper was corrected to create a fresh CI server/application per MCP client while retaining the same Core fixture. The subsequent run passed.

| Check | Status |
|---|---|
| Acceptance suite committed | Implemented |
| Workflow step committed | Implemented |
| Initial run #690 | Failed: reused single-lifecycle SDK session manager; corrected |
| SQLite schema validation #691 | PASS — corrected lifecycle; imported fixture tests were also discovered |
| SQLite schema validation #692 | PASS — focused acceptance suite: 10 tests |
| SQLite CI Reference #199 | PASS |
| SQLite CI Reference #201 | PASS |
| Production readiness | Not established |
| 24 production tools | Blocked / unpublished |

CI links:
- [SQLite schema validation #692](https://github.com/Val-Pot/CLM/actions/runs/50643321275)
- [SQLite CI Reference #201](https://github.com/Val-Pot/CLM/actions/runs/50643321298)
- [Earlier validation #691](https://github.com/Val-Pot/CLM/actions/runs/50643118642)
- [Earlier SQLite CI Reference #199](https://github.com/Val-Pot/CLM/actions/runs/50643118736)
- [Initial failed run #690, corrected in #691](https://github.com/Val-Pot/CLM/actions/runs/50642916964)
