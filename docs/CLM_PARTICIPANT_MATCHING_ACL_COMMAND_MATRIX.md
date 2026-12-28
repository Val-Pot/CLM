# Participant Matching — ACL command and authority matrix

**Status:** candidate ACL extension; not approved for runtime authorization or seed generation  
**Extension:** `config/acl/participant-matching-acl-extension.v1.json`  
**Parent manifest:** `config/acl/acl-manifest.v1.json` version 1.0.0  
**Validator:** `tools/acl/validate_participant_matching_acl.py`

This document defines the separate Matching ACL package. It does not modify the existing base permission catalogue or activate grants. Every mapping remains candidate until the complete ACL change is separately approved and the canonical resolver, platform identity provisioning, Delegation runtime, and command layer are integrated.

## 1. Principal separation

### Project principals

Matching uses the existing Project roles only where an operation is a project selection/administration operation:

- `FOUNDER` — baseline authority for Project-owned requirements, project property definitions, and Matching Session management.
- `PROJECT_MANAGER` — only explicit grants for operational Matching commands. The existing Project Manager precedence rule must be extended only by the five-command allowlist declared in the extension. Project property catalogue management is excluded from that allowlist.
- `REVIEWER` — only explicit read grants for candidate selection and session/source review. It does not gain requirement editing or session management.
- Other Project roles receive no Matching selection or source-read grants by default.

CandidateProfile ownership is not role-based. It is determined by the owning ProjectParticipant.

### Platform principals

Two distinct platform principals are introduced as candidate identity roles:

- `CLM_CATALOG_AUTHOR` — registered User provisioned by the trusted platform identity process; may prepare global PropertyDefinitionVersion and RoleTemplateVersion drafts.
- `CLM_ADMIN` — registered User provisioned by the trusted platform identity process; may publish those global versions.

They are not ProjectRole or WorkspaceRole values. They do not inherit permissions from Project membership, Workspace membership, or `PLATFORM_OPERATOR`. The Platform Operator remains a technical principal and receives no Matching business permission.

Platform principal assignment must be attributable, time-bounded, revocable, and rechecked on every use. Self-assignment is prohibited. A version must record separate `prepared_by_user_id` and `published_by_user_id`; they must differ. A user holding both platform principal assignments still cannot publish a version they prepared.

The current repository has no platform-principal assignment table or identity-provider adapter. The extension therefore defines the authority contract but does not invent a SQLite-only identity store or claim that platform roles are already assignable.

## 2. Permission families

| Permission | Scope | Candidate authority | Object/data boundary |
|---|---|---|---|
| `matching.candidate_profile.manage` | PROJECT | Owning ProjectParticipant; active object-scoped delegate | Own CandidateProfile only; delegate bound to the same ProjectParticipant |
| `matching.candidate_profile.view_own` | PROJECT | Owning ProjectParticipant | Own profile and versions only |
| `matching.candidate_profile.view_selection` | PROJECT | Founder AUTO; Project Manager and Reviewer EXPLICIT | Only profiles included in a session the actor may access |
| `matching.candidate_source.view` | PROJECT | Founder, Project Manager, Reviewer — EXPLICIT | Exact bound input/value, Evidence attachment metadata, current VerificationRecord and MeasurementRecord required by the session |
| `matching.requirement.manage` | PROJECT | Founder AUTO; Project Manager EXPLICIT | Project-owned RequirementSet/RequirementVersion |
| `matching.session.manage` | PROJECT | Founder AUTO; Project Manager EXPLICIT | Create, cancel, supersede; refresh only BLOCKED_EVIDENCE; no silent recalculation |
| `matching.session.view` | PROJECT | Founder AUTO; Project Manager and Reviewer EXPLICIT | Session pins, snapshot, status and outcome |
| `matching.property_definition.manage_project` | PROJECT | Founder AUTO; explicit project-scoped Delegate | Project-specific extensions; cannot redefine a global property |
| `matching.catalog.author` | PLATFORM | CLM_CATALOG_AUTHOR EXPLICIT | Prepare global catalogue drafts only |
| `matching.catalog.publish` | PLATFORM | CLM_ADMIN EXPLICIT | Publish global catalogue versions only |

All role mappings in the machine-readable extension are marked `candidate`. The extension has an empty approved-grant register and `effective_authorization=false`.

## 3. Command boundary

