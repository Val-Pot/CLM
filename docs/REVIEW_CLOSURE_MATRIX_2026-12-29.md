# Consolidated review closure matrix — CLM

Date: 2026-12-29

Scope: findings from the four review reports dated 2026-12-28/29. This file is a closure ledger, not a claim that the findings are fixed. A finding is closed only when its acceptance scenario is present, passes on the current branch, and any relevant upgrade path is covered.

## Status vocabulary

- OPEN — a reproduced defect or an explicit unresolved acceptance case remains.
- PARTIAL — one or more variants pass, but the finding's full acceptance criteria do not.
- VERIFY — reports show a fix, but current-branch evidence or upgrade coverage is missing.
- CLOSED — current-branch implementation and regression evidence cover the complete acceptance criteria.

## CLM findings

| ID | Finding / acceptance scope | Current status | Required closure evidence |
|---|---|---|---|
| C1-a | Structured contract terms (principal, currency, contribution rules) must be fixed before consent; no post-consent mutation may publish under old consent | VERIFY | Test amount/rules mutation before and between party confirmations; stale snapshot must reject; both parties reconfirm exact structured snapshot |
| C1-b | Agreement summary fields and snapshot_hash must derive from one consistent SQLite read snapshot | VERIFY | Deterministic two-connection WAL interleaving test; summary and hash from one read transaction/snapshot |
| C2-a | Exact final-cent payment and reserve arithmetic | VERIFY | Exact last-cent settlement, overpayment by 0.01 rejection, reserve ordering and boundary/overflow tests |
| C2-b | Existing SQLite databases receive corrected triggers safely and repeatably | CLOSED | Pre-fix schema fixture upgrades; legacy triggers replaced; composite key and reconfirmation table repaired; schema replay and FK check pass; representative pre-existing user row remains unchanged in upgraded DB and safety backup; rerun is a no-op. PR #118 run 52735387338 passed. |
| C3 | Agreement close must reject any open WorkItem, including agreements with zero contribution obligations; closed agreement rejects new work | CLOSED | Existing open-item/no-debt closeout test; empty published Agreement close with zero obligations; post-close WorkItem creation rejected. All passed on main-equivalent HEAD `3a01d5d` in run 52732790291. |
| C4 | A second initial draft must not leave both versions unpublishable; existing legacy duplicate drafts must be recoverable | PARTIAL | New duplicate rejected; migration/recovery of legacy pair; first/selected draft remains publishable |
| C5 | Stale draft cannot publish; stale draft must not block creation of next valid version | PARTIAL | Publish v2 then reject v1; create v3 despite stale v1; preserve audit history |
| C6 | Rules can be prepared for an amendment and work can be registered under the amended version | VERIFY | Amendment rule creation; completeness check before confirmation/publication; work registration |
| C6a | Paid work with acceptance_required=false must have a valid obligation/settlement path or be rejected before work starts | VERIFY | Explicit policy decision plus tests for completion, recognition, obligation creation, and close |
| C6b | Shared-result allocation must be represented and carried through acceptance, recognition, and obligation creation | CLOSED | Implemented application lifecycle, MCP boundary, Founder-only explicit ACL approval, participant-separated obligation derivation, foreign-version input rejection, withdrawal/replacement and closeout checks. SQLite and targeted Actions passed on current HEAD f1e16cb. |
| C7 | Work started under an older version can complete all permitted lifecycle steps after amendment publication, or amendment is blocked until explicit disposition | CLOSED | Regression matrix covers amendment after LOGGED, VERIFIED, ACCEPTED and RECOGNIZED; each path completes and obligation remains pinned to the original AgreementVersion. Existing before/after amendment paths also pass. Run 52732790291 passed. |
| C8 | Rejected amendment (e.g. currency change) must not strand a draft and prevent a subsequent valid amendment | VERIFY | Explicit Founder withdrawal of the current unpublished draft; preserve version and confirmation history; create and publish the next valid amendment; verify Core and MCP paths |
| C9 | Onboarding submission must be rejected unless a complete, hashable economic snapshot exists | VERIFY | Submit without repayment policy/rules rejected before status transition; valid complete snapshot advances to AWAITING_ACCEPTANCE; full activation path remains covered by existing E2E |

