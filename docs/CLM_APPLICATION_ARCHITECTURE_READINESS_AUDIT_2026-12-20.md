# CLM Application Architecture Readiness Audit — 2026-12-20

**Branch:** `physical/mysql-design`  
**Scope:** architecture and integration readiness of the current repository. SQLite CI reference only. No MySQL work is performed in this block.

## 1. Executive conclusion

The repository has a meaningful **application-boundary reference**, but it is not yet a deployable multi-channel CLM backend. The existing Command/Query core is sufficiently separated from SQLite to support a future production adapter, and four CI application compositions expose 44 catalogued operations, including the complete CI labor compensation lifecycle. The boundary is nevertheless incomplete at the production persistence, repository, identity, API DTO, channel, file-storage and deployment layers.

The correct next implementation is not to connect a UI or MCP directly to the current SQLite fixtures. It is to establish production-neutral ports and a production composition root, then implement and test each adapter behind those ports. Production registries must remain empty until individual operations pass their release gates.

## 2. Repository reality: components and status

| Component | Present evidence | Status | What is still missing |
|---|---|---|---|
| Domain/application Core | `core.py`, authorization guard, command pipeline, lock-plan coordinator, registries and endpoints | CI reference implemented | Production transaction and lock adapters; domain-level repository ports; production composition |
| Query Core | `query.py`, independent access guard, read-only repository capability and query registry | CI reference implemented | Production read-only connection principal, domain read repositories and approved public DTOs |
| Application composition | Generic application builder plus Contribution lifecycle, Agreement draft, ProjectDecision, Project process profile and Labor Compensation components | Four catalogued MCP-facing CI application surfaces; 44 operations (43 client-callable tools) | One production composition root, typed runtime configuration, lifecycle and startup validation |
| Persistence contracts | `persistence.py`: UnitOfWorkFactory, UnitOfWork, ReadOnlySessionFactory, ReadOnlySession | Persistence-neutral at interface level | Current UnitOfWork still exposes arbitrary SQL execution; define domain repository interfaces and production adapter semantics |
| SQLite persistence | `sqlite_adapters.py` | CI adapter only | No production adapter is inferred from it |
| MySQL persistence | Read-only metadata inventory helper exists | No application adapter | MySQL UnitOfWork, read-only session, row mapping, error translation, grants and concurrency tests are not part of this stage |
| Repositories | `ReadRepository` / `WriteRepository` generic statement wrappers | CI reference only | Domain-specific repository interfaces; no arbitrary SQL passthrough in production |
| ACL / authorization | Approved role-permission resolver, policy logic, SQLite role assignment fixtures | CI reference and policy contracts | Production DB-backed resolvers, mapping administration and complete command registration; no unapproved grants |
| File storage / Evidence | `EvidenceStorage` protocol, upload coordinator, trusted receipt and metadata registration | CI boundary contract | Production object-storage adapter, malware/content scanning policy if required, retention/deletion lifecycle, signed download delivery and operational reconciliation |
| Notifications / delivery side effects | No production outbox/notification backend found | Not implemented | Event/outbox contract, retry and idempotency semantics, provider adapters |
| Web/API backend | `WebAdapterFixture` | In-process fixture only | HTTP application, routing, request validation, sessions/authentication, API DTOs, pagination, rate limits and lifecycle |
| MCP backend | Official SDK CI server, Streamable HTTP and test-only endpoint bridge | CI protocol/auth fixture; production tool allow-list empty | Production identity provider, operation-specific tools and DTOs, approved allow-list, runtime composition and deployment controls |
| WhatsApp / Telegram / SMS | No channel adapter implementation found in the current source tree | Not implemented | Channel ingress/egress adapters, identity binding, delivery receipts, retry policy, templates and channel-specific security |
| Frontends | No web/mobile frontend application found in the current source tree | Not implemented | Product UX, client API contract, authentication/session flow and channel interaction design |
| Output DTOs | CI-only Pydantic examples and selected internal read models | Partial CI evidence | Stable public request/response DTO per approved operation; identifier encoding, field visibility, pagination and versioning |
| Production identity | CI token-verifier protocol, static verifier fixtures and request-scoped actor mapping | Design contract + CI fixture | Provider selection, token verification, issuer/audience policy, identity mapping store, account lifecycle and operational controls |
| Runtime/deployment | Contracts and gap assessments only | Not implemented | Runtime packaging, configuration/secrets, health checks, observability, deployment, scaling, backup/recovery and incident procedures |

