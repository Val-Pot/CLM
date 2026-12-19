# PD-12 — ValueRole and UnitCode catalogue specification

**Stage:** SQLite model specification.
**Status:** USER CONFIRMED — semantic roles, canonical dimension representation and initial code inventory.
**Scope:** SQLite derivative model and executable validation design. This document does not authorize MySQL DDL or production implementation.

## 1. Purpose and boundaries

Define the finite semantic domain used by `ContributionInputValue.value_role` and the canonical unit/currency representation needed by PD-12 Allocation.

The model deliberately does not introduce a general-purpose dimensional-analysis engine, unit conversion, aliases, formula evaluation or user-defined units. All matching is exact and case-sensitive.

## 2. Closed ValueRole catalogue

| Code | Meaning | Dimension kind | Allocation eligible |
|---|---|---|---|
| `EFFORT` | Amount of working time spent | `TIME` | Yes |
| `QUANTITY` | Count/quantity of an output or object | `QUANTITY` | Yes |
| `CONTRACTUAL_VALUE` | Contractually agreed value assigned to a result | `CURRENCY` | Yes |
| `MONETARY_AMOUNT` | Monetary amount representing an actual monetary input, expense or accrual | `CURRENCY` | Yes |

The semantic distinction between `CONTRACTUAL_VALUE` and `MONETARY_AMOUNT` is intentional. They share the physical currency dimension but are not interchangeable business meanings. A rule selects exactly one role; roles are never aggregated or substituted for one another.

Qualitative/non-numeric contribution characteristics are not ValueRole rows and cannot be used as AllocationLine numeric sources.

## 3. Initial UnitCode catalogue

| Code | Dimension kind | Currency |
|---|---|---|
| `MIN` | `TIME` | No |
| `HOUR` | `TIME` | No |
| `UNIT` | `QUANTITY` | No |
| `MAD` | `CURRENCY` | Yes |
| `EUR` | `CURRENCY` | Yes |
| `USD` | `CURRENCY` | Yes |
| `RUB` | `CURRENCY` | Yes |

Currency codes are uppercase ISO 4217 codes. The initial supported currency set is deliberately limited to the four listed codes. Adding a code is a controlled schema/catalogue change, not user-defined input. No aliases or conversion rates are stored.

## 4. Canonical ContributionInputValue shape

The existing columns remain `value`, `unit`, `value_role` and `currency_code`. Their meaning is constrained as follows:

| Role | `unit` | `currency_code` | Canonical dimension |
|---|---|---|---|
| EFFORT | Required: MIN or HOUR | Must be NULL | `unit` |
| QUANTITY | Required: UNIT | Must be NULL | `unit` |
| CONTRACTUAL_VALUE | Must be NULL | Required: MAD/EUR/USD/RUB | `currency_code` |
| MONETARY_AMOUNT | Must be NULL | Required: MAD/EUR/USD/RUB | `currency_code` |

Therefore `unit` must become nullable. A monetary row must not use a placeholder such as `MONEY`, `AMOUNT` or `CURRENCY` in `unit`. `unit` and `currency_code` are mutually exclusive, not jointly populated.

The canonical dimension code used by PD-12 is:
- `unit` for TIME and QUANTITY roles;
- `currency_code` for CURRENCY roles.

## 5. Reference-table design

Use two small reference tables in the SQLite derivative schema:

### 5.1 `value_roles`

- `value_role` — TEXT PRIMARY KEY; one of the four approved codes.
- `dimension_kind` — TEXT NOT NULL; TIME, QUANTITY or CURRENCY.
- `description` — human-readable meaning.

Seed exactly the four rows from §2.

### 5.2 `unit_codes`

- `unit_code` — TEXT PRIMARY KEY.
- `dimension_kind` — TEXT NOT NULL; TIME, QUANTITY or CURRENCY.
- `is_currency` — INTEGER NOT NULL, constrained to 0/1.
- `description` — human-readable meaning.

Seed exactly the seven rows from §3. For the initial catalogue, `is_currency=1` exactly for MAD, EUR, USD and RUB.

Do not add a general conversion factor, base-unit relation, alias, locale label or user-maintained status lifecycle in this MVP catalogue.

## 6. Relational and row-shape constraints

