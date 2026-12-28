# Participant Matching — identity and ownership findings

**Status:** identity and ownership findings plus PM-D01–PM-D15 domain decisions confirmed; detailed domain contract and SQLite table-level design drafted  
**Scope:** identity boundary, candidate-profile ownership, project scope, and role-template relationship  
**Branch:** `implementation/participant-matching-session`  
**Database target for later implementation:** SQLite only

This note records repository facts and the consequences for the Participant Matching model. PM-D01–PM-D15 are approved product decisions; the detailed executable contract is recorded in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). This note does not independently authorize schema changes, ACL changes, or implementation.

## 1. Existing identity layers

The SQLite reference schema currently distinguishes:

- `users`: global application identity.
- `project_participants`: project-scoped participation record, with its own ID and a reference to `users`.
- `project_roles`: role catalogue with a globally unique `code`, `name`, and `description`.
- `project_role_assignments`: time-bounded assignment of a catalogue role to a ProjectParticipant.
- `project_invitations`: project-scoped invitation, whose `target_role_code` references the global `project_roles.code`.

The ProjectParticipant is therefore not the same entity as the User. A User can participate in multiple Projects through distinct ProjectParticipant records.

**Confirmed domain decisions:**
- A candidate must be a registered CLM User before being included in Matching. Candidate discovery/matching must not create an anonymous or synthetic User.
- Within one Project, a User has at most one ProjectParticipant record, including after leaving and later rejoining. Rejoining reactivates the same ProjectParticipant. That ProjectParticipant may hold multiple roles through multiple role assignments; roles do not create separate participant identities or candidate profiles.
- CandidateProfile and CandidateProfileVersion are owned by the ProjectParticipant in the relevant Project. They are not global User-owned profiles and are not reused across Projects. The profile ownership boundary follows the ProjectParticipant identity.

The SQLite schema now enforces this rule with a unique index on `(project_id, user_id)`. The onboarding approval path reactivates a prior `LEFT` participant record instead of inserting a second record. Existing databases must be checked for duplicate pairs before applying the updated canonical schema/index; this source-schema change is not a data migration.

## 2. Consequences for CandidateProfile ownership

Three possible ownership boundaries exist:

### A. User-owned reusable profile

Advantages:
- one profile can be reused across Projects;
- candidate declarations can be maintained independently of project membership.

Risks:
- a project may see declarations that were intended for another context;
- changes to a global profile create privacy and disclosure questions;
- project-specific declarations, evidence, and provenance can leak across project boundaries unless visibility is carefully designed;
- a Matching Session must still pin an immutable profile version and prove that the candidate identity is the expected User.

### B. ProjectParticipant-owned profile

Advantages:
- profile visibility naturally follows the Project boundary;
- candidate declarations are tied to the participant's role in that Project;
- no cross-project disclosure is implied;
- a session can validate candidate ownership through the project-scoped participant record.

Risks:
- repeated participation in different Projects requires separate declarations;
- duplicate ProjectParticipant rows for one User in one Project are not permitted by the confirmed identity rule; the canonical schema has a unique `(project_id, user_id)` index. Existing deployed databases still require a duplicate audit before applying schema changes.

### C. Project-owned candidate dossier

Advantages:
- the Project controls the candidate record and its visibility;
- a candidate need not be a registered CLM User at initial intake.

Risks:
- external/unregistered candidate identity and later account claiming require a separate identity-linking lifecycle;
- duplicate detection and ownership transfer become explicit domain concerns;
- this is materially broader than the current User/ProjectParticipant model.

### Confirmed CandidateProfile ownership decision

**ProjectParticipant owns CandidateProfile and its CandidateProfileVersion history.** A candidate must already be a registered CLM User and have a ProjectParticipant record in the relevant Project.

Each profile version must carry an immutable reference to its owning ProjectParticipant. A Matching Session must validate the Project and candidate ownership together. A bare User ID is not sufficient as the project-scoped candidate identity.

