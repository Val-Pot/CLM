# Participant Matching — implementation readiness audit

**Status:** repository-grounded technical audit; no schema or ACL changes authorized  
**Branch:** `implementation/participant-matching-session`  
**Database target:** SQLite only  
**Normative product decisions:** PM-D01–PM-D15  
**Normative domain contract:** [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md)

This audit checks the proposed domain and SQLite table designs against the current repository schema, application lifecycle, and ACL policy. It separates confirmed reusable structures from blockers that must be resolved before a persistence/application integration block.

## 1. Reusable key shapes confirmed in `db/sqlite/schema.sql`

The following candidate keys required by the proposed source-binding design already exist:

| Source | Existing key | Use in Matching |
|---|---|---|
| `project_participants` | `(project_id, project_participant_id)` | Enforce CandidateProfile owner and project scope. |
| `contribution_inputs` | `(project_id, contribution_input_id, project_participant_id)` | Enforce that a bound input belongs to the same project participant who owns the candidate profile. |
| `contribution_input_values` | `(contribution_input_id, contribution_input_value_id)` | Bind one exact input value, not an arbitrary value from another input. |
| `measurement_records` | `(project_id, measurement_record_id)`; `(contribution_input_id, measurement_record_id)` | Two composite references can enforce exact project and input ownership of a measured fact. |
| `verification_records` | `(contribution_input_id, verification_record_id)` | Preserve verification-chain scope to one input. |
| `matching_sessions` | `(project_id, matching_session_id)` | Support project-scoped session self-reference and lookup. |

The proposed table design can use these keys without inventing surrogate relationships or reusing ProcessProfile entities.

## 2. Existing lifecycle facts and enforcement gaps

### 2.1 VerificationRecord

- The application model allows a current verification to be superseded by a new immutable record.
- The SQLite schema protects the payload and allows only CURRENT → SUPERSEDED on the prior row.
- The schema now has a partial unique index guaranteeing at most one CURRENT verification per ContributionInput.
- The read-side method `get_current_verification_result(project_id, input_id)` now reads all matching CURRENT rows and fails closed with `INTEGRITY_ERROR` if more than one exists. It does not silently select an arbitrary row.
- Matching must preserve the exact current VerificationRecord ID and result in its immutable evaluation snapshot.

**Implemented:** `ux_verification_records_one_current_per_input` enforces the invariant in SQLite. The read-side fail-closed guard remains defense in depth. Before applying this schema change to any already-populated pilot database, run the duplicate-current preflight query documented below; this repository does not contain that database.

### 2.2 MeasurementRecord

- The command lifecycle creates one CURRENT record and rejects a second current record.
- Corrections append a new record with an explicit supersession link and move the prior record to SUPERSEDED atomically.
- The inspected SQLite table has project/input composite keys and a unique supersession successor constraint. A partial unique index now enforces one CURRENT record per input. A dedicated payload-immutability trigger is still absent.
- The Matching binding must point to one exact MeasurementRecord and exact MethodVersion; a later supersession makes sessions using the old binding stale.

**Implemented:** `ux_measurement_records_one_current_per_input` enforces one CURRENT record per input. A dedicated payload-immutability trigger remains a separate review item. Before applying this schema change to any already-populated pilot database, run the duplicate-current preflight query documented below.

### 2.3 ContributionInput and ContributionInputValue

The canonical access model declares both immutable after registration. The inspected SQLite schema has no dedicated no-update/no-delete triggers for these rows. Current application commands are the enforcement boundary.

For Matching, any future mutation path that changes a bound input or input value must either remain prohibited or atomically invalidate affected active sessions. Do not assume the database already enforces immutability.

### 2.4 Evidence attachment and verification changes

