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

The SQLite CI reference factory is implemented in `tools/command_layer/sqlite_domain_repositories.py`. The Review, Contribution, Valuation and Ledger write/read adapters are wired into the lifecycle bundles. The corresponding lifecycle handlers receive the write bundle from the command pipeline; read models consume the read bundle.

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
| Concrete SQLite domain repository bundle | SQLite CI adapters are present for the listed ports, including Authorization and Lock; remaining unrelated vertical slices are not migrated. |
| Migration of current handlers to domain ports | Review, Contribution, Valuation and Ledger lifecycle handlers and their read models are migrated; other SQL-backed handlers remain outside this tranche. |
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
- [x] Review, Contribution, Valuation and Ledger lifecycle handlers migrated to repository ports.
- [x] Concrete SQLite reference adapters and read-only projections implemented for those four lifecycle ports.
- [x] SQLite CI Authorization adapter resolves only explicitly approved ACL grants and rechecks persisted delegation use.
- [x] SQLite CI Lock adapter validates Project anchors and typed resource targets; SQLite BEGIN IMMEDIATE remains a coarse database-writer lock, not row-level or production locking.
- [ ] Remaining SQL-backed handlers migrated to domain ports.
- [ ] Production persistence and identity adapters implemented.
- [ ] Production transport deployed.

**Conclusion:** the domain repository and runtime composition contracts are now explicit and testable. The next implementation block is the concrete SQLite domain repository bundle and migration of one complete vertical slice to it. No MySQL work is authorized or implied by this contract.


## 8. SQLite adapter implementation tranche — 2026-12-20

Added `tools/command_layer/sqlite_domain_repositories.py` with concrete SQLite implementations for the currently covered Project, Membership, ContributionInput, Evidence and Audit write-side ports, plus Project/Membership/ContributionInput/Evidence read-side adapters. The factory binds write repositories to one active UnitOfWork and read repositories to one read-only session. Adapter contract tests are in `tests/sqlite_domain_repository_adapter_contract_test.py`.

This is intentionally recorded as a **partial adapter tranche**, not a completed full domain bundle. Review, Agreement, Contribution, Valuation, Ledger, Authorization and Lock repositories are not implemented by this adapter yet. The bundle exposes those unavailable slots as `None`; callers must not treat it as a complete `WriteRepositoryBundle` or `ReadRepositoryBundle`. Existing ContributionInput command/query handlers are still SQL-backed and have not yet been migrated to these ports. The next acceptance gate remains completing the missing adapters and then migrating the full ContributionInput vertical slice, including authorization/validation lookups and audit persistence, with unchanged ACL, isolation and rollback behavior.

The SQLite adapter is for executable CI reference only. It does not establish production locking, production error mapping, or MySQL compatibility. No MySQL work was performed.


## 9. Review, Contribution, Valuation and Ledger tranche — 2026-12-20

The next lifecycle tranche now adds concrete SQLite write adapters and separate read-only adapters for Review, Contribution, Valuation and Ledger. The write and read bundles expose these implementations rather than `None`. The command pipeline can attach the transaction-scoped write bundle to the trusted command context; the read dispatcher already supplies the read bundle to query handlers.

The Review, Contribution, Valuation and Ledger lifecycle command modules no longer issue SQL directly. They call domain repository methods for invariant reads, state transitions, aggregate writes, posting, correction and AuditEvent persistence. The lifecycle read models for Review, Contribution, Valuation and Ledger now read through their domain ports. Measurement read projection remains session-backed because MeasurementRepository is outside this tranche.

Contract tests cover the four write ports, read-only capability separation, handler SQL-boundary checks and shared UnitOfWork rollback of business and audit writes. These tests are committed and the full SQLite CI validation workflow passed on the current PR head. The run includes the new lifecycle adapter contracts, Review and Recognition/Valuation command contracts, and Ledger posting/correction contracts.

**Remaining gaps:** Other command/query vertical slices may still use the legacy SQL-capable UnitOfWork/read-session path. SQLite remains a CI reference only. No MySQL schema, adapter, transaction or concurrency work is included.


