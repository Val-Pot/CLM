# CLM Command Layer — Python CI harness

**Date:** 2026-12-19  
**Status:** CI-ONLY TEST IMPLEMENTATION  
**Runtime status:** Not production code; no deployment or runtime placement decision is implied.

## Purpose

The Python package under `tools/command_layer/` is an executable test harness for validating Command Layer orchestration contracts in GitHub Actions. It exists only to support automated tests at different levels while production architecture and runtime technology remain undecided.

## Implemented in the initial slice

- Trusted actor context is passed separately from command payload.
- A command must declare a non-empty Project ID and explicit permission.
- One command executes inside one injected Unit of Work.
- Project anchor acquisition is the first business lock.
- Current Project-scoped authorization is evaluated after the Project anchor.
- Command execution and success AuditEvent append occur in the same Unit of Work.
- Authorization failure prevents command execution and audit append; the Unit of Work rolls back.
- Stable error codes are represented by `CommandError`.

## Deliberate limits

- The harness uses dependency-injected protocols and test doubles; it does not connect to SQLite or MySQL.
- No real SQL transaction, row lock, deadlock retry, isolation-level, or concurrency guarantee is claimed.
- PT-03 typed-resource ordering is not yet implemented.
- ACL policy data and Allocation permissions are not invented.
- No Allocation or Contribution business command is implemented in this first slice.
- No HTTP, MCP, PHP, deployment, or production adapter is created.
- No MySQL DDL or migration is created or modified.

## Next test slices

1. Add a deterministic PT-03 lock coordinator model and order-violation tests.
2. Add ACL manifest adapter tests against the existing versioned permission catalog.
3. Add rollback and atomic audit tests with a transactional test repository.
4. Add domain command models for Project lifecycle, Allocation and Contribution recognition, keeping unresolved Allocation ACL decisions explicit.
5. Add MySQL 8.4 integration tests only when a canonical approved schema and safe test fixture are available.
6. Add two-session InnoDB concurrency tests before making any race-safety claim.

## Interpretation of CI results

A passing run proves only that this Python harness satisfies the tests implemented for it. It does not prove that a future production Command Layer has the same behavior, nor that SQLite behavior predicts MySQL/InnoDB locking behavior.
