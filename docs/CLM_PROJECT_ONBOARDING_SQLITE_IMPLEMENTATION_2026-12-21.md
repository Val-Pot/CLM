# Project onboarding lifecycle — SQLite reference implementation

**Status:** implementation candidate in `sqlite/project-onboarding-lifecycle`.  
**Scope:** SQLite schema, application service, ACL approval register, and CI tests.  
**Not claimed:** production deployment, provider-specific OAuth/JWT verification, production MCP publication, or MySQL/InnoDB behavior.

## Approved authority

Decision `FOUNDER-ONBOARDING-ACL-APPROVAL-2026-12-21` approves six AUTO mappings:

- FOUNDER: `project.view`, `project.participant.manage`, `project.role.assign`.
- PROJECT_ADMIN: `project.view`, `project.participant.manage`, `project.role.assign`.

Founder may appoint and revoke Project Admin. Project Admin may manage invitations and participants and assign/revoke only roles in the Project Admin allowlist. Project Admin cannot appoint, revoke, or remove another Project Admin. Founder role changes remain outside ordinary role assignment and require the collective ProjectDecision boundary. Project Manager remains operational-only.

## Invitation issue and revocation

1. The actor is resolved from the authenticated request by the existing Bearer middleware and exact external identity mapping.
2. The application command runs through `CommandExecutionPipeline`; it locks the Project anchor before authorization.
3. Invitation creation requires both `project.participant.manage` and `project.role.assign`.
4. The server checks the actor's actual assigned role codes against `role_assignment_allowlists` and verifies the target role exists in the canonical Project role catalog.
5. A cryptographically random one-time token is returned once. Only SHA-256(token) is stored.
6. Revocation is allowed only while the invitation is PENDING. The invitation row is not deleted; lifecycle changes are audited.

## First claim

Ordinary authentication remains unchanged: an unknown external identity is rejected by `SQLiteCLMIdentityResolver` and cannot create a User.

The separate claim service requires:
- a `VerifiedPrincipal` produced by the trusted token verifier (never request-supplied claims);
- the dedicated `clm:onboarding` scope;
- the raw one-time invitation token;
- a PENDING, unexpired invitation for a Project accepting participants.

Inside one SQLite write transaction it either reuses an existing ACTIVE identity mapping/User or creates a new User and exact issuer/subject mapping, then creates ProjectParticipant and the invitation's initial role assignment, consumes the invitation, and writes the audit event. Any failure rolls back the complete operation. No email-based auto-linking or JIT login provisioning exists.

The claim method is exposed through a dedicated ASGI app at POST `/onboarding/claim`, separate from the ordinary MCP app and MCP catalog. It accepts only a verifier-produced principal with the dedicated onboarding scope and a body containing the one-time invitation token; callers cannot supply user IDs or role codes. The authenticated runtime factory mounts this route beside the MCP app when supplied `onboarding_service`; the exact claim path is routed before the ordinary mapped-identity middleware, while all other MCP paths retain the existing fail-closed identity resolver. CI tests cover the isolated HTTP boundary and SQLite transaction; they do not prove Clerk/Auth0 cryptographic validation or production deployment wiring.

## Participant and role lifecycle

- Assign/revoke role uses `project.role.assign` and the manifest allowlist.
- A Project Admin cannot assign or revoke Project Admin, Founder, or any role absent from its allowlist.
- Founder can assign/revoke Project Admin and permitted lower roles.
- Revoking the REVIEWER role or removing a participant also closes that participant's active WorkLogCorrection reviewer assignments in the same transaction, preserving the existing role-loss invariant.
- Ordinary participant removal uses `project.participant.manage`, closes active role assignments, marks membership LEFT, and appends audit.
- Founder membership cannot be removed through ordinary participant administration. Only Founder may remove a Project Admin.
- External identity mappings are not disabled or globally edited by Project Admin.

## SQLite evidence boundary

The SQLite adapter uses `BEGIN IMMEDIATE`, which serializes SQLite writers globally. This is not evidence of row-level Project locking, production concurrency, or MySQL compatibility. SQLite is the only test database for this implementation block. No MySQL DDL, migration, or test is introduced.

## MCP publication boundary

No tool is added to `OPERATION_DTO_CONTRACTS`, `OPERATION_SURFACES`, `OPERATION_ENDPOINTS`, the frozen command catalog, or production MCP allow-list. The application service is available for CI composition and future separately approved transport wiring only.