## 10. SQLite lock adapter — CI reference only

The write bundle now exposes `SQLiteLockRepository`. It validates Project anchors and typed resource targets against the canonical SQLite fixture while the command UnitOfWork is active. The actual SQLite exclusion remains the adapter's existing `BEGIN IMMEDIATE`; the port methods do not claim row-level locks and do not emulate production `SELECT ... FOR UPDATE`. A contract test covers valid targets, missing targets and unknown resource types. At that point Authorization was deliberately unimplemented; Section 11 records the subsequent adapter. Candidate ACL role mappings must not be treated as approved grants.


## 11. SQLite authorization adapter — CI reference only

The repository bundle now binds SQLiteAuthorizationRepository to the active write UnitOfWork and to the read-only session for query-side fact resolution. The adapter uses the approved-grant resolver and reads current User, ProjectParticipant, Workspace membership and role-assignment state from the canonical SQLite fixture. Candidate ACL mappings remain denied; only entries in approval_policy.approved_grants can resolve.

The authorization port requires an explicit UTC now value for direct command/query facts. Delegation resolution additionally requires the persisted delegation ID and exact subject/object target. Each use re-reads the persisted delegation and checks the delegator's current direct approved permission in the same active write transaction. The current ACL manifest has no approved contribution_input.create_for_other direct grant, so delegated use correctly remains denied until that grant is explicitly approved. This adapter does not approve or seed ACL policy.

Tests cover approved versus candidate grants, expiry, read-only query resolution and fail-closed delegated use. This remains a SQLite CI adapter, not a production identity or persistence implementation.


## 12. Evidence and Measurement attachment tranche — 2026-12-21

The SQLite CI reference now routes the following Evidence operations through transaction-scoped domain repositories:

- AttachEvidenceToOwnInput: scoped Input owner lookup, Evidence owner lookup, duplicate-link check and attachment insert.
- RegisterEvidenceUpload: duplicate staged-storage locator lookup and immutable Evidence metadata insert.
- AttachEvidenceToMeasurement: Measurement parent lookup, same-Project Evidence lookup, duplicate-link check and attachment insert.
- EvidenceContentAccess: linked storage locator lookup through the Evidence read port; parent visibility, fresh evidence.view authorization and provider-issued short-lived access remain separate checks.

All three command audit writers now append through AuditRepository in the same UnitOfWork. The SQLite bundle adds a narrow MeasurementRepository / MeasurementReadRepository for scoped MeasurementRecord lookup. The external object-storage operation remains outside the database transaction: upload staging occurs before metadata registration, and the content provider is called only after authorization and parent-visibility checks.

The new Evidence and Measurement methods are part of the canonical PORT_CATALOGUE; SQLite write/read bundles expose the corresponding capabilities. Existing behavior and error codes are retained by the Evidence attachment, upload-registration and Measurement attachment contract suites.

Still outside this tranche: Measurement creation/read projections beyond the parent lookup, and any other legacy SQL-backed handlers. This is a SQLite CI reference migration only; it does not claim production persistence or concurrency behavior.


## 13. ContributionInput rule assignment tranche — 2026-12-21

The append-only ContributionInput-to-AgreementRule assignment command now uses the ContributionInput domain port for all persistence reads and writes: current assignment lineage, Project-scoped Input/Agreement/Version/Rule context, historical process profile at submission, rule measurement/valuation flags, downstream-processing existence checks and append-only assignment insertion. Its audit event is appended through the shared AuditRepository in the same UnitOfWork.

The handler no longer issues SQL. SQLite adapter contracts exercise the new repository operations; the composed post-submission lifecycle E2E suite retains coverage for initial assignment, duplicate assignment denial, explicit append-only replacement, replacement denial after verification starts, contribution-type mismatch and audit-failure rollback.

This completes the currently identified ContributionInput/Evidence command migration tranche for the SQLite CI reference. It does not claim that every remaining Command Layer handler or Measurement read projection has been migrated, and it does not add MySQL work.


## 14. Agreement consent and Work lifecycle repository adoption — 2026-12-21

