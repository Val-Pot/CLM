# CandidateProfile ownership implementation — SQLite reference

**Status:** first ownership aggregate slice implemented.  
**Branch:** `implementation/participant-matching-session`.  
**Authorization:** Matching ACL grants and CandidateProfile Delegation remain inactive.

## Ownership

CandidateProfile is unique to one `(Project, ProjectParticipant)`. Its immutable owner is the User linked to that ProjectParticipant. It is not global, reusable across Projects, or created for an unregistered onboarding candidate.

Creation requires the trusted `ActorContext` to resolve to the active participant's User. The profile starts in `PENDING_CONFIRMATION` and has no usable Matching authority.

## Confirmation

The owner confirms in a separate operation. The operation re-reads current ProjectParticipant and User facts in the active transaction and requires exact Project, participant and owner identity, an ACTIVE participant with no `left_at`, and an ACTIVE User. The actor must equal the immutable owner User.

One immutable `AUTHENTICATED_ACCOUNT_MATCH` confirmation is stored. The profile moves one way from PENDING_CONFIRMATION to CONFIRMED. Owner IDs cannot be reassigned; profile and confirmation history cannot be deleted or rewritten.

This proves control of the authenticated CLM User account already bound to the ProjectParticipant. It does not independently validate an email, government identity, or external identity provider. The authentication adapter remains responsible for establishing the trusted actor.

## Security boundary

- A different participant or User cannot create or confirm the profile.
- Inactive users and participants cannot create or confirm it.
- An administrator cannot confirm on behalf of the owner.
- Confirmation is not a permission grant and does not activate Delegation.
- Matching cannot consume a CandidateProfileVersion until immutable version persistence and same-project/same-participant session checks are implemented.
- No MCP route, dispatcher command, ACL grant, or Delegation path is enabled by this slice.

SQLite triggers enforce immutable ownership anchors, one profile per participant, one-time confirmation, and append-only confirmation evidence. They are integrity defenses, not authentication.

## Next gate

The persistence-agnostic CandidateProfileVersion snapshot and typed value/source-binding domain slice is now implemented; see [CANDIDATE_PROFILE_VERSION_DOMAIN_IMPLEMENTATION.md](CANDIDATE_PROFILE_VERSION_DOMAIN_IMPLEMENTATION.md). Next, review the exact SQLite table design against the canonical schema and resolve the remaining technical gates before DDL: property-definition version authority/catalogue, source mutation invalidation, atomic version allocation, and the MatchingSession composite owner reference. CandidateProfile Delegation remains disabled until the aggregate is persisted and the shared authorization path is complete and tested.

SQLite only. No MySQL DDL or migrations. No main changes or merge.
