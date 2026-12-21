# CLM External Identity Administration — Platform Command and Audit Boundary

**Date:** 2026-12-21  
**Branch:** `sqlite/identity-mapping-admin-boundary`  
**Status:** implementation boundary audit and decision proposal  
**Depends on:** PR #49 SQLite-backed identity mapping resolver; merged PR #48 persistence contract  
**Scope:** SQLite only. No MySQL DDL, migrations, or engine tests.

## 1. Executive result

The read path is implemented: a verified exact `(issuer, subject)` resolves through the SQLite mapping table to an active CLM User and a fresh `ActorContext`. The write lifecycle is not safe to implement by adding CRUD methods to that repository.

The repository currently has three structural gaps that must be closed together:

1. **No platform-scoped ACL permission exists.** The ACL manifest contains no identity-mapping permission. The permission table and manifest currently model `WORKSPACE`, `PROJECT`, and `BOTH`; there is no `PLATFORM` scope.
2. **The shared CommandDispatcher is Project-anchored.** Every command resolves a `LockPlan` containing at least one Project, the dispatcher requires `request.project_id`, and the authorization guard requires an active ProjectParticipant. An identity mapping is a platform-level object and must not be assigned an arbitrary Project merely to reuse this pipeline.
3. **The existing AuditEvent row is not sufficient by itself for the full identity lifecycle evidence.** It is append-only and can represent a platform event with null Workspace/Project, but it has no structured before/after target or reason fields. The existing `context_reference` is limited to 255 characters and must not become an ad-hoc serialized audit payload.

Therefore, implementing identity mapping mutations directly in `SQLiteIdentityMappingRepository`, adding an unauthenticated endpoint, or pretending a Project Founder permission is platform authority would create an authorization bypass. This proposal deliberately does none of those things.

## 2. Existing evidence

### 2.1 Identity mapping storage and resolver

PR #49 provides:

- `external_identity_mappings` with an exact unique `(issuer, subject)` key;
- `ACTIVE` / `DISABLED` status and permanent reservation of disabled keys;
- multiple external identities per CLM User;
- a read-only SQLite repository and resolver;
- per-lookup read-only sessions, no cache, no JIT provisioning;
- fail-closed behavior for unknown, disabled, or inactive users.

The resolver is intentionally read-only. That boundary must remain.

### 2.2 Canonical AuditEvent

The SQLite `audit_events` table contains:

- `audit_event_id`;
- nullable `workspace_id` and `project_id`;
- required `actor_user_id`;
- `action_code`, `object_type`, `object_id`, `occurred_at`, `result`;
- `denial_reason`, `delegation_id`, and `context_reference`.

The schema permits a platform-level event with both Workspace and Project null. The table has explicit BEFORE UPDATE and BEFORE DELETE immutability triggers. The canonical append-only audit facility must be reused; no mutation or deletion of prior events is permitted.

### 2.3 Existing command pipeline

The shared command pipeline:

- requires a concrete Project identifier;
- resolves a Project-anchored `LockPlan`;
- locks Project anchors before authorization;
- resolves authorization facts for an active ProjectParticipant;
- invokes the handler and audit writer in the same Unit of Work before commit.

This is appropriate for Project business commands. It is not a platform-scoped command contract.

### 2.4 ACL catalogue

The current ACL manifest has no identity-mapping permission. Its permission scope catalogue and SQLite `permissions.scope_type` constraint do not include `PLATFORM`. Candidate role mappings are not effective unless both their approval status and exact approval-register entry are present.

The prior decision to begin with Founder-only administration identifies the intended human authority. It does not, by itself, make a Project-scoped permission a valid platform permission.

## 3. Recommended target design

Introduce a first-class **Platform Command** path, sharing transaction and audit infrastructure with the existing command layer but not fabricating a Project context.

### 3.1 Platform command contract

Add a platform command definition with:

- fixed server-owned command name;
- fixed server-owned permission code;
- handler;
- resource lock resolver for platform resources;
- no caller-supplied actor, permission, scope, or target User;
- request idempotency support;
- the same Unit of Work and audit-before-commit guarantee as Project commands.

