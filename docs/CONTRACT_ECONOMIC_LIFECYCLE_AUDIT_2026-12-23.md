# Contract and Economic Lifecycle Audit

**Audit baseline:** `main` at `c2a98515a6e5521c040772e4f2cfd344e1e2ce9a`  
**Previous review baseline:** `cdf6269d8556ea6142eb082334cae2bb0edfd441`  
**Scope:** current contract and economic lifecycle, including PR #65, PR #67 and subsequent hardening in PR #69.  
**Boundary:** source-level audit of the SQLite reference implementation. No MySQL DDL, migrations, MySQL tests, production MCP publication, or changes to `main`.

## 1. Baseline and included changes

The current `main` baseline is the merge commit for PR #69. The previously stated `46264a79b8ec5e4585ecf5cdc02ff0873eea2465` is the base SHA of PR #69, not the current `main` head.

| PR | Merge commit | Scope relevant to this audit |
|---|---|---|
| #65 | `8dda58ab3883a3eadeca1c7e26b7c38817acc784` | Measurement, Verification and Acceptance process; current-stage gates and correction guards |
| #67 | `c47708419c8ce18f07b53c43547df992f7be3d6e` | MCP-to-SQLite E2E and business/catalog DTO coverage |
| #69 | `c2a98515a6e5521c040772e4f2cfd344e1e2ce9a` | Nested Project reference isolation across contract, review, recognition and query paths |

PR #67 is not part of the remediation scope as an independent workstream. Its tests and integration effects are included as existing baseline. PR #65 is explicitly included.

## 2. Confirmed findings

### CLM-ECO-001 — Multiple full-principal obligations can be created for one agreement version

**Status:** CONFIRMED  
**Severity:** Critical financial-integrity risk.

`CreateCompensationObligation` creates a new obligation using the complete `repayment_policies.principal` each time it is called. The command validates source inputs but does not check whether an obligation already exists for the same AgreementVersion (or whether the policy principal has already been committed to another obligation).

The schema makes `obligation_sources.contribution_input_id` unique, so the exact same input cannot be attached to two obligations. That does not prevent a second obligation for the same version and executor using a different set of accepted and recognized inputs. `compensation_obligations` has no uniqueness constraint on AgreementVersion/executor.

**Impact:** total obligations may exceed the principal agreed in the version's single repayment policy.

**Required remediation:** make the economic meaning explicit and enforce it transactionally. Recommended default: one obligation per AgreementVersion, with all accepted/recognized sources accumulated before obligation creation or represented by one obligation. If multiple executor obligations are intended, the model must explicitly split the policy principal between executors; it must not copy the full principal into every obligation.

**Required tests:** repeated creation with disjoint sources; repeated creation with the same sources; multiple executors; transaction rollback if source linking fails.

### CLM-ECO-002 — Superseding an AgreementVersion blocks the existing obligation's repayment lifecycle

**Status:** CONFIRMED  
**Severity:** Critical contractual-integrity risk.

Publishing a successor version changes the previous version's status from `PUBLISHED` to `SUPERSEDED`. However:

- obligation creation requires the version status to be `PUBLISHED`;
- repayment allocation also requires the obligation's version status to be `PUBLISHED`;
- the old repayment policy is immutable and remains attached to the old version;
- existing obligations remain visible and are included in the agreement close guard.

**Impact:** an already-created obligation can become impossible to repay after an amendment is published. Recognized work not yet converted into an obligation can also become stranded when its governing version is superseded.

**Required remediation:** distinguish the version governing the work/obligation from the version currently governing future work. Preserve the ability to recognize and settle rights accrued under a superseded version, using that version's immutable policy. New work must use the new published version. Add explicit tests for both pre-existing and not-yet-created obligations across amendment publication.

### CLM-ECO-003 — Income-event allocation mixes policy-specific caps with aggregate prior allocations

**Status:** CONFIRMED IMPLEMENTATION; ECONOMIC SEMANTICS REQUIRE DECISION  
**Severity:** High.

The SQLite adapter calculates an allocation using the current obligation's policy rate and the income event, while passing the sum of all prior allocations for that income event as `already_allocated`. It then also caps against the obligation's outstanding principal and its pending reservations.

This combines a policy-specific repayment rate with a project/income-event-wide accumulated amount. With multiple obligations governed by different AgreementVersions/policies, the meaning of the resulting cap is unclear and can suppress a valid obligation's allocation.

