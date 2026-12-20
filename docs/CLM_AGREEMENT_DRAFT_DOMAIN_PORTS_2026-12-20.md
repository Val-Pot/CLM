# Agreement draft domain repository ports — 2026-12-20

## Scope

SQLite CI/reference only. This change migrates the existing Agreement draft vertical slice behind domain repository ports. It does not publish Agreements, confirm parties, change AgreementVersion lifecycle semantics, or add production persistence.

## Implemented operations

- Agreement creation;
- adding an active same-Project AgreementParty;
- removing a party from a draft Agreement;
- creating a draft AgreementVersion with the existing date, text and SHA-256 validation rules;
- writing the corresponding AuditEvent through the shared repository bundle.

## Port boundary

`AgreementRepository` now expresses domain operations for Agreement draft lifecycle. The SQLite adapter owns SQL statements and row mapping. The application handlers no longer import or instantiate `UnitOfWorkRepository`, and contain no SQL statements.

A separate `AgreementReadRepository` protocol and SQLite read-only implementation expose only read methods. Mutation methods are absent from the read repository object.

The Agreement, Project/Membership and Audit repositories are obtained from one transaction-scoped write bundle. The business mutation and AuditEvent continue to share the command Unit of Work.

## Verification

The existing Agreement draft application contract tests retain the previous behavior checks: same-Project active parties, draft-only mutation, version prerequisites, foreign-Project denial, exact permissions and audit failure behavior. New repository adapter tests cover write-port persistence and read-only capability separation.

## Explicit limits

- SQLite is a CI reference, not a production persistence adapter.
- No MySQL, production transactions, concurrency or lock behavior is claimed.
- Review, Contribution, Valuation, Ledger, Authorization and Lock ports remain unimplemented in the SQLite bundle.
- Agreement publication, party confirmation and Agreement reads remain outside this slice.
