# CLM — MVP Command / Query Catalogue for CI Reference
**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** WORKING CATALOGUE — derived from approved MVP/ACL documents; not a production API specification and not an authorization to implement unresolved operations.

## 1. Purpose and boundary

This catalogue is the bridge between the existing generic Command/Query CI contracts and concrete CLM application operations. It identifies candidate operations, their read/write direction, permission basis, scope and unresolved conditions.

The catalogue does not:
- select a production language, process topology, Web or MCP protocol;
- authorize MySQL DDL, migrations, or production adapters;
- create new permission codes or infer role grants;
- turn every ER entity into CRUD;
- imply that an operation is implementable while its ACL, lifecycle, or physical contract remains open.

Python implementations remain CI reference fixtures only. SQLite tests remain supplementary and do not prove MySQL/InnoDB concurrency safety.

## 2. Normative product rules

1. MVP's main cycle is agreement → contribution registration → applicable verification → acceptance when required → history.
2. A registered fact is not automatically verified, accepted, recognized, valued, or posted to the Ledger.
3. BASIC / EXTENDED / FULL process depth is Project-specific and versioned. Existing ContributionInput processes are not silently moved when a new profile is published.
4. ContributionInput and its values are immutable after registration under the approved ACL decisions. No edit/withdraw operation is inferred.
5. Evidence metadata and links are immutable after creation; corrections create new records/links according to the approved rules.
6. Verification and Acceptance are separate. Self-verification and self-acceptance are prohibited under CO-01; WorkLogCorrection review has the stricter CO-02 conflict rule.
7. Contribution recognition requires an accepted basis and applicable rule. Valuation is conditional on FULL profile and agreement; it has no generic approval workflow.
8. Ledger history is immutable. Corrections use LedgerCorrection with mandatory reversal; Balance is derived.
9. WorkLog is optional operational support, not a substitute for ContributionInput. WorkLogCorrection triggers complete downstream review.
10. Ordinary ProjectDecision is a recorded decision, not Governance voting.

Sources: `docs/CLM_MVP_SCOPE.md`, `docs/CLM_ACL_OPEN_DECISIONS.md`, `docs/CLM_ACL_COMMAND_MATRIX_MVP.md`, `docs/CLM_DOMAIN_MODEL.md`, `docs/CLM_SCENARIO_VALIDATION.md`.

## 3. Operation status vocabulary

- **READY_FOR_CI_CONTRACT** — command/query and access basis are sufficiently specified to create a CI reference contract. Does not mean production-ready.
- **CONDITIONAL** — implement/test only with the stated parent rule, profile, lifecycle state, or prerequisite.
- **BLOCKED_ACL** — approved ACL source says deny until a missing permission/rule is resolved.
- **BLOCKED_DOMAIN** — lifecycle or domain semantics are not sufficiently specified.
- **SYSTEM_ONLY** — trusted system/deployment principal, not an ordinary user command.
- **DEFERRED** — outside first MVP implementation or explicitly deferred.
- **READ_POLICY_GAP** — read operation exists conceptually, but exact visibility/field policy is incomplete.

## 4. Cross-cutting contract for every command

Every command definition must declare:
- stable command name;
- Project scope (or explicit Workspace scope for onboarding/project creation);
- server-owned permission or trusted system basis;
- trusted actor context supplied out-of-band by the adapter;
- object and subject scope checks;
- self/conflict-of-interest checks;
- delegation eligibility (false unless explicitly permitted);
- lock-plan resolver and transaction ownership;
- domain handler;
- audit event type and idempotency/retry semantics where applicable.

No client-supplied actor, role, permission, scope, or delegation facts are trusted. Unknown commands and permissions deny by default. One command owns one transaction. AuditEvent is written in the same transaction as the business effect. Repositories do not own transaction lifecycle.

Every query definition must declare:
- stable query name;
- Project/Workspace scope;
- server-owned read permission or explicit parent-object visibility policy;
- trusted actor context;
- field-level visibility/minimization;
- a read-only handler and result shape.

