# ContributionInput post-submission lifecycle E2E — 2026-12-20

## Completed path

The composed SQLite CI application now exercises:

1. `contribution_input.create_own` — immutable fact registration and audit;
2. `contribution_input.assign_rule` — explicit append-only assignment of a published, effective Project AgreementContributionRule;
3. `evidence.attach_own` — attach owner-owned Evidence and audit;
4. `contribution_input.verify` — independent reviewer VerificationRecord;
5. `acceptance.decide` — independent reviewer positive Acceptance;
6. `contribution.recognize` — Contribution and immutable ContributionSource.

The E2E no longer performs SQL UPDATE to inject a rule into ContributionInput.

## Assignment invariants

- Agreement and Input must belong to the same Project.
- Rule ContributionType must equal Input ContributionType.
- Agreement and AgreementVersion must be ACTIVE and the version effective at assignment time.
- The historical process profile must permit the rule's required measurement/valuation stages.
- A replacement is an append-only assignment with explicit supersedes ID and reason.
- Replacement is denied once MeasurementRecord, VerificationRecord, Acceptance, or ContributionSource downstream processing exists.
- Assignment and its AuditEvent are atomic.
- The ContributionInput row and its original values remain unchanged.

## Scope

SQLite CI/reference only. No production adapter, schema, MySQL or deployment changes. SQLite CI remains a reference environment, not a production concurrency guarantee.
