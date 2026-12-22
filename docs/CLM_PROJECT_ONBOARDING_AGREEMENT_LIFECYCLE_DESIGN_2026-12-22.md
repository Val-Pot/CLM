# CLM — Project Onboarding and Agreement Lifecycle Design

**Status:** DESIGN_APPROVED — decisions D1–D12 approved by project owner  
**Date:** 2026-12-22  
**Target baseline:** `main` after PR #57 at `eb7d2e52149fbccf3a5e5df0c978ce92785fbaa9`  
**Database scope:** SQLite only  
**Purpose:** Define the complete business lifecycle from candidate intake through agreement activation, amendment and termination before implementation.

## 1. Scope and architectural boundary

Onboarding forms, changes and ends contractual relations with a Project participant. It is not the workflow for assigning daily work, recording contributions, accepting deliverables or operating the Contribution Ledger.

The onboarding process and the execution process are separate processes connected by a stable Agreement identity. Contractual changes may occur while execution is in progress. Legal/contractual termination must not automatically imply that WorkItems are complete, deliverables accepted, or outstanding obligations settled.

This design covers:
- candidate intake and identification of the intended Project relationship;
- negotiation and recording of proposed terms;
- preparation and immutable versioning of Agreement terms;
- explicit bilateral approval/acceptance evidence;
- activation of the contractual relationship;
- amendments, renewal and supersession;
- termination, withdrawal and expiry;
- audit, authorization, query visibility and handoff to execution.

Out of scope:
- provider-specific OAuth/Clerk/Auth0 implementation;
- legal electronic-signature compliance for any particular jurisdiction;
- execution task management and contribution acceptance;
- automatic economic allocation or payment decisions;
- production identity-provider provisioning;
- MySQL DDL, migrations or engine tests.

## 2. Existing baseline and integration status

The approved implementation baseline is current `main` after PR #57:
`eb7d2e52149fbccf3a5e5df0c978ce92785fbaa9`.

PRs #52–#55 were developed as a stacked feature lineage and their final SQLite onboarding functionality was selectively integrated into `main` through PR #57. The old stacked branch history is not an ancestor of current `main`; this is intentional. Do not merge that divergent history or replay its full commit sequence.

The current `main` already contains the governed Project invitation/claim lifecycle, identity mapping boundary, onboarding read models, lifecycle E2E coverage, and SQLite failure/concurrency tests. The corresponding Python Command Layer CI and SQLite schema validation passed on the integration head. These are the reusable onboarding/identity foundations for this Agreement lifecycle implementation.

The remaining work in this design is the contractual lifecycle: OnboardingCase-to-Agreement linkage, immutable proposed versions, explicit bilateral acceptance, atomic activation and execution handoff, amendment, termination, and closeout. This document does not claim those contractual lifecycle capabilities are already implemented.

The provider-neutral identity boundary remains an application seam. CI test doubles do not establish production token verification or production identity assurance.

## 3. Domain concepts

| Concept | Responsibility | Lifecycle rule |
|---|---|---|
| Candidate | A person or organization being considered for a Project relationship | Not a Project participant merely because a candidate record exists |
| OnboardingCase | One negotiation/process for a proposed contractual relationship | Owns process status, participants in negotiation, and references to Agreement versions |
| Agreement | Stable identity of the contractual relationship | Survives amendments; is not replaced by each new version |
| AgreementVersion | Immutable snapshot of proposed/accepted contractual terms | Any material term change creates a new version |
| PartyAcceptance | Evidence that a named Agreement party accepted one exact AgreementVersion | Cannot be transferred to another version |
| OnboardingDecision | Explicit decision such as proceed, reject, withdraw, terminate or renew | Actor, authority, timestamp, reason and target version are recorded |
| ParticipantLink | Link from an eligible internal User to Project participation | Created/activated only under an authorized activation policy |
| ExecutionHandoff | Reference to the activated Agreement and exact accepted version for execution | Does not copy mutable draft terms or imply work completion |

The Candidate and internal User are distinct concepts. A candidate must not become a User through ordinary first login or an unverified email match. Identity resolution remains based on the trusted identity boundary and explicit provisioning policy.

An OnboardingCase may exist before an Agreement exists. An Agreement may have multiple immutable versions. A single OnboardingCase should normally lead to one contractual relationship; exceptional split/parallel agreements require an explicit separate case or an explicit relationship model rather than silently overloading one case.

## 4. Proposed lifecycle state machines

### 4.1 OnboardingCase

