# CLM — SQLite economic command atomicity and idempotency acceptance

**Status:** implementation candidate; CI verification required.  
**Base:** `sqlite/canonical-contract-economics`.  
**Database:** SQLite only.

## Scope

This block validates the shared CommandExecutionPipeline receipt boundary. It does not approve economic ACL grants, publish MCP tools, or change production allow-lists.

## Acceptance scenarios

1. Same project, actor, command and idempotency key with the same request hash returns the stored response. The handler, business write and audit write execute once.
2. Reusing the key with a different request hash returns `IDEMPOTENCY_KEY_REUSED` and produces no additional effects.
3. An audit failure rolls back the business write, partial audit write and idempotency receipt as one transaction. Retrying the same key can then complete.
4. A handler failure leaves no business write, audit write or receipt. Retrying the same key can then complete.
5. Receipt identity is scoped by project, actor and command, not by key alone.

## Interpretation

The tests exercise SQLite transaction behavior through the shared pipeline and the repository callback contract. They are not evidence of multi-process locking behavior or a different database engine's transaction semantics.

## Security boundary

- Candidate economic permissions remain inactive.
- MCP command/query/tool allow-lists remain empty unless independently approved.
- No changes to `main`.
- No MySQL artifacts or workflows.