The machine-readable companion inventory is `docs/clm_application_architecture_inventory.json`. It records each component's evidence, status and explicit missing work.

## 3. Core and service-backend boundary

The intended dependency direction is:

```text
Web / MCP / WhatsApp / Telegram / SMS
                 |
        channel delivery adapters
                 |
       verified request identity
                 |
       operation-specific DTOs
                 |
          Command / Query
             Endpoints
                 |
        Application composition
                 |
       Domain command/query logic
                 |
      Domain repository interfaces
            /           \
     write UnitOfWork   read-only session
            \           /
         persistence adapters
                 |
          canonical database

External file storage and notification delivery are separate ports.
They are not called from retryable database transaction callbacks.
```

Rules:

1. Channel adapters parse, authenticate and translate. They do not decide business permissions or write domain tables.
2. Each operation is fixed in server-side registration. Generic client-selected command/query names are test probes only.
3. The trusted ActorContext is request-scoped and supplied out-of-band from client payloads.
4. Command and Query authorization remain separate.
5. Domain services do not depend on HTTP, MCP SDK, WhatsApp/Telegram SDKs or a specific database driver.
6. Repository contracts express domain operations. SQL dialect, row mapping, locking and driver error translation belong to persistence adapters.
7. Binary file bytes are staged outside a retryable database transaction. Metadata registration and AuditEvent remain atomic. File cleanup/reconciliation is a separate compensating workflow.
8. Notifications and other external side effects require an explicit outbox/delivery contract; they must not run inside a transaction that may be retried.

## 4. Important distinction: persistence-neutral is not yet domain-neutral

The current `persistence.py` successfully removes SQLite imports from the command/query orchestration. That is a useful dependency inversion. However, `UnitOfWork.execute(statement, parameters)` and `executemany` remain generic SQL capabilities, and current repositories are wrappers over arbitrary statements.

Therefore the current boundary is **driver-neutral but not yet a domain repository abstraction**. A production implementation must not simply substitute a MySQL connection under these generic wrappers and call the persistence layer complete.

Required next design:

- Define repository ports by aggregate/use case (for example Project access, ContributionInput, Evidence metadata, Contribution/Valuation, Ledger and Agreement).
- Define the minimum methods each command/query actually needs.
- Define typed result records and explicit not-found/unique/conflict outcomes.
- Define transaction-bound repository construction and ensure all write repositories share one UnitOfWork.
- Keep database-specific SQL and row mapping in adapter implementations.
- Define lock operations separately from ordinary repository reads; locking reads must be explicit and testable.
- Preserve the SQLite adapter as a test implementation of the same domain ports once those ports exist.

## 5. Application composition and operation readiness

The three existing CI builders are:

- `build_clm_contribution_lifecycle_ci_application`
- `build_agreement_draft_ci_application`
- `build_project_decision_ci_application`

They are independent SQLite reference compositions, not one production runtime. The generic `build_ci_application` composes supplied definitions but intentionally does not populate a product catalogue or choose production adapters.

The operation inventory contains 14 commands and 10 queries. Their executable test-module mapping is complete for this current CI inventory. That result must not be interpreted as full MVP command coverage or as production API readiness.

Before any operation enters a production allow-list, its release record must contain:

1. approved domain semantics and lifecycle transitions;
2. approved permission, actor/subject/scope and delegation rules;
3. strict input DTO and validation limits;
4. domain-level repository methods and production persistence behavior;
5. lock plan and concurrency evidence for its actual database;
6. atomic audit behavior and defined idempotency/retry behavior;
7. public output DTO and field-level visibility rules;
8. channel binding and safe error mapping;
9. positive, negative, isolation and failure-injection tests;
10. owner approval for production exposure.

## 6. Gaps that must not be papered over

### 6.1 No production runtime root