`OPEN → NEGOTIATING → TERMS_READY → AWAITING_ACCEPTANCE → ACTIVATION_READY → ACTIVATED`

Terminal or alternate outcomes:
- `REJECTED`: authorized party declines the proposed relationship;
- `WITHDRAWN`: initiator or candidate withdraws before activation;
- `EXPIRED`: a configured negotiation deadline passes without required action;
- `CANCELLED`: an authorized administrative cancellation with a reason.

Rules:
- `OPEN` is created with Project, initiator and candidate reference.
- `NEGOTIATING` records proposals, counterproposals and unresolved terms.
- `TERMS_READY` means a complete immutable AgreementVersion is prepared; it does not mean accepted.
- `AWAITING_ACCEPTANCE` records which parties still need to accept the exact version.
- `ACTIVATION_READY` is reached only after all required parties have accepted and activation preconditions pass.
- `ACTIVATED` is reached atomically with the creation/activation of the Agreement relationship and the required Project participation link.
- A terminal pre-activation case cannot be reopened by mutating history. Start a new case or use a specifically authorized reopen command that creates a new process episode and preserves the old terminal record.

### 4.2 Agreement

Proposed states:
- `DRAFT`: no accepted contractual version yet;
- `ACTIVE`: an accepted version is in force;
- `AMENDMENT_PENDING`: a proposed successor version is awaiting required acceptance;
- `TERMINATION_PENDING`: termination has been proposed but is not yet effective;
- `EXPIRED`: the contractual end condition was reached according to the accepted terms;
- `TERMINATED`: termination became effective under the agreed rule;
- `CLOSED`: contractual relationship is closed after the required contractual closeout decision.

An Agreement is not `ACTIVE` because a draft was saved, a participant was invited, a role was assigned, or one party accepted. Activation requires the configured acceptance rule for every required party and a successful atomic activation operation.

### 4.3 AgreementVersion

Each version has an immutable status:
- `DRAFT`;
- `PROPOSED`;
- `ACCEPTED`;
- `SUPERSEDED`;
- `REJECTED`;
- `WITHDRAWN`.

A version becomes immutable when proposed for acceptance. Corrections after proposal require withdrawing/rejecting that proposal and creating a new version. An accepted version is never edited or deleted. A successor version records its predecessor and the reason for change.

## 5. Negotiation and terms

Negotiation is a sequence of append-only proposal events, not a mutable chat transcript treated as a contract.

Every material proposal records:
- OnboardingCase and Project;
- author identity and authority basis;
- timestamp;
- proposed term key and value;
- prior value or explicit absence;
- rationale;
- proposal status and response reference.

A prepared AgreementVersion is a complete snapshot, not a patch. It must contain or reference the full set of contractual terms needed to interpret the agreement without reconstructing a chat.

For the first implementation, terms should be represented as validated structured data with a versioned schema. Preserve unknown extension data only where the schema explicitly permits it; do not allow arbitrary unvalidated JSON to become authoritative contract content.

Minimum term groups:
1. parties and their contractual capacities;
2. subject and scope of cooperation;
3. WorkItems or deliverable commitments, where applicable;
4. contribution/compensation model, including whether compensation is absent, fixed, conditional or revenue-linked;
5. currency and calculation basis where money is involved;
6. repayment/allocation policy references where applicable;
7. term, start condition, renewal and expiry;
8. amendment and termination rules;
9. evidence and acceptance expectations;
10. dispute/escalation procedure;
11. governing-law/signature metadata only when explicitly supplied and supported.

Do not infer hours, rates, ownership shares, monetary value, legal signatures or economic entitlements from messages, commits or activity records.

## 6. Acceptance and activation

Acceptance must target one exact `AgreementVersion` and one exact party/capacity.

Required evidence fields:
- AgreementVersion identifier;
- party identifier and contractual capacity;
- internal actor/User resolved by the trusted server;
- acceptance action and explicit affirmative intent;
- timestamp;
- evidence method and provenance;
- request/idempotency identity;
- immutable audit reference.

A client-supplied actor, party role, Project role or user ID is never authoritative.

Recommended MVP acceptance policy:
- bilateral acceptance by all required Agreement parties;
- Founder acts only in the Founder capacity for that Project;
- the counterparty accepts as the explicitly designated contractual party;
- a Project Admin may administer invitations and participant records but cannot accept contractual terms on behalf of Founder or another party merely by holding the administrative role;
- a service operator or Platform Admin cannot substitute for a contractual party.

