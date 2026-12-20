# CLM Contract E2E through MCP — Block 6: Domain Gap Audit and Execution Contract

Date: 2026-12-20  
Branch: `mcp/contract-e2e`  
Status: domain and MCP execution contract defined; implementation not yet claimed.

## 1. Objective

Build and execute one complete test agreement between one Founder and one Executor through the CLM MCP Server, from draft creation through work acceptance, project-income allocation, four confirmed payouts and final closure.

This is a SQLite CI reference E2E scenario. The test client must invoke operation-specific MCP tools over the official MCP SDK Streamable HTTP transport. It must not call Core endpoints, handlers, repositories or SQL to perform business actions.

Core remains authoritative for business rules, ACL, transaction boundaries, audit and persistence. MCP remains a delivery adapter.

This block does not authorize production MCP exposure. The production allow-list remains empty. CI test identities remain deterministic fakes and are not production authentication.

## 2. Agreed test parameters

| Parameter | Agreed value |
|---|---:|
| Project | One isolated test project |
| Founder | One ProjectParticipant |
| Executor | One ProjectParticipant |
| Agreement | One agreement, one effective version |
| Work items | Two |
| Fixed price per accepted work | 500 TST |
| Total accepted work value | 1,000 TST |
| Interest | 0% |
| Repayment source | Project operating income only |
| Repayment allocation | 50% of positive operating income after project expenses |
| Payout count | Four |
| Payout amount | 250 TST each |
| Insufficient available income | Defer; no automatic overdue state |
| Payout confirmation | Both parties |
| Conversion/equity | None |
| Calendar schedule | None; payout is income-triggered |

`TST` is an internal test unit, not a legal or bank currency. It avoids implying that the test creates a real financial obligation in MAD, EUR or another currency.

Deterministic income fixture: four independent project-income events. Each event has net operating income of 500 TST after expenses; 50% produces 250 TST available for this agreement's repayment. Aggregate net operating income is 2,000 TST, aggregate repayment is 1,000 TST, and 1,000 TST remains in the project.

For a transparent income/expense fixture, each event may be represented as gross income 600 TST and project expense 100 TST. The resulting net operating income is 500 TST. Those gross/expense values are test-fixture choices; the agreed economic parameter is the net 500 TST per event.

## 3. Repository facts established by inspection

### 3.1 Existing CI application operations

The current repository has three separate SQLite CI application surfaces and 24 registered Core operations (14 commands and 10 queries):

- Contribution lifecycle: ContributionInput, Evidence, Verification, Acceptance, Recognition, Valuation, Ledger adjustment and reads.
- Agreement draft: Agreement creation, AgreementParty add/remove and draft AgreementVersion creation.
- ProjectDecision: create and list.

These operations are Core CI operations. They are not yet business tools exposed by the MCP SDK.

### 3.2 Existing persistence model

The SQLite schema already contains:

- Agreement, AgreementParty, AgreementVersion, AgreementTerm and AgreementContributionRule;
- WorkItem, WorkLog and WorkLog-related revision/correction structures;
- ContributionInput, Evidence, VerificationRecord, Acceptance, Contribution, ContributionSource and ContributionValuation;
- ContributionLedgerEntry and LedgerCorrection.

Therefore the absence of a command handler must not be confused with absence of a physical entity. WorkItem and WorkLog tables exist, but their operational application commands and queries are not part of the current composed CI application.

### 3.3 Missing lifecycle capabilities

The current application inventory and domain documents explicitly leave the following outside the implemented command/query surface:

- Agreement party consent and effective publication of a version;
- AgreementTerm and AgreementContributionRule creation/editing;
- WorkItem create/read/update lifecycle;
- WorkLog create/read lifecycle;
- a unified application composition for Agreement + WorkItem/WorkLog + Contribution lifecycle;
- project income event registration and an operating-income calculation;
- SettlementPolicy, Settlement, repayment allocation and payout confirmation;
- Agreement closure and close eligibility query;
- business-specific strict MCP input and output DTOs.

The domain model explicitly classifies SettlementPolicy, Settlement, Conversion and ProjectValuation as a future economic contour. The agreed E2E scenario requires implementing a deliberately narrow Settlement slice; it must not silently repurpose ContributionLedgerEntry as a cash-payout ledger.

## 4. Critical semantic boundaries