Pre-invitation or external candidates are outside the confirmed Matching model. Do not create a Project-owned external dossier or synthetic User as a workaround. Cross-project profile reuse is not implicit and is outside the current MVP.

## 3. RequirementVersion ownership

The existing `project_process_profile_versions` pattern is project-owned and uses a monotonically increasing `version_no` unique within Project. It also records creator, timestamp, and reason.

This is useful precedent for version numbering and audit metadata, but not a substitute for RequirementVersion: process profiles govern ContributionInput assignment and have their own lifecycle.

### Confirmed ownership and lifecycle direction

RequirementVersion is Project-owned, with project-scoped monotonically increasing version numbers and immutable published snapshots. Creator, publisher, timestamps, and publication reason are audit facts. Detailed item semantics and publication rules are specified in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).

## 4. RoleTemplate versus existing project_roles

The existing `project_roles` table is a global catalogue: `code` is globally unique, and the record contains only name and description. ProjectRoleAssignments attach those catalogue roles to ProjectParticipants. Project invitations also refer to role codes.

This is not a versioned role-template model. It does not define property semantics, units, cardinality, accepted values, evidence policy, or requirement defaults.

### Confirmed RoleTemplateVersion ownership decision

**RoleTemplateVersion belongs to a global, reusable catalogue shared across Projects.** Published versions are immutable. A Matching Session pins the exact version selected for that session. Project-specific requirements and thresholds remain in the Project-owned RequirementVersion; reusing a role template does not share or merge project requirements.

Keep the concepts separate:

- `project_roles` remains the authorization/participation role catalogue.
- `RoleTemplateVersion` describes a matching context and its stable property vocabulary.
- No implicit mapping exists or is required between RoleTemplate and project_roles.
- RoleTemplateVersion numbering is sequential within each template; a catalogue author prepares drafts and the global CLM Admin publishes. Its property references and recommended requirement levels are specified in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).

## 5. Confirmed decisions and engineering work

### Confirmed domain decisions

| Decision | Confirmed rule | Implementation consequence |
|---|---|---|
| Candidate registration | Candidate must be a registered CLM User before entering Matching. | Resolve candidate identity through User and project participation through ProjectParticipant; no anonymous/synthetic candidate identity. |
| Participant cardinality | At most one ProjectParticipant per (Project, User). | Enforce uniqueness for `(project_id, user_id)` after checking existing data and application assumptions. |
| Multiple roles | One ProjectParticipant may have multiple roles. | Keep role assignments separate; multiple roles do not create multiple participant or candidate-profile records. |
| CandidateProfile ownership | ProjectParticipant owns CandidateProfile and CandidateProfileVersion. | Profile and versions are project-scoped through the owning ProjectParticipant; no implicit cross-project reuse. |
| RoleTemplateVersion ownership | Global reusable catalogue shared across Projects; published versions immutable. | Sessions pin an exact RoleTemplateVersion; project-specific requirements remain in RequirementVersion. |

### Approved decisions and detailed contract

PM-D01–PM-D15 are all approved. The concise decision register is in Section 7 below; the full implementation-level semantics are in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). No PM-D item remains an open product choice.

The table-level design is now drafted in [PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md](PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md). Remaining work is technical verification against actual repository keys/triggers, review of the snapshot model, and mapping approved authorities to the existing ACL resolver.

## 6. Implementation guardrails

Before creating canonical version tables:

1. Inspect existing data and application/test assumptions before enforcing UNIQUE(project_id, user_id); resolve any existing duplicates without silently deleting or merging participant history.
2. Use the detailed domain contract to design the global/project property catalogue, RoleTemplate, RequirementVersion, CandidateProfileVersion, explicit source bindings, and session snapshots.
3. Map the approved per-aggregate publishing authorities to the canonical authorization resolver.
4. Review composite foreign keys, immutable version lifecycle, stale-session handling, and supersession constraints before SQLite DDL.