Activation must be one atomic application operation:
1. re-check the OnboardingCase state and target version;
2. verify every required acceptance for that exact version;
3. verify the Project and required parties remain eligible;
4. create/activate the Agreement against that accepted version;
5. create or activate the required ProjectParticipant link under the approved policy;
6. create the execution handoff reference;
7. append the activation audit event;
8. commit all effects together.

If any step fails, no partial activation, participant link or success audit may remain.

## 7. Amendments, renewal and supersession

An amendment never edits an accepted AgreementVersion.

Flow:
1. authorized party opens an amendment proposal against the active Agreement;
2. a complete successor AgreementVersion is prepared;
3. the system records the predecessor version and change rationale;
4. all required parties accept the successor version;
5. one atomic command activates the successor version and supersedes the predecessor for the effective period;
6. an immutable amendment event records the effective time and handoff to execution.

Until the successor version is accepted and activated, the previous accepted version remains authoritative. A pending amendment must not silently change execution permissions, compensation, allocation rules or obligations.

Renewal should use the same versioned amendment mechanism, with explicit new term dates and acceptance. Automatic renewal is not part of MVP unless a later decision defines the exact notice window, opt-out, and effective-date semantics.

## 8. Termination and closeout

Termination is distinct from completion of work.

A termination proposal records:
- initiating party and authority;
- reason/category;
- proposed effective date;
- applicable notice period;
- affected AgreementVersion;
- required counterparty acknowledgement or consent, if the accepted terms require it;
- open obligations and closeout references.

Recommended states:
`ACTIVE → TERMINATION_PENDING → TERMINATED → CLOSED`

Rules:
- The accepted Agreement terms determine whether termination is unilateral with notice, bilateral, immediate for a specified cause, or subject to another agreed mechanism.
- A generic system command must not invent legal termination rights or bypass the accepted terms.
- The system records the termination decision and effective date; it does not claim that all WorkItems, deliverables, settlements or financial obligations are complete.
- `CLOSED` requires a distinct closeout assessment of contractual obligations. Open execution obligations and unpaid balances remain visible and are not erased.
- Where a termination dispute exists, record the disputed status and preserve evidence; do not force a false completed state.

## 9. Authority and ACL proposal

The platform has Platform Admin only; Founder exists at Project scope. These scopes must not be conflated.

| Action | Proposed authority |
|---|---|
| Open an OnboardingCase | Project Founder; optionally an explicitly authorized Project Admin for administrative intake |
| Invite a candidate | Project Admin within the approved invitation boundary; Founder may also initiate |
| View case | Parties to the case and explicitly authorized Project administrators, scoped to the Project |
| Submit own proposal | The relevant negotiating party |
| Prepare AgreementVersion | Founder or authorized contractual party; administrative assistance does not imply authority to set terms |
| Accept own party's version | The authenticated actor mapped to that exact Agreement party |
| Accept for another party | Denied by default; only a separately approved legal representation/delegation model could permit it |
| Activate Agreement | System command after verified acceptance and precondition checks; no caller-supplied bypass |
| Propose amendment | Any party permitted by the accepted Agreement rules |
| Accept amendment | Every required party for the successor version |
| Terminate | Only a party and procedure allowed by the accepted Agreement terms |
| Administer Project invitation/participant records | Project Admin within its allow-list |
| Appoint/revoke Project Admin | Project Founder |
| Platform-wide identity recovery | Platform Admin through a separate audited procedure |

No permission is activated by this design document. Exact permission codes, role/grant tuples and ACL approval-register entries must be proposed and approved before implementation.

## 10. Audit, privacy and query rules

Append-only audit events are required for:
- case opened and participants added/removed;
- proposal created, changed, withdrawn, accepted or rejected;
- version prepared, proposed, accepted, rejected or superseded;
- activation, amendment, renewal and termination decisions;
- expiry, cancellation and closeout;
- authorization failures where security-relevant.

Audit facts must identify the actor, authority basis, Project, case/Agreement, exact version where applicable, event time, outcome, reason/reference and correlation/idempotency key. Never store bearer tokens, raw invitation tokens, client secrets or unnecessary identity-provider claims in business audit payloads.

Read models must:
- enforce Project and party scoping server-side;
- distinguish candidate, participant, contractual party and administrator;
- expose only safe invitation metadata;
- never expose raw invitation token/hash or external issuer/subject;
- distinguish proposed, accepted, active, superseded and terminated terms;
- show pending acceptance and outstanding actions without implying acceptance;
- provide history without allowing read paths to mutate state.

