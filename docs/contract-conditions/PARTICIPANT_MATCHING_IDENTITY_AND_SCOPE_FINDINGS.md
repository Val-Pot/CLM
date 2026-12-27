# Participant Matching — identity and ownership findings

**Status:** identity and ownership findings plus PM-D01–PM-D15 domain decisions confirmed; detailed implementation contracts remain to be specified  
**Scope:** identity boundary, candidate-profile ownership, project scope, and role-template relationship  
**Branch:** `implementation/participant-matching-session`  
**Database target for later implementation:** SQLite only

This note records repository facts and the consequences for the Participant Matching model. It does not approve domain semantics, schema changes, ACL changes, or implementation.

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
- if duplicate ProjectParticipant rows for one User in one Project are possible, the domain must decide whether each has a separate profile or whether a canonical participant identity exists.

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

### Recommendation — not approved

Make RequirementVersion Project-owned, with project-scoped monotonic version numbers, immutable published snapshots, creator, timestamp, and reason. This aligns the criteria with the Project selection context and prevents requirements from being silently reused across Projects.

## 4. RoleTemplate versus existing project_roles

The existing `project_roles` table is a global catalogue: `code` is globally unique, and the record contains only name and description. ProjectRoleAssignments attach those catalogue roles to ProjectParticipants. Project invitations also refer to role codes.

This is not a versioned role-template model. It does not define property semantics, units, cardinality, accepted values, evidence policy, or requirement defaults.

### Confirmed RoleTemplateVersion ownership decision

**RoleTemplateVersion belongs to a global, reusable catalogue shared across Projects.** Published versions are immutable. A Matching Session pins the exact version selected for that session. Project-specific requirements and thresholds remain in the Project-owned RequirementVersion; reusing a role template does not share or merge project requirements.

Keep the concepts separate:

- `project_roles` remains the authorization/participation role catalogue.
- `RoleTemplateVersion` describes a matching context and its stable property vocabulary.
- A future explicit mapping may associate a RoleTemplate with a project role code, but a role code is not itself a complete matching template.
- Version numbering, property-catalogue relationship, and publishing authority remain to be specified.

## 5. Confirmed decisions and remaining open questions

### Confirmed domain decisions

| Decision | Confirmed rule | Implementation consequence |
|---|---|---|
| Candidate registration | Candidate must be a registered CLM User before entering Matching. | Resolve candidate identity through User and project participation through ProjectParticipant; no anonymous/synthetic candidate identity. |
| Participant cardinality | At most one ProjectParticipant per (Project, User). | Enforce uniqueness for `(project_id, user_id)` after checking existing data and application assumptions. |
| Multiple roles | One ProjectParticipant may have multiple roles. | Keep role assignments separate; multiple roles do not create multiple participant or candidate-profile records. |
| CandidateProfile ownership | ProjectParticipant owns CandidateProfile and CandidateProfileVersion. | Profile and versions are project-scoped through the owning ProjectParticipant; no implicit cross-project reuse. |
| RoleTemplateVersion ownership | Global reusable catalogue shared across Projects; published versions immutable. | Sessions pin an exact RoleTemplateVersion; project-specific requirements remain in RequirementVersion. |

### Remaining design findings and open questions

| Decision | Finding | Recommended direction |
|---|---|---|
| PM-D01 Property catalogue scope | No canonical property catalogue found in the inspected schema; project roles and process profiles are different concepts. | Keep stable property definitions in a separately governed versioned catalogue; do not embed them in process profile JSON. |
| PM-D02 CandidateProfile owner | **Confirmed:** ProjectParticipant owns CandidateProfile and CandidateProfileVersion. | Enforce immutable ProjectParticipant ownership and same-project scope for every profile version and Matching Session. |
| PM-D03 RoleTemplate owner | **Confirmed:** RoleTemplateVersion belongs to a global reusable catalogue; published versions are immutable. | Keep separate from `project_roles`; sessions pin an exact version; define version numbering and publishing authority. |
| PM-D09 Cross-project reuse | User identity is global, participation is project-scoped. | Defer reuse; no implicit sharing. |
| PM-D10 Role defaults | Existing role records contain no matching property or requirement defaults. | Do not infer defaults from project_roles; decide separately. |

Other decisions remain open: value types, cardinality, ContributionInput meaning, evidence predicates, active-session refresh, publishing authority, and completed-session snapshot/supersession.

## 6. Implementation guardrails

Before creating canonical version tables:

1. Inspect existing data and application/test assumptions before enforcing UNIQUE(project_id, user_id); resolve any existing duplicates without silently deleting or merging participant history.
2. Implement the confirmed ProjectParticipant ownership boundary for candidate declarations and candidate profile versions, with project-scoped visibility.
3. Specify the global RoleTemplateVersion catalogue's property vocabulary, version numbering, publishing authority, and any explicit mapping to `project_roles`.
4. Only then specify composite foreign keys, immutable version lifecycle, and ACL requirements.

Until these decisions are approved:
- do not add CandidateProfileVersion, RequirementVersion, or RoleTemplateVersion tables until the remaining version lifecycle, typed property, and authorization contracts are specified; CandidateProfile ownership itself is now confirmed;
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
