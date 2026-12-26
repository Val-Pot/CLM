# Project invitations and Founder approval

**Status:** SQLite implementation contract  
**Scope:** public and personal invitations, verified claim, Founder decision, Project membership activation.

## 1. Authority

- Founder is a Project-scoped role. There is no Platform Founder.
- Only the Project Founder may issue or revoke invitations and approve or reject join requests.
- Project Admin cannot approve or reject access requests. Project Manager remains operational-only.
- The requested initial Project role is selected by the Founder and is rechecked against the canonical role-assignment allowlist at approval time.
- Identity-provider authentication does not itself grant Project access.

## 2. Invitation types

### Public

- Founder creates a shareable link with an expiry and initial Project role.
- The invitation token is high entropy; only its SHA-256 digest is stored.
- A public invitation remains available until revoked or expired and may receive multiple distinct claims.
- Each authenticated claimant creates an independent pending join request.
- The Founder can revoke the public invitation to stop further claims. Existing requests remain visible for an explicit decision.

### Personal

- Founder supplies one exact email address.
- The normalized email is derived with PBKDF2-HMAC-SHA256 and a random per-invitation salt before storage; neither the plaintext address nor bearer token is stored in the invitation row.
- Claim succeeds only when the trusted provider verifier supplies the same email and explicitly marks email_verified=true.
- Email equality without provider-verified status is insufficient.
- A successful claim consumes the personal invitation, even though the resulting Project access request remains pending.

Email normalization is trim plus Unicode case-folding. The same normalization is applied at invitation creation and claim. The provider verifier is responsible for establishing that the email claim is authoritative and verified for the authenticated issuer/subject.

## 3. Lifecycle

1. Founder creates a public or personal invitation.
2. Recipient opens the link and authenticates through the configured identity provider.
3. The dedicated /onboarding/claim route validates the invitation, expiry, verified identity, and (for personal invitations) provider-verified email.
4. If necessary, the explicit claim transaction creates the global CLM User and external identity mapping. This does not create Project membership.
5. The system creates a project_join_requests row in PENDING and appends PROJECT_JOIN_REQUEST_SUBMITTED.
6. The request is visible in the Founder-only pending request query.
7. Founder approves or rejects with a mandatory reason:
   - APPROVED: one transaction creates an active ProjectParticipant, assigns the invitation's initial Project role, and records the audit event.
   - REJECTED: no ProjectParticipant or role assignment is created; the decision and reason are retained.
8. Replayed claims, duplicate pending requests, expired/revoked invitations, cross-Project IDs, and repeat decisions are rejected.

A rejected or pending claimant may still have a global CLM User account and verified external identity. That global account does not imply access to the Project or any other Project.

## 4. API boundary

When the authenticated runtime is composed with an onboarding service, it can expose:

- POST /projects/{project_id}/invitations — Founder creates an invitation. JSON fields: target_role_code, expires_at, invitation_type; target_email is required only for PERSONAL.
- DELETE /projects/{project_id}/invitations/{invitation_id} — Founder revokes a pending invitation.
- GET /projects/{project_id}/join-requests?status=PENDING — Founder reads the pending queue. The query never returns invitation tokens or email hashes.
- POST /projects/{project_id}/join-requests/{join_request_id}/decision — Founder sends decision (APPROVE or REJECT) and mandatory reason.
- POST /onboarding/claim — recipient submits the invitation token with a provider-verified Bearer token carrying clm:onboarding.

The administration routes require the normal verified MCP scope and resolve the actor from the verified provider identity. Request JSON cannot supply the actor, User ID, role, or Project authorization scope. The invitation and decision service calls run through the existing Project command pipeline and ACL.

The optional Founder request queue query is registered in SQLiteProjectOnboardingQueries and is Founder-only. Project Admin and other Project roles are denied.

## 5. Persistence and audit

- project_invitations stores invitation type, token hash, optional salted email verifier, expiry, creator, and one-time personal claim/revocation state.
- project_join_requests stores the claimant, requested role, status, request time, decision actor/time, and mandatory decision reason.
- Pending request uniqueness is enforced per (project_id, user_id).
- Invitation and join-request identity fields are immutable; join-request history cannot be deleted; terminal decisions are one-way.
- User creation, external identity mapping, pending request creation, invitation consumption, and submission audit are atomic.
- Approval/rejection, membership activation, initial role assignment, and decision audit are atomic.
- Raw bearer tokens and invitation secrets are never written to the database or audit.

## 6. Fixed implementation boundaries

- SQLite only; no MySQL DDL, migrations, or engine tests.
- No production identity provider or credentials are selected by this change.
- The provider adapter must explicitly populate VerifiedPrincipal.email and VerifiedPrincipal.email_verified from verified provider claims; unverified email claims must remain false.
- No automatic identity linking by email. Personal invitation email matching is only an additional invitation check; identity mapping remains keyed by verified (issuer, subject).
- No platform Founder role and no change to global identity resolver semantics.
- No public registration UI is included; these are opt-in authenticated backend routes and read models.
