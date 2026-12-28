# Participant Matching — versioned domain model proposal

**Status:** PM-D01–PM-D15 approved; CandidateProfile ownership and the first CandidateProfileVersion domain slice implemented; global/project PropertyDefinition catalogue persisted in SQLite; RoleTemplate and RequirementVersion schema remain NOT IMPLEMENTED  
**Scope:** domain model and version semantics required before persistence or command integration  
**Branch:** `implementation/participant-matching-session`  
**Database target for later implementation:** SQLite only

This document separates established repository facts from proposed semantics and unresolved product decisions. It does not approve a schema, create canonical version entities, or authorize new ACL codes.

## 1. Why a separate model is required

The current Matching Session stores three immutable opaque pins: `requirements_version_id`, `candidate_profile_version_id`, and `role_template_version_id`. The repository does not yet contain canonical `RequirementVersion`, `CandidateProfileVersion`, or `RoleTemplateVersion` entities.

These existing concepts are not substitutes:
- `ProjectProcessProfileVersion` controls process-profile and ContributionInput assignment lifecycle. Its `profile_config_json` is an arbitrary JSON object, not a candidate-property schema.
- The atomic contract conditions registry describes contractual rules, not candidate attributes.
- `ContributionInput` is a contribution-related submission. Its `input_kind`, `description`, and `contribution_type_id` do not define candidate properties.
- `Evidence` is an asset, not a verification result.

## 2. Proposed conceptual separation

### 2.1 RequirementVersion

**Approved owner:** Project.

An immutable snapshot of criteria against which candidates are evaluated in a project selection context. It contains a monotonically increasing project-scoped version number and requirement items. Each item references a stable property code and defines:
- requirement level: MANDATORY, CONTRACTUAL, PREFERRED, OPTIONAL, INFORMATIONAL;
- typed accepted values, ranges, or comparison policy;
- evidence policy;
- negotiability and applicable contractual decision requirements;
- applicability and lifecycle state.

A requirement states what the project expects. It is not a candidate declaration.

### 2.2 CandidateProfileVersion

**Confirmed owner:** ProjectParticipant in the relevant Project. CandidateProfile and its immutable versions are project-scoped; a global User-owned profile and implicit cross-project reuse are not part of the MVP.

An immutable snapshot of candidate declarations. It contains a candidate identity reference, version number, typed property declarations keyed by stable property code, value state (NOT_PROVIDED / DECLARED), value, and provenance.

Project-specific thresholds do not belong here. Candidate profile changes create a new version and do not rewrite a version pinned by an existing Matching Session.

### 2.3 RoleTemplateVersion

**Confirmed owner:** global, reusable, versioned role-template catalogue shared across Projects. Published versions are immutable. A Project selects and pins the exact RoleTemplateVersion used by a Matching Session; project-specific criteria remain in its RequirementVersion.

Defines the role context and semantic vocabulary: stable property codes, meaning, type, units, value shape, and applicability. It must not silently duplicate project requirements or candidate declarations. It also contains recommended requirement levels for its properties. A Project may override these recommendations in its RequirementVersion; project-specific requirements are authoritative.

### 2.4 Candidate declaration versus ContributionInput

A candidate property may be:
1. a direct profile declaration (for example, a language or availability statement);
2. a value derived from contribution records;
3. a claim requiring supporting Evidence;
4. a contractual parameter negotiated for the project.

These are not interchangeable. Do not force every property into ContributionInput.

Candidate declarations are stored in CandidateProfileVersion. ContributionInput sources are permitted only through explicit immutable bindings with one of the approved source roles. The detailed binding and typed-value rules are in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). Never infer a binding from free text, contribution type, input kind, parameters_json, or current process-profile assignment.

## 3. Property definition and typed values

A stable property code identifies a semantic attribute, not a particular value or requirement level. A property definition version specifies:
- stable code and immutable definition version;
- name and description;
- MVP value types, cardinality, and canonical representations are defined in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md); do not extend the type list independently in this proposal.
- unit/currency semantics;
- cardinality (single or collection);
- normalization and comparison rules;
- whether candidate declaration is allowed;
- whether ContributionInput-backed proof is allowed;
- evidence policy and lifecycle status.

