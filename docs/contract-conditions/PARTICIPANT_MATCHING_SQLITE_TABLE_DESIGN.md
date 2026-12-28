# Participant Matching — SQLite table-level design

**Status:** property-definition catalogue slice implemented in canonical SQLite schema; RoleTemplate, RequirementVersion, and remaining Matching aggregates remain design-only  
**Normative domain contract:** [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md)  
**Canonical schema inspected:** `db/sqlite/schema.sql` on `implementation/participant-matching-session`  
**Database target:** SQLite only

**MVP decision:** one `project_requirement_sets` row per `(project_id, role_template_id)`.

This document maps the approved domain contract to a proposed relational design. It is not DDL and does not authorize schema changes. Table and column names are proposed; existing repository conventions and exact key shapes must be checked before implementation.

## 1. Existing schema facts that constrain the design

- IDs are 16-byte BLOB values.
- Timestamps use canonical UTC TEXT with microseconds.
- JSON columns use TEXT plus `json_valid` and `json_type` checks.
- Scoped relationships use composite candidate keys such as `(project_id, project_participant_id)`.
- `project_participants` is project-scoped and references global `users`.
- `contribution_inputs` contains `project_id` and `project_participant_id`, and has a unique candidate key on `(project_id, contribution_input_id, project_participant_id)`.
- `contribution_input_values` are keyed by input and value ID and are restricted by existing value-role/unit/currency domains.
- `contribution_input_evidence` links Evidence to an input within a Project.
- `verification_records` references ContributionInput and records CURRENT/SUPERSEDED plus VERIFIED/NOT_VERIFIED/NEEDS_CLARIFICATION.
- `matching_sessions` currently has three opaque version pins, no participant owner pin, no STALE state, no successor reference, and no immutable evaluation snapshot.

Do not reuse `project_process_profile_versions`, `project_roles`, or `profile_config_json` as Matching domain storage.

## 2. Proposed table groups

### 2.1 Property catalogue

#### `property_definitions`

One stable property identity.

| Column | Meaning |
|---|---|
| `property_definition_id` | 16-byte primary key |
| `scope` | GLOBAL or PROJECT |
| `owner_project_id` | NULL for GLOBAL; required for PROJECT |
| `property_code` | Stable code within its namespace |
| `lifecycle_status` | ACTIVE or RETIRED |
| `created_by_user_id`, `created_at` | Audit origin |

Constraints:
- GLOBAL requires `owner_project_id IS NULL`.
- PROJECT requires non-NULL `owner_project_id` and FK to projects.
- Partial unique indexes: global `property_code`; project `(owner_project_id, property_code)`.
- Retiring a definition does not delete versions or invalidate existing pins.

#### `property_definition_versions`

Immutable semantic definition snapshots.

| Column | Meaning |
|---|---|
| `property_definition_version_id` | 16-byte primary key |
| `property_definition_id` | Parent stable identity |
| `version_no` | NULL while DRAFT; sequential positive integer when PUBLISHED |
| `status` | DRAFT or PUBLISHED |
| `display_name`, `description`, `semantic_meaning` | Required, bounded human-readable label and semantic definition snapshot |\n| `value_type` | BOOLEAN, INTEGER, DECIMAL, STRING, DATE, DATETIME, ENUM (scalar element type) |
| `cardinality` | SINGLE or COLLECTION; COLLECTION stores a set of distinct values of `value_type` |
| `unit_code` | Optional; must match numeric property semantics |
| `enum_values_json` | Required for ENUM; applies to both SINGLE and COLLECTION cardinality |
| `candidate_declaration_allowed` | Boolean |
| `input_value_allowed` | Boolean |
| `created_by_user_id`, `created_at` | Draft audit |
| `published_by_user_id`, `published_at`, `publication_reason` | Publication audit |

Constraints:
- UNIQUE `(property_definition_id, version_no)`.
- UNIQUE `(property_definition_id, property_definition_version_id)` for composite references.
- Published versions require version number, publisher, and publication timestamp.
- Draft versions have no published metadata.
- Published rows are immutable and undeletable.
- A publication transaction assigns the next version number under serialized write/locking; concurrent publishers cannot allocate the same number.
- The exact JSON shape for enum values must be validated by the application and SQLite JSON checks.

### 2.2 Global RoleTemplate catalogue

#### `role_templates`