The SQLite CI reference now routes AgreementParty resolution, AgreementVersion lookup and confirmation, publication prerequisites, contribution-rule creation, repayment-policy creation, and Agreement publication through AgreementRepository. WorkItem creation/completion, WorkLog creation, Agreement-rule binding, Executor ownership checks, verification prerequisite checks, acceptance state changes, and recognition-source Agreement/Executor checks now use AgreementRepository, WorkRepository, ContributionInputRepository, ReviewRepository and ContributionRepository.

The SQLite write and read bundles now expose WorkRepository / WorkReadRepository. Agreement summary and WorkItem list queries use the read ports. The shared review/recognition handlers continue to own Verification, Acceptance and Contribution mutations; the contract layer only enforces Agreement-specific preconditions. Parent visibility for review commands now uses ContributionInputRepository.

The composed contract lifecycle E2E suite remains the behavioral acceptance test for Founder/Executor consent, publication, WorkItem/WorkLog lifecycle, verification, acceptance and recognition. The remaining SQL-backed contract operations are the economic lifecycle (CompensationObligation, ProjectIncomeEvent, repayment Allocation, Settlement confirmation and Agreement closure) plus compensation/settlement read projections and the query-access adapter. These are the next migration block. SQLite CI only; no MySQL DDL or production concurrency claim.


## 15. Contract economics and Settlement repository adoption — 2026-12-21

The SQLite CI contract lifecycle now routes CompensationObligation creation and source binding, ProjectIncomeEvent registration, repayment Allocation, Settlement creation and bilateral confirmation, and Agreement closure checks through the ProjectIncomeRepository, CompensationRepository, SettlementRepository, AgreementRepository and WorkRepository ports. The existing SQLiteContractEconomicsRepository remains the CI persistence/economics adapter behind those ports; application handlers no longer instantiate it or issue SQL.

Agreement closure now obtains obligation facts, unfinished WorkItem count, unpaid Settlement count and unresolved Allocation count through repositories, then applies the existing domain closure invariant before the Agreement status transition. Agreement compensation and Settlement list projections also use read repositories. The shared Project transaction and audit writer remain the command boundary; no provider I/O is introduced.

The query-access authorization callback now resolves AgreementParty access through AgreementReadRepository, and the Measurement read projection uses MeasurementReadRepository. The contract lifecycle application module no longer issues SQL directly. The wider Command Layer audit still has a ProjectDecision mutation adapter to move behind ports. This is still SQLite CI reference work only; no MySQL DDL, migrations or production concurrency claims are made.


## 16. Contract query-access and Measurement read projection — 2026-12-21

AgreementParty query access now uses AgreementReadRepository, including active User and ProjectParticipant state; the contract query callback no longer reads tables directly. Project Measurement listing now uses MeasurementReadRepository and retains the same bounded Project-scoped read model. Together with the prior command migration, the contract lifecycle application and its four read projections now delegate persistence to domain repositories; the remaining identified SQL-backed Command Layer vertical is ProjectDecision mutation.


## 17. ProjectDecision create/list repository adoption — 2026-12-21

ProjectDecision creation and listing now use a dedicated ProjectDecisionRepository / ProjectDecisionReadRepository. Active author and participant snapshot validation, immutable decision insertion, participant snapshot insertion and Project-scoped list projections are all adapter operations. The command audit event uses the shared AuditRepository in the same UnitOfWork. The old generic WriteRepository and raw-SQL read bundle were removed from the ProjectDecision application slice.

The composed ProjectDecision application contract suite continues to cover author inclusion, same-Project active participant validation, rollback on cross-Project participant, independent create/list permissions and Project-scoped list visibility. The separate acknowledgement/supersession CI mutation reference remains a distinct test harness and is not reclassified as the ProjectDecision create/list application.


## 18. Application SQL boundary regression contract — 2026-12-21

The domain-port runtime contract suite now audits the composed application/handler/query modules and fails if they contain direct execute, executemany, fetch_one or fetch_all calls. Persistence SQL remains in concrete SQLite repository adapters, transaction/locking infrastructure and the isolated Delegation-use reader; application orchestration is required to depend on named domain ports. The audited modules include Agreement, Work, ContributionInput, Evidence, Measurement, Ledger, ProjectDecision and their composition/query entry points.