Command permission does not imply Query permission. Query access must be evaluated independently.

## 5. Candidate MVP catalogue

### 5.1 Identity, Workspace and Project

| Operation | Kind | Access basis / scope | Status | Notes |
|---|---|---|---|---|
| Read own minimal User profile/status | Query | Own User; Auth/Identity boundary | CONDITIONAL | Exact Auth integration is outside this CI slice. |
| Create Workspace | Command | Trusted onboarding/provisioning | SYSTEM_ONLY | No business `workspace.create` grant is inferred. |
| View Workspace | Query | `workspace.view`, Workspace | READY_FOR_CI_CONTRACT | Workspace membership/role basis required. |
| Change Workspace metadata/settings | Command | Approved `workspace.manage`, Workspace | READY_FOR_CI_CONTRACT | Keep separate from membership management. |
| List Workspace members | Query | `workspace.view`; admin listing also `workspace.member.manage` | CONDITIONAL | Minimize personal fields. |
| Add/change/remove Workspace membership | Commands | `workspace.member.manage`, Workspace | CONDITIONAL | Exact transitions and self-exit remain distinct. |
| Create Project | Command | Approved `project.create`, Workspace | READY_FOR_CI_CONTRACT | Workspace Administrator basis; Workspace membership does not grant Project data access. |
| View Project | Query | `project.view` plus active ProjectParticipant or another explicit basis, Project | READY_FOR_CI_CONTRACT | No access from Workspace membership alone. |
| Change Project metadata | Command | Approved `project.metadata.manage`, Project | READY_FOR_CI_CONTRACT | Do not broaden `project.manage` (WorkItem lifecycle). |
| Archive Project | Command | `project.archive`, Project | CONDITIONAL | Prerequisites must be checked; preserve all history. |
| Arbitrary Project status/close | Command | No approved transition map | BLOCKED_DOMAIN | Do not infer from `project.archive`. |
| List Project participants | Query | `project.view`; admin operations may require `project.participant.manage` | CONDITIONAL | Project-only scope. |
| Assign/revoke Project roles | Commands | `project.role.assign`, Project | CONDITIONAL | Founder assignment/removal requires collective ProjectDecision procedure. |
| Read role/permission catalog and role mappings | Query | Deployment/config or internal ACL evaluator | SYSTEM_ONLY | Not ordinary business CRUD. |
| Change role definitions or role→permission mappings | Command | Versioned deployment/seed principal | SYSTEM_ONLY | No runtime user mutation. |

### 5.2 Delegation and audit

| Operation | Kind | Access basis / scope | Status | Notes |
|---|---|---|---|---|
| Create Delegation | Command | `delegation.manage`, Project | READY_FOR_CI_CONTRACT | Exact permission, Project/object scope and expiry; no self-delegation or escalation. |
| Revoke Delegation | Command | Delegator with `delegation.manage` or trusted lifecycle principal | READY_FOR_CI_CONTRACT | Revoke, never delete. |
| View/list Delegation | Query | Delegator/delegate own records; `delegation.manage` for Project administration | READ_POLICY_GAP | Query visibility must be encoded explicitly. |
| Use Delegation | Command authorization input | Original permission + active exact Delegation | CONDITIONAL | Never expands review/acceptance/recognition/valuation/Ledger rights automatically. |
| Append AuditEvent | Internal write | Trusted audit writer | SYSTEM_ONLY | Same transaction; actor from trusted server context. |
| View Project/Workspace audit | Query | `audit.view` + matching scope | READY_FOR_CI_CONTRACT | Audit read itself is auditable. |
| Export Project/audit | Command/query workflow | `project.export` and separately `audit.view` as applicable | CONDITIONAL | Export cannot bypass object-level visibility. |

### 5.3 Project decisions and process profiles