Stable template identity: ID, code, name, lifecycle status, created-by/created-at. Code is globally unique. Retired templates remain readable through pinned versions.

#### `role_template_versions`

One immutable published snapshot per version number.

Fields: ID, parent template ID, version number, status DRAFT/PUBLISHED, created-by/at, published-by/at, publication reason. Unique `(role_template_id, version_no)`; published versions immutable.

#### `role_template_version_properties`

The exact property set and recommendations for one template version.

Fields:
- role-template-version ID;
- property-definition-version ID;
- recommended requirement level;
- optional recommendation rationale;
- display/order metadata if needed.

Unique `(role_template_version_id, property_definition_version_id)`. Composite FKs must ensure both references exist. The referenced property definition may be GLOBAL or a deliberately reusable catalogue definition; project-scoped property extensions must never be attached to a global RoleTemplateVersion. The MVP therefore permits only GLOBAL property definitions in this table.

Only the global CLM Admin publishes a RoleTemplateVersion. The catalogue author is recorded as draft creator.

### 2.3 Project-owned requirements

#### `project_requirement_sets`

One project selection context for one stable RoleTemplate.

Fields: ID, project ID, role-template ID, status, created-by/at. Unique `(project_id, role_template_id)`. MVP decision confirmed: exactly one RequirementSet per Project + stable RoleTemplate. Independent tracks are out of scope and require a later explicit product extension.

#### `requirement_versions`

Immutable project-owned snapshot.

Fields:
- requirement-version ID;
- project ID and requirement-set ID;
- exact role-template-version ID;
- sequential version number within requirement set;
- status DRAFT/PUBLISHED;
- creator/created-at and publisher/published-at/reason.

Required fields and composite keys:
- Store `role_template_id` as an immutable identity alongside `role_template_version_id`;
- UNIQUE `(project_id, requirement_version_id)`;
- UNIQUE `(project_id, requirement_version_id, role_template_version_id)`;
- UNIQUE `(requirement_set_id, version_no)`;
- composite FK `(requirement_set_id, project_id, role_template_id)` to the parent RequirementSet;
- composite FK `(role_template_id, role_template_version_id)` to the exact RoleTemplateVersion.

The requirement set must reference a RoleTemplate from the same stable template identity as the pinned RoleTemplateVersion. Published versions are immutable and undeletable.

#### `requirement_items`

One property policy per RequirementVersion.

Fields:
- requirement item ID;
- project ID and requirement-version ID;
- exact property-definition-version ID;
- requirement level;
- comparison operator;
- accepted value/bound in canonical typed JSON;
- evidence policy;
- negotiable flag;
- applicability state;
- source marker (ROLE_TEMPLATE_DEFAULT, PROJECT_OVERRIDE, PROJECT_ADDITION);
- optional rationale.

Unique `(requirement_version_id, property_definition_version_id)`. Composite FK to RequirementVersion enforces Project scope. Application validation enforces operator/type/cardinality compatibility before publication. MANDATORY + negotiable is prohibited; only CONTRACTUAL may require negotiation. Evidence policy is NONE, ATTACHED, VERIFIED_INPUT, or ATTACHED_AND_VERIFIED.

### 2.4 ProjectParticipant-owned candidate profiles

#### `candidate_profiles`

One stable profile per ProjectParticipant.

Fields: candidate-profile ID, project ID, project-participant ID, lifecycle status, created-at. Unique `(project_id, project_participant_id)`; composite FK `(project_id, project_participant_id)` to project_participants.

#### `candidate_profile_versions`

Immutable published candidate declaration snapshots.

Fields: candidate-profile-version ID, project ID, project-participant ID, parent candidate-profile ID, version number, status DRAFT/PUBLISHED, created-by/at, published-by/at/reason.

Required composite keys:
- UNIQUE `(project_id, candidate_profile_version_id)`;
- UNIQUE `(project_id, candidate_profile_version_id, project_participant_id)`;
- UNIQUE `(candidate_profile_id, version_no)`.

The candidate-profile owner must be the same ProjectParticipant recorded on every version. The owner or authorized delegate publishes. Published versions are immutable.

#### `candidate_profile_values`

Typed direct declarations for one profile version.

Fields: candidate-profile-version ID, project ID, property-definition-version ID, value state, canonical typed value JSON, provenance marker DIRECT_DECLARATION or CONTRIBUTION_INPUT.

