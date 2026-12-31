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
`WITHDRAWN`, a partial unique index limiting each WorkItem and pinned ContributionRule to
one confirmed allocation, and version uniqueness scoped by the same WorkItem/rule
pair. Multiple independent shared-allocation rules may therefore have active
allocation chains on one WorkItem. Triggers enforce the rule/dimension/source
relationships and immutability of confirmed history.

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


## Implementation now present on the review branch

The following application path has been added after the initial gap analysis:

- Shared-allocation rules may be created in an AgreementVersion draft.
- WorkItems may be created under a published version containing multiple shared-allocation rules. Each allocation chain is pinned to its exact WorkItem and ContributionRule; the schema and application enforce at most one current confirmed allocation per WorkItem/rule pair, not per WorkItem globally.
- A Founder can create a draft allocation pinned to the WorkItem's originating AgreementVersion and rule, add participant/input/value lines, confirm it, or withdraw a draft/current confirmed allocation that has not been consumed by recognized work. A withdrawn draft can be replaced with a new allocation version without superseding a nonexistent confirmed allocation.
- Line creation checks that the input was logged on the exact WorkItem by the same participant, that its rule/value role/dimension match, and that the positive allocated amount does not exceed the source value.
- Confirmation checks line presence, exact decimal totals, the full-allocation policy, source caps and replacement provenance. Replacements supersede the previous confirmed allocation in the same UnitOfWork. A confirmed allocation already consumed by recognized work cannot be superseded.
- WorkItem completion now requires a confirmed allocation when its pinned rule requires one. Agreement close rejects draft shared-result allocations.
- Shared-result obligation creation derives principal from active recognized source values for the named Executor, requires each confirmed line to be fully recognized, and requires the supplied compatibility amount to match the derived amount. This currently supports allocations whose dimension is the Agreement repayment currency; non-currency allocations require an explicit valuation/conversion contract and are rejected for monetary obligation creation.
- The new commands use a dedicated shared_result_allocation.manage permission in the economic ACL extension. Its Founder/EXPLICIT mapping remains candidate in the source extension and is activated only by the exact Founder-approved tuple in the canonical base manifest approval register. No Contributor or Reviewer grant is present. Line-add locking includes the ContributionInput and ContributionInputValue resource locks; the Project anchor serializes WorkItem/allocation lifecycle changes because WorkItem and allocation are not currently lock resource types in the global lock catalogue. The protected pilot test harness grants the command permission explicitly for regression tests.

The end-to-end regression now exercises draft rule creation, WorkItem logging, allocation creation, line creation, confirmation, withdrawal/replacement, pre-recognition supersession, recognition against the replacement line, WorkItem completion, obligation derivation, repayment and Agreement closeout. A dedicated negative case seeds an input governed by a different AgreementVersion rule, links its WorkLog to the original WorkItem, and verifies that line addition rejects the foreign-version provenance. Negative coverage rejects an unpinned rule, participant mismatch, source over-allocation, dimension mismatch, incomplete full allocation, supersession/withdrawal after recognition, and checks withdrawal/replacement recovery.

## Remaining closure requirements

C6b remains **OPEN** until the branch's SQLite test suite has been run and its results inspected. The GitHub connector has not provided a workflow run for the latest push commits, so no CI success is claimed. The exact Founder/EXPLICIT ACL grant has been approved in the canonical register; the extension source row remains candidate-only by design. The dedicated wrong-version input provenance regression is now present. C6b remains VERIFY until the current branch executes the new regression and all relevant SQLite/Actions checks successfully. No MySQL DDL or MySQL test is part of this work.