**Required remediation:** define whether `allocation_rate` means (a) a per-obligation entitlement against net operating income, or (b) a shared project-wide repayment pool. Then encode the rule explicitly, including the aggregate cap and deterministic allocation order. Do not silently treat rates from different AgreementVersions as interchangeable.

**Required tests:** two obligations with equal rates; two obligations with different rates; old and new AgreementVersions; one income event allocated more than once; pending and paid settlements.

### CLM-ECO-004 — Project Founder who also has Project Manager role is denied income registration

**Status:** CONFIRMED  
**Severity:** High authorization correctness.

`RecordProjectIncome` denies when the actor is a Project Manager **or** is not a Project Founder. This rejects a user who legitimately holds both roles, even though the error text and intended permission say that an active Project Founder may register income.

**Required remediation:** authorize by the required Founder role, not by the absence of a Manager role. Keep Project Manager-only denial.

**Required tests:** Founder only; Project Manager only; Founder + Project Manager; inactive Founder; non-member.

### CLM-ECO-005 — Reviewer work-list response does not match its MCP DTO

**Status:** CONFIRMED  
**Severity:** High availability / reviewer workflow.

The contract work query returns a `review_materials` payload for an assigned Reviewer. The MCP adapter maps every `contract.work.list` result to `WorkListResult`, whose strict schema only declares `work_items`.

**Impact:** the reviewer query cannot be represented by the current DTO and fails strict response validation.

**Required remediation:** add a distinct Reviewer response DTO (or a properly discriminated result union) and map the two read models explicitly. Keep Reviewer data restricted to exact assigned ContributionInputs.

**Required tests:** assigned Reviewer receives only review materials; unassigned Reviewer is denied/empty according to the intended contract; Founder and Executor continue receiving work items; DTO rejects mixed or extra fields.

### CLM-API-001 — Onboarding expiry timestamp pattern rejects canonical UTC timestamps

**Status:** CONFIRMED  
**Severity:** Medium.

The `expires_at` Pydantic pattern contains over-escaped digit and decimal escapes. A canonical value such as `2026-12-23T10:20:30.123456Z` does not match the pattern, although the command-layer validator expects that canonical UTC form.

**Required remediation:** correct the regex and test valid/invalid calendar values at the API boundary. Prefer shared strict timestamp parsing so MCP and Command Layer accept the same format.

### CLM-API-002 — Timestamp fields are length-checked but not consistently parsed

**Status:** CONFIRMED  
**Severity:** Medium.

Some contract command fields, including work-log and income-event timestamps, are validated as non-empty text with a maximum length rather than parsed as canonical UTC timestamps. The SQLite schema stores these fields as text.

**Required remediation:** centralize timestamp validation and apply it consistently to MCP DTOs and command handlers. Reject impossible dates, invalid offsets, and malformed fractional seconds.

### CLM-LIFE-001 — Agreement closure requires at least one compensation obligation

**Status:** CONFIRMED IMPLEMENTATION; BUSINESS RULE REQUIRES DECISION  
**Severity:** Medium.

The close command rejects an Agreement with no recognized compensation obligations. This prevents closing a contract that was terminated or cancelled before any compensable work was recognized, even if there are no open WorkItems, pending settlements, or unresolved allocations.

**Required remediation:** decide whether zero-obligation closure is valid. Recommended default: permit closure when all work and economic closeout guards are satisfied, including the zero-obligation case. Preserve explicit termination/closeout audit events and do not manufacture a zero-value obligation.

## 3. PR #65 and PR #67 integration assessment

PR #65 is not absent from the current implementation. Contract-specific acceptance delegates to the shared acceptance handler, and that handler requires a current positive Verification. The current contract obligation source checks also require accepted/verified work and recognition facts.

PR #67 provides a full MCP-to-SQLite contract scenario with four bilateral repayments, but the scenario creates one CompensationObligation. It therefore does not cover the multiple-obligation/full-principal defect, amendment after obligation creation, or mixed-policy allocation described above.

The current contract E2E suite also lacks targeted tests for:
- Founder + Project Manager registering income;
- Reviewer MCP DTO response mapping;
- canonical `expires_at` validation;
- superseded-version repayment;
- a contract that closes with no compensation obligation;
- multiple obligations against one repayment policy.

