# CLM Domain Repository Ports and Runtime Composition Contract — 2026-12-20

## Purpose and status

This document defines the next stable application boundary between CLM domain use cases and persistence/transport adapters. It is a **target contract**, not a claim that all current handlers have already been migrated.

The SQLite CI reference remains unchanged as the executable reference for existing handlers. The ports below do not introduce a database driver, SQL dialect, production identity provider, HTTP framework or messaging vendor. MySQL/InnoDB is outside this stage.

## 1. Domain repository port catalogue

The port catalogue is split by domain responsibility rather than by table or SQL statement.

| Port | Responsibility | Core operations |
|---|---|---|
| ProjectRepository | Project lookup and workspace boundary | project lookup, workspace ID |
| MembershipRepository | Active membership and participant identity | active participant, scoped participant, membership state |
| ContributionInputRepository | Submitted input and normalized values | create, add values, assign profile, scoped reads |
| EvidenceRepository | Evidence metadata and attachment relations | register, scoped lookup, attach to input/measurement, list |
| ReviewRepository | Verification and Acceptance records | create, supersede current record, list |
| AgreementRepository | Agreement, parties and contribution rules | scoped lookup, create, party changes, rule lookup |
| ContributionRepository | Recognition and source allocation | recognize, add source, scoped lookup, supersede, withdraw, list |
| ValuationRepository | Contribution valuations | create, scoped lookup, supersede, withdraw, list |
| LedgerRepository | Append-only ledger and corrections | post, scoped lookup, correction, own/project lists, balances |
| AuditRepository | Durable accepted-operation audit writes | append event |
| AuthorizationRepository | Server-resolved current access facts | command facts, query facts, delegation facts |
| LockRepository | Explicit transaction-bound lock acquisition | Project anchor, typed resource lock |

Canonical Python protocols are defined in `tools/command_layer/domain_ports.py`. The machine-readable method catalogue is `PORT_CATALOGUE` in that module.

### Contract rules

1. All identifiers are canonical domain IDs. Ports do not accept transport-specific encoded identifiers.
2. All project-scoped reads require a Project ID and return only records in that Project. A caller-provided object ID never substitutes for the Project scope.
3. Repository methods return typed records/value objects or explicit absence; they do not leak driver cursors or driver exceptions to domain handlers.
4. Mutation methods are available only from a write bundle bound to the active command UnitOfWork.
5. Read bundles are bound to a read-only session and expose no mutation capability.
6. Audit writes in a command use the same write transaction as the business mutation.
7. Authorization facts are resolved from trusted server-side state; ports never accept client-supplied role, permission or membership claims.
8. Lock methods are explicit and transaction-bound. A normal read is not an implicit lock.
9. Repository adapters own SQL, row mapping, database error translation and dialect-specific locking.
10. External storage and notification calls are not repository methods and must not be executed inside a retryable DB transaction.

## 2. Transaction-scoped repository bundles

Two bundle interfaces are defined:

- `WriteRepositoryBundle`: project, membership, contribution input, evidence, review, agreement, contribution, valuation, ledger, audit, authorization and lock ports, all sharing one UnitOfWork.
- `ReadRepositoryBundle`: read-side domain ports sharing one ReadOnlySession; no audit or mutation methods.

`RepositoryBundleFactory` is the composition seam that constructs these bundles from the corresponding persistence capability.

No concrete factory is shipped in this block. Existing handlers still use the current SQL-capable UnitOfWork/ReadOnlyQueryRepository path. That is an acknowledged migration gap, not a hidden compatibility adapter.

## 3. Production-neutral runtime composition contract

`tools/command_layer/runtime.py` defines:

- `RuntimeConfig`: explicit command/query definitions, immutable allow-lists, persistence factories, trusted identity resolver and shared application dependencies;
- `TrustedIdentityResolver`: resolves an already-authenticated transport principal to the trusted ActorContext;
- `build_application_runtime`: validates the complete definition/allow-list match, composes frozen registries and returns an `ApplicationRuntime`;
- `ApplicationRuntime.handle_command/handle_query`: denies unlisted operation names before identity resolution, resolves actor from the trusted principal, then delegates to the existing Command/Query endpoint.

### Runtime invariants

- Allow-lists are immutable `frozenset` values.
- Every definition must be present in the corresponding allow-list and every allow-listed name must have exactly one definition.
- Duplicate names and missing/extra definitions fail closed.
- Empty allow-lists are valid and expose no operations. There is no wildcard/default registration.
- Actor identity is resolved from a transport principal, never from request payload fields.
- Existing Command/Query authorization still executes after identity resolution.
- Runtime composition does not authenticate a raw bearer token. The transport must first validate it and supply a trusted principal.
- The runtime does not open network listeners or manage process lifecycle.

