# Participant Matching — detailed domain contract

**Status:** implementation-contract draft derived from approved PM-D01–PM-D15; no schema approval yet  
**Scope:** property catalogue, typed values, versioned aggregates, input bindings, evidence policy, evaluation, session lifecycle, authorization  
**Database target:** SQLite only  
**Branch:** `implementation/participant-matching-session`

This document converts the approved product decisions into a deterministic contract for implementation. It is the proposed source of truth for the next engineering slice. Existing repository behavior is described separately from the target contract. No canonical version tables, new ACL codes, commands, or MySQL artifacts are authorized by this document alone.

## 1. Aggregate boundaries

| Aggregate | Owner | Versioning | Purpose |
|---|---|---|---|
| PropertyDefinition | Global catalogue or one Project | Immutable published definition versions | Defines the meaning and type of one property |
| RoleTemplate | Global catalogue | Immutable published versions, sequential per template | Reusable professional role context and recommended requirement levels |
| RequirementSet | One Project | Immutable published versions, sequential per Project | Project-authoritative criteria for a selected RoleTemplate |
| CandidateProfile | One ProjectParticipant | Immutable published versions, sequential per ProjectParticipant | Candidate declarations and explicit source bindings |
| MatchingSession | One Project, one ProjectParticipant candidate | Immutable version pins; append-only session history | Evaluates one candidate against one RequirementSet |

A User is global identity; ProjectParticipant is the project-scoped candidate identity. A Matching Session must validate that the CandidateProfileVersion owner belongs to the same Project as the session. External or synthetic candidates are excluded.

A RequirementVersion is Project-owned and must pin the exact RoleTemplateVersion from which its initial property set was prepared. A Matching Session's RoleTemplateVersion pin must equal the RoleTemplateVersion pinned by its RequirementVersion. A project may add project-catalogue properties to its RequirementVersion, but cannot silently replace or reinterpret a property definition.

## 2. Property catalogue

### 2.1 Namespaces and ownership

The catalogue is hybrid:

- Global definitions are reusable across Projects and have globally unique stable codes.
- Project extensions belong to exactly one Project and have project-scoped codes.
- A project extension cannot shadow a global code or another extension in that Project.
- A project extension is not visible or reusable in another Project.
- No implicit copy-on-write fork of a global definition is allowed. A project needing different semantics creates a project extension with a distinct code.

Use an explicit scope discriminator and owner reference, not a naming convention alone, to enforce scope. A property reference in any published aggregate must identify the exact immutable PropertyDefinitionVersion, not only the mutable current definition.

### 2.2 Property definition fields

A definition version contains:

- stable property code and definition version number;
- scope: GLOBAL or PROJECT;
- owner Project ID only for PROJECT scope;
- display name, description, and semantic meaning;
- value type and, where applicable, element type;
- cardinality: SINGLE or COLLECTION;
- unit code where numeric values are dimensioned;
- enum domain for ENUM and SET-of-ENUM;
- whether a candidate may declare the property directly;
- whether ContributionInputValue may supply a measured value;
- lifecycle status and audit origin.

Changing meaning, type, cardinality, unit dimension, or enum domain is a semantic change and requires a new definition version. A published definition version is immutable. A cosmetic display-label correction may be a new version but must not change comparison semantics.

### 2.3 Property-definition publication

To close the publishing-authority gap for PM-D11:

- Global PropertyDefinitionVersion: a trusted CLM_CATALOG_AUTHOR prepares and edits drafts; a different registered User with a trusted CLM_ADMIN assignment publishes. Author and publisher must be distinct Users for every global version.
- Project PropertyDefinitionVersion: the Project Founder or an explicitly authorized delegate with the exact whole-Project catalogue permission prepares, edits their draft, and publishes it. Project Manager role alone does not grant this authority.
- Project catalogue delegation is scoped to the whole Project, requires the delegator to hold the permission directly, and is revalidated on every use. It cannot be self-delegated, subdelegated, or widened.
- Platform principals are provisioned through the trusted platform identity source; Project and Workspace roles do not confer global catalogue authority.
- A published version cannot be edited or deleted. Retirement prevents new references but does not invalidate existing pins.

The canonical authorization resolver must establish the actor's current authority. A caller-supplied role string is never sufficient.