## 19. ProjectDecision acknowledgement and supersession commands — 2026-12-21

The composed ProjectDecision CI application now registers participant acknowledgement/disagreement and decision supersession commands. Both use ProjectDecisionRepository operations; acknowledgement resolves its subject participant from the persisted participant row and is constrained by the Command Layer own-subject guard. A same-current-outcome retry is a no-op without a duplicate audit event; changing the outcome preserves the original acknowledgement timestamp. Disagreement requires a non-empty comment; NOT_REQUIRED is terminal.

Supersession validates the effective predecessor, single-successor rule, same-Project chain, cycle prevention, and a fresh snapshot of currently active participants. Successor creation, predecessor status transition, participant snapshot and audit event share one UnitOfWork. These are SQLite CI command semantics only.

The canonical SQLite schema currently has no durable response-history or request-idempotency records. The older mutation reference uses TEMP tables for those extra checks; this PR does not promote those fixtures to canonical persistence or claim durable request-key idempotency / response-history retention. Those require a separate domain/schema decision. No MySQL DDL, migrations or production concurrency claim is included.


## 20. Delegation-use repository adoption — 2026-12-21

Persisted Delegation use facts now flow through the explicit `DelegationRepository` port. The SQLite adapter owns the joined read of Delegation, delegator ProjectParticipant and delegate User within the active command UnitOfWork; the policy component no longer issues SQL or depends on SQLite cursor behavior.

The authorization adapter composes that repository with the current direct-permission resolver, rechecks the delegator's direct grant in the same transaction, and returns the delegator identity from the same persisted fact record. This removes the second ad hoc Delegation lookup from the authorization adapter.

The write repository bundle exposes the transaction-bound DelegationRepository. Runtime boundary contracts now include `delegation_policy.py` in the SQL-free application/policy audit and require the Delegation port in the port catalogue. Existing policy checks are unchanged: transferable permission allow-list, no self-delegation, no subdelegation, no scope widening, active participant/delegate, direct source permission and validity interval on every use.

This is SQLite CI reference work only. It does not add Delegation create/revoke/list commands, decide the unresolved Delegation query visibility policy, approve ACL role grants, or establish production concurrency behavior. No MySQL work is included.

## 21. Delegation create/revoke command tranche — 2026-12-21

The SQLite CI reference now composes `delegation.create` and `delegation.revoke` through the shared Command Layer and the transaction-scoped `DelegationRepository` port.

Creation validates the active delegator ProjectParticipant, active delegate User, direct current source permission, manifest transferable-permission allow-list, no-self/no-subdelegation rules, exact Project/object scope and finite UTC validity interval. The new Delegation row and its AuditEvent are written inside the same command UnitOfWork. Revocation is a conditional ACTIVE → REVOKED transition that preserves the row; only the original delegator may revoke it. Repeated/stale revocation fails closed. Both commands require the fixed `delegation.manage` permission and the Project anchor lock.

No `delegation.list` or `delegation.get` query was added: query visibility remains unresolved. The manifest's FOUNDER and PROJECT_MANAGER `delegation.manage` mappings remain candidate and were not approved or activated. Consequently the canonical SQLite authorization adapter continues to deny those candidate grants; application contract fixtures may inject an explicitly approved authorization result but do not alter the canonical ACL policy.

The new repository tests cover active/inactive identity lookup, persisted creation, revocation, repeat-revoke conflict and row preservation. Audit atomicity is provided by the existing shared pipeline contract: audit append executes before the same UnitOfWork commits. This is SQLite CI reference work only; no production adapter, transport exposure, role-grant approval or MySQL work is included.


## 22. Delegation query visibility and read projection — 2026-12-21

The previously recorded D-01 visibility rule is now implemented in the SQLite CI reference:

