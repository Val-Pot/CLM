# CLM — Recognition and Valuation CI command audit

**Date:** 2026-12-20  
**Scope:** SQLite CI reference only.  
**Status:** Shared Command Layer handlers and contract tests added for Contribution recognition and ContributionValuation create/withdraw operations.

## 1. Existing checks retained

This work does not replace or duplicate the existing physical checks. The repository already contains:
- Contribution / ContributionSource / ContributionValuation schema and relational constraints;
- immutable payload and lifecycle-status checks;
- direct-successor lineage checks for Contribution and Valuation;
- review dependency closure across ContributionSource siblings, Valuation and LedgerCorrection legs;
- PT-03 typed lock closure checks.

The existing schema and review-closure tests remain unchanged.

## 2. New shared Command Layer references

Added `tools/command_layer/contribution_recognition.py`.

### `contribution.recognize`

- Requires the exact `contribution.recognize` permission through the shared CommandDispatcher.
- Rejects delegated execution in this CI reference.
- Accepts an explicit source set; derives Project, ProjectParticipant and ContributionType from the source Inputs.
- Requires every source to have a Project-scoped AgreementContributionRule.
- Requires all sources to share one ProjectParticipant and ContributionType.
- Enforces current positive Acceptance when the rule requires it.
- Enforces a current MeasurementRecord when the rule requires it.
- Checks that each selected InputValue belongs to its Input and that allocation unit/currency matches.
- Enforces non-negative source values, positive partial allocations, and exact Decimal cumulative caps without SQLite REAL/NUMERIC arithmetic.
- Enforces confirmed SharedResultAllocationLine matching and the independent line cap when the rule requires shared allocation.
- Creates Contribution and its complete immutable ContributionSource set in one UnitOfWork.
- Revisions require an explicit current Contribution successor target with the same Project, ProjectParticipant and ContributionType; the prior row becomes SUPERSEDED in the same transaction.
- Withdrawal requires a reason and changes only an ACTIVE Contribution to WITHDRAWN.

### `valuation.create`

- Requires the exact `valuation.create` permission through the shared CommandDispatcher.
- Rejects delegated execution in this CI reference.
- Requires an ACTIVE Contribution with source Inputs.
- Checks every source Input's historical ProfileAssignment; every source must resolve to FULL.
- Revalidates persisted source ancestry before valuation: every source Input must match the Contribution's Project, participant and ContributionType; its AgreementContributionRule must match the Input type and belong to the same Project; its historical ProfileVersion must also belong to that Project. This is necessary because the SQLite physical derivative's ContributionSource foreign keys are single-column and do not themselves enforce Project equality.
- Checks that all source AgreementContributionRules agree on `valuation_required`, and that the agreed value is true. The CI reference does not infer optional/voluntary valuation where the rule does not require it.
- Validates an optional AgreementVersion against the current Project. The physical specification does not require equality with the source rules' AgreementVersion; the atomic `contribution.recognize.initial_valuation` path has its own stricter common-source-version rule.
- Stores amount as a decimal string and validates it with Python Decimal; no floating-point arithmetic is used.
- Revision requires an explicit current valuation from the same Contribution or its immediately superseded Contribution and preserves currency/unit and valuation basis.
- A changed currency/unit or valuation basis starts a separate series without a supersedes link.
- Withdrawal requires a reason and changes only an ACTIVE valuation to WITHDRAWN.

Both command families append AuditEvent in the same UnitOfWork as their domain changes. Audit failure rolls back the complete operation.

## 3. CI test coverage

Added `tests/contribution_recognition_command_contract_test.py` and a dedicated workflow step.

Coverage includes:
- exact permission denial;
- source eligibility and required Acceptance / Measurement;
- same ProjectParticipant and ContributionType;
- InputValue ownership and unit matching;
- exact cumulative allocation cap;
- Contribution supersession and preserved source history;
- withdrawal;
- historical FULL profile requirement;
- valuation-required rule enforcement;
- valuation supersession and immutable basis/unit;
- separate valuation series when basis or currency/unit changes;
- audit failure rollback.

## 4. Explicit boundaries and remaining work

This is a SQLite CI command reference, not production wiring.

Not included:
- MySQL/InnoDB serialization proof or production lock adapters;
- production command registration or MCP allow-list;
- production API / transport endpoints;
- automatic Contribution-to-Ledger posting;
- LedgerEntry or LedgerCorrection mutation;
- final PT-02 numeric precision/range approval;
- a general-purpose Contribution/Valuation query/read model;
- production ACL adapter and delegation policy wiring.

The recognition command deliberately does not create LedgerEntry rows. Ledger posting remains a separate stage and must not be implemented as generic caller-supplied ledger payload.

## 5. Interpretation

The previous SQLite physical checks remain evidence for schema, immutability, lineage and dependency closure. This new stage adds the missing shared-pipeline command contracts for Recognition and Valuation. A passing CI workflow proves only these SQLite CI reference contracts; it does not prove MySQL runtime behavior or production readiness.
