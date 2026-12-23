# Contract and Economic Lifecycle Review Resolution

Status: implementation candidate; validation required through the SQLite CI workflows.
Baseline reviewed: `main` at `c2a98515a6e5521c040772e4f2cfd344e1e2ce9a`.
Scope: AgreementVersion, WorkItem/WorkLog, acceptance, CompensationObligation, ProjectIncomeEvent, repayment allocation, Settlement, Agreement closeout, and the contract MCP adapter.

## Domain decisions

### Compensation principal

`repayment_policies.principal` is the maximum aggregate principal that may be recognized under one AgreementVersion. It is not a per-obligation multiplier.

Each `compensation_obligation.create` command must supply the principal for the new obligation. The command validates that the amount is positive and that the sum of all obligations already created for that AgreementVersion plus the new amount does not exceed the version's repayment principal. SQLite also enforces the aggregate cap with an insert trigger, so direct persistence cannot bypass the invariant.

Separate AgreementVersions retain separate principal ceilings. A successor version does not rewrite or erase obligations already created under its predecessor.

### Superseded AgreementVersions

Publishing a fully confirmed successor marks the predecessor `SUPERSEDED`. This prevents creation of new WorkItems under the predecessor, but does not invalidate work already linked to it.

Existing WorkItems remain executable under their immutable AgreementVersion reference. WorkLog recording, verification, acceptance, recognition, obligation creation, and repayment allocation can finish against either a currently published version or its superseded predecessor. Repayment terms are read from the obligation's own version; a successor's policy does not replace them.

### Rejection

The Founder can reject verified contract work. Rejection creates an immutable current Acceptance decision with result `REJECTED`, marks the ContributionInput rejected, and cancels its active WorkLogs. WorkItems left with no active WorkLogs are marked `CANCELLED`; WorkItems with other active logs remain open for their remaining work.

Recognized Contributions cannot be rejected through this path; they must use the contribution correction lifecycle. Rejected work is not eligible for CompensationObligation creation.

### Closeout

An Agreement with no CompensationObligations can be closed if it has no unresolved WorkItems, pending Settlement confirmations, or unresolved repayment allocations. The absence of a recognized obligation is not itself a closeout failure.

### Income allocation

For one ProjectIncomeEvent:
- total allocations across all obligations cannot exceed positive net income (`income_amount - eligible_expenses`);
- allocations under one AgreementVersion cannot exceed that version's `allocation_rate` multiplied by the event's positive net income;
- each allocation also remains bounded by the obligation's unreserved outstanding principal.

This separates the event-wide cash ceiling from each version's rate ceiling. For example, a 50% version allocation followed by a 20% version allocation against the same event is valid when both their individual version caps and the event-wide net-income cap are respected.

## MCP and transport corrections

- `clm.work.list` now returns a dedicated Reviewer result shape (`review_materials`) as well as the Founder/Executor `work_items` shape.
- `clm.work.reject` exposes the Founder rejection path through the fixed MCP tool catalogue.
- The onboarding expiry DTO accepts canonical UTC timestamps rather than a double-escaped regular expression.
- The authenticated MCP wrapper exposes the underlying Starlette router so opt-in Evidence upload routes and their lifespan manager can be mounted alongside the onboarding claim route.
- Evidence filename headers support UTF-8 RFC 5987 percent-encoded values; UTF-8 names are no longer silently corrupted by Latin-1 decoding.

## Input validation and authority

Core command handlers validate canonical UTC instants for ProjectIncomeEvent and WorkLog timestamps before persistence. The MCP DTOs apply the same exact timestamp shape.

ProjectIncomeEvent registration requires an active Founder. A participant who also holds Project Manager retains Founder authority; Project Manager alone remains insufficient.

## Required regression coverage

- Two obligations split one AgreementVersion principal; an attempted over-allocation is rejected and the aggregate cannot exceed the policy principal.
- WorkItem created under an earlier AgreementVersion remains executable, recognizable, and repayable after a successor version is published; new WorkItems cannot be created under the superseded version.
- Terminated onboarding with no work or economic obligations can close out.
- Rejected WorkLog creates a REJECTED acceptance record, cancels active logs, and resolves an otherwise empty WorkItem.
- Different AgreementVersion allocation rates can share one income event without reusing the current obligation's rate as the event-wide cap.
- Reviewer MCP list output, onboarding expiry input, UTF-8 Evidence filenames, authenticated onboarding/upload route composition, Founder+Project Manager authority, and malformed timestamps have regression tests.

## Validation boundary

These changes target the canonical SQLite reference environment and its CI contracts. They do not create MySQL DDL or migrations, do not claim InnoDB concurrency validation, and do not authorize production MCP tool exposure. Production allow-lists and deployment approvals remain separate gates.