| Operation | Kind | Access basis / scope | Status | Notes |
|---|---|---|---|---|
| Create ordinary ProjectDecision | Command | `project.decision.create`, Project | READY_FOR_CI_CONTRACT | Snapshot participants; not Governance voting. |
| View one/list ProjectDecision | Query | `project.decision.view`, Project | READY_FOR_CI_CONTRACT | Does not grant Agreement or Governance access. |
| Supersede ProjectDecision | Command | `project.decision.create`, Project | READY_FOR_CI_CONTRACT | Approved: only the effective/current decision may be superseded; one immediate successor per predecessor; linear chain; successor gets a fresh active-Project participant snapshot; predecessor remains immutable; cycle/cross-Project/self links denied; successor audit includes predecessor context. CI reference may implement; MySQL concurrency still requires multi-session tests. |
| Acknowledge/disagree on own decision participant row | Command | `project.decision.acknowledge`, own participant row | READY_FOR_CI_CONTRACT | Approved: first response PENDING→ACKNOWLEDGED/DISAGREED; NOT_REQUIRED terminal; later opposite response is a new historical action; same-outcome retry is idempotent; disagreement requires comment; first-response timestamp retained; outcome-specific audit; request-level idempotency key. Implement in CI reference only; see approved contract for details. |
| View ProjectProcessProfileVersion | Query | `project.process_profile.view`, Project | READY_FOR_CI_CONTRACT | Contributor visibility limited to own process needs. |
| Publish new profile version | Command | `project.process_profile.manage`, Project | READY_FOR_CI_CONTRACT | Immutable published version; author/time/reason; validate rule compatibility. |
| Explicitly reassign unfinished Input to profile version | Command | `project.process_profile.manage`, Project | CONDITIONAL | Atomic close/open assignment; check completed stages, review locks and agreement-rule compatibility. |
| Mutate published profile / silently reassign all Inputs | Command | Prohibited | DEFERRED | Must not exist as executable command. |

### 5.4 Agreement and contribution rules

| Operation | Kind | Access basis / scope | Status | Notes |
|---|---|---|---|---|
| Create Agreement | Command | `agreement.create`, Project | READY_FOR_CI_CONTRACT | Parties assigned separately. |
| View Agreement | Query | AgreementParty or explicitly granted Project access under ACL-06 | READ_POLICY_GAP | Exact field and party visibility must be retained. |
| Edit draft metadata/status | Command | `agreement.edit_draft`, Project | CONDITIONAL | Only before an effective version; cannot rewrite concluded terms. |
| Add/change/remove AgreementParty in draft | Commands | `agreement.edit_draft`, Agreement/Project | CONDITIONAL | Party must be a ProjectParticipant from same Project; physical/legal entities excluded from MVP. |
| Archive/close Agreement | Command | No approved lifecycle permission | BLOCKED_ACL | Deny. |
| Early terminate AgreementVersion | Command | Explicitly not supported | DEFERRED | Change terms/period through a new version and required consent. |
| Manage ContributionType catalog | Command | Versioned deployment/seed principal | SYSTEM_ONLY | Retire, do not rename/delete used codes. |
| Create/edit AgreementContributionRule in draft | Commands | `agreement.edit_draft`, Agreement/Project | CONDITIONAL | Validate type, process depth, measurement and review requirements. |
| Read applicable rules | Query | Agreement/Project visibility | READ_POLICY_GAP | Must not expose unrelated Agreement data. |

### 5.5 Contribution registration, Evidence and work