The platform dispatcher must:

1. accept only a trusted `ActorContext` produced by the existing authenticated MCP boundary;
2. open one Unit of Work;
3. lock the identity-mapping key/resource using the SQLite adapter's transaction semantics;
4. resolve current User eligibility and platform authorization facts from storage;
5. require the exact platform permission;
6. execute one lifecycle transition;
7. append the AuditEvent and structured audit detail in the same transaction;
8. commit both together or roll back both;
9. return no sensitive issuer/subject details to an unauthorized caller.

Do not weaken the Project dispatcher or change Project command semantics to accommodate platform commands.

### 3.2 Permission model

Add a new explicit permission code:

`identity.mapping.manage`

Its scope must be `PLATFORM`, not `PROJECT`, `WORKSPACE`, or a synthetic `BOTH` grant.

The initial grant should be limited to the `FOUNDER` role, as already selected in the identity administration decision. The grant must be explicit and registered in the ACL approval register. The permission must not be effective until the platform scope is represented consistently in:

- ACL manifest schema and validator;
- permission catalogue;
- SQLite `permissions.scope_type` constraint and seed validation;
- platform authorization resolver;
- command registration and runtime allow-list.

This is a platform authority, not an automatic consequence of being a Founder in an arbitrary Project. The resolver must verify the designated platform Founder authority using a canonical, persisted source. If the repository has no canonical platform Founder assignment, that source must be introduced explicitly; do not infer it from whichever Project happens to be present in a request.

### 3.3 Lifecycle commands

Expose only these server-registered operations:

| Command | Transition | Required rules |
|---|---|---|
| `identity.mapping.create` | absent → ACTIVE | Existing ACTIVE User only; exact verified issuer/subject; unique pair; no JIT User creation |
| `identity.mapping.disable` | ACTIVE → DISABLED | Retain key permanently; require non-empty reason; idempotent retry must not create duplicate audit events |
| `identity.mapping.reenable` | DISABLED → ACTIVE | Same mapping and same User only; explicit proof that the identity remains controlled by the intended person; require reason |
| `identity.mapping.correct` | controlled correction | Separate exceptional workflow; never silently change `user_id`; require old/new target, reason, and explicit review evidence |

No ordinary update or delete command is allowed. Reassignment is not a shortcut or a parameter on create/disable.

### 3.4 Structured append-only audit detail

Keep the canonical `audit_events` row as the event envelope:

- `action_code`: exact lifecycle action;
- `object_type`: `EXTERNAL_IDENTITY_MAPPING`;
- `object_id`: `identity_mapping_id`;
- `actor_user_id`: trusted authenticated CLM actor;
- `workspace_id` and `project_id`: null for platform scope;
- `occurred_at`: UTC;
- `result`: `SUCCEEDED`;
- `context_reference`: stable non-secret operation reference only.

Add a narrow `identity_mapping_audit_details` table keyed by `audit_event_id`, with:

- mapping identifier;
- action code;
- previous User identifier (nullable on create);
- new User identifier (nullable only where the action semantics require it);
- mandatory human-readable reason;
- optional reviewed-by User identifier and review reference for correction;
- no issuer secret, bearer token, raw JWT, or provider credential.

The detail row and AuditEvent row must be inserted in the same transaction as the mapping mutation. Add BEFORE UPDATE and BEFORE DELETE triggers for the detail table. The detail table must reference the corresponding AuditEvent and mapping; it must not become a second mutable source of truth.

### 3.5 Bootstrap

The first mapping must be established through a one-time offline bootstrap operation, not an unauthenticated HTTP or MCP endpoint.

The bootstrap operation must:

- run only through an explicitly invoked local administrative entry point;
- require an existing ACTIVE founder User;
- accept an exact issuer/subject pair obtained from a separately verified identity proof;
- reject an existing pair, including a disabled reservation;
- write the mapping and an append-only audit envelope/detail atomically;
- be one-time and refuse to run after the platform Founder identity is established;
- never create a CLM User or infer identity from email.