Unique `(candidate_profile_version_id, property_definition_version_id)`. NOT_PROVIDED has no value and no value-supplying binding; DECLARED requires a validated value snapshot. `provenance=DIRECT_DECLARATION` requires no value-supplying binding; `provenance=CONTRIBUTION_INPUT` requires one or more source bindings whose normalized source values equal the stored snapshot. SUPPORTING_RECORD bindings may accompany either provenance. The table must reference only property definitions visible to the same Project: global definitions or project extensions owned by the version's Project. This ownership check requires a trigger or a normalized catalogue-scope key.

#### `candidate_profile_source_bindings`

Explicit immutable source bindings.

Fields:
- binding ID;
- project ID, candidate-profile-version ID, project-participant ID;
- property-definition-version ID;
- source role DECLARATION / SUPPORTING_RECORD / MEASURED_FACT;
- contribution-input ID;
- optional contribution-input-value ID;
- optional MeasurementRecord ID;
- created-by/at.

Required FK shapes:
- `(project_id, candidate_profile_version_id, project_participant_id)` to the owning candidate profile version;
- `(project_id, contribution_input_id, project_participant_id)` to ContributionInput;
- `(contribution_input_id, contribution_input_value_id)` to ContributionInputValue.

Checks and references:
- SUPPORTING_RECORD requires both value and MeasurementRecord IDs to be NULL.
- DECLARATION requires a ContributionInputValue ID and NULL MeasurementRecord ID.
- MEASURED_FACT requires a MeasurementRecord ID and NULL ContributionInputValue ID; it must be CURRENT at CandidateProfileVersion publication.
- Composite FKs to MeasurementRecord must validate both `(project_id, measurement_record_id)` and `(contribution_input_id, measurement_record_id)` so the bound record belongs to the exact bound input and Project.
- One value-supplying binding at most for SINGLE properties.
- Multiple value-supplying bindings only for COLLECTION properties.
- A CandidateProfileValue with provenance DIRECT_DECLARATION cannot have a value-supplying binding; provenance CONTRIBUTION_INPUT requires bindings and a matching normalized snapshot.
- Multiple SUPPORTING_RECORD bindings are allowed.
- Bindings are immutable after CandidateProfileVersion publication.

Partial unique indexes or publication-time validation are needed for the conditional cardinality constraints. SQLite cannot express all cross-table type/cardinality rules as simple CHECK constraints; use explicit triggers and domain validation, with tests for both.

### 2.5 Matching sessions and immutable evaluations

#### `matching_sessions` extension

Keep the existing table and its three pins, but add:
- `project_participant_id` — candidate owner pin;
- `supersedes_session_id` — nullable same-project predecessor;
- STALE to the allowed status set.

Required keys:
- UNIQUE `(project_id, matching_session_id)` already exists.
- Composite FK `(project_id, candidate_profile_version_id, project_participant_id)` to CandidateProfileVersion.
- Composite FK `(project_id, requirements_version_id, role_template_version_id)` to RequirementVersion, ensuring the session pins the exact template version used by that RequirementVersion.
- Composite self-FK `(project_id, supersedes_session_id)` to matching_sessions.
- Partial unique index on `(project_id, supersedes_session_id)` WHERE predecessor is not NULL, enforcing at most one successor per prior session.
- Version pins, candidate owner, origin, and predecessor are immutable.

Lifecycle:
- BLOCKED_EVIDENCE -> ACTIVE only through explicit refresh/new-session evaluation that proves required predicates.
- ACTIVE -> STALE when a bound input, bound input value, attachment, or current verification changes.
- ACTIVE -> COMPLETED after all completion conditions are met.
- BLOCKED_EVIDENCE / ACTIVE / STALE -> CANCELLED only through authorized cancellation.
- STALE is not repaired in place. Refresh creates a successor session with the same or newer published version pins.
- COMPLETED and CANCELLED are terminal and immutable.

A session must never supersede itself. A successor must be in the same Project and refer to the same candidate ProjectParticipant unless a separately approved workflow is introduced.

#### `matching_session_evaluations`

Append-only immutable evaluation snapshot.

Fields: evaluation ID, project ID, session ID, evaluation number, all three version pins, normalized snapshot JSON, result summary JSON, evaluated-at, evaluated-by user ID, command/correlation ID. The snapshot must include MeasurementRecord IDs and their MethodVersion IDs for every MEASURED_FACT source.

