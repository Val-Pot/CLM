# Participant Matching — ACL mapping gap

**Status:** repository audit finding; no new permission codes or role grants approved here  
**Related contract:** [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md)  
**Branch:** `implementation/participant-matching-session`

## 1. Finding

PM-D11 and PM-D15 define the business authorities for publishing CandidateProfileVersion, RequirementVersion, RoleTemplateVersion, and property definitions. The current CLM ACL catalogue does not yet define Matching-specific commands or a global CLM Admin role/principal.

The inspected access model defines:
- Project roles: FOUNDER, PROJECT_MANAGER, CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT;
- Workspace role: WORKSPACE_ADMINISTRATOR;
- Platform Operator as a technical principal outside WorkspaceRole and ProjectRole, without automatic business grants.

The current permission/command matrix and role seed matrix contain no Matching-specific permission codes. Existing permissions such as `project.process_profile.manage`, `project.participant.manage`, `contribution_input.create_own`, and `contribution_input.create_for_other` have separate meanings. They must not be silently reused for Matching.

The access model also states that global catalogues such as ContributionType, MeasurementMethod, MethodVersion, and BalanceType are managed by a versioned deployment/seed principal, not business users. PM-D15, however, explicitly names a global CLM Admin as the RoleTemplateVersion publisher. The repository does not yet establish that the global CLM Admin is the same identity as the deployment/seed principal.

## 2. Approved authority versus current ACL representation

| Matching operation | Approved authority | Current ACL representation | Finding |
|---|---|---|---|
| Prepare/publish own CandidateProfileVersion | Owning ProjectParticipant | No Matching-specific own-profile permission | Do not substitute contribution_input.create_own; profile publication is a separate aggregate. |
| Publish CandidateProfileVersion by delegate | Explicitly authorized delegate | Delegation model exists, but Matching permission is not in the current transfer allowlist/command matrix | Requires explicit permission and delegation-scope mapping. |
| Prepare/publish RequirementVersion | Project Founder or explicitly authorized project delegate | project.process_profile.manage exists but controls a different aggregate | Do not reuse process-profile permission. |
| Prepare RoleTemplateVersion draft | Registered catalogue author | No Matching catalogue-author principal or permission identified | Catalogue-author identity and audit scope must be defined. |
| Publish RoleTemplateVersion | Global CLM Admin | No global CLM Admin role/principal identified in the current access model | Must not map this authority to Workspace Administrator, Project Founder, or Platform Operator by inference. |
| Publish global PropertyDefinitionVersion | Proposed global catalogue author / global CLM Admin | No corresponding principal/permission identified | The detailed domain contract proposes this split to close PM-D11's property-catalogue gap; platform authority mapping remains open. |
| Publish Project PropertyDefinitionVersion | Project Founder or explicitly authorized project delegate | No Matching-specific permission | Requires project-scoped permission mapping. |
| Create/refresh/cancel MatchingSession | Authorized project selection operator | No Matching-specific command permission | Requires command-by-command authority and state guards. |
| Read MatchingSession and candidate sources | Project-scoped Matching read permission plus candidate/source visibility policy | Existing generic project and input/evidence permissions do not define Matching visibility | Do not assume project.view grants access to candidate declarations or all source evidence. |

## 3. Proposed minimum permission families (not approved)

The following are candidates for an ACL change request, not runtime permission codes:

| Candidate code | Scope | Intended use |
|---|---|---|
| `matching.candidate_profile.manage_own` | PROJECT | Candidate participant creates, edits, and publishes their own profile versions; command enforces owner ProjectParticipant. |
| `matching.candidate_profile.manage_for_other` | PROJECT | Explicit delegated profile operation for another participant; usable only with a matching Delegation and object scope. |
| `matching.requirement.manage` | PROJECT | Create/edit/publish RequirementVersion; Founder baseline, Project Manager only by explicit grant. |
| `matching.session.manage` | PROJECT | Create, refresh/supersede, and cancel Matching Sessions; Founder baseline, Project Manager only by explicit grant or a separately assigned selection-operator grant. |
| `matching.session.view` | PROJECT | Read session result and permitted candidate/source facts; access remains candidate- and object-scoped. |
| `matching.catalog.author` | PLATFORM/CONFIG | Prepare global PropertyDefinition and RoleTemplate drafts. |
| `matching.catalog.publish` | PLATFORM/CONFIG | Publish global PropertyDefinitionVersion and RoleTemplateVersion as the global CLM Admin. |
| `matching.property_definition.manage_project` | PROJECT | Prepare and publish project-specific PropertyDefinitionVersions. |