- Evidence is an asset; `contribution_input_evidence` is the attachment relation; VerificationRecord is an input-level review fact.
- A file attachment does not imply that its parent input is verified.
- Evidence attachment changes and VerificationRecord current/superseded transitions can change a Matching evidence predicate.
- The stale-session mechanism must be connected to the actual source mutation transactions or to a durable, idempotent event consumer. A best-effort post-commit callback is insufficient.
- The snapshot must store the exact Evidence IDs observed and exact current VerificationRecord ID/result. The current model cannot claim file-specific verification.

### 2.5 Existing-database preflight before schema rollout

The canonical schema now declares both partial unique indexes. Before applying equivalent DDL to an already-populated SQLite database, execute and resolve both queries:

```sql
SELECT contribution_input_id, COUNT(*) AS current_count
FROM verification_records WHERE record_status='CURRENT'
GROUP BY contribution_input_id HAVING COUNT(*) > 1;

SELECT contribution_input_id, COUNT(*) AS current_count
FROM measurement_records WHERE status='CURRENT'
GROUP BY contribution_input_id HAVING COUNT(*) > 1;
```

Both must return zero rows. Do not silently choose a current record or delete history to make the index creation succeed.

## 3. MatchingSession schema gap

The current `matching_sessions` table contains three opaque version pins and a limited lifecycle state. It does not yet contain:

- STALE status;
- candidate ProjectParticipant owner pin;
- same-project `supersedes_session_id`;
- immutable evaluation snapshot;
- append-only session lifecycle events.

The existing triggers already protect version pins and origin, terminal sessions, and history deletion. The next schema patch must extend rather than replace these protections. A successor must be a new row; the predecessor row and its evaluation must remain unchanged.

The proposed one-successor partial unique index must be paired with a transaction/locking rule so concurrent successor creation is deterministic. Completion and stale marking must serialize under the same project/session anchor.

## 4. ACL compatibility blocker

The approved PM-D11 business authorities are not yet represented by the current ACL catalogue.

Repository facts:

1. The canonical base ACL manifest still contains no Matching-specific permission codes. A separate candidate-only extension now defines ten Matching permissions; it is not merged into the base manifest and is not effective.
2. The current Delegation allowlist contains only `contribution_input.create_for_other`; all other permissions are non-transferable.
3. Therefore, the domain contract's “explicitly authorized delegate” for CandidateProfileVersion and RequirementVersion cannot currently be implemented through the existing Delegation mechanism.
4. The access model defines Workspace Administrator as Workspace-scoped and Platform Operator as a technical principal with no automatic business grants.
5. The global CLM Admin named by PM-D15 is not a defined role in the canonical base ACL. The candidate extension defines CLM_ADMIN and CLM_CATALOG_AUTHOR as distinct registered-User platform principals. A persistence-neutral resolver contract now exists in `tools/command_layer/platform_identity.py` and is covered by `tests/acl/test_platform_identity_resolver.py`; it accepts only an injected trusted provider and an explicitly approved permission catalog. This is not a production identity provider: no authoritative provisioning/read adapter is wired, the canonical ACL manifest/schema still rejects PLATFORM scope, and the candidate extension remains unapproved and inert.
6. Project Manager is operational-only and must not be treated as Founder or Project Admin.

**Implementation rule:** do not add Matching permission codes, expand the Delegation allowlist, or map CLM Admin to another principal as an implementation convenience. A separate ACL decision must define:
- the global CLM Admin principal and its authentication/audit identity;
- whether catalogue authors are human users, trusted deployment principals, or both;
- project-scoped Matching permissions and exact command mapping;
- whether CandidateProfile/RequirementVersion delegation is permitted and, if so, the explicit transferable permission and object scope;
- candidate profile and source-data read visibility.

The candidate extension is structurally validated but inert. PM precedence groundwork is present in the role resolver and the platform-principal contract has isolated tests, but the production trusted identity provider, canonical PLATFORM-scope manifest/resolver integration, CandidateProfile object-scoped Delegation, and Matching CommandDispatcher composition are still absent. Publication/session commands must remain unavailable through the application boundary until the complete authorization path is approved and tested.

