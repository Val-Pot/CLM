# C8 and C9 — Agreement amendment recovery and onboarding submission gate

Date: 2026-12-30
Branch: review/c8-c9-onboarding-closure
Base: review/closure-block-clm (C6b)

## C8 — Withdraw a rejected unpublished amendment

A failed publication does not mean the draft can be silently edited or deleted. The draft may already have bilateral confirmations, and those confirmations must remain attributable to the exact version and snapshot that the parties accepted.

The new command `agreement.version.withdraw_draft` provides an explicit terminal disposition for the current latest draft of an ACTIVE Agreement:

- only an Agreement Founder party may invoke it;
- the caller supplies a non-empty reason;
- only the latest version in DRAFT status can be withdrawn;
- a version currently submitted by an onboarding case in AWAITING_ACCEPTANCE cannot be withdrawn through this command;
- the version row and all confirmation records are retained; only its lifecycle status changes to WITHDRAWN;
- the command is transactional and audited through the existing Core command pipeline;
- once withdrawn, the version no longer occupies the pending amendment slot, so the next version number can be created.

The command is exposed through the fixed MCP tool `clm.agreement.withdraw_draft_version`; transport cannot choose an arbitrary Core command.

The regression scenario publishes v1 in TST, creates v2 with TST terms, verifies that an attempted switch to USD is rejected by the early currency guard, confirms the still-valid v2 snapshot, withdraws v2, creates v3 in TST, obtains fresh confirmations and publishes v3. The test also checks that both v2 confirmations remain and that withdrawal changes its status rather than deleting historical data.

## C9 — Validate economics before onboarding submission

Submitting an AgreementVersion for bilateral acceptance must not move the onboarding case to AWAITING_ACCEPTANCE if the version cannot produce a complete economic snapshot.

Before changing the case state, `onboarding.case.submit_version` now verifies:

1. a version-scoped repayment policy exists;
2. repayment principal is positive;
3. at least one contribution rule exists;
4. the existing canonical structured-snapshot builder can hash the version's text, repayment policy and contribution rules.

If any condition fails, the command returns a domain invariant error before calling the repository status transition. The case therefore remains in NEGOTIATING or TERMS_READY and the current version pointer is unchanged. The user can complete the missing terms and submit again.

A regression verifies that a version with no repayment policy or contribution rule is rejected without changing the case state, then configures both and verifies the transition to AWAITING_ACCEPTANCE. The existing bilateral activation E2E remains the downstream acceptance test.

## Scope and constraints

- SQLite is the validation engine.
- No MySQL DDL, migrations or tests are added or run.
- No change to main; this branch is based on the C6b review branch.
- C8 and C9 remain VERIFY until the new branch's CI checks pass.