## 3. Typed values and canonical representation

MVP scalar value types:

| Type | Canonical value | Notes |
|---|---|---|
| BOOLEAN | JSON boolean | No string aliases such as "yes"/"no" |
| INTEGER | Base-10 integer | No fractional part; range validated |
| DECIMAL | Canonical decimal string | No binary floating-point persistence |
| STRING | UTF-8 string | Exact comparison unless a future normalization policy is explicitly versioned |
| DATE | ISO-8601 calendar date | No timezone |
| DATETIME | ISO-8601 UTC timestamp | Normalize to UTC |
| ENUM | One declared enum code | Exact code match |

The value type remains the scalar element type (BOOLEAN, INTEGER, DECIMAL, STRING, DATE, DATETIME, or ENUM); cardinality determines whether the property contains one scalar or a collection/set of distinct values. ENUM collections are supported. Collection order is never meaningful in MVP; no coercion is permitted.

Numeric values with a unit must carry the unit declared by the property definition. Values with different units are not comparable unless an explicit, versioned conversion rule is introduced. Currency values are never converted using a live exchange rate during Matching. A currency mismatch is a type/unit validation error, not a candidate mismatch.

A missing value is represented as NOT_PROVIDED. A declared empty string, false, zero, or empty collection is a supplied value and must not be conflated with missing data. Null is not a valid declared value.

Published CandidateProfileVersion, RequirementVersion, and RoleTemplateVersion values must be validated against the exact pinned PropertyDefinitionVersion before publication. Invalid values fail publication; they do not become MISMATCH results.

## 4. Cardinality and comparison operators

Cardinality belongs to PropertyDefinitionVersion:

- SINGLE: exactly one scalar value when provided.
- COLLECTION: zero or more distinct elements of the declared element type.

Requirement items specify one operator from the MVP set:

| Operator | SINGLE semantics | COLLECTION semantics |
|---|---|---|
| ANY | Candidate scalar equals at least one accepted value | At least one candidate element is in the accepted set |
| ALL | Invalid | Every accepted/required element is present in the candidate collection |
| EXACT | Candidate scalar equals the single configured target | Candidate and accepted collections contain exactly the same elements; order is ignored |
| MIN | Candidate numeric value is greater than or equal to the configured lower bound | Invalid |
| MAX | Candidate numeric value is less than or equal to the configured upper bound | Invalid |

Validation rules:

- MIN and MAX apply only to INTEGER or DECIMAL properties with compatible units.
- ALL applies only to COLLECTION.
- EXACT on SINGLE requires exactly one accepted target.
- ANY on SINGLE may have one or more accepted values.
- ANY/ALL/EXACT on COLLECTION require a collection-valued accepted set.
- Empty accepted sets are invalid for ANY and ALL; EXACT may use an empty collection only when the property explicitly permits empty values.
- The evaluator must reject an invalid operator/type/cardinality combination before evaluating a candidate.
- Collection comparisons are set comparisons; order is not meaningful and duplicate elements are invalid.
- No implicit aggregation, sorting-based priority, or fuzzy matching is allowed in MVP.

## 5. RoleTemplateVersion contract

A RoleTemplate is a global reusable catalogue aggregate. Each published version:

- receives the next sequential version number within that template;
- references exact PropertyDefinitionVersions;
- declares the properties relevant to the professional role;
- may provide one recommended RequirementLevel per property;
- may provide a short rationale for the recommendation;
- does not define project-specific accepted values, evidence predicates, contractual decisions, or candidate values.

Allowed recommended levels are MANDATORY, CONTRACTUAL, PREFERRED, OPTIONAL, and INFORMATIONAL. Recommendations are defaults only. A Project's RequirementVersion is authoritative and may override the recommended level or omit a property. The Project may add properties from the global or its own project catalogue.

A catalogue author may create/edit a draft. Only the global CLM Admin may publish. Version numbers are sequential and assigned at publication; concurrent publication must serialize so two versions cannot receive the same number. Published versions are immutable. RoleTemplate is not implicitly mapped to project_roles.

## 6. RequirementVersion contract

RequirementVersion is owned by one Project and pins one exact RoleTemplateVersion as its starting context. It is a complete immutable snapshot, not a live overlay.

