# Labor Compensation Lifecycle — approved domain rules

**Status:** implementation work in progress; domain decisions below are approved by the project owner.  
**Branch:** `implementation/labor-compensation-lifecycle`  
**Scope:** SQLite CI reference only. No MySQL DDL, migrations, production MCP publication, or production ACL approval is included.

## Approved operating rules

1. AgreementVersion terms are immutable calculation snapshots. Rate, risk coefficient, currency, cash-base percentage, and scope are contractual, not global project defaults.
2. Scope may target a participant, work group, or participation type. Every cash-base allocation names one compensation scope.
3. Accrual is based only on a current accepted measurement in `NORM_HOUR`; raw WorkLog duration is not a substitute.
4. Accrual formula: `accepted_norm_hours × hourly_rate × risk_coefficient`. Persist the applied AgreementVersion and parameter snapshot.
5. A participant cash contribution may be split between compensation scopes using explicit allocation records. The sum of allocations for one contribution must never exceed the contribution amount.
6. A refund must be explicitly allocated back to the original cash-base allocation slices. It reduces only those scopes' bases; refund allocation must equal the refund event amount and cannot exceed the remaining allocated slice.
7. A scope's cash limit is `net_allocated_cash_base × agreed_percent / 100`. Currency is never mixed.
8. Pending payout requests reserve capacity. Queue order is confirmation timestamp, then stable request ID.
9. Accrual, payout request, executed payout, and reinvestment are distinct events. A request is not a payment. Reinvestment is not a cash payout.
10. Total payout plus reinvestment dispositions cannot exceed the accrual. Corrections are append-only reversals/replacements; no in-place rewriting of economic history.
11. “Project shares” remain an accounting record of intent/decision until the separate legal instrument, price, quantity, rights, and authorized issuer are agreed. The platform must not claim a legal issuance or transfer.

## Separation from existing contract repayment

`ProjectIncomeEvent` and its income-based repayment policy are not participant cash contributions and must not be used as the cash base for labor compensation. The two cash flows have separate policy, reservations, and history.

## Implementation boundary

The initial domain rules are persistence-neutral. The complete lifecycle still requires canonical SQLite tables, repository ports/adapters, Command Layer handlers, strict DTOs, query projections, ACL matrix updates, audit events, and end-to-end tests in one functional block. Until those pieces are connected, the feature is not considered complete or production-ready.

## Deferred pilot fee

The separate fixed 500 RUB pilot fee remains a distinct agreement obligation. The unresolved “3 or 4 completed projects” trigger and the definition of a completed pilot project do not change the labor-compensation lifecycle.


## Command Layer integration

The labor-compensation lifecycle is exposed through a dedicated application and repository port. It is deliberately separate from the existing contract-obligation `CompensationRepository`.

Commands:
- `labor_compensation.terms.configure`: immutable terms snapshot for a published AgreementVersion and Project scope.
- `labor_compensation.cash.record`, `cash.allocate`, `cash.refund`: cash contribution facts, scope allocations and refund allocations back to their original slices.
- `labor_compensation.labor.accrue`: accrual from a current active contribution with current accepted `NORM_HOUR` measurement; rate and risk coefficient are snapshotted.
- `labor_compensation.payout.request`, `payout.execute`, `payout.cancel`: FIFO reservations, bounded partial executions and append-only cancellations.
- `labor_compensation.reinvestment.record`: separate accounting-only disposition; it is not a payout or a cash event.
- `labor_compensation.summary`: project-scoped participant/currency projection.

The ACL extension remains `CANDIDATE_NOT_APPROVED` with `effective_authorization=false`. These permissions are not production grants. SQLite remains a logic-test adapter; no MySQL DDL, migration or engine test is introduced by this block.


### Transactional and visibility constraints

- Every command is project-anchor serialized and uses the common Command Layer transaction, authorization, audit and idempotency receipt pipeline. Callers should supply `CommandRequest.idempotency_key`; reuse with a different canonical payload is rejected by the shared dispatcher.
- Cash contribution recording, payout requests and reinvestment entries are own-participant operations. A Contributor cannot nominate another participant or request payment against another participant's accrual.
- The payout request confirmation timestamp is assigned by the server clock; FIFO order is `confirmed_at`, then `payout_request_id`. Executions may be partial but cannot exceed the remaining reservation.
- A refund must identify its original cash-base slices. It is rejected if it would reduce the cash limit below already paid amounts plus outstanding payout reservations.
- Contributor summary queries are restricted to the acting participant. A Project Founder may inspect the Project-wide summary.
- All monetary aggregation in the SQLite adapter is performed with Python `Decimal` over canonical decimal-text values; SQLite `REAL` arithmetic is not used for compensation amounts.
- SQLite triggers reject updates and deletes of all labor-compensation fact tables. Corrections are represented by additional events.


### Scope support boundary

The SQLite Command Layer currently enables only `PARTICIPANT` compensation scopes. The schema reserves `WORK_GROUP` and `PARTICIPATION_TYPE` values, but the repository rejects them until CLM has explicit, project-scoped membership records for those classifications. Treating an arbitrary `scope_key` as proof of membership would permit unrelated participants to draw against a shared cash limit and would make participant projections misleading. Group/type scopes are therefore a deferred extension, not an implicitly supported feature.

Cash-base allocation is append-only. A refunded slice remains consumed in the original contribution history and cannot be reallocated as fresh cash. Refund validation recomputes the scope limit from the resulting net cash base before accepting the refund; already paid amounts and outstanding payout reservations must still fit.
