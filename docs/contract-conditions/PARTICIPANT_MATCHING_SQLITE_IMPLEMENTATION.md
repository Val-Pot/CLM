# Participant Matching — SQLite domain slice

**Branch:** `implementation/participant-matching-session`  
**Current implementation status — 28 December 2026**

The earlier design-only and lifecycle-envelope descriptions in this document are historical. The current branch contains an integrated SQLite implementation of the versioned Matching model:

- Immutable RoleTemplateVersion and RequirementVersion aggregates, with exact published-version pins and typed property snapshots.
- Project-scoped CandidateProfile ownership and immutable CandidateProfileVersion publication, including exact ContributionInputValue, MeasurementRecord, and supporting-record provenance bindings.
- MatchingSession application orchestration that pins one published RequirementVersion, its exact RoleTemplateVersion, and one published CandidateProfileVersion.
- Source freshness revalidation at profile publication and session creation. Candidate owner membership and user status are checked again at session creation.
- Canonical authorization is injected into the application boundary. Session creation requires matching.session.manage; candidate selection and source visibility are separately checked inside a savepoint. Denial rolls back the provisional session and its automatically recorded event.
- Evidence requirements are evaluated against the exact source bindings. Evidence attached to an unrelated input is not treated as supporting evidence. Only bound supporting records contribute to the ATTACHED predicate; current verification records contribute to VERIFIED_INPUT.
- SQLite triggers append CREATED and status-change events, preserve version pins, and invalidate sessions when bound facts change.

The integrated implementation is covered by tests/matching_aggregates_test.py, tests/matching_aggregates_persistence_test.py, tests/candidate_profile_version_persistence_test.py, tests/participant_matching_domain_test.py, and tests/participant_matching_persistence_test.py.

**Remaining cross-service integration boundary:** PPAM has submitted [PR #12](https://github.com/Val-Pot/CLM-PPAM/pull/12) with PPAM-owned SQLite persistence for immutable disclosure grant revisions, append-only revocation history, and a server-side resolver that returns only the authorized property projection. That PR is Draft and not merged. The CLM SQLite application service still does not call a production PPAM private route: PPAM's provider-backed identity mapping, private HTTP route, and trusted MatchingRun orchestration are not implemented. CLM must not create a local substitute disclosure table or accept a client-supplied authorization flag. Production Matching Sessions remain blocked until the cross-service resolver is connected and its grant revisions/projection are pinned.

SQLite only. No MySQL DDL, migrations, or MySQL test runs are part of this workstream. This PR remains Draft and must not be merged until the full required CI checks pass and the disclosure integration decision is resolved.

---

**Historical design notes follow. Where they conflict with the current status above, the current status is authoritative.**

This slice introduces deterministic domain policy for the participant matching concept:

- Requirement levels remain distinct: MANDATORY, CONTRACTUAL, PREFERRED, OPTIONAL and INFORMATIONAL.
- Value, Evidence and Negotiation states are evaluated independently.
- Mandatory mismatches and missing required VERIFIED Evidence are not compensated by preferred-property matches.
- Missing CONTRACTUAL values do not reject a candidate, but keep Agreement composition unready.
- Matching sessions pin the requirements, candidate profile and role-template version identifiers.
- A session is blocked when required Evidence is not VERIFIED; refreshing trusted Evidence facts can move it to ACTIVE.
- Delegated authority is resolved through a required trusted callback on every action. The callback must reuse the existing Delegation policy and persisted facts; this module does not create a second representation of Delegation.
- INCLUDE omits absent OPTIONAL properties and reports missing MANDATORY/CONTRACTUAL properties as blockers.
- A new persistence-agnostic typed evaluator implements BOOLEAN, INTEGER, DECIMAL, STRING, DATE, DATETIME, and ENUM values; SINGLE/COLLECTION cardinality; ANY/ALL/EXACT/MIN/MAX; and independent EvidencePolicy predicates.
- The pure-domain lifecycle now models STALE and linked successor sessions, including the rule that input/value/measurement changes require a new CandidateProfileVersion while evidence/verification changes may reuse the pinned version.

## Boundary

The module is persistence-agnostic and does not add tables, migrations, commands, MCP tools, or a second Evidence/Delegation model. STALE and successor rules are domain primitives only; no SQLite event, snapshot, or source-mutation transaction integration exists yet. The next implementation slice must connect it to SQLite repositories and the application dispatcher, using the existing Evidence, VerificationRecord and Delegation records. Until that integration is complete, this is a domain-policy layer, not an end-to-end Matching Session feature.

SQLite only. No MySQL DDL or migrations are part of this work.


## SQLite persistence boundary

The current SQLite slice now includes a `matching_sessions` table and repository adapters for create, read and optimistic status transition. Session version pins and origin are immutable; terminal sessions cannot be changed or deleted. `requirements_version_id` is retained as an opaque version pin. It is not constrained to `project_process_profile_versions`: a process profile version and a matching requirement version are different domain concepts, and no canonical `RequirementVersion` entity has been established yet.

This is persistence for the lifecycle envelope, not yet a complete Matching Session application. The current schema has no canonical CandidateProfileVersion or RoleTemplateVersion entity, so those identifiers are retained as opaque version pins and are not presented as referentially verified. Ownership decisions are now confirmed: CandidateProfileVersion is owned by the project-scoped ProjectParticipant; RoleTemplateVersion belongs to a global reusable catalogue with immutable published versions. These decisions do not create the entities or authorize schema changes. The current ProjectProcessProfile configuration does not define a canonical property-to-ContributionInput mapping. The approved mapping contract is now specified in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). The repository still must not infer Evidence verification from a free-standing Evidence row. The eventual adapter must resolve the explicit CandidateProfileVersion source binding. DECLARATION uses an exact ContributionInputValue snapshot; MEASURED_FACT uses an exact CURRENT MeasurementRecord for the same input; SUPPORTING_RECORD uses the input's attached Evidence and current `verification_records` row (`record_status='CURRENT'`, `result='VERIFIED'`) according to the RequirementVersion evidence policy.

