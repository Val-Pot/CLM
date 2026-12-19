# CLM Command Layer — Project archive/restore CI slice

**Status:** CI-only command models and test doubles. Not production runtime code.

## Scope

This slice adds two domain command models to the existing dependency-injected CommandHandler harness:

- `project.archive`: accepts only an expected current status of `COMPLETED` or `CANCELLED`, checks the current status under the Project-serialized command transaction, invokes an injected archive-eligibility guard, then appends the `ARCHIVED` transition.
- `project.restore`: requires current status `ARCHIVED`, an explicit target of `COMPLETED` or `CANCELLED`, invokes an injected restore-integrity guard, then appends the transition.

Both commands use the exact existing ACL manifest permission codes and PROJECT scope. The shared handler performs Project anchor acquisition, authorization, transaction ownership and success AuditEvent append. Command failures propagate through the handler and roll back the transaction.

## Source-grounded lifecycle boundaries

The Project Domain Model allows archive from COMPLETED or CANCELLED after required closing procedures and the archive date. Restore from ARCHIVED does not reactivate ordinary work; it returns to a terminal business state. The ER model names the existing permissions `project.archive` and `project.restore`, and requires Project status plus immutable transition history to change atomically.

The command models deliberately inject the archive and restore guards. They do not invent the detailed retention clock, closing checklist, integrity criteria, or role grants. Candidate role grants in the ACL manifest are not treated as effective authorization.

## Tests

The test suite checks:
- exact permission code and PROJECT scope are passed through the shared handler;
- Project anchor precedes current-status reads;
- stale expected status is rejected;
- non-terminal archive source and ACTIVE restore target are rejected;
- archive/restore guard failures roll back without transition or success audit;
- ACL denial prevents lifecycle execution;
- successful transition is followed by the shared success AuditEvent inside the same transaction.

## Limits

These are Python CI contract models with fakes. They do not establish:
- production database repositories or MySQL/InnoDB behavior;
- actual row locking, isolation, deadlock or race-freedom;
- complete lifecycle commands for DRAFT/FORMING/ACTIVE/PAUSED/COMPLETED/CANCELLED;
- real archive/restore guard implementation;
- effective role-to-permission grants or production ACL;
- public API or MCP operation names.

No MySQL DDL/migration, production runtime adapter, or database privilege configuration is created by this slice.