Unique `(project_id, session_id, evaluation_no)`; composite FK to session and user. The first evaluation is number 1. A successor session starts its own sequence at 1. Snapshot JSON records property outcomes, normalized values, evidence predicate results, exact Evidence IDs, exact current VerificationRecord IDs/results, ContributionInput IDs, ContributionInputValue IDs, and explanations. JSON is immutable and must be schema-versioned.

If normalized snapshots become too large or require direct relational queries, split property outcomes and source facts into child tables without changing the domain contract.

#### `matching_session_events`

Append-only audit trail for creation, stale marking, completion, cancellation, and successor creation.

Fields: event ID, project ID, session ID, event type, actor user ID, occurred-at, reason, details JSON, optional command/correlation ID. No UPDATE or DELETE. The event that marks a session STALE must identify the changed source entity and its prior/new version or verification reference.

### 2.6 Contractual decisions

The current MatchingSession JSON field for contractual decisions can remain during the first relational slice only if the application validates its keys against the pinned RequirementVersion and values against the negotiation state enum. A normalized append-only negotiation-decision table is preferable before production command integration because it can record actor, time, proposal/counterproposal, and supersession. Do not silently treat a mutable JSON object as a complete negotiation history.

## 3. Cross-table invariants

The following invariants require a combination of composite FKs, partial unique indexes, triggers, and application validation:

1. A CandidateProfile belongs to exactly one ProjectParticipant.
2. A CandidateProfileVersion inherits the same Project and ProjectParticipant as its parent.
3. Every bound ContributionInput belongs to that same ProjectParticipant.
4. A ContributionInputValue belongs to the exact bound ContributionInput.
5. A RequirementVersion belongs to one Project and pins one RoleTemplateVersion.
6. A MatchingSession's RoleTemplateVersion pin equals the one pinned by its RequirementVersion.
7. A MatchingSession's candidate profile version belongs to the same Project and candidate participant.
8. A RequirementVersion property may reference a global property or an extension owned by its Project, never another Project's extension.
9. A global RoleTemplateVersion may reference only global property definitions.
10. Published version rows, evaluation snapshots, and event rows are immutable and undeletable.
11. Sequential version numbers are allocated atomically within the owning aggregate.
12. A prior MatchingSession has at most one successor in the MVP.
13. A source mutation affecting an ACTIVE session makes it STALE in the same transaction or through a durable, idempotent event consumer before another completion can succeed.
14. Completion and stale marking serialize; a completed session cannot later be changed to STALE.
15. Every command rechecks authority using the canonical authorization resolver in the same transaction as its state change.

## 4. Index and trigger plan

Proposed indexes:
- partial unique index on `verification_records(contribution_input_id)` WHERE `record_status='CURRENT'`, preventing multiple current verification roots/successors for one input;
- partial unique index on `measurement_records(contribution_input_id)` WHERE `status='CURRENT'`, matching the MeasurementRecord lifecycle contract;
- global property code unique; project property code unique per Project;
- property definition version number unique per definition;
- RoleTemplate version number unique per template;
- RequirementSet unique per Project/template; RequirementVersion number unique per set;
- CandidateProfile unique per ProjectParticipant; CandidateProfileVersion number unique per profile;
- property item/value uniqueness per version/property;
- binding lookup by project/profile-version/property and by input/value;
- MatchingSession by project/status/created-at and by supersedes_session_id;
- evaluation sequence unique per session;
- event history by project/session/occurred-at.

Proposed triggers:
- reject UPDATE/DELETE of published version rows;
- reject UPDATE/DELETE of evaluation snapshots and session events;
- enforce DRAFT -> PUBLISHED as the only version publication transition;
- enforce sequential version numbering under serialized write;
- prevent invalid cross-project property references;
- enforce source-binding role/value-ID shape;
- enforce one successor per prior session;
- enforce MatchingSession pin/origin immutability;
- enforce terminal session immutability;
- reject session completion if stale or required evidence unresolved.

Application validation remains mandatory for JSON typed values, operator/type compatibility, and authorization. SQLite triggers must not become an alternative authorization mechanism.

## 5. Open technical verification items

These are engineering checks, not new product decisions:

