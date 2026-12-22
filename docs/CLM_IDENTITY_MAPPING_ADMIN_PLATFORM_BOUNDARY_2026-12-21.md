# CLM Identity Onboarding — Project Administration and Global Identity Boundary

**Date:** 2026-12-21  
**Branch:** `sqlite/identity-mapping-admin-boundary`  
**Status:** revised architecture decision and implementation boundary  
**Depends on:** PR #49 SQLite-backed identity mapping resolver; merged PR #48 persistence contract  
**Scope:** SQLite only. No MySQL DDL, migrations, or engine tests.

## 1. Decision

Routine user onboarding and project access administration belong to the **Project Admin**, not the Platform Admin.

The platform has a Platform Admin role, but no Platform Founder. Founder is a Project role. A Project Admin is responsible for the people and access inside that Project and should not need Platform Admin intervention for ordinary onboarding.

There is, however, an important technical boundary: an external identity mapping is global to a CLM User, not local to one Project. The current resolver maps the exact pair `(issuer, subject)` to one global `user_id`. A Project Admin must therefore not be allowed to arbitrarily create, reassign, disable, or correct that global mapping. Doing so could change the identity used to enter every Project in which that User participates.

The target design separates two responsibilities:

1. **Project Admin manages Project access:** invites people, approves their entry, assigns Project roles, suspends or removes Project membership, and reviews onboarding status.
2. **The person claims and manages their own global login identity:** after proving control of the external identity and a one-time Project invitation/claim, the person links that identity to their existing CLM User. The system records the operation in the audit trail.

Platform Admin is reserved for platform-wide administration and exceptional account-recovery escalation. It is not part of routine Project onboarding.

## 2. Existing implementation and why the boundary matters

### 2.1 Existing identity resolver

PR #49 provides:

- exact unique `(issuer, subject)` identity keys;
- one global CLM User target per external identity;
- multiple external identities per CLM User through explicit linking;
- `ACTIVE` / `DISABLED` mapping status, with disabled keys permanently reserved;
- a read-only SQLite repository and resolver;
- fresh read-only lookup sessions, no cache, and no JIT User provisioning;
- fail-closed behavior for unknown, disabled, or inactive Users.

The resolver must remain read-only. Identity mapping writes must not be added directly to the resolver.

### 2.2 Global identity versus Project membership

These are different records with different authority boundaries:

| Object | Meaning | Authority |
|---|---|---|
| External identity mapping | Which global CLM User controls a verified `(issuer, subject)` | User-initiated verified claim/link; exceptional recovery under controlled platform procedure |
| Project membership | Whether a CLM User belongs to a Project | Project Admin, through Project authorization |
| Project role assignment | What the member may do in that Project | Project Admin, subject to the Project ACL and role-assignment rules |
| Project invitation | A time-limited request for a person to claim/join a Project | Project Admin creates; recipient claims |

A Project Admin may invite an existing CLM User or create an invitation for a person who must first prove control of an external identity. The Admin must not be able to bind an arbitrary provider subject to an arbitrary CLM User.

A successful invitation claim must establish the Project membership and the global identity mapping only through a verified claim flow. No email-based auto-linking is allowed.

### 2.3 Existing command and audit constraints

The shared Project command pipeline is Project-anchored and authorizes active Project participants. That is appropriate for Project Admin operations such as invitations, membership, and role assignments.

The existing `audit_events` table is append-only and can record Project-scoped events. Its envelope includes actor, action, object, result, and optional Project context. It has immutable update/delete triggers.

The global identity resolver is not a Project-owned object. A Project Admin operation must not bypass the normal Project command authorization or use a synthetic Project to authorize a platform-wide identity reassignment.

## 3. Target workflow

### 3.1 Routine onboarding by Project Admin

1. Project Admin creates an invitation for a specific existing CLM User or for a new participant claim.
2. The invitation is bound to the Project, the intended onboarding purpose, expiry, and permitted initial Project role.
3. The invitation is delivered through the configured invitation channel. The invitation secret is high entropy, single-use, time-limited, and stored only as a hash.
4. The recipient proves possession of the invitation and authenticates with an external identity provider.
5. If the recipient already has a global identity mapping, the authenticated CLM User accepts the invitation and joins the Project.
6. If the recipient has no mapping but already has a CLM User, the verified claim flow links the verified external identity to that existing User only after the invitation claim has established the required proof. The flow must not infer the User from email.
7. If this is a genuinely new participant with no CLM User, the invitation claim may create the User only as an explicit, one-time registration transaction after validating the invitation and external identity proof. This is not JIT provisioning: ordinary authentication/API requests never create Users, and the registration transaction must atomically create the User, identity mapping, Project membership, initial role assignment, and audit records.
8. The Project membership and role assignment are created through Project commands and audited.
9. The invitation is consumed atomically; replay, expiry, revocation, or cross-Project use is denied.

