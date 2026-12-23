# Labor Compensation — Collective Scope Share Rules

Status: CLM-74 SQLite reference implementation contract.

## 1. Scope

This document defines how a collective compensation scope distributes its cash ceiling among the participants whose labor accruals belong to that scope. It does not change contribution recognition, labor valuation, agreement economics, production ACL publication, or payment execution outside the CLM accounting record.

A `PARTICIPANT` scope has one implicit participant share of 100%. A `WORK_GROUP` or `PARTICIPATION_TYPE` scope requires an explicit immutable share for every participant who is an active member when the compensation terms are configured.

## 2. Share snapshot

The share snapshot is configured together with `labor_compensation.terms.configure` and is stored in `compensation_scope_participant_shares`.

For a collective scope:

- Every share owner must be an active participant in the same Project.
- Every share owner must be an active member of the selected group/type at terms-configuration time.
- Every active member of that group/type at terms-configuration time must appear exactly once.
- Duplicate participant IDs, missing members, non-members, zero/negative shares, shares above 100%, and totals other than exactly 100% are rejected.
- Share rows are append-only and immutable. They cannot be updated or deleted.
- A later membership change does not rewrite the snapshot. A changed share allocation requires a new published AgreementVersion and a new compensation scope; historical accruals and share rows are retained.

A participant who joins after the snapshot has no share in that scope and cannot accrue against it. A participant who leaves retains the historical share snapshot; eligibility for a new accrual is still checked against membership at the Contribution recognition time.

## 3. Cash pool and individual ceiling

For one scope and currency:

`NetCashBase = Sum(CashBaseAllocations) - Sum(CashBaseRefundAllocations)`

`ScopeCashLimit = RoundHalfUp(NetCashBase * CashBasePercent / 100, 2)`

For participant (i):

`ParticipantCashLimit(i) = RoundHalfUp(ScopeCashLimit * SharePercent(i) / 100, 2)`

An individual `PARTICIPANT` scope uses `SharePercent = 100`.

The share percentage is applied to the net scope cash limit, not independently to each cash contribution. The same scope-wide ceiling is therefore shared across every participant's accruals.

## 4. Payout invariants

A payout request and every payout execution must satisfy both constraints:

- Aggregate scope: `Paid(scope) + Reserved(scope) + NewAmount <= ScopeCashLimit`.
- Participant: `Paid(i, scope) + Reserved(i, scope) + NewAmount <= ParticipantCashLimit(i)`.

The existing accrual-disposition rule also remains in force: paid amounts, open reservations, reinvestments, and the new disposition cannot exceed the participant's labor accrual. Reinvestment remains accounting-only and does not consume the cash pool.

Cancelled reservation amounts are released; executed amounts remain paid. FIFO execution order remains scope-wide.

## 5. Refund invariants

A refund reduces the net cash base and therefore recalculates the scope ceiling and every participant's share ceiling.

A refund is rejected if, after the proposed reduction:

- Aggregate paid plus reserved amounts exceed the reduced scope ceiling; or
- Any participant's paid plus reserved amounts exceed that participant's reduced share ceiling.

The system never reduces historical payouts or rewrites accruals to accommodate a refund. The refund must be smaller, delayed until reservations are released, or resolved through a new agreed economic decision outside this automatic rule.

## 6. Summary semantics

The `labor_compensation.summary` projection reports each participant's own share ceiling, not the full shared scope ceiling.

For each participant and scope:

`AccrualCapacity = Accrued - Paid - Reinvested - Reserved`

`CashCapacity = ParticipantCashLimit - Paid - Reserved`

`Available = Max(0, Min(AccrualCapacity, CashCapacity))`

The aggregate scope check remains authoritative for writes. Per-participant summary rows must not be summed as though each row owned the full shared pool.

## 7. Verification boundary

The SQLite MCP E2E covers two participants with a 60/40 snapshot, separate labor accruals, payout limits, over-share rejection, and a refund that would breach a paid participant's share. It also verifies that a cash-contribution object from another Project cannot be allocated into the current Project.

This is a SQLite CI reference guarantee only. Production MCP allow-lists remain empty. MySQL DDL/migrations, InnoDB locking/concurrency, and production payment execution are outside this block.
