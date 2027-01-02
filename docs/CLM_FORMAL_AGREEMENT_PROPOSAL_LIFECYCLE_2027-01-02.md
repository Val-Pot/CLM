# CLM — Formal Agreement Proposal and Activation Lifecycle

**Date:** 2027-01-02  
**Status:** implementation block — SQLite CI/reference  
**Scope:** formal proposal, immutable version, bilateral acceptance, activation and exact-version execution handoff.

## Boundary

PPAM's `AgreementDraft` remains a non-binding negotiation output. Its own content hash, property-level acceptances, inclusion decisions and `bindingNotice` describe the PPAM snapshot; they do not activate a CLM Agreement and are not CLM contractual consent.

CLM owns the formal contractual record. An AgreementVersion is proposed and accepted inside CLM, against CLM AgreementParty identities and the complete CLM economic/accounting snapshot. A PPAM draft must not be treated as a signed, accepted or active Agreement merely because PPAM reports `COMPLETE`.

## Initial agreement lifecycle

1. The Project onboarding flow creates an OnboardingCase, Candidate, Agreement and AgreementParty records.
2. The Founder prepares a CLM AgreementVersion in `DRAFT`, including its full text, validity period, repayment policy and contribution rules.
3. `onboarding.case.submit_version` validates the complete snapshot and requires the authenticated Founder AgreementParty.
4. In the same Command Layer Unit of Work, CLM changes the version from `DRAFT` to `PROPOSED` and the OnboardingCase to `AWAITING_ACCEPTANCE`.
5. Each AgreementParty separately invokes `agreement.version.confirm`. The command resolves the actor to exactly one active AgreementParty and verifies the exact current snapshot hash.
6. The case becomes `ACTIVATION_READY` only when every required party has confirmed the same immutable version.
7. `onboarding.case.activate` rechecks the Candidate link, the exact Founder/Executor party set and bilateral confirmation evidence. It then publishes the version, activates the Agreement, creates the exact-version ExecutionHandoff, updates the case and appends the case/audit events in one Unit of Work.

The first party's confirmation does not activate the Agreement. The PPAM negotiation acceptance is not substituted for either CLM party confirmation.

## Amendment lifecycle

For an already active Agreement, a Founder may create a successor draft, configure its economic/accounting snapshot, and invoke `agreement.version.propose`. That command requires the latest draft, a complete repayment policy and contribution rules, and changes its status to `PROPOSED`.

Both parties must then confirm the proposed version. Publication supersedes the prior `PUBLISHED` version and activates the successor in the same transaction. Until publication succeeds, the previous published version remains authoritative.

## Immutability and transitions

- `DRAFT → PROPOSED → PUBLISHED → SUPERSEDED` is the successful initial/amendment path.
- `DRAFT → WITHDRAWN` or `PROPOSED → WITHDRAWN` preserves the rejected/withdrawn version as history.
- A proposed version's text, hashes, dates, identity and version number cannot be updated or deleted.
- Only the lifecycle status may advance along an allowed transition. A proposal cannot be reverted to `DRAFT`.
- Economic policy and contribution rules are closed to command-layer edits after proposal because their handlers require a `DRAFT` version.
- A terminal onboarding case withdraws its proposed version without deleting the version or acceptance evidence.
- Version acceptance binds to the exact text hashes plus repayment policy and contribution-rule snapshot. A stale hash fails closed.

## Authorization

- Only the authenticated Founder AgreementParty may submit the initial onboarding version or propose an amendment.
- Each party accepts only as its own authenticated AgreementParty.
- Project Manager may administer draft/onboarding records under existing permissions but cannot impersonate the Founder or counterparty.
- Activation is a guarded system transition; the caller cannot supply an accepted flag, party role or bypass.
- Existing permission codes are reused; no platform-wide Founder role or external Core Auth integration is introduced.

## Atomicity and verification

The formal activation command shares one Unit of Work across Agreement publication, Agreement status, ExecutionHandoff, OnboardingCase transition, case event and audit write. A forced ExecutionHandoff insert failure is covered by the MCP E2E scenario; after rollback the Agreement remains `DRAFT`, the version remains `PROPOSED`, and no handoff exists. Retrying after removal of the injected failure succeeds.

The MCP E2E also checks that direct SQL mutation of a proposed version is rejected and that the repayment policy cannot be changed after proposal. Active amendment tests cover proposal, bilateral confirmation, withdrawal and successor publication.

## Scope limits

- SQLite remains the current logic/CI reference. No MySQL DDL, MySQL migration, concurrency claim or production deployment is included.
- This block does not claim jurisdiction-specific electronic-signature compliance.
- PPAM's non-binding draft remains separate from CLM's legal/contractual acceptance. Any future automated PPAM-to-CLM transfer must preserve source draft ID/version/content hash and must never import PPAM acceptance as CLM party consent.