A semantic change must not silently redefine an existing property code. It requires a new immutable definition version and a documented compatibility rule. Global definitions and project extensions have separate ownership namespaces.

Do not store all values as untyped JSON without validation. JSON may hold snapshots, but the typed contract must be explicit and validated.

## 4. Explicit property-to-input binding

Where a property uses ContributionInput as a source, its binding must be explicit and versioned. A conceptual binding record needs:
- binding ID;
- owning CandidateProfileVersion (or another explicitly selected aggregate);
- property code;
- ContributionInput ID;
- finite source role, such as DECLARATION, SUPPORTING_RECORD, or MEASURED_FACT;
- collection order/aggregation metadata where approved;
- creator and timestamp.

Project scope and candidate ownership must be enforced. Exact composite foreign keys depend on the aggregate ownership decision.

Do not assume one property maps to one input. The approved binding contract defines explicit source roles, SINGLE/COLLECTION cardinality, exact ContributionInputValue references for value-supplying bindings, and the allowed multiplicity rules. See [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).

A SINGLE property permits at most one value-supplying binding. A COLLECTION property permits multiple compatible, distinct value-supplying bindings. SUPPORTING_RECORD bindings may be multiple. Exact rules are in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).

A session resolves bindings only through its pinned CandidateProfileVersion. It must not read the candidate's latest profile or current ProjectProcessProfile assignment to reinterpret a historical session.

If a bound input, value, attachment, or current verification changes during an ACTIVE session, the session becomes STALE. Explicit refresh creates a successor session and immutable evaluation snapshot; it does not rewrite the stale session. See [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).

## 5. Evidence and verification semantics

Existing persisted facts:
- Evidence is an asset record.
- `contribution_input_evidence` attaches an Evidence asset to a ContributionInput in a Project.
- `verification_records` records the review outcome against a ContributionInput.
- Only a current record with `record_status='CURRENT'` and `result='VERIFIED'` can establish a current verified result.
- A historical/superseded verification or mere attachment cannot establish VERIFIED.

For a property backed by ContributionInput, distinguish:
1. value present;
2. required Evidence attached;
3. current verification positive;
4. ownership and project scope valid.

The RequirementVersion selects NONE, ATTACHED, VERIFIED_INPUT, or ATTACHED_AND_VERIFIED. A current VERIFIED input does not prove that a particular attached file was reviewed: VerificationRecord references the input, not a specific Evidence asset. File-specific verification is outside the MVP.

No adapter may convert an Evidence attachment into `EvidenceState.VERIFIED` without a current VERIFIED record and required scope checks.

## 6. Matching Session evaluation contract

A session pins one RequirementVersion, one CandidateProfileVersion, and one RoleTemplateVersion. All pins are immutable.

Evaluation should be deterministic and explainable:
- every requirement item produces a status and explanation;
- MANDATORY mismatch blocks eligibility;
- missing mandatory values remain unresolved and prevent completion;
- required evidence not satisfying its explicit policy blocks completion;
- CONTRACTUAL values/deviations require explicit negotiation decisions;
- PREFERRED properties may inform ranking but cannot compensate for mandatory failure;
- OPTIONAL and INFORMATIONAL properties do not block unless a separately approved policy says so.

A score must never hide a mandatory mismatch. If ranking is introduced, it must be separate from eligibility and record its scoring-policy version.

A completed session should preserve the version pins and an immutable evaluation outcome or reproducible snapshot. The persistence format must implement immutable evaluation snapshots. A source-fact change marks an ACTIVE session STALE; explicit refresh creates a successor session. The full transition contract is in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).

## 7. Version lifecycle

The following lifecycle direction is approved:
- Draft versions may be edited; publishing creates an immutable version.
- Version numbers are monotonic within each owning aggregate.
- A new published version affects new sessions only unless an explicit rebase/new-session command is approved.
- Existing sessions retain their original pins.
- Candidate profile changes create a new CandidateProfileVersion.
- A session cannot silently replace a pin with a newer version.
- Re-evaluation against newer versions creates a new session or an explicit superseding session, preserving history.