- A delegator can list and read only Delegation records created for their own ProjectParticipant.
- A designated delegate can list and read only Delegation records naming that User as delegate. This remains available for historical/revoked records while the User account is active.
- A caller with an explicitly approved `delegation.manage` Project grant can list and read all Delegation records in that Project. Founder and Project Manager receive no implicit visibility; candidate grants remain inert.
- `delegation.list` and `delegation.get` are named Query Layer definitions. The access resolver checks the exact record for detail queries, and cross-Project or non-visible identifiers fail closed without disclosing whether another record exists.
- The read projection is backed by a dedicated `DelegationReadRepository` capability exposed only through the read-only repository bundle. SQL is confined to the SQLite adapter; the application query module is covered by the SQL-free boundary audit.
- The returned projection includes lifecycle, scope, validity, reason and actor fields needed to understand the delegation record. It does not expose unrelated Project data.

Contract tests cover delegator/delegate visibility, unrelated-user denial, explicit project-wide visibility, Project isolation, detail lookup and absence of mutation methods on the read repository. No ACL grant was approved or activated by this tranche. This remains SQLite CI reference work only; no production transport allow-list or MySQL work is included.


## 23. Delegation Query repository composition — 2026-12-21

The Delegation list/detail access policy no longer constructs the concrete SQLite repository bundle. Its composition root now receives an explicit read repository bundle factory and uses that same port composition for the pre-dispatch access-facts read. Query handlers continue to receive the read bundle through the QueryDispatcher. This keeps the policy module independent of a particular persistence adapter while preserving its separate read-only session boundary.

The contract suite verifies that the injected factory is actually used for access checks and that the application module does not import the SQLite adapter. The SQL-free application boundary audit also includes Project lifecycle orchestration. The read adapter remains the only layer that owns the Delegation SQL and exposes no mutation methods through its read repository.

No visibility rule, ACL approval, seed state, command behavior or transport exposure changes in this tranche. This is SQLite CI reference work only; no MySQL work is included.


## 24. Runtime composition now carries the domain repository bundle — 2026-12-30

A composition gap was found between the already-tested domain repository bundle factory and the production-neutral runtime contract: `Application` and `build_application` accepted the factory and passed it to both command and query dispatchers, but `RuntimeConfig` did not expose it. A runtime assembled through `build_application_runtime` therefore silently composed handlers without their domain repository bundle.

The runtime contract now accepts an optional `repository_bundle_factory`, validates it against the runtime-checkable `RepositoryBundleFactory` port, and forwards the exact instance into `build_ci_application`. The default remains `None` for backward compatibility with closed/empty test runtimes. Invalid non-port objects fail during composition rather than being ignored.

Regression coverage verifies:
- a valid factory is retained by the composed Application;
- an invalid factory is rejected before a runtime is exposed;
- existing empty allow-list and identity/operation matching behavior remains unchanged.

This closes the missing dependency-wiring seam between the domain repository ports and the runtime composition contract. It does not claim that a production persistence adapter, production identity verifier, listener, secrets/configuration provider or deployment lifecycle exists. SQLite remains a CI adapter only; production allow-lists remain empty; no MySQL work is included.


## 25. PPAM/Matching repository-port migration — 2026-12-30

The PPAM/Matching vertical now participates in the shared transaction-scoped domain repository bundle.

The port catalogue and write bundle include:
- `CandidateProfileRepository` for profile creation, ownership lookup and ownership confirmation;
- `CandidateProfileVersionRepository` for draft creation, property/source binding, publication and immutable published snapshots;
- `MatchingAggregateRepository` for RoleTemplate and ProjectRequirementSet version lifecycle;
- `MatchingSessionRepository` for current project/user/owner facts, source provenance rechecks, provisional insertion, evidence-block state, activation and savepoint rollback.

The SQLite CI bundle constructs these adapters over the exact same UnitOfWork. The matching ACL callback is injected at factory construction. If no callback is supplied, CandidateProfileVersion and Matching aggregate mutations fail closed; the bundle never installs an allow-all policy. Existing matching-session read projections remain on a separate read-only session and expose no write methods.

`MatchingSessionApplicationService` now accepts the repository bundle and performs its application orchestration through the domain ports. SQL and savepoint statements for session creation and source-fact revalidation are confined to the SQLite adapter. The canonical source-scalar decoder now lives in the persistence-agnostic CandidateProfileVersion domain module rather than in the SQLite repository.