There is no composition root that loads production configuration, creates production connection pools, constructs production identity, wires production repositories and freezes approved registries before serving requests. The CI builders must not be renamed or repurposed as production roots.

### 6.2 No production transport

The Web adapter is an in-process fixture. MCP has a real SDK protocol scaffold in CI, but its production tool registry is empty. Neither one constitutes a deployed product API.

### 6.3 No production identity source

The CI middleware accepts an injected test verifier. It does not perform cryptographic token verification, issuer/audience validation, key rotation, revocation/introspection or real account linking. No provider is selected.

### 6.4 No public operation DTO catalogue

Internal result objects and CI read models are not stable public API responses. Raw binary UUIDs need explicit canonical encoding. Each operation must define its own visible fields, omitted fields, pagination and result semantics before channel binding.

### 6.5 No channel or frontend layer

WhatsApp, Telegram and SMS are not adapters in the current repository. There is no web frontend. These should consume the same application operations rather than becoming independent business-logic implementations.

### 6.6 External services need their own lifecycle contracts

Evidence upload has a useful port and CI coordinator, but no production storage provider. Notifications, webhook delivery and other external side effects have no implemented outbox/delivery runtime. These need idempotency, retry, observability and compensation contracts before production use.

## 7. Recommended implementation order

This order preserves the existing tested work and avoids premature UI or MCP wiring.

**A. Freeze the domain application boundary**
- Agree the domain repository port catalogue and command/query dependency map.
- Separate domain services from persistence statement wrappers.
- Define typed application result and error contracts.

**B. Build the production-neutral composition contract**
- Typed configuration and startup validation.
- Dependency graph and lifecycle ownership.
- Explicit production allow-list loader; default empty.
- Separate write/read persistence identities.
- Production identity adapter interface.
- Health/readiness and graceful shutdown contracts.

**C. Implement one complete vertical slice**
- Choose one already-tested operation with approved ACL and stable domain semantics.
- Implement its domain repository port and persistence adapter.
- Add production identity-to-ActorContext binding.
- Add one strict public DTO and one transport binding.
- Verify transaction, audit, error and access boundaries end-to-end.
- Only then generalize the adapter pattern to other operations.

**D. Add the remaining service backends**
- Evidence object storage and secure content delivery.
- Outbox and notification delivery.
- Web API, MCP tools, WhatsApp, Telegram and SMS adapters.
- All channels call the same Command/Query endpoints.

**E. Add frontends**
- Web client first if selected as the primary product surface.
- Messaging channels may be used as interaction adapters, not separate business backends.
- Frontends consume versioned operation DTOs only.

**F. Production acceptance**
- Runtime security, observability, backups, deployment and recovery.
- Operation-by-operation allow-list approval.
- Database-specific transaction and concurrency acceptance in a separately authorized stage.

This order does not select a runtime language, provider, topology, messaging vendor or frontend framework.

## 8. Scope and decision register

| Topic | Current decision/status |
|---|---|
| SQLite | CI reference only |
| MySQL/InnoDB | Not touched in this audit; requires separate explicit authorization |
| Production MCP tools | Empty allow-list |
| Production identity provider | Not selected |
| Web/API framework | Not selected |
| WhatsApp/Telegram/SMS provider | Not selected |
| File-storage provider | Not selected |
| Outbox/notification provider | Not selected |
| Frontend framework | Not selected |
| Full MVP command catalogue | Not implemented by the 44-operation CI inventory |

## 9. Acceptance result

- [x] Current source tree inspected for Core, service backends, adapters, DTOs and composition.
- [x] CI/reference evidence separated from production implementation.
- [x] Missing Web, messaging, frontend, identity, storage and runtime components recorded.
- [x] Driver-neutral persistence protocols distinguished from domain repository ports.
- [x] Four CI composition surfaces and 44 catalogued operations recorded without production claims.
- [x] Production MCP allow-list remains empty.
- [x] No MySQL work performed.

**Conclusion:** the Core and CI application boundary are a useful foundation, but production integration readiness is **BLOCKED** by the missing domain repository ports, production persistence/runtime composition, production identity and public operation DTOs. Web/MCP/messaging/frontends are downstream integrations and should not be built directly against the SQLite fixtures.