RequirementVersion is Project-scoped; CandidateProfile is ProjectParticipant-scoped; RoleTemplateVersion belongs to a global reusable catalogue. PM-D01–PM-D15 are approved. Detailed implementation semantics are specified in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).

## 8. Approved decision register and remaining engineering prerequisites

| ID | Decision | Why it blocks implementation |
|---|---|---|
| PM-D01 | Property catalogue scope | **Resolved:** global reusable definitions plus project-specific extensions. |
| PM-D02 | Who owns CandidateProfile and CandidateProfileVersion? | **Resolved:** ProjectParticipant in the relevant Project. The schema must enforce ownership and project scope. |
| PM-D03 | RoleTemplate ownership | **Resolved:** global reusable catalogue; immutable published versions; sequential numbering; catalogue author drafts and global CLM Admin publishes. |
| PM-D04 | Property types/operators | **Resolved:** typed scalars, enumerations, sets; ANY, ALL, EXACT, MIN, MAX. |
| PM-D05 | Cardinalities/aggregation | **Resolved:** explicit per property; supported operators ANY, ALL, EXACT, MIN, MAX. |
| PM-D06 | ContributionInput role | **Resolved:** may supply declarations and supporting records with explicit source roles. |
| PM-D07 | Evidence predicates | **Resolved:** defined by Project-owned RequirementVersion; RoleTemplate recommendations are non-authoritative. |
| PM-D08 | Active-session changes | **Resolved:** session becomes stale; explicit refresh or supersession/recreation required. |
| PM-D09 | Cross-project reuse | **Resolved:** no implicit reuse; profiles remain ProjectParticipant-scoped. |
| PM-D10 | RoleTemplate defaults | **Resolved:** professional properties plus recommended requirement levels; Project RequirementVersion may override. |
| PM-D11 | Publishing authority | **Resolved:** per version type; see approved decisions below. |
| PM-D12 | Completed-session lifecycle | **Resolved:** immutable; later evaluation is a linked superseding session. |

## 9. Implementation sequence

1. Review the detailed contract in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md) against the existing schema and command-layer conventions.
2. Review the proposed table-level SQLite design in [PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md](PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md) against actual candidate keys, source mutation paths, and repository conventions.
3. The PropertyDefinition authority mapping is implemented as a candidate ACL policy: CLM_CATALOG_AUTHOR prepares global drafts; CLM_ADMIN publishes; Founder or a current exact project-scoped delegate manages project extensions. The ACL remains inert and grants are not activated.
4. Complete RoleTemplate/RoleTemplateVersion and RequirementVersion table-level designs, including composite references to published PropertyDefinitionVersion rows.
5. Implement remaining SQLite DDL and repositories only after each table-level design is reviewed.
6. Add full canonical-schema tests for typed values/operators, input bindings, evidence predicates, stale detection, immutable snapshots, and supersession concurrency.
7. Integrate commands through the shared CommandDispatcher and canonical authorization resolver.
8. Add end-to-end tests before considering MCP publication.

## 10. Explicit non-goals

This proposal does not create canonical version tables, approve ACL permissions, use ProjectProcessProfileVersion as candidate profile, use the contract-condition registry as a candidate-property catalogue, infer property bindings from ContributionInput text/type, treat Evidence attachment as verification, change contribution/acceptance/measurement/economic lifecycle rules, introduce MySQL DDL or tests, or authorize a PR/merge.

## 11. Repository references

- `docs/PROJECT_PROCESS_PROFILE_LIFECYCLE.md` — process-profile lifecycle, separate from candidate matching.
- `docs/contract-conditions/ATOMIC_CONDITIONS_REGISTRY.md` — atomic contractual condition catalogue.
- `docs/contract-conditions/CONDITION_TAXONOMY.md` — condition taxonomy and versioning.
- `docs/contract-conditions/PARTICIPANT_MATCHING_EVIDENCE_READ_BOUNDARY.md` — Evidence/VerificationRecord facts and read boundary.
- `docs/contract-conditions/PARTICIPANT_MATCHING_SQLITE_IMPLEMENTATION.md` — current matching domain and SQLite persistence slice.
- `tools/command_layer/participant_matching.py` — persistence-agnostic matching policy and session lifecycle.
- `db/sqlite/schema.sql` — current ContributionInput, InputValue, Evidence, VerificationRecord, and Matching Session persistence.

