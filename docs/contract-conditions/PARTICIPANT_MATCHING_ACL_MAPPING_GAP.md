# Participant Matching — ACL mapping gap

**Status:** candidate ACL extension implemented; no new permission codes or role grants are effective  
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


## 9. Candidate ACL package implemented

The separate package now exists:

- `config/acl/participant-matching-acl-extension.v1.json`
- `config/acl/participant-matching-acl-extension.schema.json`
- `docs/CLM_PARTICIPANT_MATCHING_ACL_COMMAND_MATRIX.md`
- `tools/acl/validate_participant_matching_acl.py`
- `tests/participant_matching_acl_extension_test.py`

It defines ten Matching permissions, separates ProjectParticipant owner access from role-based selection permissions, and introduces two distinct platform principals:
- `CLM_CATALOG_AUTHOR` — prepare global catalogue drafts;
- `CLM_ADMIN` — publish global catalogue versions.

The extension is explicitly `CANDIDATE_NOT_APPROVED`, has no approved grants, and sets `effective_authorization=false`. It does not modify the canonical base ACL manifest or seed. This preserves the existing ACL's candidate/approval boundary.

The extension also defines the exact six-command Project Manager allowlist addition and restricts CandidateProfile Delegation to one `PROJECT_PARTICIPANT` object. It does not claim that current runtime Delegation supports this new permission; the current runtime remains hard-coded to `contribution_input.create_for_other`.

### Remaining integration gates

1. Add a trusted platform identity provisioning/read adapter for time-bounded `CLM_ADMIN` and `CLM_CATALOG_AUTHOR` assignments. No platform assignment table is added as a SQLite-only substitute.
2. Extend canonical manifest/schema and permission resolver with `PLATFORM` scope, separate platform principals, and no inheritance from Workspace/Project roles or Platform Operator.
3. Add the exact Project Manager Matching commands to the resolver's operational precedence allowlist.
4. Generalize Delegation create/use authorization for `PROJECT_PARTICIPANT` object scope while preserving ContributionInput behavior and checking owner equality on every use.
5. Wire Matching commands through the shared CommandDispatcher and canonical authorization resolver.
6. Promote candidate mappings only after the integrated positive/negative authorization tests pass and the permission grants are approved.

Validate the inert package with:

```bash
python tools/acl/validate_participant_matching_acl.py
python -m unittest tests.participant_matching_acl_extension_test -v
```


## 10. Implemented platform identity boundary and PM precedence

The implementation branch now contains a persistence-neutral platform identity contract in
`tools/command_layer/platform_identity.py`. It is deliberately separate from the
Project/Workspace role resolver and does not introduce a local platform-assignment table.

The contract requires a trusted identity provider to return a registered User snapshot
from `TRUSTED_PLATFORM_IDENTITY_PROVISIONING`. It validates:
- active User state and exact User identity;
- only `CLM_ADMIN` and `CLM_CATALOG_AUTHOR` principals at `PLATFORM` scope;
- trusted source attribution on each assignment;
- issuer identity and rejection of self-assignment;
- assignment status, revocation, and UTC validity interval on every resolution;
- duplicate/conflicting principal assignments fail closed;
- author and publisher must be different registered Users for each version.

The resolver accepts only an explicitly approved platform permission catalog. The current
candidate extension still has zero approved grants, so passing its empty grant inventory
produces no authorization. The test suite uses an in-memory fake trusted provider solely
to exercise the contract; this is not a production identity adapter or persistent store.

The six Matching Project Manager commands from the candidate extension are now present in
the existing operational precedence allowlist. Tests verify all six and verify that
Project Manager precedence still blocks unlisted Matching commands even when another
Project role would otherwise grant them.

### Current boundary

This is contract-level groundwork, not activation:
- canonical ACL manifest/schema still does not accept `PLATFORM` scope;
- no production trusted platform identity provider is wired;
- no Matching permission is approved or effective;
- Matching commands are not yet composed into the shared dispatcher;
- candidate-profile Delegation remains unsupported by the current runtime path.

CI includes the platform identity contract tests. No SQLite schema, MySQL DDL, migration,
canonical approved grant, PR, or merge was introduced by this step.



## 11. CandidateProfile Delegation runtime gate — verified

A targeted inspection of the current SQLite schema and Delegation composition confirms that
CandidateProfile Delegation must remain non-executable for now. The missing pieces are
structural, not merely an allowlist omission:

1. The current schema contains `project_candidates`, which represents project onboarding
   candidates and may include unregistered people. It is not the approved
   `CandidateProfile` aggregate owned by a registered `ProjectParticipant`; there are no
   `candidate_profiles` or `candidate_profile_versions` tables.
2. `delegations.permission_code` has a foreign key to the canonical `permissions(code)`
   registry. The canonical `acl-manifest.v1.json` does not define
   `matching.candidate_profile.manage`; that permission exists only in the separate
   `CANDIDATE_NOT_APPROVED` extension with no approved grants. A CandidateProfile
   Delegation cannot be persisted by adding the candidate code to the runtime path.
3. `build_delegation_ci_application` composes Delegation from the canonical ACL manifest
   and economic application extension. It deliberately does not load the
   Participant Matching candidate extension.
4. `DelegationPolicy` currently accepts only the existing `WORK_ITEM` object-scoped map,
   while `authorize_delegated_use` explicitly permits only
   `contribution_input.create_for_other`. Both boundaries need a controlled extension,
   with regression coverage for the existing ContributionInput path.
5. The current direct-permission resolver call is keyed by User, Project, and permission.
   That alone cannot establish that the delegator owns the exact `ProjectParticipant`
   whose CandidateProfile is being managed. A trusted owner-specific fact must be checked
   at creation and on every delegated use.

### Required order

- Implement and persist the approved ProjectParticipant-owned CandidateProfile and immutable
  CandidateProfileVersion relationship first.
- Add an owner-aware authorization fact/port that proves the delegator is the exact
  ProjectParticipant owner; do not infer ownership from a Project-level role grant.
- Only after canonical approval and permission-registry integration, extend the Delegation
  policy and use reader to permit exactly
  `matching.candidate_profile.manage` on `PROJECT_PARTICIPANT`, with
  `object_id == delegator_participant_id` and requested subject equal to that same ID.
- Validate the target ProjectParticipant in the same Project when creating the Delegation,
  then reload ownership, active membership, direct owner authority, delegate activity,
  revocation, and expiry on every use.
- Keep the candidate extension inert until those integrations and deny/no-side-effect tests
  are complete.

No CandidateProfile Delegation runtime support, permission activation, or schema change is
introduced by this finding.

## 12. Trusted identity topology clarified

The architectural decision is recorded in [TRUSTED_PLATFORM_IDENTITY_ARCHITECTURE_DECISION.md](TRUSTED_PLATFORM_IDENTITY_ARCHITECTURE_DECISION.md). “Separate administrative control plane” means a separate authority and access boundary, not a mandatory separate database. A shared physical database is acceptable only when project credentials cannot mutate platform assignments and the trusted provider is the only application read path. The production adapter remains a gate; no local SQLite assignment table or effective Matching grant is introduced.