- Confirm all referenced composite candidate keys exist exactly as written; add UNIQUE candidate keys only where required and safe.
- The source schema confirms `uq_project_participants_project_user` on `(project_id, user_id)`; retain it and audit deployed data before applying/rebuilding canonical schema.
- The inspected canonical schema has a status-domain trigger for ContributionInputValue, and VerificationRecord permits only CURRENT -> SUPERSEDED status changes plus append of a successor. MeasurementRecord lifecycle documentation specifies one CURRENT record, explicit supersession, and immutable payload, but those rules are command-level; the inspected schema has no dedicated one-CURRENT-per-input index, status CHECK, or immutability trigger. The access model declares ContributionInput and ContributionInputValue immutable after registration, but the canonical SQLite schema has no dedicated no-update/no-delete trigger enforcing that declaration. No dedicated no-update/no-delete trigger was found for Evidence or contribution_input_evidence attachment rows either. The stale-session mechanism must therefore cover actual application mutation paths and any permitted attachment/verification/measurement changes, not assume all source facts are database-enforced immutable.
- Confirm transaction and lock ordering for atomic version numbering, session stale marking, completion, and one-successor enforcement.
- Decide whether contractual negotiation history must be normalized before the first command integration; do not treat the existing JSON field as append-only history.
- Determine how the platform represents global CLM Admin and catalogue-author permissions. Do not add new ACL codes until the canonical resolver mapping is documented.
- Review the proposed `project_requirement_sets` uniqueness assumption. If the product needs multiple selection tracks for the same RoleTemplate in one Project, the set identity needs an explicit track key.
- Validate the snapshot JSON schema and versioning strategy; immutable JSON without a schema version is insufficient for long-term replay.

## 6. Implementation gate

No schema changes should be made from this draft alone. The next safe work is to verify the listed keys/triggers/authorization facts against the repository, resolve the technical verification items, and then prepare a complete SQLite-only schema patch with full-schema tests. Keep `main` unchanged, do not create MySQL DDL/migrations/tests, and do not create or merge a PR without explicit instruction.


## 6. Preliminary key-compatibility review

The existing SQLite schema was rechecked against the proposed source-binding and ownership
relationships. The following candidate keys are present and can support the corresponding
composite foreign keys:

| Existing table | Verified candidate key | Matching use |
|---|---|---|
| `project_participants` | `(project_id, project_participant_id)` | CandidateProfile ownership anchor |
| `contribution_inputs` | `(project_id, contribution_input_id, project_participant_id)` | Ensures every bound input belongs to the same ProjectParticipant |
| `contribution_input_values` | `(contribution_input_id, contribution_input_value_id)` | Ensures a declared value belongs to the exact bound input |
| `measurement_records` | `(project_id, measurement_record_id)` and `(contribution_input_id, measurement_record_id)` | Two composite FKs can jointly enforce the exact Project and ContributionInput for a measured fact |

The following distinctions and design corrections remain prerequisites for the unimplemented RoleTemplate, RequirementVersion, CandidateProfileVersion, and MatchingSession persistence slices:

1. `project_candidates` is an onboarding-candidate registry. It allows unlinked candidates
   and stores display/contact fields; it is not the approved registered-User,
   ProjectParticipant-owned CandidateProfile aggregate. It must not be reused.
2. `candidate_profiles` must expose a composite candidate key
   `(project_id, candidate_profile_id, project_participant_id)` in addition to its
   one-profile-per-participant uniqueness. `candidate_profile_versions` must reference
   that exact triple. Without this key, a version could reference a profile ID and a
   different ProjectParticipant while each separate FK remained valid.
3. Keep the proposed unique key
   `(project_id, candidate_profile_version_id, project_participant_id)` on
   `candidate_profile_versions`; it is needed by source bindings and MatchingSession
   ownership pins.
4. The existing `matching_sessions` table has only opaque version pins and currently
   permits four statuses. It does not yet enforce the CandidateProfileVersion/owner
   relationship or STALE/successor semantics.
5. The existing `permissions` table permits only WORKSPACE, PROJECT, and BOTH scopes,
   and `delegations.permission_code` references its canonical permission registry.
   The candidate Matching ACL extension is not in that registry and remains inert. No
   CandidateProfile Delegation can be made executable as part of a schema-only change.

This is a preliminary key-shape review, not approval to apply DDL. Property catalogue
cross-project visibility, immutable version publication, sequential version allocation,
source-binding cardinality, one-CURRENT MeasurementRecord enforcement, and atomic stale
session invalidation still require dedicated trigger/application design and tests. The
table design remains a technical draft until those invariants and transaction boundaries
are reviewed together.
