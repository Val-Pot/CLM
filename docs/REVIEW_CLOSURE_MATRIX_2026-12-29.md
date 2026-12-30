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
| C2-b | Existing SQLite databases receive corrected triggers safely and repeatably | VERIFY | Upgrade fixtures from pre-fix schema; rerun migration; verify trigger definitions and data preservation |
| C3 | Agreement close must reject any open WorkItem, including agreements with zero contribution obligations; closed agreement rejects new work | VERIFY | Open task + zero obligations; empty agreement close; work registration after close rejected |
| C4 | A second initial draft must not leave both versions unpublishable; existing legacy duplicate drafts must be recoverable | PARTIAL | New duplicate rejected; migration/recovery of legacy pair; first/selected draft remains publishable |
| C5 | Stale draft cannot publish; stale draft must not block creation of next valid version | PARTIAL | Publish v2 then reject v1; create v3 despite stale v1; preserve audit history |
| C6 | Rules can be prepared for an amendment and work can be registered under the amended version | VERIFY | Amendment rule creation; completeness check before confirmation/publication; work registration |
| C6a | Paid work with acceptance_required=false must have a valid obligation/settlement path or be rejected before work starts | VERIFY | Explicit policy decision plus tests for completion, recognition, obligation creation, and close |
| C6b | Shared-result allocation must be represented and carried through acceptance, recognition, and obligation creation | CLOSED | Implemented application lifecycle, MCP boundary, Founder-only explicit ACL approval, participant-separated obligation derivation, foreign-version input rejection, withdrawal/replacement and closeout checks. SQLite and targeted Actions passed on current HEAD f1e16cb. |
| C7 | Work started under an older version can complete all permitted lifecycle steps after amendment publication, or amendment is blocked until explicit disposition | PARTIAL | Matrix of amendment timing: before work, after log, after verification, after acceptance, after recognition; no stranded work |
| C8 | Rejected amendment (e.g. currency change) must not strand a draft and prevent a subsequent valid amendment | VERIFY | Explicit withdrawal, immutable audit reason, rejected-version history, and successful next-version publication must pass on current branch |
| C9 | Onboarding submission must be rejected unless a complete, hashable economic snapshot exists | VERIFY | Missing policy/rules rejected before status transition; valid complete snapshot reaches acceptance/activation on current branch |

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

- 2026-12-30: C8 implementation added on `review/closure-c8-c9-onboarding`: currency changes on an active Agreement are rejected while configuring the amendment, before party confirmation; the Founder can explicitly withdraw the latest unpublished version. The version remains in history with status `WITHDRAWN`, the withdrawal reason is written to the immutable audit event context, and a later version can be created and published. Regression covers original outstanding obligation, early currency rejection, withdrawal, audit reason, version numbering and successful replacement publication.
- 2026-12-30: C9 implementation added on `review/closure-c8-c9-onboarding`: onboarding submission now checks for a version repayment policy and at least one contribution rule, and constructs the canonical confirmation snapshot before changing the case to `AWAITING_ACCEPTANCE`. Regression covers missing policy/rules, missing policy after rules exist, unchanged case state on rejection, and successful submission once the economic snapshot is complete. Current-branch Actions evidence is pending.
