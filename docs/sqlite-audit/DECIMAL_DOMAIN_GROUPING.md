# DECIMAL domain grouping and decision sequence

Date: 2026-12-16  
Source: DECIMAL_PRECISION_SCALE_REGISTER.md and the five physical specifications

## Grouping by business meaning

The 13 DECIMAL fields should not be assigned one universal precision/scale. They fall into four policy families, with some fields requiring separate treatment inside a family.

| Family | Fields | Shared rule | Why one p/s is not yet justified |
|---|---|---|---|
| Monetary values | agreement_terms.rate_amount; contribution_valuations.amount; contribution_ledger_entries.amount | Exact decimal amount associated with an explicit currency | Hourly rates may need finer fractional precision than posted monetary balances; valuation and ledger sign/rounding rules differ |
| Unit-based quantities | contribution_input_values.value; measurement_records.measured_value; contribution_sources.allocated_value; contribution_ledger_entries.quantity; work_logs.quantity; work_log_measurements.included_quantity | Exact decimal quantity associated with a unit or measurement method | Different units and measurement methods have different ranges and meaningful fractional digits; allocations and included quantities must preserve source precision |
| Voting weights | voting_weight_assignments.weight; governance_electorate_entries.applied_weight; governance_votes.applied_weight | Exact snapshot and reuse of the same weight | Assignment, electorate snapshot and vote must share one precision/scale; changing scale between stages would break exact snapshot equality |
| Coefficients | agreement_terms.risk_coefficient | Exact dimensionless coefficient | Range, sign, normalization and meaningful scale are domain-specific |

## Cross-field constraints to preserve

1. Electorate applied_weight must be an exact copy of the assigned weight; Vote applied_weight must be an exact copy of the electorate snapshot. The three columns must use the same p/s and no intermediate rounding.
2. ContributionSource.allocated_value must use the same unit and exact scale as its ContributionInputValue source. Aggregate allocation must not exceed the source value.
3. WorkLogMeasurement.included_quantity must use a unit compatible with the WorkLog and MeasurementRecord; summation must use exact decimal arithmetic.
4. Ledger quantity and amount are separate XOR legs. Values cannot be aggregated across different unit/currency/balance_type domains.
5. Currency minor-unit scale alone may be insufficient for rates or intermediate calculations. Define whether rate_amount is a quote precision or a posted-money precision.
6. Rounding must occur at an explicitly named business boundary. Storage and aggregation must not round implicitly.

## Recommended design process

- Define the supported unit catalogue and, for each unit, maximum magnitude, meaningful fractional digits and conversion rules.
- Define supported currencies and their posted-money scale separately from quote/rate precision.
- Define allowed range, sign and minimum step for voting weights and risk coefficients.
- For each physical column, select a MySQL DECIMAL(p,s) large enough for the declared domain. Where one column serves several units, use the maximum supported precision/range and validate the actual unit-specific bounds in the application/command layer.
- Use the same p/s for each exact-snapshot group (weight -> electorate -> vote) and exact-source group (input value -> allocation).
- Specify rounding mode and overflow rejection before implementing calculations.

## Decisions deliberately not made

No precision/scale values are proposed as defaults in this document. The source specifications do not yet define:
- the supported currencies and whether hourly rates can carry precision beyond posted minor units;
- the unit catalogue and unit-specific ranges/scales;
- measurement-method-specific ranges and rounding;
- voting weight and risk coefficient limits;
- ledger posting and correction sign/rounding rules.

Choosing p/s before those constraints would create false precision and could force a later data migration. Keep all 13 SQLite values as decimal TEXT; do not use REAL or SQLite floating-point arithmetic. Implement arithmetic tests with an exact decimal library once the domains are approved.

## Suggested decision order

1. Freeze the unit catalogue and currency/quote precision rules.
2. Freeze voting-weight and coefficient domains.
3. Freeze measurement-method and WorkLog quantity domains.
4. Freeze valuation/ledger posting and correction rounding rules.
5. Derive p/s per column family and update the physical MySQL specifications and SQLite adapter tests together.