Each requirement item contains:

- exact PropertyDefinitionVersion reference;
- requirement level;
- comparison operator and typed accepted value/bound;
- evidence policy;
- negotiability flag;
- applicability state;
- optional rationale and source marker (ROLE_TEMPLATE_DEFAULT, PROJECT_OVERRIDE, PROJECT_ADDITION).

Creation behavior:

1. Copy the selected RoleTemplateVersion's property references and recommended levels into a draft RequirementVersion.
2. Copy the recommended level as the initial project level.
3. Copy no hidden accepted values or evidence rules; those are project decisions.
4. Permit the Project to override a level, comparison operator, accepted values, evidence policy, or applicability before publication, subject to property type validation.
5. Permit additional properties from the global catalogue or this Project's extension catalogue.
6. Do not permit a project extension to redefine a global property in place.

The Project Founder or an explicitly authorized project delegate publishes RequirementVersion. Published versions are immutable and receive monotonically increasing version numbers within the Project. A new version affects only new Matching Sessions. Existing sessions retain their pins.

## 7. CandidateProfileVersion contract

CandidateProfile is owned by one ProjectParticipant. CandidateProfileVersion is a complete immutable snapshot of candidate declarations and source bindings.

Each property entry contains:

- exact PropertyDefinitionVersion reference;
- value state: NOT_PROVIDED or DECLARED;
- typed value when DECLARED;
- provenance: DIRECT_DECLARATION or CONTRIBUTION_INPUT;
- optional source-binding references.

The candidate ProjectParticipant may prepare and publish their profile version. An explicitly authorized delegate may act only within the delegated scope. Publishing a version does not grant the Project unrestricted access to unrelated participant data; Matching reads are limited to the candidate profile version and sources explicitly bound into it.

Version numbers are sequential within the owning ProjectParticipant's CandidateProfile. Draft edits do not alter a published version. Publishing creates an immutable snapshot. A new declaration creates a new version; it never edits the version pinned by an existing session.

## 8. ContributionInput source binding

### 8.1 General rule

Every ContributionInput source used by Matching must be bound explicitly from a CandidateProfileVersion. Never infer a binding from contribution_type_id, input_kind, description, parameters_json, current process-profile assignment, or the latest input for a participant.

A binding is immutable within its published CandidateProfileVersion and identifies:

- property definition version;
- source role: DECLARATION, SUPPORTING_RECORD, or MEASURED_FACT;
- ContributionInput ID;
- optional exact ContributionInputValue ID for DECLARATION;
- optional exact MeasurementRecord ID for MEASURED_FACT;
- optional ordinal only if the property is a collection and the source is explicitly ordered (MVP collection comparisons themselves remain order-independent).

The input must belong to the same Project and the same ProjectParticipant that owns the CandidateProfile. Cross-project and cross-participant bindings are invalid.

### 8.2 Source-role semantics

- DECLARATION: the bound ContributionInputValue is the candidate-supplied value for the property. In MVP this is limited to numeric/time/quantity/currency values represented by the existing ContributionInputValue model and its existing value_role/unit/currency catalogues. Text and enum declarations remain direct CandidateProfileVersion values.
- SUPPORTING_RECORD: the ContributionInput is supporting provenance only; it does not supply or alter the property value. Evidence policy may inspect its attachments and current verification.
- MEASURED_FACT: the binding points to one exact MeasurementRecord for the same ContributionInput. The MeasurementRecord must be CURRENT when the CandidateProfileVersion is published and when a new MatchingSession is created; its measured_value, unit, and exact MethodVersion must satisfy the property definition and the applicable ContributionInput/Agreement rule. A superseding MeasurementRecord makes a session using the old binding stale; publishing a new CandidateProfileVersion is required to adopt the new measurement. No automatic derivation from an unrelated measurement or acceptance record is allowed.

A binding to a whole ContributionInput without a ContributionInputValue or MeasurementRecord is valid only for SUPPORTING_RECORD. A DECLARATION binding must point to one exact ContributionInputValue. A MEASURED_FACT binding must point to one exact MeasurementRecord.