The function currently reuses the existing generic composition primitive. The CI builders remain named and documented as CI-only; this new module is a composition contract, not a claim that a production runtime has been deployed.

## 4. Dependency graph

```text
Transport adapter
  | authenticate external credential
  | construct trusted principal
  v
TrustedIdentityResolver -> ActorContext
  |
  v
ApplicationRuntime (fixed allow-list)
  |
  +--> CommandEndpoint -> authorization -> locks -> handler -> audit -> commit
  |
  +--> QueryEndpoint -> query access -> read-only session -> handler
                         |
                         v
                 domain repository bundle
                         |
              persistence adapter / driver
```

The intended future migration is for handlers to depend on domain ports/bundles, not to add SQL to the transport or runtime module. Until that migration is completed, current SQL-based CI handlers remain the reference implementation.

## 5. Operation adoption gates

A port's existence does not make an operation production-ready. For each operation, adoption requires:

1. Identify all current SQL reads/writes and external side effects.
2. Map each statement to one or more named repository methods.
3. Define typed input/output records and null/not-found semantics.
4. Implement SQLite reference adapter methods and preserve existing behavior.
5. Migrate the handler to the port without importing SQL or database-driver types.
6. Verify project isolation, ACL, lock ordering and transaction/audit atomicity.
7. Add adapter contract tests and failure injection.
8. Implement and test the production persistence adapter in its separately authorized stage.
9. Bind the operation to a trusted identity and transport DTO.
10. Add it to a non-empty production allow-list only after explicit approval.

## 6. Current status and limitations

| Item | Status |
|---|---|
| Domain repository protocol catalogue | Defined |
| Write/read bundle contracts | Defined |
| RepositoryBundleFactory contract | Defined |
| Concrete SQLite domain repository bundle | Not implemented |
| Migration of current handlers to domain ports | Not implemented |
| Production persistence adapter | Not implemented |
| Trusted identity resolver interface | Defined |
| Production identity provider/verifier | Not implemented |
| Explicit runtime composition contract | Defined and CI-tested |
| Production transport / listener | Not implemented |
| Production operation allow-list | Empty |

## 7. Acceptance

- [x] Named domain ports cover the current contribution, evidence, review, agreement, valuation, ledger, audit, authorization and lock responsibilities.
- [x] Read and write repository bundles are distinct.
- [x] Bundle factory contract is runtime-checkable.
- [x] Runtime composition requires immutable explicit allow-lists.
- [x] Definition/allow-list mismatch and duplicate definitions fail closed.
- [x] Unlisted requests are denied before identity resolution.
- [x] Ports and runtime have no database-driver dependency.
- [ ] Existing SQL-backed handlers migrated to repository ports.
- [ ] Concrete SQLite domain repository bundle implemented.
- [ ] Production persistence and identity adapters implemented.
- [ ] Production transport deployed.

**Conclusion:** the domain repository and runtime composition contracts are now explicit and testable. The next implementation block is the concrete SQLite domain repository bundle and migration of one complete vertical slice to it. No MySQL work is authorized or implied by this contract.


## 8. SQLite adapter implementation tranche — 2026-12-20

Added `tools/command_layer/sqlite_domain_repositories.py` with concrete SQLite implementations for the currently covered Project, Membership, ContributionInput, Evidence and Audit write-side ports, plus Project/Membership/ContributionInput/Evidence read-side adapters. The factory binds write repositories to one active UnitOfWork and read repositories to one read-only session. Adapter contract tests are in `tests/sqlite_domain_repository_adapter_contract_test.py`.

This is intentionally recorded as a **partial adapter tranche**, not a completed full domain bundle. Review, Agreement, Contribution, Valuation, Ledger, Authorization and Lock repositories are not implemented by this adapter yet. The bundle exposes those unavailable slots as `None`; callers must not treat it as a complete `WriteRepositoryBundle` or `ReadRepositoryBundle`. Existing ContributionInput command/query handlers are still SQL-backed and have not yet been migrated to these ports. The next acceptance gate remains completing the missing adapters and then migrating the full ContributionInput vertical slice, including authorization/validation lookups and audit persistence, with unchanged ACL, isolation and rollback behavior.

The SQLite adapter is for executable CI reference only. It does not establish production locking, production error mapping, or MySQL compatibility. No MySQL work was performed.
