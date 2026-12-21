# ProjectDecision CI application slice

**Date:** 2026-12-20  
**Branch:** `physical/mysql-design`  
**Boundary:** SQLite CI reference only.

## Implemented surface

The module `tools/command_layer/project_decision_application.py` composes two named operations through the shared application root:

- `project.decision.create` — fixed permission `project.decision.create`;
- `project.decision.list` — independent read permission `project.decision.view`.

The command validates the exact payload, UUIDv7 identifiers, title and participant snapshot. The author must be an active ProjectParticipant and must appear in the snapshot. Every snapshot participant must be active in the same Project. Cross-Project and inactive participants are rejected.

Creation writes the immutable ProjectDecision record and participant snapshot. The shared dispatcher invokes the AuditEvent writer in the same Unit of Work, so failure rolls back all three effects. Participant roles are server-derived: the actor's participant row is AUTHOR and the remaining snapshot rows are INFORMED.

The list query is Project-scoped, independently authorized, read-only and returns the recorded decision plus its participant snapshot. It does not expose the participant comment field.

## Deliberately excluded

- Acknowledgement mutation;
- supersession mutation;
- Governance voting/quorum;
- production role grants or ACL seed changes;
- production transport/MCP exposure;
- MySQL DDL, migrations or concurrency claims.

The existing ProjectDecision catalogue/test material does not yet settle acknowledgement state transitions, same-outcome retry semantics, audit event semantics for acknowledgement, or the approved successor-chain cardinality. Those rules must be specified before exposing mutation commands.

## Verification

Contract tests are in `tests/project_decision_application_contract_test.py`. They exercise composed command/query dispatch, exact and independent permissions, atomic creation plus audit, cross-Project rollback, author inclusion, and deny-by-default registration.

SQLite tests validate this CI reference only. They do not prove MySQL/InnoDB locking or race safety.
