# Shared-result allocation lifecycle — implementation contract

Date: 2026-12-29
Branch: `review/closure-block-clm`
Finding: C6b

## Current verified repository state

The SQLite schema already contains `shared_result_allocations` and
`shared_result_allocation_lines`. Allocation headers are scoped to a Project,
WorkItem, AgreementVersion and AgreementContributionRule. Allocation lines are
scoped to a ProjectParticipant, ContributionInput and ContributionInputValue.

The schema has lifecycle states `DRAFT`, `CONFIRMED`, `SUPERSEDED` and
`WITHDRAWN`, a partial unique index limiting a WorkItem to one confirmed
allocation, and triggers enforcing the rule/dimension/source relationships and
immutability of confirmed history.

The Contribution recognition command already accepts
`shared_result_allocation_line_id`. It requires the source rule to enable
shared allocation, checks that the line is confirmed and matches the source
input, participant, value and rule, and enforces cumulative allocation caps
against both the source value and allocation line.

## Actual gap

The contract lifecycle application currently rejects shared allocation rules
in `CreateAgreementContributionRule` and rejects WorkItems containing such
rules in `CreateContractWorkItem`. The contract application registers no
commands for creating an allocation header, adding allocation lines, or
confirming an allocation.

Consequently, the existing schema and recognition support do not form an
end-to-end contract lifecycle. Removing either rejection alone would permit
work to enter a path for which no supported contract command can produce the
required confirmed allocation.

There is a second gap at obligation creation: `CreateCompensationObligation`
currently accepts a caller-supplied principal and source input IDs. It checks
that each source is accepted according to its rule, verified, logged and
recognized, but it does not derive or validate the obligation principal from
the confirmed allocation lines represented by those recognized sources.

## Required end-to-end contract

1. **Rule preparation.** A Founder may configure shared allocation only when
   both allocation dimension fields are present and consistent with the
   ContributionInputValue dimension used by the rule.
2. **Work registration.** WorkItem creation may proceed under a published rule
   that requires shared allocation, but completion/recognition cannot bypass
   the allocation lifecycle.
3. **Draft allocation.** A Founder creates an allocation header pinned to the
   exact WorkItem, AgreementVersion and AgreementContributionRule. Its unit
   must equal the rule's configured unit/currency. A superseding allocation
   must explicitly identify the previous allocation and use the next version.
4. **Allocation lines.** Each line identifies one participant's ContributionInput
   and one value belonging to that input. The input must belong to the same
   Project and participant, and be governed by the exact pinned rule. The
   value role and unit/currency must match the rule. Allocated values must be
   positive, exact decimals, and must not exceed the source value.
5. **Confirmation.** Confirmation is allowed only when the header has at least
   one valid line, line totals reconcile exactly to the header total, and the
   rule's `full_allocation_required` policy is satisfied. Confirmation freezes
   the allocation and its lines. A confirmed allocation is not edited in place;
   correction uses a superseding allocation.
6. **Recognition.** Every recognized source governed by a shared-allocation
   rule must cite its confirmed allocation line. Existing
   `RecognizeContribution` checks are retained; no fallback to unallocated
   source recognition is permitted.
7. **Obligation.** For shared-allocation sources, the economic amount must be
   derived from the recognized allocation values (and their pinned unit/
   currency), not supplied independently by the caller. The obligation must
   not exceed or duplicate the confirmed allocated amount. Multiple lines
   belonging to different participants must not be combined into one
   participant's obligation.
8. **Closeout.** Agreement close must continue to reject unresolved work,
   unsettled obligations, and any confirmed allocation whose recognized/
   obligated/settled disposition is incomplete.

## Implementation sequence

- Add repository write/read methods for allocation headers and lines, with
  explicit project-scoped reads and conditional state transitions.
- Add contract commands for allocation draft creation, line addition and
  confirmation; define lock plans that include the Project anchor, WorkItem,
  ContributionInput and ContributionInputValue resources.
- Add command permissions and audit events to the existing ACL and command
  catalog. Do not reuse a permission whose current semantics are narrower.
- Extend obligation-source facts to return the exact recognized source
  allocation lineage and its participant, value role, unit and amount.
- Derive shared-allocation obligation amounts from persisted recognized
  sources inside the same UnitOfWork. Reject mixed currencies/units and
  duplicate line consumption.
- Add a full lifecycle regression fixture, including invalid line ownership,
  mismatched rule/version, wrong dimension, over-allocation, incomplete
  allocation, supersession, duplicate recognition, participant separation,
  obligation derivation, repayment and closeout.

## Closure rule

C6b remains **OPEN** until the commands, ACL, persistence path, recognition
lineage and obligation derivation are implemented and the full SQLite
end-to-end regression passes. The existing schema smoke test is not evidence
of application-level closure. No MySQL DDL or MySQL test is part of this work.
