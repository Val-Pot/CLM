# CLM MCP ↔ Core Integration — Block 3

**Status:** CI composition and real MCP HTTP-to-endpoint integration tested.
**Scope:** SQLite CI reference only. No production persistence or business tool exposure.

## Composition

The new `tools/mcp_server/application.py` provides
`create_ci_authenticated_application_app(...)`. It composes the existing
components without duplicating their responsibilities:

1. CI application endpoints: `CommandEndpoint` and `QueryEndpoint`;
2. CI-only MCP bridge: `create_ci_endpoint_test_server`;
3. provider-neutral HTTP authentication and request-scoped ActorContext;
4. official MCP SDK Streamable HTTP runtime.

The factory validates endpoint types and injects endpoints, verifier and identity
resolver. It does not own or construct database connections, transactions, ACL
facts, permission codes, audit events, or domain handlers.

## Verified end-to-end behavior

The new tests use the actual MCP SDK client and Streamable HTTP ASGI transport.
They verify:
- fixed command tool reaches only the CommandEndpoint with a CommandRequest;
- fixed query tool reaches only the QueryEndpoint with a QueryRequest and ReadModel;
- authenticated ActorContext is passed separately from request payload/filters;
- alternating Alice/Bob/Alice HTTP requests reach the endpoints with the matching
  internal actor identity;
- missing transport scope is rejected before either endpoint is invoked;
- the CI server registers only the four existing `ci_test.*` probes.

The suite also reuses the repository's real SQLite MCP application fixture to
exercise the new composition root with actual CommandEndpoint and QueryEndpoint
instances, real registered handlers, ACL resolvers, Unit of Work, audit writer,
and read-only query session. It verifies the command write and audit row in SQLite
and the query ReadModel returned through MCP. Endpoint doubles remain in the smaller
composition-isolation tests.

## Boundaries retained

- Command and Query are separate endpoints and separate authorization paths.
- Command owns its transaction and audit behavior; MCP opens no transaction.
- Query returns a minimized ReadModel; MCP does not receive a database connection.
- ActorContext is request-local and cannot be selected by tool arguments.
- MCP does not accept generic client-selected command/query names in its fixed probes.
- No production business tool or production allow-list entry is added.

## Not claimed

This block does not establish production readiness. The current endpoints and
application builders are SQLite CI reference implementations. A production
composition root must wait for approved production persistence and runtime
adapters. OAuth provider selection, cryptographic token verification, production
identity mapping, MySQL, DDL and migrations remain outside this block.