## 5. Table-design assumptions that still need confirmation

These are technical/product clarifications, not permission to create DDL:

- `project_requirement_sets` is confirmed to be unique per Project and RoleTemplate for the MVP. One project has one current requirement-set lineage for each stable RoleTemplate; later independent selection tracks require an explicit product extension.
- Global RoleTemplateVersion can reference only global PropertyDefinitionVersions. This follows from the global/reusable template boundary; project extensions belong only in a Project's RequirementVersion.
- Project PropertyDefinition publication is proposed as Founder/authorized-delegate controlled; global PropertyDefinition publication is proposed as catalogue-author prepared / global CLM Admin published. PM-D11 explicitly fixes the three version types but does not separately approve PropertyDefinition publication authority. Keep these property-catalogue authorities marked as proposed until separately confirmed.
- Typed JSON needs a stable schema version and canonical serialization. Decimal values must use one canonical decimal string representation; binary floats and exponent notation are rejected.
- Contractual negotiation history should be append-only before production command integration. The existing `contractual_decisions_json` field is not a negotiation audit log.

## 6. Implemented pure-domain slice in this branch

The persistence-agnostic `tools/command_layer/participant_matching.py` now contains a typed evaluation layer for PM-D04, PM-D05, and PM-D07:

- scalar types BOOLEAN, INTEGER, DECIMAL, STRING, DATE, DATETIME, ENUM;
- SINGLE and COLLECTION cardinality;
- ANY, ALL, EXACT, MIN, MAX operators with shape validation;
- strict type, enum-domain, unit, and collection-duplicate checks;
- independent NONE, ATTACHED, VERIFIED_INPUT, ATTACHED_AND_VERIFIED evidence predicates;
- invalid source data raises validation errors instead of being converted into candidate MISMATCH;
- contractual deviations remain NEGOTIABLE; only CONTRACTUAL requirements may set the negotiable flag.

This is a pure-domain policy layer. Typed evaluation and stale/successor transitions are not yet wired to published version aggregates, SQLite persistence, source binding resolution, immutable MatchingSession evaluation snapshots, atomic source-mutation invalidation, or application authorization. The legacy untyped evaluator remains for compatibility until a deliberate migration replaces its callers.

## 7. Next implementation sequence

1. Finish and pass the typed-domain tests; keep this layer persistence-agnostic.
2. Integrate the candidate ACL extension with trusted platform identity provisioning, the canonical resolver, Project Manager precedence, and narrowly scoped CandidateProfile Delegation.
3. RequirementSet multiplicity is resolved for MVP: one RequirementSet per Project + RoleTemplate.
4. Complete a schema patch with all composite keys, partial unique indexes, immutability constraints, STALE/supersession, snapshots, and append-only events.
5. Add full canonical-schema tests, including cross-project and cross-participant rejection, duplicate CURRENT records, concurrent version allocation, one-successor semantics, and stale/completion races.
6. Implement source-binding and evidence read resolution in read-only repositories.
7. Integrate commands through the shared CommandDispatcher and canonical authorization resolver.
8. Run the complete SQLite and Python command-layer CI on the final branch head.

No MySQL DDL, migration, or test is in scope. Do not change `main`, create a PR, or merge without explicit instruction.


## 8. Candidate ACL extension status\n\nThe separate Matching ACL package is now defined in [CLM_PARTICIPANT_MATCHING_ACL_COMMAND_MATRIX.md](../CLM_PARTICIPANT_MATCHING_ACL_COMMAND_MATRIX.md) and `config/acl/participant-matching-acl-extension.v1.json`. It remains candidate-only, with no approved grants and no effective authorization. The remaining integration gates are enumerated in [PARTICIPANT_MATCHING_ACL_MAPPING_GAP.md](PARTICIPANT_MATCHING_ACL_MAPPING_GAP.md).\n

