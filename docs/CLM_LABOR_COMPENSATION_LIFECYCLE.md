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