## 4. Remediation sequence — one integrated functional block

Do not split these into isolated PRs. The remediation block must include:

1. Economic model and invariants for policy principal, obligation cardinality, source ownership, repayment pool and version supersession.
2. Command handlers and domain ports for obligation creation, income registration, repayment allocation, settlement and closeout.
3. SQLite repository implementation and schema constraints/triggers.
4. MCP request/response DTOs for onboarding expiry and Reviewer work queries.
5. Shared timestamp validation.
6. ACL and authorization tests for Founder, Executor, Reviewer and Project Manager combinations.
7. End-to-end tests spanning original version, amendment, accepted work, obligation, multiple income events, bilateral settlements and closeout.
8. Updated lifecycle documentation and CI coverage.

## 5. Execution boundary

- Base branch: `main` at `c2a98515a6e5521c040772e4f2cfd344e1e2ce9a`.
- Work branch: `audit/contract-economic-lifecycle`.
- SQLite remains the only implementation/test engine in this block.
- Do not create MySQL DDL, migrations, or MySQL workflows.
- Do not publish production MCP tools.
- Do not merge to `main` until the integrated block and its CI have passed.
- Keep PR #67's already-merged scope unchanged.


## 6. Confirmed economic decisions

The following decisions were confirmed by the product owner after the source-level audit:

1. **Agreement principal is a single total per AgreementVersion.** It is not copied in full into each executor's obligation. Where multiple executors are entitled to compensation, their obligation amounts must be explicit allocations of the version's total principal. The sum of obligations sourced from one version must never exceed that version's principal.
2. **Repayment allocation rate is a shared project-level policy.** It defines the maximum share of positive project operating income that can be reserved for repayment of all outstanding compensation obligations. It is not independently available to each obligation or AgreementVersion.
3. **One income event has one aggregate repayment ceiling.** The sum of all allocations against that event must not exceed positive operating income multiplied by the effective project-level rate. Pending reservations count against the ceiling; confirmation of settlement changes settlement state but does not create additional capacity in the same income event.
4. **Allocation must be deterministic.** The implementation must define and test a stable ordering for eligible obligations (including obligations under superseded AgreementVersions). The ordering must not depend on query-plan or insertion-order accidents.
5. **AgreementVersion remains the source of contractual principal and executor entitlements.** Project-level repayment policy controls only the shared cash-flow ceiling. Publishing a successor AgreementVersion must not rewrite or invalidate accrued obligations under an earlier version.

### Consequences for the integrated implementation

- Move the effective repayment rate out of per-version repayment policy and into a project-scoped repayment policy/configuration with explicit lifecycle and audit history.
- Enforce the per-version principal ceiling transactionally across all obligations and executors.
- Enforce the shared income-event ceiling transactionally across all allocations, regardless of obligation version.
- Keep obligation and allocation records linked to their original AgreementVersion and preserve settlement eligibility after supersession.
- Add migration-free SQLite schema/test-fixture changes only; no MySQL DDL or migration work is authorized in this block.
- Add tests for multiple executors sharing one version principal, multiple versions sharing one project repayment pool, differing historical rates, pending reservations, deterministic ordering, and superseded-version obligations.

These decisions supersede the open economic-semantics questions in CLM-ECO-001 and CLM-ECO-003 above.

## 7. Implementation status — project/version policy split

The implementation branch now separates the two economic records:

- `repayment_policies` stores only the immutable currency and total principal for one AgreementVersion. It no longer stores an allocation rate.
- `project_repayment_policy_versions` stores the immutable project-wide rate history per currency.
- `income_event_repayment_policy_snapshots` records the exact project policy version and rate applied when an income event is registered.
- `contract.repayment_policy.configure` configures AgreementVersion principal and remains restricted to the Agreement Founder party.
- `project.repayment_policy.configure` creates a new project policy version and is restricted to an active Project Founder. It reuses the already-approved Founder-only permission grant; it does not introduce a platform Founder role.
- Configuring or amending AgreementVersion principal no longer creates, changes, or versions the project repayment policy.
- Each income event uses the policy snapshot captured at registration. Later project policy changes apply only to later income events.

This is the SQLite reference implementation only. The CI suite is the executable verification gate; MySQL DDL, migrations, concurrency claims and production MCP publication remain out of scope.