## 9. Trusted platform identity architecture decision

The trust boundary is now explicitly decided in [TRUSTED_PLATFORM_IDENTITY_ARCHITECTURE_DECISION.md](TRUSTED_PLATFORM_IDENTITY_ARCHITECTURE_DECISION.md): use a trusted CLM administrative control plane, but do not require a separate physical database. The control plane may share infrastructure or a physical database if project application credentials cannot mutate platform assignments and all reads pass through the trusted provider boundary. The existing provider port remains persistence-neutral. Its production adapter and canonical PLATFORM-scope ACL integration are still not implemented; candidate grants remain inert.


## 10. Trusted control-plane integration contract

The protocol-neutral integration contract is now recorded in
[TRUSTED_PLATFORM_IDENTITY_CONTROL_PLANE_CONTRACT.md](TRUSTED_PLATFORM_IDENTITY_CONTROL_PLANE_CONTRACT.md).
It defines the provider's logical snapshot read, subject/principal identity rules,
assignment lifecycle semantics, service-to-service trust requirements, fail-closed
error behavior, audit requirements, and production adapter acceptance tests.

This is a proposed integration contract, not a production implementation. It
deliberately does not choose REST/gRPC, a framework, database, hosting topology,
or a human approval workflow. The current `PlatformIdentityProvider` port remains
the application boundary; any additional snapshot metadata must be added to that
typed port deliberately rather than passed through untyped data.

The physical deployment boundary is not an open decision: the accepted architecture permits the trusted control plane to share existing infrastructure and a physical database, provided project application credentials cannot mutate platform assignments.

The remaining implementation gate is repository-grounded: identify an existing administrative assignment interface and a workload/service identity mechanism that can authenticate the provider adapter with read-only snapshot access. The current repository review has not established either integration point. Do not invent an API, deployment credential, or local SQLite substitute. If no suitable control-plane interface exists, define the minimal administrative provisioning interface and its operational owner before implementing the adapter.

Once those concrete integration points are established, implement the production provider adapter and its contract/integration tests. The candidate ACL extension remains inert; no grants, canonical ACL changes, runtime commands, or schema changes are activated by this document.

## 11. Repository evidence: trusted control-plane integration is not present

A review of the existing server-pilot deployment and identity composition establishes the following:

- `docker-compose.server-pilot.yml` injects the application OIDC settings through `.env`, forces `CLM_PILOT_LOCAL_AUTH=0`, and exposes the MCP application only on the internal Docker network. It defines no administrative control-plane URL, workload identity, or service credential for platform-assignment reads.
- `.env.server-pilot.example` contains only the public API's OIDC issuer, audience, JWKS URL, algorithm, and timeout settings, plus domain/ACME configuration. These settings authenticate external API users; they do not authenticate a backend provider to an administrative control plane.
- `tools/mcp_server/oidc_auth.py` verifies user access tokens and extracts the external issuer/subject and scopes. `tools/mcp_server/sqlite_identity.py` resolves that external identity to a registered CLM User through a read-only project-database mapping. Neither component provisions platform principals or establishes a workload identity.
- `tools/mcp_server/server_pilot.py` composes the OIDC verifier, SQLite external-identity resolver, project-role/economic ACL resolvers, and pilot application. It does not instantiate or inject a `PlatformIdentityProvider`.
- `docs/CLM_SQLITE_MULTI_TENANT_AGENT_SERVER_PILOT.md` explicitly excludes IdP administration and a platform Admin console from the pilot.

**Finding at initial review:** the repository had no administrative assignment API, platform Admin console, or service-to-service identity path. The subsequent consolidated architecture decision resolves the protocol and trust model without pretending that those external resources already exist.