## Execution constraints

- SQLite remains the active test engine for this work.
- Do not create MySQL DDL/migrations or run MySQL tests.
- Do not merge to main.
- Group fixes into a complete functional block and keep the full regression matrix in this repository.
- No finding is closed solely because a CI workflow is green or a similarly named test passes.

## Work started on 2026-12-29

- SQLiteReadOnlySession.open() now begins a read transaction before installing the read-only authorizer, pinning subsequent SELECTs to one SQLite WAL snapshot.
- Added tests/test_sqlite_read_snapshot.py, a deterministic two-connection WAL regression test.
- Obligation source validation now reads the rule's acceptance_required policy and requires one accepted record only when that policy is enabled; otherwise zero acceptance records are expected.
- Extended tests/review/check_lifecycle.py::test_c6_optional_acceptance_has_a_complete_work_path to require successful obligation creation.
- Inspected the existing shared-allocation schema and Contribution recognition path. Added docs/CLM_SHARED_RESULT_ALLOCATION_LIFECYCLE_2026-12-29.md to specify the missing contract commands, ACL/audit, and obligation derivation; C6b remained OPEN because no application-level allocation lifecycle existed yet.
- These changes are VERIFY, not CLOSED: the complete CLM test suite has not yet been run on this branch.
- 2026-12-29: C6b repository foundation added on review/closure-block-clm: WorkRepository port and SQLite adapter now support allocation header/line persistence, version lookup, confirmation and supersession. C6b remained OPEN pending application commands, permission/ACL treatment, amount derivation, closeout enforcement and end-to-end SQLite regression coverage.
- 2026-12-29: C6b application implementation advanced on review/closure-block-clm: dedicated allocation commands, project-pinned SQLite persistence, participant/source/value checks, full-allocation confirmation, supersession guard, WorkItem completion guard, draft-allocation closeout guard, and shared-allocation obligation derivation were added. Regression cases cover the happy path, supersession before recognition, participant mismatch and incomplete full allocation. C6b remained OPEN: no full SQLite run or latest-commit Actions result was verified, and the new Founder ACL grant remained candidate pending explicit approval.
- 2026-12-29: C6b follow-up tightened the economic end state: obligations now derive from active recognized source amounts (not merely planned line values), each line must be fully recognized before obligation creation, and Agreement close rejects confirmed allocation lines that are not fully recognized and linked to an obligation for the same participant and AgreementVersion. Added source-over-allocation and pre-obligation closeout regressions. These changes remained unverified by a full SQLite run; C6b stayed OPEN.
- 2026-12-29: C6b lifecycle completed with explicit draft/current-confirmed withdrawal when no recognized work consumes the allocation. Rejected drafts can be withdrawn and replaced by a new version; a consumed confirmed allocation cannot be withdrawn or superseded. Added the withdrawal/replacement regression and registered the fourth command under the dedicated candidate ACL permission. C6b remained OPEN pending full SQLite execution and Founder approval of the new ACL grant.
- 2026-12-29: The primary C6b regression path was extended through income allocation, settlement confirmation and Agreement closeout. It also checks an allocation rule outside the WorkItem's pinned AgreementVersion is rejected. A two-Executor regression checks participant-separated recognition and exact obligation derivation; a dedicated negative regression rejects a ContributionInput governed by a rule from another AgreementVersion.
- 2026-12-29: Founder approved the exact shared_result_allocation.manage / FOUNDER / EXPLICIT tuple. The canonical approved_grants register records that decision; the extension's source row remains candidate-only and becomes effective only through the exact register match. Contributor and Reviewer receive no grant.
- 2026-12-29: C6b closure evidence on HEAD f1e16cb80ac7e2e4ac1354df7d4ec3d1028b931f: SQLite schema validation run 52623955656 succeeded, including pr-smoke and the CLM contract lifecycle re-review scenarios. Python Command Layer CI harness run 52623955669 succeeded, including command-layer-contract, windows-mcp-targeted-tests, and ppam-bridge-review. Full-regression jobs were skipped by the PR workflow policy; no full-regression result is claimed.

