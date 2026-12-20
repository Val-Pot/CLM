# ContributionInput post-submission lifecycle E2E — 2026-12-20

## What is exercised

The test `tests/contribution_input_post_submission_lifecycle_e2e_test.py`
runs one composed SQLite CI application through:

1. `contribution_input.create_own` — registration and initial audit;
2. `evidence.attach_own` — attach owner-owned Evidence and audit;
3. `contribution_input.verify` — independent reviewer creates a positive VerificationRecord;
4. `acceptance.decide` — independent reviewer creates a positive Acceptance;
5. `contribution.recognize` — create Contribution and immutable ContributionSource.

It also checks that recognition is blocked before positive Acceptance and that
review record plus audit are atomic on audit failure.

## Explicit uncovered transition

The current `contribution_input.create_own` command inserts
`agreement_contribution_rule_id = NULL`. Recognition requires every source
ContributionInput to reference a valid Project-scoped
AgreementContributionRule. There is currently no command in this composed
surface to bind a submitted Input to an Agreement rule.

For that reason, this E2E fixture binds the rule with fixture SQL after
registration. The test verifies the composed downstream lifecycle, but it
does **not** claim a fully automated registration-to-recognition workflow.
A separate domain command and authorization policy are needed to close this
transition without trusting a client-supplied rule ID.

## Boundaries

SQLite CI/reference only. No production adapter, schema, MySQL or deployment
changes. The SQLite test is not a production concurrency guarantee.