**Current status:** HTTPS REST over mTLS is selected, the read-only provider client is implemented, and the wire contract defines snapshot reads, assignment administration, one-time bootstrap, and certificate rotation. The external control-plane service, authoritative assignment store, bootstrap credential, and certificates remain deployment-owned dependencies. Do not substitute the public user OIDC token flow or project-local SQLite for them.
## 12. Consolidated blocker decisions and implementation boundary

The product authority rules are already approved in PM-D01–PM-D15 and represented by the candidate ACL package. They are not separate open questions to be raised serially. The implementation baseline is consolidated as follows:

1. **Platform principals:** CLM_CATALOG_AUTHOR and CLM_ADMIN are distinct, registered CLM Users assigned only by the trusted platform provisioning authority. Neither is a ProjectRole, WorkspaceRole, nor PLATFORM_OPERATOR. Every assignment is time-bounded/revocable, attributed to a different registered User, and checked on every use.
2. **Global catalogue:** CLM_CATALOG_AUTHOR prepares global RoleTemplate and PropertyDefinition drafts; a different User holding CLM_ADMIN publishes. Separation of duties applies even when one User holds both principals.
3. **Project authority:** Founder has the baseline RequirementVersion, Matching Session, and project PropertyDefinition authority. Project Manager receives only the five operational/read permissions already listed in the candidate extension; it does not inherit Founder catalogue authority. Reviewer receives only explicit selection/session/source read grants.
4. **Candidate ownership:** CandidateProfile authority follows the exact owning ProjectParticipant, not Project role membership. Own-profile reads and writes must re-read active membership and confirmed owner identity.
5. **Delegation:** CandidateProfile delegation is restricted to one exact PROJECT_PARTICIPANT object and cannot be self-delegated, widened, or subdelegated. It remains non-executable until CandidateProfileVersion persistence, owner revalidation, and positive/negative unauthorized-access tests are complete. Project property-definition delegation is whole-Project scope and separately authorized; it never grants CandidateProfile access.
6. **Read visibility:** no project-wide candidate directory is introduced. Selection reads are limited to candidates in an authorized Matching Session; source reads are limited to exact immutable bindings used by that session.
7. **Platform provider protocol:** HTTPS REST over mTLS is selected. The read-only endpoint is GET /v1/platform-users/{user_id}/snapshot; the client adapter is implemented in tools/command_layer/platform_identity_http.py. The application certificate has snapshot-read capability only. Assignment writes belong to the external control plane.
8. **Bootstrap and operations:** the first CLM_ADMIN is assigned through a one-time out-of-band deployment bootstrap credential, with a registered active User actor distinct from the target; the event is audited and the credential is consumed/revoked. Normal assignment/revocation requires an authenticated active CLM_ADMIN. OIDC scopes do not themselves grant platform authority.
9. **Storage and trust:** platform assignments are not stored in project SQLite. The control plane may share hosting infrastructure but is a separate authority boundary. The application receives only a read-only mTLS identity; keys and bootstrap credentials are held by deployment secret management and rotated/revoked there.

These decisions close the previously listed product/architecture questions without activating grants. The candidate extension remains inert until canonical manifest/resolver integration and the full command-level positive/negative test suite are complete. The external control-plane server, authoritative assignment store, bootstrap credential, and certificates are deployment-owned dependencies; they are not represented as existing repository components.

### Final implementation block

The remaining work is one integrated engineering block, not a sequence of new product questions:

- persist RoleTemplate/RoleTemplateVersion and RequirementSet/RequirementVersion;
- persist CandidateProfileVersion, typed property snapshots, and exact source bindings with atomic publication/version allocation;
- replace opaque MatchingSession pins with same-project/same-participant composite references, immutable evaluation snapshots, append-only lifecycle events, STALE transitions, and one-successor enforcement;
- connect Evidence and current VerificationRecord reads to exact bindings;
- invalidate active sessions atomically in the same transaction as source changes;
- integrate all Matching commands through the shared CommandDispatcher and canonical authorization resolver;
- integrate PLATFORM scope and the two platform principals without role inheritance; keep CandidateProfile Delegation disabled until its ownership/security gate passes;
- run complete SQLite schema, domain, ACL, concurrency, source-invalidation, dispatcher, and end-to-end tests.