| Operation | Kind | Access basis / scope | Status | Notes |
|---|---|---|---|---|
| Create ContributionInput | Command | `contribution_input.create_own`, own ProjectParticipant, Project | READY_FOR_CI_CONTRACT | Raw fact; record profile assignment and applicable rule status. No automatic recognition. |
| View own ContributionInput | Query | `contribution_input.view_own`, own Input | READY_FOR_CI_CONTRACT | Own object only. |
| View Project ContributionInput | Query | `contribution_input.view_project`, Project | READY_FOR_CI_CONTRACT | Exact permission and Project scope. |
| Edit/withdraw ContributionInput or mutate InputValue | Command | Explicitly disallowed by approved ACL decision I-01/I-02/I-03 | DEFERRED | Immutable after registration; no implicit update/delete command. |
| Upload Evidence / link to Input | Command | `evidence.upload` and applicable Input access | CONDITIONAL | Metadata immutable; protected external storage URI/key. |
| View Evidence metadata/content | Query | `evidence.view` | READ_POLICY_GAP | Metadata/content access must be separately enforced; protected URL not public. |
| Detach Evidence / edit metadata | Command | Explicitly disallowed by E-01/E-02/E-03 | DEFERRED | New record/link; no mutation of historical provenance. |
| Create WorkItem | Command | `project.manage`, Project | CONDITIONAL | WorkItem operational layer, not ContributionInput. |
| Create WorkLog | Command | `worklog.create_own`, own WorkItem/ProjectParticipant | CONDITIONAL | Optional capability, not required for all contributions. |
| Correct WorkLog before downstream lock | Command | `worklog.correct_own`, own WorkLog | CONDITIONAL | Preserve WorkLogRevision history. |
| WorkLogCorrection after lock | Command | `worklog.correct_own`, own WorkLog | CONDITIONAL | Opens full downstream review; PT-03 locks and CO-02 apply. |
| View WorkLog/revisions/correction review | Query | Exact own/project permissions and review policy | READ_POLICY_GAP | Separate visibility of original, revisions and review items. |

### 5.6 Measurement, verification, acceptance, recognition, valuation and Ledger

| Operation | Kind | Access basis / scope | Status | Notes |
|---|---|---|---|---|
| Create MeasurementRecord | Command | `measurement.create`, Project | CONDITIONAL | Only if profile and applicable rule require measurement; superseding revision permitted. |
| Read MeasurementRecord | Query | Parent Input visibility + stage policy | READ_POLICY_GAP | No access by unrelated Project membership alone. |
| Create VerificationRecord | Command | `verification.create`, Project | CONDITIONAL | Only if required; CO-01 prohibits self-verification where independent review is required. |
| Read VerificationRecord | Query | Parent Input visibility + stage policy | READ_POLICY_GAP | Verification is not Acceptance. |
| Decide Acceptance | Command | `acceptance.decide`, Project | CONDITIONAL | Separate decision; self-acceptance prohibited. |
| Read Acceptance | Query | Parent Input visibility + stage policy | READ_POLICY_GAP | Distinguish current effective from historical versions. |
| Recognize Contribution / create ContributionSource | Command | Approved recognition permission in ACL matrix; accepted basis and applicable rule | CONDITIONAL | No recognition from raw Input alone. Verify exact source command/permission before CI implementation. |
| Read Contribution / ContributionSource | Query | Contribution visibility policy and Project scope | READ_POLICY_GAP | Preserve source lineage and supersession. |
| Create ContributionValuation | Command | `contribution.valuation.create` (confirm exact matrix entry), Project | CONDITIONAL | FULL profile + agreement requirement only; no generic approval workflow. |
| Read ContributionValuation | Query | Contribution visibility + valuation policy | READ_POLICY_GAP | Valuation is not an ownership share or payment. |
| Post LedgerEntry | Command | Approved Ledger posting basis in ACL matrix; recognized Contribution | CONDITIONAL | Append-only; do not expose raw Ledger write. |
| Correct Ledger | Command | `ledger.adjust` + LedgerCorrection protocol | CONDITIONAL | Mandatory reversal; immutable history; separate correction matrix. |
| Read Ledger / derived Balance | Query | `ledger.view` / explicit balance visibility | READ_POLICY_GAP | Balance derived; currency/units not mixed without rule. |

### 5.7 Governance

| Operation | Kind | Access basis / scope | Status | Notes |
|---|---|---|---|---|
| GovernancePolicy / GovernanceDecision / vote / quorum / rounds | Commands and Queries | Governance-specific permissions | DEFERRED | Full Governance/weighted voting is outside first MVP implementation. |
| Ordinary ProjectDecision | Commands and Queries | See §5.3 | READY_FOR_CI_CONTRACT | Remains in MVP; not a vote. |