The Project Admin controls who may join and what Project role they receive. The recipient proves which external identity they control. Neither party can silently impersonate the other.

### 3.2 Existing User links another external identity

An already authenticated User may add another external identity through an explicit account-linking flow:

- require fresh authentication of the existing CLM account;
- require independent proof of control of the new external identity;
- require confirmation of the link;
- reject an identity already mapped to another User, including a disabled reservation;
- write the mapping and append-only audit evidence atomically;
- do not require Platform Admin involvement for ordinary self-service linking.

A Project Admin may direct a participant to the flow or revoke that participant's Project membership, but cannot reassign the global identity.

### 3.3 Disable, recovery, and correction

- A Project Admin can suspend or remove a User's membership in that Project. This does not disable the User's global login or affect other Projects.
- A User can remove an identity only through a safe account-management flow that preserves at least one valid recovery/sign-in method and respects disabled-key reservation rules.
- Suspected account compromise or a mapping that points to the wrong User is an exceptional global recovery case. It requires a controlled Platform Admin procedure with strong independent identity evidence, mandatory reason, before/after User targets, and append-only audit.
- A Project Admin cannot globally disable or reassign an identity mapping as a shortcut for removing someone from a Project.

## 4. Authorization contract

### Existing role gap — Project Admin is not yet a canonical role

The current ACL manifest does **not** define a `PROJECT_ADMIN` role. Its Project roles are `FOUNDER`, `PROJECT_MANAGER`, `CONTRIBUTOR`, `REVIEWER`, `OBSERVER`, and `CONSULTANT`.

Do not silently treat `PROJECT_MANAGER` as `PROJECT_ADMIN`. The current `ApprovedRolePermissionResolver` explicitly gives `PROJECT_MANAGER` operational-only precedence: its command allow-list is limited to Project view, Agreement create/edit draft, and WorkItem create/complete. When an actor has the Project Manager role, other permissions are denied by that resolver. Project Manager is therefore not the existing onboarding administrator.

The current role-assignment allowlist also has no `PROJECT_ADMIN`: Founder may assign Project Manager and contributor/reviewer/observer/consultant; Project Manager may assign only contributor/reviewer/observer/consultant.

**Approved model (owner decision, 2026-12-21):** introduce a distinct Project role named `PROJECT_ADMIN`, separate from both Founder and Project Manager.

- Founder appoints and revokes Project Admin through the existing governed Project role-assignment process.
- Project Admin manages invitations, Project participants, and permitted non-privileged Project role assignments inside that Project.
- Project Admin cannot appoint/revoke Founder, cannot appoint/revoke another Project Admin, and cannot grant permissions beyond the approved role-assignment allowlist.
- Project Manager remains an operational role and does not gain onboarding powers by implication.
- The Project Admin role receives only explicitly approved Project-scoped permissions needed for invitation, participant, and role administration.
- The role code, role-assignment allowlist, permission grants, ACL schema validator, SQLite seed validation, and acceptance tests must be updated together. No grant becomes effective until its explicit approval-register entry exists.

The owner approved this role boundary. PR #51 adds the role to the canonical ACL inventory and assignment allowlist. The role's permission mappings remain `candidate`; they are not effective until separate exact grant approvals are recorded. Do not implement Project Admin authorization by borrowing Founder or Project Manager permissions.

### Project Admin permissions

Use Project-scoped permissions for the Project onboarding lifecycle, for example:

- create/revoke Project invitations;
- inspect invitation status;
- approve/complete Project membership according to the invitation claim;
- assign only the Project roles permitted by the existing role hierarchy;
- suspend/remove Project membership.

The exact permission codes and role grants must follow the canonical ACL manifest and approval register. Do not invent a new role code or activate a candidate grant merely by documenting it.

Every Project Admin command must:
- use a trusted authenticated `ActorContext`;
- derive Project and actor authority server-side;
- verify the Admin's active membership and exact Project scope;
- reject caller-supplied actor, role, permission, or authorization scope;
- execute the membership/invitation transition and append its audit event in one Unit of Work;
- prevent cross-Project invitation use and role escalation.

### Global identity permissions

Do not add a Project Admin grant for unrestricted `identity.mapping.manage`.

The normal global identity link path is self-service and requires proof of both the existing CLM account and the new external identity. Exceptional recovery is a separate, platform-level operation reserved for Platform Admin under a stronger approval/evidence policy.

There is no Platform Founder role. No permission may assume one exists.

## 5. Audit requirements

Project onboarding events must be recorded as Project-scoped AuditEvents with:

- trusted actor User;
- Project identifier;
- action and object identifiers;
- timestamp and result;
- invitation/membership/role transition;
- reason where the operation is administrative or exceptional.

