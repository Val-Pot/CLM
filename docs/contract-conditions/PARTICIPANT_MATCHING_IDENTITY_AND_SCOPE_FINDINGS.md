# Participant Matching — identity and ownership findings

**Status:** design findings with two confirmed domain decisions; remaining recommendations and findings are NOT APPROVED  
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

### Recommendation for MVP — not approved

Use **ProjectParticipant as the ownership boundary** for the first CandidateProfileVersion implementation. The confirmed registration rule means a candidate must already be a CLM User and must have a ProjectParticipant record in the relevant Project.

The version should carry an immutable reference to the owning ProjectParticipant. The session's project and candidate ownership must be validated together. Do not use a bare User ID as the sole project-scoped candidate identity.

Pre-invitation or external candidates are outside the confirmed Matching model. Do not create a Project-owned external dossier or synthetic User as a workaround.

Defer cross-project profile reuse. It can be added later as an explicit opt-in sharing model rather than being an accidental consequence of global User ownership.

## 3. RequirementVersion ownership

The existing `project_process_profile_versions` pattern is project-owned and uses a monotonically increasing `version_no` unique within Project. It also records creator, timestamp, and reason.

This is useful precedent for version numbering and audit metadata, but not a substitute for RequirementVersion: process profiles govern ContributionInput assignment and have their own lifecycle.

### Recommendation — not approved

Make RequirementVersion Project-owned, with project-scoped monotonic version numbers, immutable published snapshots, creator, timestamp, and reason. This aligns the criteria with the Project selection context and prevents requirements from being silently reused across Projects.

## 4. RoleTemplate versus existing project_roles

The existing `project_roles` table is a global catalogue: `code` is globally unique, and the record contains only name and description. ProjectRoleAssignments attach those catalogue roles to ProjectParticipants. Project invitations also refer to role codes.

This is not a versioned role-template model. It does not define property semantics, units, cardinality, accepted values, evidence policy, or requirement defaults.

### Recommendation — not approved

Keep the concepts separate:

- `project_roles` remains the authorization/participation role catalogue.
- `RoleTemplateVersion` describes a matching context and its property vocabulary.
- A future explicit mapping may associate a RoleTemplate with a project role code, but do not assume that a role code itself is a complete matching template.
- Whether RoleTemplateVersion is global/reusable or Project-owned remains unresolved. A reusable global catalogue is plausible only if its definitions are immutable/versioned and project-specific requirements remain in RequirementVersion.

## 5. Confirmed decisions and remaining open questions

### Confirmed domain decisions

| Decision | Confirmed rule | Implementation consequence |
|---|---|---|
| Candidate registration | Candidate must be a registered CLM User before entering Matching. | Resolve candidate identity through User and project participation through ProjectParticipant; no anonymous/synthetic candidate identity. |
| Participant cardinality | At most one ProjectParticipant per (Project, User). | Enforce uniqueness for `(project_id, user_id)` after checking existing data and application assumptions. |
| Multiple roles | One ProjectParticipant may have multiple roles. | Keep role assignments separate; multiple roles do not create multiple participant or candidate-profile records. |

### Remaining design findings and open questions

| Decision | Finding | Recommended direction |
|---|---|---|
| PM-D01 Property catalogue scope | No canonical property catalogue found in the inspected schema; project roles and process profiles are different concepts. | Keep stable property definitions in a separately governed versioned catalogue; do not embed them in process profile JSON. |
| PM-D02 CandidateProfile owner | User and ProjectParticipant are distinct; participant is project-scoped. | ProjectParticipant for MVP, conditional on registered candidates. |
| PM-D03 RoleTemplate owner | Existing project_roles is a global role-code catalogue, not a matching template. | Separate RoleTemplateVersion; global immutable catalogue is a candidate, still unresolved. |
| PM-D09 Cross-project reuse | User identity is global, participation is project-scoped. | Defer reuse; no implicit sharing. |
| PM-D10 Role defaults | Existing role records contain no matching property or requirement defaults. | Do not infer defaults from project_roles; decide separately. |

Other decisions remain open: value types, cardinality, ContributionInput meaning, evidence predicates, active-session refresh, publishing authority, and completed-session snapshot/supersession.

## 6. Implementation guardrails

Before creating canonical version tables:

1. Inspect existing data and application/test assumptions before enforcing UNIQUE(project_id, user_id); resolve any existing duplicates without silently deleting or merging participant history.
2. Confirm ProjectParticipant ownership and visibility rules for candidate declarations and evidence.
3. Decide whether RoleTemplateVersion is global or Project-owned and whether it maps to project_roles.
4. Only then specify composite foreign keys, immutable version lifecycle, and ACL requirements.

Until these decisions are approved:
- do not add CandidateProfileVersion, RequirementVersion, or RoleTemplateVersion tables;
- do not apply the new unique index to an existing database until duplicate `(project_id, user_id)` pairs have been audited and a safe reconciliation path is specified;
- do not repurpose project_roles or project_process_profile_versions;
- do not infer property-to-ContributionInput bindings;
- do not add ACL permissions;
- do not change the economic or contribution lifecycle;
- do not create MySQL DDL or migrations.