No new ACL permission has been introduced and no command is published by this persistence-only change. Existing Delegation remains the authorization source; end-to-end command integration must use the shared CommandDispatcher and its authorization resolver.


The repository test now installs the complete canonical `db/sqlite/schema.sql` in an in-memory SQLite database and inspects the actual Matching Session foreign keys and lifecycle triggers. This replaces schema-free confidence based solely on a hand-created test table for DDL validation; the repository round-trip test remains a separate adapter test.

## Evidence resolution prerequisites

The repository audit confirms the following persisted facts:

1. The `evidence` table has no verification status column; it is an evidence asset record only.
2. `contribution_input_evidence` associates an Evidence asset with a ContributionInput inside a Project.
3. `verification_records` stores the verification outcome and lifecycle. Only the current record (`record_status='CURRENT'`) with `result='VERIFIED'` can support a VERIFIED conclusion.
4. A verification record must be joined back through its ContributionInput and Project. A bare Evidence asset, filename, upload timestamp or historical/superseded verification must never be treated as verified.

The missing link is the property binding. `ProjectProcessProfileVersion.profile_config_json` is accepted as an arbitrary JSON object today; the profile lifecycle contract does not define a property-code-to-ContributionInput mapping schema. The repository also has no canonical CandidateProfileVersion, RoleTemplateVersion or RequirementVersion tables. The matching implementation therefore must use only the explicit bindings defined by the approved domain contract; it must not guess a binding from `contribution_type_id`, `input_kind`, description text, `parameters_json`, or the current process profile assignment.

The approved domain contract now defines the versioned requirement, candidate profile, global role template, typed property catalogue, exact source-binding roles/cardinality, evidence predicates, and ownership boundaries. The next step is a table-level SQLite design and repository contract review, not ad hoc binding inference.

Until the table-level design is accepted and the source-binding/evidence adapters are implemented, the safe boundary is to keep EvidenceState supplied only by a trusted caller and to refuse to claim persisted Evidence verification. This is an implementation gap, not an unresolved product decision.


## Versioned domain model proposal

The separate versioned model proposal is recorded in [PARTICIPANT_MATCHING_VERSIONED_MODEL_PROPOSAL.md](PARTICIPANT_MATCHING_VERSIONED_MODEL_PROPOSAL.md). The approved implementation-level domain contract is recorded in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). Neither document authorizes schema or ACL changes before the table-level design is reviewed.

## Identity and ownership findings

Before defining canonical version tables, see [PARTICIPANT_MATCHING_IDENTITY_AND_SCOPE_FINDINGS.md](PARTICIPANT_MATCHING_IDENTITY_AND_SCOPE_FINDINGS.md) and [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). They document the existing User / ProjectParticipant / project_roles boundaries and approved domain contract. They authorize no schema or ACL changes by themselves.


