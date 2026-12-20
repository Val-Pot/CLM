# Adapter Error and Information-Leakage Audit — SQLite CI

## Scope

This audit covers the application-facing response boundary implemented by the in-process Web/MCP adapter fixtures. It is a CI contract audit, not evidence of production HTTP or MCP transport security.

## Public error mapping

| Internal CommandError | Public adapter code | Public message | Rationale |
|---|---|---|---|
| INVALID_REQUEST | INVALID_REQUEST | Request is invalid | Safe request-shape feedback |
| FORBIDDEN | FORBIDDEN | Request is not authorized | No authorization details |
| NOT_FOUND | FORBIDDEN | Request is not authorized | Conceals whether an inaccessible object exists |
| STATE_CONFLICT | STATE_CONFLICT | Request conflicts with the current state | No internal state details |
| DOMAIN_INVARIANT | STATE_CONFLICT | Request conflicts with the current state | Domain rule text is not exposed |
| REVIEW_LOCKED | STATE_CONFLICT | Request conflicts with the current state | Review lock internals are not exposed |
| CONCURRENCY_RETRY_EXHAUSTED | STATE_CONFLICT | Request conflicts with the current state | Retry/locking details are not exposed |
| INTERNAL_ERROR | INTERNAL_ERROR | Application operation failed | Database and implementation details are not exposed |
| Unknown code / unexpected exception | INTERNAL_ERROR | Application operation failed | Fail closed with generic response |

## Verified CI cases

- Web and MCP fixtures return the same sanitized public error shape.
- Internal exception messages containing SQL, table names, constraint text, credentials, and foreign object identifiers are not copied into adapter responses.
- Query endpoint exceptions are sanitized at the adapter boundary.
- Principal resolver exceptions are converted to generic authorization failure.
- NOT_FOUND is collapsed into FORBIDDEN to prevent cross-project object-existence probing.
- Existing strict envelope validation and trusted-principal resolution tests remain in place.

Executable coverage: `tests/command_layer_adapter_boundary_test.py`.

## Audit and rollback boundary

The adapter boundary intentionally does not return exception text or stack traces. Application command handlers are still responsible for transactional audit semantics: successful mutation and its audit event commit together; a failed command must not leave a partial mutation or success audit. Rejected attempts are not universally written to a durable security audit stream by this CI reference. The verified contract is narrower: denied commands do not execute the success audit callback, and an audit failure rolls back both business and partial audit writes. A separate durable security-event channel for rejected attempts is not implemented.

## Limitations

1. These are in-process fixtures, not deployed Web or MCP servers.
2. No production HTTP status mapping, JSON-RPC error mapping, request correlation, rate limiting, or operational logging policy is established here.
3. Internal diagnostics are not exposed through the response contract; a production observability channel with access controls and redaction remains a deployment requirement.
4. SQLite CI does not prove MySQL/InnoDB behavior.

## Acceptance status

The adapter response sanitization cases above are executable regression tests. Production transport and operational audit controls remain outside this stage and must be implemented before enabling a production MCP allow-list.