Until the table-level design is reviewed against the detailed contract:
- do not add CandidateProfileVersion, RequirementVersion, or RoleTemplateVersion tables yet; the domain direction is approved, but the exact relational representation and lifecycle constraints still require review;
- do not apply the new unique index to an existing database until duplicate `(project_id, user_id)` pairs have been audited and a safe reconciliation path is specified;
- do not repurpose project_roles or project_process_profile_versions;
- do not infer property-to-ContributionInput bindings;
- do not add ACL permissions;
- do not change the economic or contribution lifecycle;
- do not create MySQL DDL or migrations.


## 7. Approved Participant Matching decisions (PM-D01–PM-D15)

The following decisions were approved by the product owner. They are domain-contract decisions for subsequent specification; they do not, by themselves, authorize schema changes or implementation before the detailed contracts are written.

| ID | Approved decision |
|---|---|
| PM-D01 | **Hybrid property catalogue.** Stable property definitions are maintained in a global catalogue, while Projects may add project-specific extensions. Definitions and their semantic versions must remain explicit; a project extension does not silently redefine a global property. |
| PM-D02 | **ProjectParticipant owns CandidateProfile and CandidateProfileVersion** in the relevant Project. |
| PM-D03 | **RoleTemplateVersion belongs to a global reusable catalogue.** Published versions are immutable and sessions pin the exact version. |
| PM-D04 | MVP supports simple typed values plus enumerations and sets of values. |
| PM-D05 | Property cardinality and collection comparison are explicit per property. The MVP comparison operators are ANY, ALL, EXACT, MIN, and MAX; arbitrary implicit aggregation is prohibited. |
| PM-D06 | ContributionInput may provide candidate declarations and supporting evidence/records. Declaration, supporting record, and measured fact remain distinct source roles. |
| PM-D07 | Evidence requirements are defined by the Project's RequirementVersion. A RoleTemplate may supply recommendations, but the Project's requirement policy is authoritative. |
| PM-D08 | If a bound input or its verification changes during an active session, the session is marked stale and must be refreshed or superseded/recreated under an explicit lifecycle command. No silent recalculation. |
| PM-D09 | Candidate properties are not implicitly reused across Projects. ProjectParticipant-scoped profiles remain isolated by Project. |
| PM-D10 | RoleTemplateVersion contains professional properties and recommended requirement levels. A Project may override those recommendations in its RequirementVersion; the Project's values are authoritative. |
| PM-D11 | Publishing authority is defined separately by version type: CandidateProfileVersion is published by the candidate participant or an explicitly authorized delegate; RequirementVersion by the Project Founder or an explicitly authorized project delegate; RoleTemplateVersion by a catalogue author, with publication/approval by the global CLM Admin. |
| PM-D12 | Completed Matching Sessions are immutable. A subsequent evaluation is a new session explicitly linked as superseding the prior session; the prior outcome and version pins remain intact. |
| PM-D13 | RoleTemplate is not implicitly linked to `project_roles`. The latter remains the CLM authorization/participation role catalogue; RoleTemplate describes professional matching context. |
| PM-D14 | RoleTemplate versions use monotonically increasing sequential numbers within each template (1, 2, 3, ...). |
| PM-D15 | A catalogue author may prepare a RoleTemplate version, but only the global CLM Admin may publish it. |

These decisions close the corresponding product questions. Detailed authorization checks, immutable snapshot contents, stale-session transition rules, and schema constraints must still be specified before persistence changes.


## 8. Detailed contract reference

The complete approved-decision implementation contract, including property types, operators, source binding, evidence predicates, publication authority, session lifecycle, snapshots, and SQLite prerequisites, is maintained in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md).


## 9. SQLite table-level design

The proposed relational mapping of the approved domain contract is recorded in [PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md](PARTICIPANT_MATCHING_SQLITE_TABLE_DESIGN.md). It is a technical draft only; it does not authorize DDL or migrations.
