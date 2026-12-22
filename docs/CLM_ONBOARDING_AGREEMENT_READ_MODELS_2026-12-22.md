# CLM — Complete Project onboarding-to-settlement MCP reference block

**Date:** 2026-12-22  
**Target:** one integrated SQLite CI/reference block.  
**Status:** implemented; Python Command Layer CI and SQLite schema validation passed on the current PR head `fa99dd57462f1ed9c26f5d3f4e3a3e1261ab31d0`.

## Functional path

The block joins Project onboarding, Agreement lifecycle, execution and economic closeout into one scenario that crosses the authenticated MCP boundary and the real SQLite Core application.

1. Founder creates a Candidate and OnboardingCase.
2. Founder links the Candidate to an existing active Project User.
3. Founder creates a draft Agreement and assigns the Founder and Executor parties.
4. Founder creates the immutable draft AgreementVersion and configures the repayment policy and contribution rule.
5. Founder links the Agreement to the OnboardingCase and submits that exact version.
6. Founder and Executor independently confirm the exact AgreementVersion.
7. Founder activates the OnboardingCase. The application publishes the accepted version and creates exactly one ExecutionHandoff.
8. Executor records work against two WorkItems. Founder verifies, accepts and recognizes both results.
9. Founder creates a 1,000 TST obligation. Four income events each have 600 TST gross income and 100 TST eligible expenses; 50% of the 500 TST net amount is allocated to each Settlement.
10. Founder and Executor separately confirm each Settlement. Paid and outstanding totals are checked after each bilateral confirmation.
11. After full repayment, Founder requests termination, Executor confirms as the other party, and Founder performs guarded closeout. The Agreement and OnboardingCase become closed.

TST is a deterministic test unit, not a production currency.

## MCP surface

The CI-only fixed contract server now includes explicit tools for the OnboardingCase lifecycle:

- create Candidate and OnboardingCase;
- link Candidate to an existing User;
- link Agreement and submit an exact version;
- activate and create the ExecutionHandoff;
- withdraw, reject, cancel or expire a pre-activation case;
- request and confirm bilateral termination;
- close out a terminated case.

Every tool has a fixed Core command mapping and a strict input model. The client cannot select a Core command name or provide actor, role, grant or permission fields. Core remains responsible for authorization, domain invariants, transaction and audit behavior.

The existing read-only QueryEndpoint work is included in this same branch: Candidate list, OnboardingCase list/detail with immutable event history, Agreement list/detail, exact-version confirmations and handoff projections. It remains Project-scoped and protected by the existing approved `project.view` query access path.

## ACL mapping

The onboarding commands reuse existing approved permission codes; no new permission code or role grant is introduced.

| Onboarding command | Existing permission |
|---|---|
| case create | `agreement.create` |
| candidate link, Agreement link, version submit, expire, reject, cancel | `agreement.edit_draft` |
| activate | `agreement.version.publish` |
| Candidate withdrawal, termination request and confirmation | `agreement.version.confirm` |
| guarded closeout | `agreement.close` |

The party-level handlers still enforce the linked Candidate User or exact AgreementParty, and termination confirmation must be performed by the other party. Closeout remains Founder-only and still calls the existing economic close guard. Production allow-lists remain empty.

## Acceptance evidence required

- Strict MCP tool schemas and exact fixed tool inventory.
- Authenticated MCP-to-Core E2E covering the entire path above.
- Independent SQLite persisted-record reconciliation for Candidate, case events, handoff, work, income, allocations, Settlements and confirmations.
- ACL matrix tests proving each onboarding operation maps to the intended existing permission and party restrictions.
- Read-model tests for Project scope, pagination, validation, immutable case history and Agreement version confirmations.
- Python Command Layer CI run #355 — SUCCESS (current head).\n- SQLite schema validation run #1184 — SUCCESS (current head).\n- Full Founder/Executor MCP lifecycle test passed, including Candidate linking, exact-version activation/handoff, two WorkItems, four bilateral repayments and guarded closeout.

## Boundaries

- CI/reference MCP only; this does not publish production business tools.
- No production identity provider or OAuth issuer is selected.
- No new ACL grants are approved or activated.
- SQLite only. No MySQL DDL, migrations or engine tests.
- No merge into `main` without separate approval.