Global identity link/recovery events must be recorded separately from Project membership events. Their audit evidence must include:

- mapping identifier and action;
- previous and new User target as applicable;
- mandatory reason for exceptional recovery;
- proof/provenance reference without storing bearer tokens, raw JWTs, provider credentials, or invitation secrets;
- accountable actor and, for exceptional recovery, reviewer evidence where required.

Mapping mutation and its audit record must commit atomically. Audit records and their structured details must be append-only.

## 6. Required SQLite acceptance suite

### Project Admin and invitation security
- Project Admin can create and revoke invitations only in their own Project.
- A Project Admin cannot administer another Project's invitations, members, or roles.
- Non-Admin project members are denied.
- Invitation secrets are stored hashed, expire, are single-use, and cannot be replayed.
- Cross-Project invitation use is denied.
- A caller cannot select the actor, target role, Project scope, or permission through payload fields.
- Membership and role assignment are audited atomically with invitation consumption.

### Identity claim and account linking
- Unknown external identities cannot authenticate before a verified claim/link completes.
- The claim requires both a valid invitation/account proof and proof of control of the external identity.
- Email equality alone never links identities.
- An identity already mapped to another User, including a disabled key, cannot be claimed.
- A User can link another identity only after fresh proof of the existing account and the new identity.
- No JIT User creation occurs.
- The resolver remains read-only and fails closed.

### Global recovery
- Project Admin cannot disable or reassign a global identity mapping.
- Project membership removal does not disable global login or affect other Projects.
- Exceptional global recovery requires Platform Admin authority, independent evidence, reason, and append-only audit.
- Recovery cannot silently overwrite the previous User target.

### Atomicity and regression
- Identity mutation and audit evidence commit together or roll back together.
- Audit UPDATE/DELETE attempts fail.
- Duplicate and replayed commands are idempotent and do not duplicate successful audit events.
- Existing authenticated MCP identity tests, spoofing tests, SQLite schema validation, economic ACL tests, and Founder–Executor lifecycle tests remain green.
- No MySQL DDL, migration, or engine test is added.
- Provider validation remains pending until real Clerk/Auth0 test infrastructure and an HTTPS test MCP server exist.

## 7. Implementation sequence

Deliver one cohesive SQLite implementation block, not a chain of micro-PRs:

1. Inspect and reuse the canonical Project Admin role/ACL contract; identify any genuinely missing approved Project permissions without activating unapproved grants.
2. Implement Project invitation lifecycle, secure token storage, expiry, revocation, and single-use claim.
3. Implement Project Admin membership and role-management commands through the existing Project command pipeline.
4. Implement verified invitation claim and self-service external identity linking without email auto-link or JIT provisioning.
5. Add the narrow global recovery path for Platform Admin only; keep it separate from routine Project Admin commands.
6. Add append-only audit evidence and transaction atomicity for all transitions.
7. Add the full SQLite acceptance suite and CI coverage.
8. Keep the MCP publication allow-list unchanged unless a separate approval explicitly authorizes publication.

## 8. Fixed boundaries and non-goals

- Platform has a Platform Admin role; it has no Founder.
- Founder is a Project role.
- Project Admin owns routine onboarding and Project access administration.
- Project Admin cannot arbitrarily mutate a global identity mapping.
- Global identity linking is verified and user-initiated; exceptional recovery is platform-controlled.
- Multiple external identities per CLM User are allowed only through explicit proof and audited linking.
- Disabled identity keys remain reserved.
- No auto-link by email; no JIT provisioning; no identity cache.
- The resolver remains read-only.
- SQLite is the only test database for this work.
- No MySQL DDL, migrations, or engine tests.
- No change to `main`.
- No OAuth provider completion claims.
- No MCP publication allow-list expansion without separate approval.

## 9. Completion criterion

The identity onboarding block is complete when Project Admin can safely manage the complete Project invitation/membership lifecycle, participants can securely claim and link their own verified external identities, exceptional global recovery is separately controlled, the audit trail is atomic and append-only, and the complete SQLite acceptance suite passes in one reviewable PR.


## 10. Owner decision and ACL implementation status

The owner confirmed the separate `PROJECT_ADMIN` role on 2026-12-21 with the following boundary:

- Founder appoints and revokes Project Admin.
- Project Admin manages Project invitations, participants, and permitted lower Project roles.
- Project Admin cannot appoint Founder or another Project Admin.
- Project Manager remains operational-only.
- Project Admin cannot mutate global external identity mappings.

PR #51 records the role in the canonical Project role inventory and role-assignment allowlist. It adds only candidate mappings for `project.view`, `project.participant.manage`, and `project.role.assign`. The approval register is unchanged, so those mappings remain ineffective. This is an ACL model implementation, not completion of the invitation/claim lifecycle described in Section 3.