- 2026-12-30: C8 implementation added on `review/c8-c9-onboarding-closure`: Founder can explicitly withdraw the current unpublished amendment draft with a required reason. The AgreementVersion row and prior confirmations remain as history; status becomes WITHDRAWN and the next version number can be created. The operation is exposed as a fixed MCP tool. Regression covers currency-change publication rejection, withdrawal, corrected v3 publication and MCP mapping. Status VERIFY pending Actions.
- 2026-12-30: C9 submission gate added: onboarding version submission now validates the immutable economic snapshot before changing case status. A repayment policy and at least one contribution rule are required; incomplete submissions leave the case in its prior state. Regression covers rejection with no policy/rules and successful submission after completing both. Status VERIFY pending Actions.
- 2026-12-30: PR #114 added three SQLite lifecycle regressions: C3 rejects WorkItem creation after Agreement close; C4 withdraws a legacy duplicate draft while preserving its row/history and publishes a successor; C7 completes recognition and creates an obligation for work logged against the original AgreementVersion after amendment publication. PR head `18dba5c3ff47afa3d9b369ea7deba150e75b635e` passed Python Command Layer CI harness run 52726758080: command-layer-contract, ppam-bridge-review and windows-mcp-targeted-tests all succeeded; windows-mcp-full-regression was skipped by workflow policy. PR #114 was merged as `b12303078af0e79afe1c6bd9fccb011498bddce5`; no workflow run was returned for the merge commit. These cases strengthen evidence but do not close C3/C4/C7: C3's empty-agreement close case and C7's post-verification/post-acceptance/post-recognition timing matrix remain outstanding; C4's full upgrade/recovery acceptance remains partial. Statuses intentionally unchanged.


- 2026-12-30: PR #116 completed the C3/C4/C7 lifecycle regression block. The final head `3a01d5db8e5e942e00a761e57dce1f9a28f96e6b` passed Python Command Layer CI harness run 52732790291: command-layer-contract, ppam-bridge-review and windows-mcp-targeted-tests all succeeded; windows-mcp-full-regression was skipped by workflow policy. PR #116 was merged as `74dd475caefb6520875d6d7819c40e2e924ba485` and that exact SHA is main HEAD. C3 and C7 are CLOSED based on the acceptance cases above. C4 remains PARTIAL: legacy duplicate recovery, preservation of predecessor terms/rules/history and successor publication pass, but the full pre-fix database upgrade/data-preservation path has not yet been demonstrated. C1, C2, C5, C6, C6a, C8 and C9 remain VERIFY until their complete acceptance/upgrade criteria are explicitly reconciled; a green general workflow alone does not close them.


- 2026-12-30: C2-b migration data-preservation acceptance completed in PR #118. Added a representative legacy `users` row to the pre-upgrade fixture and verified the exact row survives both the upgraded database and the pre-migration SQLite backup. The existing migration test also passed legacy trigger replacement, composite parent-key repair, reconfirmation-table creation, schema replay, foreign-key integrity and idempotent rerun. Added `tests/sqlite_money_trigger_migration_test.py` to the SQLite schema workflow path filters so changes to this test actually trigger the `pr-smoke` job that executes it. Run 52735387338 passed `pr-smoke` in full; `full-regression` was skipped by policy. PR #118 merged as `e460747922474d30b71cf745c4aff46e046906e7`. C2-b is CLOSED for the documented migration acceptance scope.