## 11. Concurrency, idempotency and integrity

Every mutating command must have:
- authenticated actor derived from server context;
- exact Project/case/Agreement scope;
- application-level authorization;
- optimistic version/state precondition or equivalent concurrency guard;
- idempotency key and request hash;
- one transaction for business state, acceptance evidence, participant link, handoff and audit effects where they form one business operation.

Required race outcomes:
- two simultaneous activations: at most one succeeds;
- two simultaneous amendment activations: only one successor can supersede the same current version;
- acceptance replay: same idempotency key and request replays the original result without a second acceptance;
- same key with different request hash: reject;
- acceptance for a superseded or withdrawn version: reject;
- termination racing with amendment activation: one deterministic state transition wins; the loser receives a stable conflict result;
- audit insertion failure: roll back all business effects in the transaction.

SQLite tests must use independent connections for concurrency probes and verify persisted state independently. These tests establish the SQLite reference behavior only, not MySQL/InnoDB concurrency guarantees.

## 12. Command and query surface proposal

Names are illustrative until aligned with the existing canonical command registry.

Commands:
- `onboarding.case.open`
- `onboarding.case.withdraw`
- `onboarding.proposal.submit`
- `onboarding.proposal.respond`
- `agreement.version.prepare`
- `agreement.version.propose`
- `agreement.version.accept`
- `agreement.version.reject`
- `agreement.activate`
- `agreement.amendment.propose`
- `agreement.amendment.activate`
- `agreement.termination.propose`
- `agreement.termination.confirm` (only where the agreed rule requires confirmation)
- `agreement.closeout.record`

Queries:
- `onboarding.case.list`
- `onboarding.case.get`
- `onboarding.case.history`
- `agreement.get`
- `agreement.version.get`
- `agreement.acceptance.status`
- `agreement.history`
- `agreement.closeout.status`

Do not publish these as MCP tools merely because the application command/query exists. Production MCP allow-lists remain deny-by-default and require separate tool-by-tool approval.

## 13. MVP acceptance scenarios

The complete implementation is accepted only when these scenarios pass end-to-end through the application boundary and persisted SQLite state:

1. Founder opens a case for a candidate; no ProjectParticipant or active Agreement is created prematurely.
2. Project Admin may perform only the approved administrative invitation actions and cannot impersonate Founder or accept contractual terms.
3. Candidate is claimed through the trusted one-time onboarding boundary; replay, revoked and expired invitation attempts are rejected.
4. Founder and candidate negotiate; every material proposal has actor, provenance and history.
5. A complete AgreementVersion is prepared and proposed; its contents become immutable.
6. One party accepts; Agreement remains inactive while another required party has not accepted.
7. The other party accepts the same version; activation atomically creates the Agreement, required participant link and execution handoff.
8. A failure at any activation write rolls back all effects and audit success.
9. A replayed acceptance/activation is idempotent; changed request under the same key is rejected.
10. An amendment is proposed; the old accepted version remains authoritative until all required parties accept and successor activation commits.
11. Rejected/withdrawn amendment leaves the prior active version unchanged.
12. Termination proposal follows the accepted Agreement's notice/consent rule and does not mark WorkItems or settlements complete.
13. Closeout distinguishes completed, outstanding and disputed obligations.
14. Cross-Project reads and mutations are denied; revoked/ineligible actors lose access.
15. Read models never disclose invitation secrets or external identity keys.
16. Full lifecycle tests run in Python Command Layer CI and SQLite schema validation.

## 14. Decisions required before implementation

The following are intentionally not guessed. Recommended defaults are shown for a decision review.

| Decision | Recommended MVP default | Why it needs approval |
|---|---|---|
| D1. Candidate identity | Candidate record is separate from User; claim binds exact verified external identity | Avoids JIT provisioning and email-based account linking |
| D2. Contract parties | Founder and one named counterparty for initial MVP | Matches the current simple Founder–Executor test case |
| D3. Acceptance | Explicit bilateral acceptance of one immutable version | Prevents draft/save/invitation from being mistaken for consent |
| D4. Project Admin | Administrative intake/invitation only; no contractual representation | Preserves Project role boundaries |
| D5. Multiple counterparties | One counterparty per Agreement in MVP | Avoids unresolved multi-party consent semantics |
| D6. Version activation | Previous accepted version remains effective until successor activation | Prevents pending drafts changing current obligations |
| D7. Termination | Only the procedure explicitly recorded in the accepted terms; no generic unilateral override | Avoids inventing legal rights |
| D8. Closeout | Separate from termination and execution completion | Preserves open WorkItems, settlements and disputes |
| D9. Signature evidence | Record explicit in-product acceptance event; do not claim qualified/legal e-signature | Legal signature method is jurisdiction/provider-specific |
| D10. Expiry | Case expiry only if a deadline was explicitly configured; no implicit default deadline | Avoids silently expiring negotiations |
| D11. Candidate withdrawal | Candidate may withdraw own case before activation; after activation use contractual termination | Keeps pre-contract withdrawal separate from termination |
| D12. Execution handoff | Stable Agreement ID plus exact accepted version reference; no automatic work creation | Avoids coupling onboarding to execution implementation |