## 13. Identity and ownership findings

A separate repository-grounded note records the current User / ProjectParticipant / project_roles boundaries and the confirmed CandidateProfile and RoleTemplate ownership decisions:

[PARTICIPANT_MATCHING_IDENTITY_AND_SCOPE_FINDINGS.md](PARTICIPANT_MATCHING_IDENTITY_AND_SCOPE_FINDINGS.md)

The note distinguishes repository facts from approved product decisions. No schema or ACL change is authorized by that finding.


## 12. Approved domain decisions (PM-D01–PM-D15)

The product owner approved the following decisions. They supersede any earlier "open", "recommendation", or "not yet decided" wording for these decision IDs. Approval is of the domain direction; it is not authorization to create version tables until the detailed contracts, lifecycle transitions, and authorization checks are specified.

| ID | Approved decision |
|---|---|
| PM-D01 | **Hybrid property catalogue:** globally reusable stable property definitions plus project-specific extensions. A project extension cannot silently redefine a global property. |
| PM-D02 | CandidateProfile and CandidateProfileVersion are owned by the ProjectParticipant in the relevant Project. No implicit cross-project reuse. |
| PM-D03 | RoleTemplateVersion belongs to a global reusable catalogue; published versions are immutable and sessions pin the exact version. |
| PM-D04 | MVP property types include simple typed values plus enumerations and sets of values. |
| PM-D05 | Cardinality and collection semantics are explicit per property. Supported MVP operators: ANY, ALL, EXACT, MIN, MAX. |
| PM-D06 | ContributionInput can be a source of candidate declarations and supporting evidence/records. Source roles remain explicit and distinct: DECLARATION, SUPPORTING_RECORD, MEASURED_FACT. |
| PM-D07 | Evidence predicates are specified in the Project-owned RequirementVersion. RoleTemplate recommendations do not override project policy. |
| PM-D08 | A change to a bound input or its verification makes an active session stale. It requires explicit refresh or supersession/recreation; no silent recalculation. |
| PM-D09 | No implicit cross-project reuse of candidate properties or profiles. |
| PM-D10 | RoleTemplateVersion defines professional properties and recommended requirement levels. The Project may override the recommendations in RequirementVersion, which is authoritative. |
| PM-D11 | Publishing authority is per version type: CandidateProfileVersion — owning candidate ProjectParticipant or authorized delegate; RequirementVersion — Project Founder or authorized project delegate; RoleTemplateVersion — catalogue author prepares, global CLM Admin publishes. |
| PM-D12 | Completed sessions are immutable. A new evaluation creates a new session explicitly linked as superseding the previous one. |
| PM-D13 | No implicit RoleTemplate-to-`project_roles` mapping. `project_roles` remains the authorization/participation role catalogue. |
| PM-D14 | RoleTemplate versions are sequentially numbered within each template (1, 2, 3, ...). |
| PM-D15 | A catalogue author may prepare a RoleTemplate version; only the global CLM Admin may publish it. |

### Consequences and remaining engineering work

The implementation-level rules for all items above are now specified in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). The next engineering gate is table-level SQLite design and review against existing repository conventions, including exact composite foreign keys, immutable snapshots, stale-session detection, one-successor enforcement, and ACL mapping. These are not additional product-choice questions. No MySQL work, PR, or merge is authorized; SQLite remains the only database target.


## 14. Detailed contract source

The approved implementation-level rules for property namespaces, scalar/set types, comparison operators, source binding, evidence policy, immutable snapshots, stale-session handling, supersession, and authority are specified in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). If this proposal and that contract differ, the contract is the more detailed normative reference; reconcile any discrepancy before DDL.


## 15. SQLite table-level design

The proposed relational mapping is recorded in [PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md](PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md). It remains a technical draft and does not authorize DDL, migrations, a PR, or a merge.