Regression coverage verifies:
- structural conformance of all PPAM write ports and the complete write bundle;
- all PPAM write repositories share the same UnitOfWork;
- matching ACL composition fails closed without an injected resolver;
- the application service accepts an injected repository bundle;
- no SQL or database-driver calls remain in the Matching Session application module;
- read-side Matching Session projections expose no mutation methods.

This closes the PPAM/Matching repository-port migration for the reviewed CandidateProfile, CandidateProfileVersion, RoleTemplate, RequirementVersion and Matching Session creation paths. It does not claim that every PPAM operation or every remaining CLM vertical has been migrated, nor that production persistence or production ACL adapters exist. SQLite remains a CI reference only; no MySQL, production transport or deployment work is included.


## 25. PPAM domain repositories enter the shared composition bundle — 2026-12-30

The PPAM persistence boundary now has explicit domain ports for CandidateProfile ownership, immutable CandidateProfileVersion lifecycle, versioned RoleTemplate/RequirementVersion aggregates, and Matching Session lifecycle/source facts. The write bundle exposes these ports together with the existing domain repositories, all bound to the caller's single UnitOfWork. The read bundle exposes a separate MatchingSessionReadRepository projection with no mutation methods.

The Matching Session application service now accepts an injected repository bundle and performs no SQL or SQLite-driver calls. It delegates current Project/User status, candidate ownership and version pins, declaration/measurement source checks, evidence/verification reads, aggregate lookups, and provisional-session savepoint/write operations to the ports. The prior SQLite fixture constructor remains as a compatibility path and builds the same SQLite bundle; it does not create an allow-all ACL resolver. PPAM repository adapters default to deny when no explicit authorization callback is supplied.

Regression contracts assert that the PPAM repositories share the exact command UnitOfWork, the read projection exposes no write operations, the application service is SQL-free, and missing ACL composition fails closed. The canonical source-scalar decoder was moved to the persistence-agnostic CandidateProfileVersion domain module so the application layer no longer imports a SQLite repository helper.

This is still SQLite CI reference composition. It does not create production adapters, approve ACL grants, add a public transport, establish production concurrency guarantees, or introduce MySQL/production changes. The broader repository-port migration remains incomplete outside the covered PPAM vertical slice.


## 26. Project invitation and participant-role lifecycle moved behind domain ports — 2026-12-30

The Project Access command service now composes a transaction-scoped `ProjectAccessRepository` through the shared `RepositoryBundleFactory`. The service no longer issues direct SQL for invitation creation/revocation, verified invitation claim, external identity mapping, join-request review, participant activation/reactivation, role assignment/revocation, or participant removal.

The SQLite CI adapter owns the corresponding statements and returns typed facts/counts to the application. The same command UnitOfWork is used for the business writes and audit append. The pipeline obtains the Project anchor lock from the shared write bundle rather than constructing a SQLite lock adapter inside the application service.

Preserved invariants include:
- Founder-only invitation issue/revoke and join-request approval/rejection;
- role assignment allow-list checks and canonical role lookup;
- verified-principal scope and personal-invitation verified-email matching;
- one active identity mapping, one active Project membership, and no duplicate pending join request;
- personal invitation consumption conditional on PENDING status and future expiry;
- participant reactivation only from the valid LEFT state;
- Founder role/membership protection and Project Admin removal restriction;
- reviewer-assignment closure and audit writes in the same UnitOfWork.

The SQLite Project Access repository is included in the write-bundle port catalogue. Runtime contracts verify the complete repository surface, bundle composition and absence of direct UnitOfWork SQL in the Project onboarding application service. Existing invitation, claim, role, participant-removal, failure and concurrency E2E tests remain the behavioral acceptance suite.

This is a domain-port migration of the existing SQLite CI reference only. It does not activate production identity provisioning, expose a production transport, change ACL grants, introduce MySQL, or claim production concurrency guarantees. The separate read-model module remains a read-only SQL/session adapter and is not part of this write-side migration.