For a SINGLE property, at most one value-supplying binding (DECLARATION or MEASURED_FACT) is allowed. For a COLLECTION property, multiple value-supplying bindings are allowed only when the definition permits collection values; each bound value must have the same element type and compatible unit. Duplicate values are invalid. SUPPORTING_RECORD bindings may be multiple for either cardinality.

Each declared property has one CandidateProfileVersion value snapshot. Its provenance is either DIRECT_DECLARATION or CONTRIBUTION_INPUT. For DIRECT_DECLARATION, no value-supplying binding exists. For CONTRIBUTION_INPUT, one or more value-supplying bindings exist according to cardinality and the normalized snapshot must equal their validated deterministic value/set. Supporting-record bindings may accompany either provenance. At publication, the typed value obtained from a DECLARATION or MEASURED_FACT binding is copied into CandidateProfileVersion as its immutable normalized value snapshot; the binding records provenance and the exact source row. It is not a live mutable overlay. A later change to a bound input/value payload requires a new CandidateProfileVersion. A change only to its Evidence attachments or current VerificationRecord makes an ACTIVE MatchingSession stale; a successor session may reuse the same CandidateProfileVersion while recording the new evidence snapshot. Supersession of a bound MeasurementRecord makes the session stale and requires a new CandidateProfileVersion pointing to the new CURRENT MeasurementRecord.

The current ContributionInputValue schema is limited to numeric/time/quantity/currency value roles and unit codes. Do not use its TEXT value field to smuggle arbitrary enums or untyped strings. If broader input-backed declaration types are required later, add a separately typed contract rather than parsing free-form JSON.

## 9. Evidence policy

Evidence policy belongs to RequirementVersion, not RoleTemplateVersion. MVP policy values:

- NONE: no attachment or verification predicate required.
- ATTACHED: at least one Evidence asset must be attached to a bound SUPPORTING_RECORD input.
- VERIFIED_INPUT: a current verification record for a bound input must have result VERIFIED.
- ATTACHED_AND_VERIFIED: both an attachment and a current VERIFIED input record are required.

The existing model distinguishes Evidence assets from VerificationRecord facts:

- Evidence is attached to ContributionInput through contribution_input_evidence.
- VerificationRecord references ContributionInput, not a specific Evidence asset.
- Only record_status=CURRENT and result=VERIFIED establishes a currently verified input.
- NOT_VERIFIED fails the verified predicate.
- NEEDS_CLARIFICATION and absence of a current record are unresolved, not success.
- An attachment alone never implies verification.
- MVP cannot claim that a specific file was verified; verification is input-level.

The evaluation snapshot must retain the exact input IDs, Evidence IDs observed, and current VerificationRecord ID/result used for each predicate. Project scope and candidate ownership must be checked in the read query itself.

## 10. Matching evaluation contract

Evaluation is deterministic and produces one PropertyMatch result per applicable RequirementVersion item.

- MANDATORY mismatch makes the candidate ineligible.
- Missing MANDATORY value is UNKNOWN and remains unresolved; it does not count as a successful match and prevents completion.
- Required evidence not satisfying policy produces UNVERIFIED and prevents completion.
- CONTRACTUAL missing value leaves the candidate eligible but makes the contract not ready.
- CONTRACTUAL deviation is NEGOTIABLE and requires an explicit AGREED decision before completion.
- MANDATORY is never negotiable.
- PREFERRED mismatch does not reject the candidate.
- OPTIONAL and INFORMATIONAL do not block eligibility or completion.
- No weighted score or ranking is part of this MVP. Ranking must be a separate later contract and may never compensate for a MANDATORY failure.
- Type, unit, definition-version, ownership, or scope errors are invalid aggregate/source data and fail publication or session creation; they are not converted into MISMATCH.

The final result stores each property status, typed candidate value or missing state, evidence predicate results, explanation, and the exact source references used. Evaluation output must be reproducible from the pinned versions and recorded source snapshot.

## 11. MatchingSession lifecycle and snapshots

A session pins exactly one published RequirementVersion, one published CandidateProfileVersion, and one published RoleTemplateVersion. The pins are immutable. The session must validate:

- RequirementVersion belongs to the session Project;
- CandidateProfileVersion belongs to a CandidateProfile owned by a ProjectParticipant in that same Project;
- RoleTemplateVersion is global and is the exact template version pinned by RequirementVersion;
- all referenced property definition versions are compatible across the three snapshots.