No MySQL artifacts, no main changes, and no merge are part of this block. PR #98 remains Draft until the complete block passes.

## 13. Current repository status — 2026-12-28

This section supersedes earlier progress statements in this audit where they describe Matching Session persistence, source invalidation, or the platform HTTP adapter as not yet implemented.

### Implemented in the current PR branch

- SQLite schema contains RoleTemplate/RoleTemplateVersion, ProjectRequirementSet/RequirementVersion/RequirementItem, CandidateProfileVersion/value/source-binding, and MatchingSession/event tables.
- RoleTemplate, RequirementVersion, and CandidateProfileVersion schema guards enforce draft-first publication, sequential published version numbers, immutable published versions, and the relevant project/owner constraints. These are database contracts; they do not imply that all corresponding application repositories or commands exist.
- MatchingSession insert validation resolves the requirement, role-template, and candidate-profile version pins against published rows and the same Project. Successor validation retains the exact candidate ProjectParticipant and requires a new CandidateProfileVersion after input/value/measurement changes.
- MatchingSession lifecycle persistence includes STALE, append-only events with per-session sequence numbers, source invalidation triggers for ContributionInput, ContributionInputValue, MeasurementRecord, Evidence attachments, and current VerificationRecord changes.
- Source invalidation and event insertion occur in the same SQLite transaction as the source mutation. No-op updates to the relevant mutable source fields do not invalidate sessions.
- Lifecycle guards now constrain transitions to BLOCKED_EVIDENCE → ACTIVE/CANCELLED and ACTIVE → STALE/COMPLETED/CANCELLED. STALE and terminal sessions cannot be reactivated; successor links and stale-source attribution are immutable. Lifecycle timestamps are canonical UTC values and cannot move backwards.
- Runtime tests cover version-pin rejection, atomic rollback, source invalidation, evidence attachment changes, verification supersession, successor constraints, append-only event and evaluation history, evaluation sequencing/live-session gating, event order, fan-out to multiple bound sessions, and lifecycle transition restrictions.
- The trusted platform identity HTTP client uses the selected HTTPS/mTLS snapshot-read contract. It is a client adapter only; it does not create the external control plane or deployment credentials.

### Still not implemented — do not treat schema presence as application completion

- There is no complete SQLite repository/application path that constructs, resolves, persists, and reads a CandidateProfileVersion from typed PropertyDefinition snapshots and exact source facts. The current test fixture constructs parts of this graph directly and disables foreign-key enforcement for those fixture inserts; this is not an acceptable production persistence path.
- RoleTemplate/RequirementVersion persistence and publication still need application repositories and command-level validation; their schema triggers are not a substitute.
- Matching does not yet persist an immutable typed evaluation result/snapshot derived from the pinned RequirementVersion and CandidateProfileVersion plus the exact current Evidence/Verification facts.
- Exact source binding resolution into typed candidate values, including current VerificationRecord and MeasurementRecord semantics, remains to be wired to the evaluator.
- Matching commands are not yet composed through the shared CommandDispatcher and canonical ACL resolver. The candidate ACL extension remains unapproved and inert; no Matching grants or routes are enabled.
- CandidateProfile object-scoped Delegation remains disabled. The external trusted platform control-plane service, authoritative assignment store, bootstrap credential, and mTLS certificates remain deployment-owned dependencies.

### Validation boundary

The current tests establish SQLite schema and targeted persistence contracts, including the evaluation snapshot repository API. They do not establish full Matching application readiness, dispatcher authorization, concurrent publication/successor behavior under separate connections, or end-to-end matching through MCP. SQLite only; no MySQL DDL/migrations, no changes to main, and no merge.