## Confirmed ownership decisions (design only)

- `CandidateProfile` and `CandidateProfileVersion` are owned by the `ProjectParticipant` in the relevant Project. Profiles are not implicitly reused across Projects.
- `RoleTemplateVersion` belongs to a global reusable catalogue shared across Projects. Published versions are immutable, and each Matching Session pins the exact selected version.
- `RequirementVersion` is Project-owned.

These decisions settle the ownership boundaries. PM-D01–PM-D15 also approve the product semantics recorded in the detailed domain contract. They do not approve canonical version tables, new ACL codes, or runtime command changes. SQLite remains the only database target for this workstream.


## Approved domain decisions — implementation boundary

The product owner approved PM-D01 through PM-D15. The approved direction is recorded in the versioned model proposal and identity/scope findings. In summary:

- Global property catalogue with project-specific extensions.
- MVP typed scalar values, enumerations, and sets; explicit per-property cardinality and ANY/ALL/EXACT/MIN/MAX operators.
- ContributionInput may supply declarations and supporting records, with explicit source roles.
- RequirementVersion controls project evidence policy and may override RoleTemplate's recommended requirement levels.
- Active sessions become stale when a bound input or verification changes; refresh/recreation must be explicit.
- Version publishing authority is separated by aggregate; RoleTemplate drafts may be prepared by catalogue authors but published only by global CLM Admin.
- Completed sessions are immutable; a new evaluation is a linked superseding session.
- RoleTemplate is separate from `project_roles`; its versions are sequential within each template.

The detailed executable domain contract now specifies typed property definitions, comparison rules, source binding, evidence predicates, stale-session transitions, immutable evaluation snapshots, supersession, and authority. The typed comparison/evidence policy layer is implemented and covered by domain tests, but is not yet connected to persisted version aggregates, source-binding resolution, or MatchingSession evaluation snapshots. Before changing SQLite schema, review the table-level design against actual keys, source mutation paths, transaction/locking behavior, and ACL mapping. No canonical version tables or ACL codes are authorized by this summary alone.


## Detailed contract and next engineering gate

The product owner has approved PM-D01–PM-D15. The detailed target contract is recorded in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). The next gate is to use [PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md](PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md), which verifies the key shapes and records source-mutation and ACL blockers, then resolve the ACL identity/permission gap before schema integration. No DDL should be written until those technical checks are complete.


## SQLite table-level design

The proposed table mapping is documented in [PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md](PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md). No schema changes have been made from that draft.
\n\n## Typed evaluation implementation\n\nThe pure-domain evaluator in `tools/command_layer/participant_matching.py` now provides strict scalar/enum/unit validation, explicit SINGLE/COLLECTION semantics, ANY/ALL/EXACT/MIN/MAX comparison, and the four approved EvidencePolicy predicates. Invalid types or units raise validation errors and are not converted to candidate mismatches. The old untyped evaluator remains available for compatibility; application publication and MatchingSession orchestration do not yet call the typed layer. See [PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md](PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md) for the remaining integration gates.\n\n\n## Pure-domain stale/successor policy\n\n`SessionStatus.STALE`, `mark_matching_session_stale`, and `create_successor_matching_session` now implement the PM-D08/PM-D12 transition rules. The predecessor remains immutable as a domain value; a successor carries `supersedes_session_id` and must retain the same candidate ProjectParticipant. A source change to ContributionInput, ContributionInputValue, or MeasurementRecord requires a new CandidateProfileVersion; Evidence attachment and VerificationRecord changes may reuse it. The persistence layer must later enforce one successor, append the source-change event atomically, and store immutable evaluation snapshots.\n

## PropertyDefinition catalogue — persisted first slice

The hybrid global/project property-definition catalogue is now persisted in SQLite. Global draft preparation requires trusted CLM_CATALOG_AUTHOR assignment; global publication requires a different registered CLM_ADMIN. Project extensions are created and published by the Project Founder or a current project-scoped delegate with the exact property-catalog permission. Project Manager role alone does not grant this authority.

The new property_definitions and property_definition_versions tables enforce stable identity, separate namespaces, no project shadowing of global property codes, sequential published version numbers, immutable published snapshots, and global author/publisher separation. Drafts are editable only by their creator while current authority remains valid. See [PROPERTY_DEFINITION_CATALOG_SQLITE_IMPLEMENTATION.md](PROPERTY_DEFINITION_CATALOG_SQLITE_IMPLEMENTATION.md).