## 6. First CI vertical slice recommendation

**First CI slice: ProjectDecision creation and independent read.** It consists of:
1. `project.decision.create` — create immutable decision and participant snapshot;
2. `project.decision.view` — read one/list within Project scope, with independently resolved access;
3. own-participant authorization guard contract for the future acknowledgement command, without mutating acknowledgement state yet.

The state-changing acknowledgement command and supersession are the next increments, after their transition/retry rules are made explicit. The existing status values alone do not define the full command contract.

Why this slice:
- the command names and permission codes are explicit in the ACL matrix;
- read and write permissions are separate;
- participant self-scope and Project isolation are testable;
- it is ordinary decision recording, not deferred Governance;
- it exercises Command and Query boundaries without implementing the entire contribution lifecycle.

This recommendation is a sequencing proposal, not a change to MVP scope or ACL. Before executable fixtures are added, confirm the current physical table/column contract and exact AuditEvent/idempotency semantics for ProjectDecision and ProjectDecisionParticipant.

## 7. Explicit blockers before further executable business fixtures

1. **Physical parity:** admitted subject scope is 56 entities; row-level column/key/FK/CHECK/index/trigger and command/write-path reconciliation is still open. SQLite presence does not establish Physical ER approval.
2. **ProjectDecision storage contract:** `UNIQUE(supersedes_decision_id)` in the MySQL column-spec document is explicitly conditional — only if a single linear successor chain is confirmed. The current SQLite omission is therefore not yet a proven parity defect. Keep the uniqueness rule open rather than forcing it into SQLite. Acknowledgement transitions and retry/idempotency semantics also need explicit definition.
3. **ACL seed:** role→permission grants are not to be guessed. Use the approved mapping only after verifying its current canonical seed matrix and validator.
4. **Query visibility:** several stage and Agreement/Evidence/Delegation read policies remain incomplete. Keep these queries deny-by-default until specified.
5. **Contribution pipeline:** implement only after command-specific permission, stage prerequisites, lock set, conflict checks, audit and idempotency are verified against the command matrix and domain specs.
6. **Allocation / correction closure:** do not infer allocation write semantics from generic Contribution operations; PD-12/PT-03 rules and concurrency evidence are required.
7. **MySQL:** SQLite CI cannot establish InnoDB lock/race safety. MySQL 8.4 two-session tests remain a separate later gate.

## 8. CI reference progress and next execution step

Added `tests/project_decision_command_query_contract_test.py` for the first slice: atomic creation of ProjectDecision + participant snapshot + AuditEvent, rejection of cross-Project participants with rollback, exact create permission, independent read permission and Project isolation. The test uses explicit in-memory fixture grants; it does not promote or assume the candidate role seed mapping.

The test deliberately does not implement acknowledgement mutation or supersession. Before those increments, define acknowledgement source/target transitions, whether same-outcome retry is idempotent, audit event semantics, and whether a predecessor may have more than one successor. The MySQL unique-successor note is conditional, not an approved invariant.

Do not add production handlers, DDL, migrations, or role seed assumptions.


## MCP delivery boundary

The transport and application boundary is specified in
`docs/MCP_SERVER_TRANSPORT_AND_APPLICATION_BOUNDARY_CONTRACT_2026-12-19.md`.

The contract selects Streamable HTTP over HTTPS for the initial remote server and keeps MCP as a thin delivery adapter over the fixed CommandEndpoint and QueryEndpoint registries. It does not select an identity provider, approve production tool exposure, or promote CI fixtures to production operations.

The initial production MCP tool allow-list remains empty until concrete operations have approved ACL/read policies, production persistence implementations, integration tests and explicit exposure approval. The in-process `MCPAdapterFixture` and CI ContributionInput command are not production MCP tools.