Target lifecycle states:

- BLOCKED_EVIDENCE
- ACTIVE
- STALE
- COMPLETED
- CANCELLED

A session starts BLOCKED_EVIDENCE when a required evidence predicate is unresolved or false; otherwise it starts ACTIVE. It may become ACTIVE only after an explicit refresh/new evaluation confirms all required evidence predicates. A change to a bound ContributionInput, bound ContributionInputValue, Evidence attachment, or current VerificationRecord makes an ACTIVE session STALE. No silent recalculation is permitted.

A stale session is not edited in place. An explicit refresh creates a successor MatchingSession, preserving the old session's pins, evaluation snapshot, and stale status. A new session may reuse the same CandidateProfileVersion only when the candidate value snapshot is unchanged and the change concerns Evidence attachment/current verification. If a bound input/value payload changes or a bound MeasurementRecord is superseded, the successor must pin a newly published CandidateProfileVersion. A successor may also use a newer RequirementVersion or RoleTemplateVersion for an intentional rebase. The new session records supersedes_session_id pointing to the prior session. The prior row is never rewritten to indicate supersession; the successor link is append-only. A prior session may have at most one successor in the MVP to prevent competing current evaluations.

COMPLETED and CANCELLED sessions are terminal and immutable. A later evaluation creates a new successor session; it never reopens or edits the completed outcome. The successor relationship is recorded on the new session, so the old terminal record remains byte-for-byte unchanged.

Each session must have an immutable evaluation snapshot containing:
- monotonically increasing evaluation sequence within the session (initially 1);
- version pins;
- normalized candidate values used;
- property-by-property outcomes and explanations;
- Evidence attachment IDs and current VerificationRecord IDs/results used;
- source input and input-value IDs;
- evaluated_at and evaluator command/correlation ID.

The session's first snapshot is created with the session. A successor session receives a new initial snapshot. The stale session retains its earlier snapshot. No snapshot row is updated or deleted.

Cancellation is explicit and audited. A cancelled session cannot be refreshed or superseded as an active workflow; a new independent session may be created if business policy permits.

## 12. Authorization and audit contract

All commands enter through the shared CommandDispatcher and canonical authorization resolver. The resolver reads current identity, membership, role assignments, direct ACL grants, delegation state, expiry, scope, and revocation within the command transaction. No local callback or caller-supplied role claim is an alternate authorization path.

| Operation | Required authority |
|---|---|
| Create/edit candidate profile draft | Owning ProjectParticipant or an explicitly authorized delegate |
| Publish CandidateProfileVersion | Owning ProjectParticipant or an explicitly authorized delegate |
| Create/edit RequirementVersion draft | Project Founder or an explicitly authorized project delegate |
| Publish RequirementVersion | Project Founder or an explicitly authorized project delegate |
| Prepare RoleTemplateVersion draft | Registered catalogue author |
| Publish RoleTemplateVersion | Global CLM Admin |
| Prepare global PropertyDefinitionVersion draft | Registered catalogue author |
| Publish global PropertyDefinitionVersion | Global CLM Admin |
| Prepare/publish project PropertyDefinitionVersion | Project Founder or explicitly authorized project delegate |
| Create/refresh/cancel MatchingSession | Authorized project selection operator under an explicit Matching command permission |
| Read candidate data | Project-scoped Matching permission plus the candidate's explicit profile/source visibility policy |

Every publication, session creation, refresh, cancellation, and supersession records actor, authority/delegation reference where applicable, timestamp, aggregate/version IDs, and reason/correlation ID. The exact permission codes must be mapped to the existing ACL vocabulary before command implementation; this document does not create new ACL codes. The current mismatch is documented in [PARTICIPANT_MATCHING_ACL_MAPPING_GAP.md](PARTICIPANT_MATCHING_ACL_MAPPING_GAP.md).

## 13. SQLite implementation prerequisites

A proposed table-level design is now recorded in [PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md](PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md). Before schema changes, review and verify that design against the actual canonical-schema keys, source mutation paths, transaction/locking conventions, and ACL mapping. The required design elements are:

1. global and project PropertyDefinition aggregates and immutable versions;
2. RoleTemplate and RoleTemplateVersion with publication metadata and sequential version numbers;
3. Project-owned RequirementSet and RequirementVersion with exact RoleTemplateVersion pin and typed requirement items;
4. ProjectParticipant-owned CandidateProfile and CandidateProfileVersion with typed values and explicit source bindings;
5. MatchingSession successor link, STALE status, immutable evaluation snapshots, and append-only audit events;
6. composite foreign keys that enforce Project and ProjectParticipant ownership;
7. triggers/indexes for immutable published versions, immutable snapshots, sequential numbering, and one-successor semantics.

Do not create any of these tables until the table-level design is reviewed against the existing SQLite schema and repository conventions. Do not alter existing economic, contribution, onboarding, or authorization behavior as a side effect. No MySQL DDL, migration, or test is in scope.

## 14. Known gaps requiring technical verification before DDL

- The existing MatchingSession schema does not yet include STALE or a superseding-session reference.
- The existing MatchingSession table stores lifecycle fields but no immutable evaluation snapshot.
- Existing Matching domain dataclasses do not yet express persisted PropertyDefinitionVersion aggregates or source bindings. The persistence-agnostic domain layer now models typed values, cardinality, comparison operators, EvidencePolicy, STALE transitions, and successor-session rules in `tools/command_layer/participant_matching.py`; it is not yet wired into published aggregate validation, source mutation transactions, or MatchingSession snapshots.
- MeasurementRecord is an immutable versioned measured fact at the command-contract level, but the current SQLite schema does not enforce one CURRENT MeasurementRecord per ContributionInput or its payload immutability.
- The legacy `PropertyRequirement.evidence_required` remains a boolean for compatibility; the new `TypedPropertyRequirement.evidence_policy` represents NONE / ATTACHED / VERIFIED_INPUT / ATTACHED_AND_VERIFIED.
- The legacy `PropertyRequirement.negotiable` remains permissive for compatibility; the new `TypedPropertyRequirement` rejects negotiable flags on every level except CONTRACTUAL.
- `refresh_session_evidence` still permits an explicit BLOCKED_EVIDENCE → ACTIVE refresh in place. STALE sessions are now rejected by that method; `mark_matching_session_stale` and `create_successor_matching_session` implement the pure-domain stale/successor rules. SQLite event/snapshot persistence and source-mutation atomicity remain unimplemented.
- The legacy untyped evaluator does not validate typed value/operator/cardinality compatibility and remains only for compatibility. The new typed evaluator performs these checks, but published aggregate validation and MatchingSession orchestration must call it before the typed contract is enforceable end to end.
- The current-verification read method is project-scoped and fails closed if more than one CURRENT record exists; it still does not establish file-specific verification. The schema has no partial unique index enforcing one CURRENT record per input.
- Existing ContributionInputValue supports unit/value-role-constrained numeric/time/quantity/currency facts, not arbitrary typed profile declarations.
- The global PropertyDefinition publication authority is a technical closure proposed here because PM-D11 did not separately enumerate the property catalogue; it follows the same catalogue-author/Admin-publisher split as RoleTemplate.
- The exact ACL permission codes and the identity of the global CLM Admin must be mapped to the existing platform authorization model before command integration.

## 15. Related implementation findings

- [PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md](PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md) — proposed relational table mapping; technical draft only.
- [PARTICIPANT_MATCHING_ACL_MAPPING_GAP.md](PARTICIPANT_MATCHING_ACL_MAPPING_GAP.md) — current ACL catalogue gap and proposed permission families; no codes approved.
- [PARTICIPANT_MATCHING_EVIDENCE_READ_BOUNDARY.md](PARTICIPANT_MATCHING_EVIDENCE_READ_BOUNDARY.md) — project-scoped verification read adapter and Evidence/VerificationRecord facts.
- [PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md](PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md) — verified key shapes, lifecycle enforcement gaps, and ACL blockers.

## 16. Non-goals

This contract does not authorize external candidates, cross-project profile reuse, fuzzy matching, weighted ranking, implicit property-to-input discovery, file-specific verification, currency conversion, schema changes, MySQL work, PR creation, or merge to main.