1. **WorkItem is not ContributionInput.** WorkItem describes planned/project work. ContributionInput records a fact submitted by a participant. They may be linked by WorkLog, but they are not interchangeable.
2. **WorkLog is not payment evidence.** It records operational work/time. A WorkLog does not itself create an accepted contribution or monetary obligation.
3. **Acceptance is not recognition.** Acceptance decides whether the submitted result is accepted. Recognition creates the platform-recognized Contribution under the applicable Agreement rule.
4. **Recognition is not payout.** The existing ContributionLedger records contribution/accounting history. It must not be overloaded to record a cash payout.
5. **Project income is not repayment.** Income and expenses establish the project's operating result. A separate allocation operation determines the amount available for the agreement.
6. **Available pool is not a completed payout.** Reserving/allocating 250 TST does not prove the Executor received it.
7. **Payout confirmation is a separate bilateral event.** A Settlement is complete only after the required Founder and Executor confirmations have been recorded. The history is append-only.
8. **Project is not a legal person.** The Founder and Executor are the agreement parties. Project income is the agreed source/condition for repayment; this test does not name the Project as a legal debtor.
9. **No due date means no calendar delinquency.** If a sufficient pool is not available, the installment remains pending/deferred. It is not automatically overdue.
10. **No conversion.** There is no equity, share, ownership or conversion operation in this test.

## 5. Required business lifecycle

### Phase A — project and identity fixture

Create one test Workspace, Project and two active ProjectParticipants. The Founder and Executor must resolve to different trusted ActorContext values. Each MCP call uses a separate bearer identity. Neither actor, role, participant selector nor permission selector may be accepted from MCP payloads.

The fixture setup may use test infrastructure to provision Workspace, Project and membership before MCP execution. After the fixture is created, every business action in the test must go through MCP.

### Phase B — agreement draft and bilateral consent

1. Founder creates Agreement in DRAFT.
2. Founder adds Founder and Executor as AgreementParty with distinct party roles.
3. Founder creates AgreementVersion DRAFT with the agreed terms and exact parameterized text.
4. Structured AgreementTerm and AgreementContributionRule records are added through typed Core commands.
5. Executor reads the draft and confirms that exact immutable version.
6. Founder confirms that exact immutable version.
7. Core validates both consents and publishes the version as effective.
8. Any change after one or both consents requires a new draft version and new consent; accepted historical version text is never overwritten.

Required read DTOs expose only the Agreement and version fields visible to the authenticated party. The test must prove that a non-party cannot read party-restricted agreement details.

### Phase C — two work items

Create:
- W-001: fixed price 500 TST;
- W-002: fixed price 500 TST.

Both belong to the same Project and effective AgreementVersion/rule. WorkItem creation and any agreed assignment are explicit commands. The server derives the creator from ActorContext. The Executor may see and work on the assigned items; the Founder may inspect project work under the applicable permission.

### Phase D — execution, evidence, review and acceptance

For each WorkItem independently:

1. Executor creates WorkLog records for the work performed.
2. Executor submits a ContributionInput linked to the applicable AgreementContributionRule and WorkItem trace.
3. Executor attaches Evidence using the established trusted upload/attachment boundary. The MCP request contains only a safe evidence reference/receipt, never an arbitrary storage path.
4. Founder creates the required VerificationRecord, if required by the rule/profile.
5. Founder decides Acceptance.
6. Self-verification and self-acceptance are rejected by Core.
7. Only after Acceptance does the recognition operation create the Contribution.
8. The server-side posting configuration records the accepted contribution according to the agreement rule.

The test must prove that a rejected/unaccepted work item does not create a recognized monetary obligation.

### Phase E — establish the repayment obligation

The test must establish one explicit compensation obligation for the two accepted work items:

- W-001 accepted amount: 500 TST;
- W-002 accepted amount: 500 TST;
- total principal: 1,000 TST;
- interest: zero.

The obligation must reference the effective AgreementVersion and both accepted work results. The obligation must not be inferred from raw WorkLog duration or from an unaccepted ContributionInput.

A dedicated compensation/settlement accounting record is required. Do not write a positive cash payout into ContributionLedgerEntry, and do not treat a Contribution recognition posting as proof of payment.

### Phase F — four income events and settlements

For each of four independent income events:

1. Founder records project income and associated project expenses, with source/reference and occurrence date.
2. Core calculates positive operating income for the event as income less eligible expenses.
3. Core applies the Agreement's 50% allocation rule to the positive operating result.
4. The calculated 250 TST becomes available for this Agreement's repayment, subject to already reserved/paid amounts and the outstanding principal.
5. A Settlement is created for 250 TST and linked to the income event and the obligation.
6. The parties confirm the actual payout independently: Founder confirmation and Executor confirmation.
7. Only after both confirmations does the Settlement become CONFIRMED/PAID and the outstanding principal decrease by 250 TST.
8. Replaying either confirmation is idempotent; creating a second Settlement against the same allocated funds is rejected.

Expected sequence:

| Event | Net operating income | 50% allocation | Confirmed payout | Principal remaining |
|---|---:|---:|---:|---:|
| Initial after acceptance | — | — | — | 1,000 |
| INC-001 | 500 | 250 | 250 | 750 |
| INC-002 | 500 | 250 | 250 | 500 |
| INC-003 | 500 | 250 | 250 | 250 |
| INC-004 | 500 | 250 | 250 | 0 |

If an event produces less than 500 TST net operating income, the available allocation is correspondingly lower. The test's agreed simple fixture uses four exact 500 TST net events so each of the four payouts is exactly 250 TST. No calendar payment date is inferred.

### Phase G — closure

Agreement closure is allowed only if all of the following are true:

- the effective version is known and immutable;
- both WorkItems are completed and accepted;
- all accepted work has been recognized according to its applicable rule;
- principal outstanding is exactly zero;
- no Settlement is pending confirmation;
- no reserved repayment allocation remains unresolved;
- no open work/review operation blocks closure.

Closure is a separate authorized command. A zero balance alone is not sufficient if a Settlement remains pending or work/review is unresolved.

## 6. Candidate MCP tool contract

The tool names below are proposed operation identifiers, not claims that the tools already exist. The final registration must use strict Pydantic input DTOs with `extra="forbid"`, bounded strings/arrays, canonical UUID strings and explicit enums. Output DTOs must be bounded and operation-specific. No generic operation-name dispatch or raw ReadModel serialization is allowed.

### Agreement

- `clm.agreement.create`
- `clm.agreement.party.add`
- `clm.agreement.version.create_draft`
- `clm.agreement.version.get_for_party`
- `clm.agreement.version.confirm`
- `clm.agreement.version.publish`
- `clm.agreement.close`
- `clm.agreement.get_for_party`

### Work and contribution

- `clm.work_item.create`
- `clm.work_item.get`
- `clm.work_item.list_project`
- `clm.work_log.create_own`
- `clm.work_log.list_own`
- `clm.contribution_input.create_own`
- `clm.evidence.attach_own`
- `clm.contribution_input.verify`
- `clm.acceptance.decide`
- `clm.contribution.recognize`
- `clm.contribution.get`

### Income and settlement

- `clm.project_income.record`
- `clm.project_income.list`
- `clm.settlement_policy.get`
- `clm.settlement.calculate_available`
- `clm.settlement.create`
- `clm.settlement.confirm_own`
- `clm.settlement.get`
- `clm.settlement.list_agreement`
- `clm.compensation.balance.get`

The names are subject to reconciliation with established Core naming and ACL permission codes before implementation. Each tool maps to exactly one fixed Core operation; one MCP tool must not accept a client-selected operation name.

## 7. Minimum domain capabilities to implement

### 7.1 Agreement lifecycle

Add typed AgreementTerm/AgreementContributionRule draft operations, party-scoped version read, per-party version confirmation, publication and closure. Consent must bind to AgreementVersion ID and immutable content hash. A consent to an older or changed version cannot satisfy the current version's publication gate.

### 7.2 Work lifecycle

Add WorkItem create/read/list and WorkLog create/read operations over the existing schema. Preserve the established rule that WorkItem and WorkLog are distinct from ContributionInput. WorkLog author is derived from ActorContext and must be the matching active ProjectParticipant. Cross-project and other-participant access is denied unless an explicitly approved permission allows it.

### 7.3 Compensation and Settlement slice

Add a narrowly scoped testable economic model, not a generic payroll or banking platform:

- ProjectIncomeEvent: immutable positive income/expense facts with project scope, amount, test currency and source reference;
- AgreementRepaymentPolicy: effective-version-bound 50% positive operating-income allocation;
- CompensationObligation: principal created from accepted work, tied to AgreementVersion and accepted work/contribution lineage;
- RepaymentAllocation: reserves the available portion of an income event for one obligation;
- Settlement: payout intent/record with amount, source allocation and bilateral confirmation state;
- append-only compensation ledger or equivalent immutable settlement history.

The exact physical schema and port methods are a separate implementation decision to be derived from existing schema conventions. Do not mutate ContributionLedger semantics. Do not add a bank connector. A confirmed Settlement in this CI test means both parties attest that the test payout occurred; it does not mean a bank transfer was executed by CLM.

### 7.4 Application composition

Create one SQLite CI application composition that combines Agreement, WorkItem/WorkLog, Contribution lifecycle, ProjectIncome and Settlement operations behind the same CommandEndpoint and QueryEndpoint. Keep separate application modules where that preserves bounded responsibilities, but provide one frozen composition root for the test. All mutations share the existing dispatcher transaction/audit model.

### 7.5 MCP adapter

Create a separate CI business MCP server factory with operation-specific tools. It must:
- use authenticated request-scoped ActorContext only;
- call the real composed CommandEndpoint/QueryEndpoint;
- never accept actor/user/role/permission/grant/delegation selectors;
- use strict operation-specific input DTOs;
- serialize only explicit bounded DTOs;
- map public errors through the established safe error contract;
- leave the production MCP allow-list empty;
- keep the existing `ci_test.*` probe server separate.