The ACL extension remains candidate-only: no approved grants, no seed generation, and no runtime activation. Trusted platform identity assignments are not copied into SQLite. The SQLite repository consumes injected trusted authorization resolvers.

RoleTemplateVersion, RequirementVersion, MatchingSession composite references, CandidateProfileVersion persistence/source resolution, and source-change invalidation remain unimplemented.

## CandidateProfileVersion domain snapshot — first slice

A persistence-agnostic immutable CandidateProfileVersion snapshot constructor is now implemented in \`tools/command_layer/candidate_profile_version.py\`. It rechecks confirmed owner identity and active membership, validates typed property snapshots, and distinguishes direct declarations from exact ContributionInputValue / CURRENT MeasurementRecord bindings and supporting-record provenance.

This is deliberately not yet a persisted CandidateProfileVersion aggregate. There are no CandidateProfileVersion/value/source-binding tables, CandidateProfileVersion atomic version allocator, or publication command. The separate PropertyDefinition/PropertyDefinitionVersion catalogue is persisted; this module is not yet wired to load and verify the exact published property-definition row in the same transaction. Source rows are still supplied as trusted facts by a future adapter. MatchingSession does not consume these snapshots and source mutations do not yet trigger persisted STALE transitions. See [CANDIDATE_PROFILE_VERSION_DOMAIN_IMPLEMENTATION.md](CANDIDATE_PROFILE_VERSION_DOMAIN_IMPLEMENTATION.md).

## CandidateProfile ownership aggregate — first persistence slice

The stable CandidateProfile root and its explicit ownership-confirmation record are implemented in the SQLite reference schema and `tools/command_layer/candidate_profile.py`. The root is unique per ProjectParticipant and stores an immutable owner User reference. Creation requires the trusted actor to be that active participant. A separate confirmation re-reads current User and ProjectParticipant state, records one immutable `AUTHENTICATED_ACCOUNT_MATCH` confirmation, and transitions the root from PENDING_CONFIRMATION to CONFIRMED.

This slice does not implement CandidateProfileVersion publication, property values, source bindings, MatchingSession consumption, MCP routes, ACL grants, or Delegation. A confirmed profile is not by itself a Matching permission. See [CANDIDATE_PROFILE_OWNERSHIP_IMPLEMENTATION.md](CANDIDATE_PROFILE_OWNERSHIP_IMPLEMENTATION.md).


## Consolidated SQLite persistence implementation — current branch

The canonical SQLite schema now contains the first versioned aggregate persistence layer:

- `role_templates`, `role_template_versions`, and `role_template_version_properties`;
- `project_requirement_sets`, `requirement_versions`, and `requirement_items`;
- `candidate_profile_versions`, `candidate_profile_values`, and `candidate_profile_source_bindings`;
- `matching_session_events`, with immutable event history.

The DDL enforces published-version immutability, sequential publication numbers, distinct global catalogue author/publisher identities, same-Project RequirementSet/RoleTemplateVersion references, confirmed active CandidateProfile ownership, published property-definition visibility, and CandidateProfile source/value consistency. MatchingSession creation now rejects opaque or cross-Project pins: it requires a published RequirementVersion, its exact published RoleTemplateVersion, and a published CandidateProfileVersion in the same Project. A successor must point to a STALE or COMPLETED predecessor, preserve the exact candidate ProjectParticipant, and use a new CandidateProfileVersion when an input/value/measurement source changed. A unique index permits at most one successor.

Source mutations are handled in the same SQLite transaction by triggers. Changes to a bound ContributionInput, exact ContributionInputValue, CURRENT MeasurementRecord, Evidence attachment, or current VerificationRecord mark active Matching Sessions STALE and append a source-invalidation event. Historical verification rows do not invalidate sessions. Event rows are append-only.

The SQLite Matching Session repository now exposes explicit optimistic stale transition, successor insertion, and event-history read methods. CandidateProfileVersion remains a pure-domain publication constructor; its full transactional repository and application command are still required. Requirement/RoleTemplate lifecycle repository methods and the end-to-end evaluation snapshot/dispatcher route also remain part of the final application block.

The canonical SQLite schema validation and core structural audit include the new table inventory and Matching source-invalidation contract. No MySQL DDL or migrations are created.