1. `contribution_input_values.value_role` references `value_roles.value_role`.
2. Non-NULL `unit` references `unit_codes.unit_code`.
3. Non-NULL `currency_code` references `unit_codes.unit_code`.
4. Exactly one of `unit` and `currency_code` is populated.
5. The selected code must have the same `dimension_kind` as the selected ValueRole.
6. TIME and QUANTITY roles use `unit`; CURRENCY roles use `currency_code`.
7. Currency roles require a code with `is_currency=1`; non-currency roles require `is_currency=0`.
8. A ValueRole and UnitCode with mismatched dimension kinds must be rejected.
9. Allocation rule `allocation_value_role` references `value_roles`; `allocation_unit_or_currency` references `unit_codes`.
10. An enabled allocation rule must specify both fields, and their dimension kinds must match.
11. AllocationLine source InputValue must match the rule's exact `value_role` and canonical dimension code. Exact equality only; no conversion or alias resolution.
12. Allocation's scalar role and canonical dimension must match the same rule. All lines in that pool inherit that one role/dimension.

SQLite CHECK constraints cannot query another table. Use FKs for code existence and deterministic BEFORE INSERT/UPDATE triggers (or equivalent tested command predicates where SQLite trigger design is insufficient) for cross-table dimension compatibility. Do not rely on application-only validation for the row-shape rules that can be enforced in SQLite.

## 7. Numeric representation

Continue storing decimal values as canonical decimal TEXT and perform all arithmetic with Python `Decimal`. SQLite REAL is prohibited.

This specification does not select precision, scale, maximum magnitude, sign/range rules or rounding mode. Those remain PT-02 decisions and must be based on actual role/unit usage and business limits. Do not infer numeric scale solely from currency minor-unit conventions: intermediate agreed allocation values may require a separately justified precision policy.

## 8. Existing-data admission check

Before adding FKs or triggers:
- inventory every distinct existing `value_role`, `unit` and `currency_code` value in the SQLite database and all seed/fixture sources;
- report counts and representative rows for every unknown or malformed code;
- do not silently map unknown role codes to one of the four approved roles;
- do not rewrite legacy values without an explicit mapping decision;
- confirm whether any existing row currently populates both `unit` and `currency_code`, or uses a non-NULL unit for a currency role.

If the inventory finds legacy values outside the approved catalogue, stop schema admission and present a mapping report first.

## 9. Required SQLite executable tests

### Positive cases
- Insert one valid InputValue for each of the four roles.
- Accept MIN and HOUR for EFFORT.
- Accept UNIT for QUANTITY.
- Accept MAD, EUR, USD and RUB for both currency roles.
- Accept NULL unit with populated currency_code for both currency roles.
- Accept populated unit with NULL currency_code for EFFORT and QUANTITY.

### Negative cases
- Reject unknown ValueRole.
- Reject unknown UnitCode/currency code.
- Reject EFFORT with UNIT or a currency code.
- Reject QUANTITY with MIN, HOUR or a currency code.
- Reject CONTRACTUAL_VALUE/MONETARY_AMOUNT with MIN, HOUR or UNIT.
- Reject a currency role with NULL currency_code.
- Reject a non-currency role with NULL unit.
- Reject both unit and currency_code populated.
- Reject a currency code in unit and a non-currency code in currency_code.
- Reject rule role/unit dimension mismatch.
- Reject an AllocationLine whose exact source InputValue role differs from the rule.
- Reject an AllocationLine whose canonical dimension code differs from the rule, even if its dimension kind is the same (e.g. HOUR versus MIN, or EUR versus USD).
- Reject case/alias variants such as `hour`, `hrs`, `usd` and `US$`.

### Regression and audit cases
- Existing ContributionSource exact InputValue FK behavior remains valid.
- Existing decimal TEXT canonicalization and Python Decimal tests continue to pass.
- Foreign-key check and integrity_check pass after catalogue admission.
- All existing SQLite semantic, parity, governance and ACL tests remain green.
- Unknown legacy code inventory blocks admission rather than being auto-normalized.

## 10. Admission sequence

1. Add this specification and reconcile the canonical ER/physical candidate descriptions.
2. Run the existing-data inventory described in §8.
3. If the inventory is clean or explicitly mapped, add the two reference tables and seed rows.
4. Make `contribution_input_values.unit` nullable and add the role/unit/currency FKs and compatibility enforcement.
5. Add normalized PD-12 rule fields and their FKs/compatibility enforcement.
6. Only after all Allocation structural decisions are reconciled, add Allocation and AllocationLine tables.
7. Implement the tests in §9 and the PD-12 validation plan.
8. Run the complete SQLite workflow and report PASS/OPEN/NOT TESTABLE separately.

No MySQL DDL, MySQL server test or InnoDB concurrency work is authorized by this SQLite-stage specification.