## 8. Required acceptance tests

### Positive E2E

- MCP SDK discovers only the explicitly registered CI business tools plus no generic command/query dispatch tool.
- Founder creates the Agreement draft, parties, version, terms and rule.
- Executor and Founder confirm the same immutable version.
- Published version is readable only by authorized parties.
- Founder creates two WorkItems.
- Executor submits two independent work/evidence records.
- Founder verifies and accepts each; self-review is denied.
- Two accepted contributions establish exactly 1,000 TST obligation.
- Four income events each calculate 500 TST net operating income and 250 TST available.
- Four Settlements are created and bilaterally confirmed.
- Compensation balance is 0 TST; total confirmed payout is 1,000 TST.
- Agreement closes only after the close guard succeeds.
- All reads in the scenario are made through MCP tools.

### Negative and isolation tests

- Executor cannot create a party confirmation as Founder.
- Founder cannot submit or attach evidence as Executor.
- Executor cannot accept own contribution.
- Consent to another AgreementVersion cannot publish the current version.
- Draft or unaccepted work cannot create compensation obligation.
- Cross-project IDs are rejected.
- Income event cannot be allocated twice beyond its available amount.
- Allocation cannot exceed 50% of positive net operating income.
- Negative net operating income produces zero available allocation, not a negative payout.
- Settlement cannot exceed outstanding principal.
- Same confirmation replay does not duplicate a payout.
- One party's confirmation alone does not mark Settlement paid.
- A party cannot submit the other party's confirmation.
- Closure is denied with outstanding principal, pending Settlement or unresolved work.
- Unknown fields and identity smuggling are rejected at the MCP DTO boundary.
- Core ACL denial is preserved; MCP does not pre-authorize or override it.
- Audit failure rolls back the corresponding business mutation.
- Internal exception details never cross the MCP boundary.

## 9. CI-only exposure and production boundary

The new test tools must be registered only by the explicit CI business-server factory. They are not entries in the production allow-list. The current catalog's 24 business operations remain blocked until their individual public DTO and production readiness gates are met. The test-only MCP factory is not a reason to mark production operations approved.

The deterministic Alice/Bob verifier and identity resolver remain test doubles. This block does not select or implement an OAuth provider, production identity store, production persistence adapter, deployment runtime, rate limiting, revocation or operational security controls.

SQLite remains the only persistence target in this implementation stage. No MySQL DDL, migrations or concurrency claims are included.

## 10. Implementation sequence and exit criteria

The work is grouped into three substantial implementation blocks rather than one-off tool wiring:

**Block 7 — Core vertical slice**
- Agreement consent/publication and terms/rules;
- WorkItem and WorkLog operations;
- compensation obligation and income/settlement domain model;
- focused domain contract tests and SQLite schema parity.

Exit: the full business lifecycle can be executed through Core endpoints in one CI application composition, with no SQL-based business shortcuts.

**Block 8 — MCP business adapter**
- operation-specific strict input/output DTOs;
- CI business MCP server factory;
- trusted identity and fixed Core endpoint mapping;
- positive, negative, actor-isolation and safe-error tests over official MCP SDK Streamable HTTP.

Exit: all business actions in the contract scenario are performed via MCP tools, with production allow-list still empty.

**Block 9 — Full contract E2E and closure**
- deterministic Founder/Executor fixture;
- two work cycles;
- four income events and four bilateral Settlements;
- independent MCP reads and financial reconciliation;
- closure gate and failure/replay tests;
- CI workflow and final execution report.

Exit: end-to-end run passes and proves the exact expected balances, payouts, actor boundaries and closure state.

## 11. Current status

- [x] Repository and current MCP catalog inspected.
- [x] Existing Agreement, Contribution, Evidence, Review and Ledger capabilities mapped.
- [x] WorkItem/WorkLog table existence distinguished from missing application operations.
- [x] Missing consent, publication, income, Settlement and closure capabilities recorded.
- [x] Agreed financial parameters translated into deterministic test expectations.
- [x] Production MCP allow-list kept separate from CI business tool exposure.
- [x] Core lifecycle extension implemented and tested through the shared Core application.
- [x] Fixed MCP business and bounded read tools implemented in the CI-only server.
- [x] Full Founder/Executor contract E2E executed through MCP and passed, including denied premature closure and successful final closure.

Final executable evidence is recorded in `docs/CLM_CONTRACT_E2E_BLOCK_9_FINAL_ACCEPTANCE_2026-12-20.md`. Production allow-list remains empty; CI/reference completion is not a production-readiness claim.