| Command family | Required permission | Additional mandatory checks |
|---|---|---|
| Create/edit/publish own CandidateProfileVersion | `matching.candidate_profile.manage` | Active User and ProjectParticipant; profile owner must equal actor's ProjectParticipant; version immutable after publish |
| Delegated CandidateProfileVersion operation | `matching.candidate_profile.manage` + current Delegation | Direct owner authority; exact ProjectParticipant object scope; same Project; active delegate; expiry/revocation checked on every use; actor and delegation ID audited |
| Read own CandidateProfile | `matching.candidate_profile.view_own` | Exact owner ProjectParticipant |
| Read candidate in a Matching Session | `matching.candidate_profile.view_selection` | Session membership/selection scope; no general candidate directory |
| Read bound source data | `matching.candidate_source.view` | Exact versioned binding; source Project and ProjectParticipant match profile owner; Evidence and VerificationRecord remain separate facts |
| Prepare/publish RequirementVersion | `matching.requirement.manage` | Founder baseline or explicit PM grant; RequirementVersion remains Project-owned; project policy is authoritative |
| Prepare/publish project PropertyDefinitionVersion | `matching.property_definition.manage_project` | Founder baseline or current exact project-scoped Delegation; Project Manager role alone is insufficient; a direct Founder grant remains valid even if the same participant also has a PM assignment; global definitions cannot be silently overridden |
| Create Matching Session | `matching.session.manage` | Exact version pins; candidate ProjectParticipant/profile ownership; source bindings validated |
| Refresh blocked session | `matching.session.manage` | Only BLOCKED_EVIDENCE; explicit command; pins unchanged; no refresh of STALE or terminal sessions |
| Supersede stale/completed session | `matching.session.manage` | New session row; same project and candidate participant; explicit predecessor; one successor maximum; predecessor snapshot immutable |
| Cancel Matching Session | `matching.session.manage` | Explicit reason and audit; terminal state immutable |
| Read Matching Session | `matching.session.view` | Project scope and permitted candidate/source visibility |
| Prepare global RoleTemplateVersion / PropertyDefinitionVersion | `matching.catalog.author` | CLM_CATALOG_AUTHOR platform assignment; draft only; immutable published versions |
| Publish global RoleTemplateVersion / PropertyDefinitionVersion | `matching.catalog.publish` | CLM_ADMIN platform assignment; author and publisher differ; sequential version number; immutable published version |

## 4. Delegation rules

Two separate permission scopes may be delegated in this candidate package:

- `matching.candidate_profile.manage` is object-scoped to exactly one ProjectParticipant. The delegator must own that participant's CandidateProfile and hold the permission directly. The delegate may act only for that participant in the same Project.
- `matching.property_definition.manage_project` is project-scoped to the whole Project. The delegator must be the Project Founder (or another principal holding this exact permission directly); the delegate may prepare/edit/publish project PropertyDefinition drafts and versions within that Project only.

For both permissions:
- No self-delegation, subdelegation, or delegated re-delegation.
- The delegator must hold the source permission directly; delegated rights cannot be re-delegated.
- Expiry, revocation, active membership, and source permission are rechecked on every use.
- Audit preserves the actual delegate actor, delegator, delegation ID, target object/project, and result.
- CandidateProfile object scope does not widen to Project scope; project catalogue scope does not grant access to CandidateProfiles.

The extension describes candidate policy only. Neither permission is activated by this change. Runtime authorization requires canonical permission approval, permission-catalog registration, and shared delegation resolver integration. No local SQLite platform-principal assignment substitute is introduced.

## 5. Project Manager precedence

The current role resolver intentionally restricts Project Manager to a small operational allowlist. The extension lists the exact five additional Matching commands that may be granted explicitly to Project Manager:

- `matching.candidate_profile.view_selection`
- `matching.candidate_source.view`
- `matching.requirement.manage`
- `matching.session.manage`
- `matching.session.view`

No CandidateProfile owner permission is added to the Project Manager role allowlist: owner access is resolved from ProjectParticipant ownership, not role inheritance.

## 6. Integration requirements before activation

1. Extend the canonical ACL manifest/schema with a `PLATFORM` permission scope and a separate platform-principal inventory. Do not put CLM_ADMIN or CLM_CATALOG_AUTHOR into ProjectRole, WorkspaceRole, or technical-principal lists.
2. Add trusted platform identity provisioning/read adapter for time-bounded platform role assignments. Do not use `PLATFORM_OPERATOR` as the assignment mechanism.
3. Extend the permission catalog and resolver with a platform-principal resolution path that is independent of Project/Workspace role resolution.
4. Extend Project Manager precedence by the exact five-command allowlist above. Project property catalogue authority is Founder-only by baseline or granted through a separate project-scoped Delegation; it is not a Project Manager role grant.
5. Integrate both the existing `PROJECT_PARTICIPANT` object scope for CandidateProfile and whole-Project scope for project PropertyDefinition management; retain all current ContributionInput constraints.
6. Add command handlers through the shared CommandDispatcher and canonical authorization resolver.
7. Add tests for platform identity inactivity/revocation/expiry, role separation, no self-publish, cross-project denial, owner/delegate scope, Delegation revocation, PM precedence, and no side effects on deny.
8. Only after those tests pass should the ACL extension be reviewed for promotion into the canonical manifest and any effective seed generation.

## 7. Explicitly out of scope

- No global permission for Platform Operator.
- No automatic access for Workspace Administrator.
- No automatic access for Project Admin.
- No Project Manager implicit grant; all six PM permissions are EXPLICIT.
- No general candidate directory or blanket Evidence access.
- No broad Delegation transferability.
- No MySQL DDL or migrations.
- No change to the existing base ACL manifest or approved grant register in this candidate package.
- No PR, merge, or main-branch change.