Do not add these codes to `acl-manifest.v1.json`, role seed, or runtime ACL until the exact command matrix, scope rules, role mappings, and delegation transferability have been approved and synchronized with the canonical ACL documents.

## 4. Delegation constraints

The current Delegation contract requires a concrete permission, Project/object scope, finite expiry, and denies self-delegation, self-escalation, and subdelegation. The current access model does not grant general permission transferability.

Therefore:
- `matching.candidate_profile.manage_for_other` must not be assumed transferable merely because PM-D11 permits an authorized delegate.
- The delegation allowlist must explicitly include the new permission if the user-facing business rule is to be implemented through Delegation.
- A delegate cannot publish a profile version beyond the candidate's own authority or read unrelated candidate/source data.
- Revocation or expiry must immediately invalidate delegated Matching actions.
- The audit event must preserve the actual actor and delegation ID.

## 5. Global CLM Admin identity gap

The current role inventory does not define CLM_ADMIN. Platform Operator is expressly a technical operations principal and has no automatic business grants. Workspace Administrator is limited to Workspace scope. Project Founder is Project-scoped.

The RoleTemplate publisher required by PM-D15 must therefore be represented as a separate platform-scoped principal or mapped to an existing trusted catalogue administration identity through an explicit, documented decision. It must not be inferred from any of the three roles above.

The same authority boundary applies to publishing global PropertyDefinitionVersions under the proposed domain contract.

## 6. Required next ACL work

1. Identify the authoritative global CLM Admin principal and determine whether it is distinct from the deployment/seed principal.
2. Decide whether global catalogue authors are human users, trusted deployment principals, or both, and define their audit identity.
3. Add a Matching-specific command matrix covering draft creation/edit, publish, read, session create, refresh/supersede, completion, and cancellation.
4. Map each command to a permission and scope; define Founder baseline versus explicit Project Manager/selection-operator grants.
5. Decide whether candidate-profile delegation is allowed through the existing Delegation model; if yes, add the exact Matching permission to the explicit transferable allowlist.
6. Define candidate/source visibility separately from generic project.view and contribution_input.view_project.
7. Synchronize `CLM_ACCESS_MODEL.md`, `CLM_ACL_COMMAND_MATRIX_MVP.md`, `CLM_ROLE_PERMISSION_SEED_MATRIX.md`, `acl-manifest.v1.json`, and ACL tests as one reviewed ACL change.
8. Only then integrate Matching commands through the canonical authorization resolver.

## 7. Guardrails

- No new permission codes are created by this finding.
- No existing permission is repurposed.
- No ACL seed or role grant is changed.
- No Workspace Administrator, Project Founder, or Platform Operator receives global catalogue authority by inference.
- SQLite remains the only database target; no MySQL DDL or tests.
- No PR or merge is authorized.


## 8. Verified ACL schema boundary

The current `config/acl/acl-manifest.schema.json` defines only three permission scopes: `WORKSPACE`, `PROJECT`, and `BOTH`. Its role inventory separates `workspace_roles`, `project_roles`, and `technical_principals`; the only technical principal currently declared is `PLATFORM_OPERATOR`.

There is no `PLATFORM`/catalogue scope and no `CLM_ADMIN` or catalogue-author principal. The manifest constraint `platform_operator_business_grants_allowed=false` also prevents treating Platform Operator as a substitute.

Therefore PM-D15 cannot be implemented by merely adding a permission row. The ACL change must explicitly decide whether to:
- extend the manifest and resolver with a distinct platform/catalogue scope and a CLM Admin principal; or
- represent global catalogue publication as a trusted versioned deployment principal while preserving the product-facing CLM Admin approval boundary through a separately authenticated approval record.

The second option must not silently equate a deployment credential with a human CLM Admin. The chosen identity must be attributable in the audit record and must not inherit Platform Operator business access.

The complete key-shape, source-lifecycle, and ACL implementation findings are consolidated in [PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md](PARTICIPANT_MATCHING_IMPLEMENTATION_READINESS_AUDIT.md).
