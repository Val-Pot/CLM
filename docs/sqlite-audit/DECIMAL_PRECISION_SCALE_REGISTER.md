# DECIMAL precision / scale decision register

Date: 2026-12-16  
Branch: `physical/mysql-design`

## Rule

The physical model requires exact `DECIMAL(p,s)` for calculation-bearing quantities and money; FLOAT/DOUBLE are not acceptable. The five physical specifications deliberately leave several precision/scale pairs open pending range, unit and rounding analysis. Do not choose a universal DECIMAL(p,s) by convenience.

SQLite represents these values as canonical decimal TEXT so that the derivative schema does not silently round through IEEE-754. This preserves the submitted decimal string but does not enforce MySQL DECIMAL range/scale and does not make SQLite REAL arithmetic safe.

## Open field inventory

| Physical field | Source table | Semantic domain / open point |
|---|---|---|
| rate_amount | agreement_terms | Hourly rate; currency-specific magnitude and fractional digits |
| risk_coefficient | agreement_terms | Coefficient range and scale |
| value | contribution_input_values | Quantity or amount according to unit/value_role; unit catalogue and scale |
| measured_value | measurement_records | Measurement-specific range, scale and rounding |
| weight | voting_weight_assignments | Positive voting weight; scale and minimum step |
| applied_weight | governance_electorate_entries | Immutable snapshot of voting weight; must preserve assignment precision |
| applied_weight | governance_votes | Must exactly match electorate snapshot; same precision as snapshot |
| allocated_value | contribution_sources | Allocation of an input value; exact scale and aggregate cap |
| amount | contribution_valuations | Valuation amount; currency/unit and sign policy |
| quantity | contribution_ledger_entries | Quantity leg; scale by unit and entry_type |
| amount | contribution_ledger_entries | Monetary leg; scale by currency and entry_type |
| quantity | work_logs | Work quantity; unit-specific precision |
| included_quantity | work_log_measurements | Quantity allocated to a MeasurementRecord; scale must align with WorkLog and measurement unit |

## Required decisions before MySQL DDL freeze

For each field or compatible field family, establish:
1. Minimum and maximum supported magnitude.
2. Maximum meaningful fractional digits.
3. Whether negative and zero values are allowed, and under which entry/status types.
4. Unit/currency catalogue and whether scale is fixed by unit/currency or stored per record.
5. Rounding mode and the exact point at which rounding occurs.
6. Whether calculations aggregate values of different scales and how conversion is represented.
7. Overflow behavior: reject, not saturate or truncate.
8. Cross-field consistency, especially LedgerCorrection legs and ContributionSource allocations.

## Dependencies / consistency constraints

- `GovernanceElectorateEntry.applied_weight` is the frozen source for every vote; `GovernanceVote.applied_weight` must match exactly.
- `ContributionSource.allocated_value` uses the unit of the referenced ContributionInputValue and must not exceed the source value in aggregate across ACTIVE Contributions.
- `WorkLogMeasurement.included_quantity` must use a compatible unit and precision with its WorkLog and MeasurementRecord.
- Ledger quantities and amounts cannot be summed across different unit, currency or balance_type.
- LedgerCorrection reversal/replacement values must follow the agreed sign and exact-amount rules.
- SQLite TEXT is a storage representation only. Any arithmetic in test helpers must use an exact decimal library or integer scaled units, never SQLite REAL.

## Result

The inventory is complete as a list of source-declared DECIMAL fields found in the five specifications. No precision or scale values were invented. This register is a decision backlog, not approval of a physical numeric type.


## Domain grouping

The 13 fields are grouped into monetary values, unit-based quantities, voting weights and risk coefficients. Cross-field exactness requirements and a recommended decision sequence are documented in `DECIMAL_DOMAIN_GROUPING.md`. This grouping does not assign precision/scale; all ranges, units, currencies, rounding and overflow rules remain to be agreed.