Implementation must not proceed past the domain/contract design gate until these decisions are approved or explicitly revised.

## 15. Approved decision register

**Decision status:** APPROVED by the project owner on 2026-12-22. All twelve decisions below were explicitly selected; no additional remarks or exceptions were supplied.

| Decision | Approved choice | Binding consequence |
|---|---|---|
| D1. Candidate identity | **B** | Candidate is separate from User; later identity binding is explicit and based on the trusted identity boundary. |
| D2. Contract parties | **A** | One Founder and one named counterparty per Agreement in MVP. |
| D3. Acceptance | **C** | Every required party explicitly accepts the exact immutable AgreementVersion. |
| D4. Project Admin | **D** | Project Admin may administer the process but cannot accept or sign for Founder or counterparty. |
| D5. Multiple counterparties | **B** | Separate Agreement per counterparty. |
| D6. Amendment/version activation | **C** | A successor version takes effect only after required parties accept it and it is activated; the previous accepted version remains authoritative until then. |
| D7. Termination | **C** | Either party may initiate termination, subject to accepted terms and applicable notice/consent rules. |
| D8. Closeout | **C** | Closeout is separate and occurs only after contractual obligations, settlements and disputes are handled or explicitly recorded. |
| D9. Acceptance evidence | **C** | Verified in-product affirmative action records exact version, actor, party, time and provenance; no claim of qualified legal e-signature. |
| D10. Offer expiry | **D** | Expiry applies only where an explicit deadline is configured; no implicit default. |
| D11. Candidate withdrawal | **A** | Candidate may withdraw before activation; after activation, use the Agreement termination procedure. |
| D12. Execution handoff | **B** | Handoff carries stable Agreement ID and exact accepted version; it creates no tasks automatically. |

### 15.1 Mandatory architectural invariants

The following invariants are approved as binding implementation constraints:

1. An accepted AgreementVersion is immutable.
2. Negotiation history is append-only and cannot be deleted through ordinary domain commands.
3. Repeated acceptance is idempotent.
4. Concurrent acceptance and activation are protected by transactional state/concurrency guards.
5. Accepting on behalf of another party is forbidden by default; no representation/delegation shortcut is implied.
6. Platform, Project and contractual authority scopes remain distinct.
7. There is no Founder role at platform level.
8. Platform Admin has platform-level powers only.
9. Cross-Project access is denied unless a separately approved explicit access rule applies.
10. Execution handoff is permitted only after Agreement activation.

**Additional remarks:** None. No exception or unresolved objection was supplied with the approval.

## 16. Implementation sequence

1. **Integration baseline:** reuse the onboarding/identity implementation already integrated by PR #57; do not replay the divergent #52–#55 branch history. Verify current-main tests before extending it.
2. **Domain contract:** freeze state machines, party model, version semantics, acceptance and termination rules.
3. **ACL and command/query contracts:** define exact operation schemas and approved permission tuples; keep production MCP allow-lists empty.
4. **SQLite persistence/application:** implement repository ports, transactional lifecycle commands, read models, audit and idempotency.
5. **Lifecycle E2E:** test happy paths, negative paths, rollback, replay, revocation, expiry, concurrency, amendment and termination.
6. **Acceptance:** Python Command Layer CI and SQLite schema validation pass on the same implementation head; document SQLite-only evidence limits.
7. **Handoff:** expose only separately approved operations and transfer exact accepted Agreement version to the execution process.

## 17. Completion definition

The business decisions in Section 14 are resolved and recorded in the approved decision register in Section 15. The domain and command/query contracts still require implementation-level freezing, and the implementation plan must be reconciled with the actual `main` baseline.

This document alone does not implement onboarding, create database tables, activate ACL grants, publish MCP tools, select an OAuth provider, or establish legal signature validity.