The bootstrap actor representation must be explicit in the audit contract. It must not falsely claim that an unauthenticated HTTP caller was authenticated. The recommended implementation is a dedicated bootstrap actor/provenance value recorded in the structured audit detail, with the existing required `actor_user_id` set to the pre-created Founder User only if the owner accepts that this field denotes the accountable subject for this one-time operation rather than the physical operator. Otherwise the AuditEvent contract needs an explicit system-actor extension before bootstrap is implemented.

## 4. Required acceptance suite for the implementation block

The implementation is complete only when all of the following pass against the SQLite fixture:

### Authorization and transport
- unauthenticated HTTP/MCP callers cannot invoke lifecycle operations;
- request payload cannot select actor, permission, role, or authorization scope;
- non-Founder actor is denied;
- Project Founder without platform Founder authority is denied;
- only the exact registered command names are exposed;
- no identity lifecycle command is added to the MCP publication allow-list without separate approval.

### Lifecycle and data integrity
- create succeeds only for an existing ACTIVE User;
- duplicate exact pair is denied, including case-sensitive and disabled-key cases;
- multiple mappings may target one User only through explicit create/link;
- disable immediately prevents resolver authentication;
- re-enable is same mapping/same User only;
- correction cannot silently reassign;
- inactive User cannot authenticate even when mapping is ACTIVE;
- no JIT provisioning, no email auto-link, no cache.

### Atomic audit
- successful mutation, AuditEvent, and detail commit together;
- audit insert failure rolls back the mapping mutation;
- mapping mutation failure creates no success audit event;
- all lifecycle actions contain actor, action, mapping id, timestamp, reason, and before/after User target as applicable;
- AuditEvent and detail UPDATE/DELETE attempts fail;
- retries are idempotent and do not duplicate successful lifecycle events.

### Operational boundaries
- SQLite schema validation and all existing MCP auth/identity tests pass;
- authenticated SQLite Core E2E remains green;
- no MySQL DDL, migration, or engine test is added;
- provider token validation remains pending until a real Clerk/Auth0 test instance and HTTPS test MCP server exist.

## 5. Work sequencing

This is one cohesive implementation block, not a series of micro-PRs:

1. Add platform scope to the ACL contract and SQLite validation.
2. Add platform authorization facts and a Project-independent command execution path sharing the existing Unit of Work/audit pipeline.
3. Add structured append-only identity audit details.
4. Add create/disable/re-enable/correction handlers and SQLite repositories.
5. Add one-time offline bootstrap with explicit provenance.
6. Wire only the approved authenticated runtime path; keep publication allow-list unchanged unless separately approved.
7. Add the full acceptance suite and CI coverage.

Do not split these into separate feature PRs unless a genuinely independent review boundary is discovered.

## 6. Decisions and non-goals

The following are fixed by the prior identity decisions:

- Founder-only administration initially;
- multiple external identities per CLM User are allowed only through explicit audited linking;
- disabled identity keys remain reserved;
- no auto-link by email;
- no JIT provisioning;
- one-time offline bootstrap, no unauthenticated endpoint;
- User eligibility follows the canonical `ACTIVE` lifecycle status;
- reuse the append-only AuditEvent facility without weakening its guarantees.

The exact permission code and the platform-scope representation are proposed here as the implementation contract. They are not made effective merely by appearing in this document; the ACL approval register and owner decision must authorize them before any command can succeed.

Explicitly out of scope:

- selecting Clerk/Auth0 or another provider;
- JWT/JWKS/OIDC validation and provider-specific setup;
- OAuth completion claims;
- MySQL DDL, migrations, or tests;
- modifying `main`;
- expanding the MCP publication allow-list.

## 7. Completion criterion

The identity administration block is complete only when the complete acceptance suite above passes and the implementation is delivered as one reviewable PR. Until then, PR #49 remains the read-only SQLite identity resolver, not a complete identity administration subsystem.
