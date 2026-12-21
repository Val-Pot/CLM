# PD-12 — SQLite audit of value_role and unit/currency domains

**Stage:** SQLite model audit.
**Status:** SEMANTIC DOMAIN USER CONFIRMED — SQLite schema admission pending existing-data inventory and implementation.
**Scope:** Repository evidence only. No MySQL work and no SQLite DDL changes.

## 1. Existing SQLite representation

### contribution_input_values

The current table has:
- `value` stored as TEXT;
- `unit` stored as required TEXT;
- `value_role` stored as required TEXT;
- `currency_code` stored as nullable three-character uppercase TEXT.

The schema enforces basic type/length/ASCII shape only. It does not constrain `value_role` to a finite set, does not reference a unit catalogue and does not enforce semantic compatibility between `unit` and `currency_code`.

### agreement_contribution_rules

The current SQLite table does not yet contain the PD-12 fields:
- `shared_result_allocation_required`;
- `allocation_unit_or_currency`;
- `full_allocation_required`;
- `allocation_value_role`.

No Allocation tables are present in the current SQLite schema.

### Existing seed and test evidence

The repository seed `db/seeds/0001_self_pilot_bootstrap.sql` does not provide an authoritative finite inventory of ContributionInputValue.value_role codes or unit codes. Existing SQLite checks validate the column shape, not an approved domain catalogue.

## 2. What is and is not established

Established:
- `value_role` is the semantic discriminator reused by PD-12.
- A single ContributionInput may contain several values with different roles/units; unlike values must not be aggregated.
- `currency_code`, when used, is ISO 4217 three-letter uppercase.
- PD-12 exact source binding requires AllocationLine to reference one exact ContributionInputValue.
- MVP requires exact code matching and does not perform conversions or aliases.

Not established:
- Allowed `value_role` codes and their exact meanings.
- Whether `unit` is a physical/quantity unit, a semantic placeholder, or also populated for monetary values.
- Whether `currency_code` and `unit` may coexist on one InputValue and, if so, what the pair means.
- The canonical dimension value to compare with `allocation_unit_or_currency` when currency_code is populated.
- Unit-code inventory, casing, aliases and deprecation policy.
- Whether contractual-value roles are distinct from monetary-amount roles or quantity roles.
- Per-role/per-unit numeric magnitude, fractional scale and rounding boundaries.

## 3. SQLite-stage design options (not approved)

### Option A — closed role catalogue plus code registry

Maintain an explicit finite `value_role` code catalogue and a unit/currency dimension registry. Each role declares its dimension kind (quantity, currency amount, contractual value, or another explicitly approved kind). A rule selects one role and one canonical dimension code. SQLite foreign keys/checks can validate code existence and role/dimension compatibility.

Advantages: declarative referential integrity and clear domain governance.
Cost: adds reference tables and seed lifecycle.

### Option B — closed role catalogue and strict inline code validation

Keep `value_role` as TEXT with a closed application/schema allowlist and validate unit/currency codes in the command layer. This is smaller but weaker against direct SQL writes and makes catalogue evolution more procedural.

Do not select a role list or unit table until the actual MVP value examples and allowed domains are confirmed.

## 4. Proposed canonical dimension resolution

A scalar allocation must compare one dimension only. The current source columns `unit` and `currency_code` do not yet define which is authoritative for each value_role.

Proposed rule to evaluate:
- For a quantity role, canonical dimension is `unit`; `currency_code` must be NULL.
- For a monetary role, canonical dimension is `currency_code`; the treatment/required value of `unit` must be explicitly decided (prefer NULL if schema is revised to permit it).
- For a contractual-value role, decide whether it is currency-denominated or uses a separate dimension kind; do not silently classify it as money.

This is a proposal, not an established rule. The current SQLite schema requires `unit` NOT NULL, so the monetary-role proposal cannot be applied without an intentional schema change.

## 5. Numeric policy gate

Do not select precision/scale or numeric range until:
1. permitted value_role codes are listed with meanings;
2. each role is mapped to quantity, currency amount, contractual value or other dimension;
3. supported unit and currency codes are listed;
4. maximum magnitude and meaningful fractional digits are stated per domain;
5. rounding boundary and mode are specified.

SQLite values remain canonical decimal TEXT. Test and command arithmetic uses Python Decimal only. SQLite REAL is prohibited.

## 6. Required next decisions

1. Provide/approve the MVP value_role code list and meanings.
2. Decide whether monetary InputValue rows may have `unit=NULL`, and whether currency_code is then mandatory.
3. Decide how contractual-value roles are represented and whether they use currency_code.
4. Approve the initial unit-code inventory and currency policy.
5. Choose Option A or B for enforcing the closed code domains.

Until these decisions are made, keep the PD-12 Allocation tables out of `db/sqlite/schema.sql`. Do not create placeholder values or infer codes from column names.


## 7. User-confirmed semantic domain

The user approved the semantic roles, initial code inventory and canonical monetary representation. The detailed normative specification is `PD12_VALUE_ROLE_UNIT_CATALOG_SPEC.md`.

- `EFFORT` → TIME; `MIN`, `HOUR`; unit required, currency NULL.
- `QUANTITY` → QUANTITY; `UNIT`; unit required, currency NULL.
- `CONTRACTUAL_VALUE` → CURRENCY; `MAD`, `EUR`, `USD`, `RUB`; unit NULL, currency required.
- `MONETARY_AMOUNT` → CURRENCY; `MAD`, `EUR`, `USD`, `RUB`; unit NULL, currency required.

The catalogue uses two reference tables (`value_roles`, `unit_codes`). FKs enforce code existence; triggers or equivalent executable predicates enforce role/dimension compatibility. Unit and currency are mutually exclusive. Exact code matching only; no conversion or aliases.

This approval closes the semantic-role and canonical-dimension decisions. It does not establish numeric p/s, range or rounding, and does not itself add tables or alter the SQLite schema. The existing-data inventory in §8 of the specification must pass before DDL admission.


## 8. Repository inventory and implementation result

Inventory was performed against the current branch copies of:
- `db/sqlite/schema.sql`: schema definition only; it contained no seeded InputValue rows or domain seed statements.
- `tests/sqlite_semantic_smoke.py`: one pre-existing InputValue fixture, using `HOUR / EFFORT / NULL`; no other InputValue role/unit/currency fixture was found in this file.
- `db/seeds/0001_self_pilot_bootstrap.sql`: no `value_role`, `unit` or `currency_code` entries and no ContributionInputValue rows.

This is a tracked-file inventory of the three named schema/seed/test sources, not a claim that an external or untracked runtime SQLite database has been inspected. No runtime database file was available in this repository-level check. No legacy value was found in the inspected InputValue fixtures; the one existing fixture conforms to the approved catalogue.

Implementation now present in `db/sqlite/schema.sql`:
- reference tables `value_roles` and `unit_codes`, seeded with the approved four roles and seven codes;
- nullable `contribution_input_values.unit`;
- foreign keys from InputValue role, unit and currency fields to the catalogues;
- a mutually-exclusive unit/currency CHECK;
- INSERT and UPDATE triggers enforcing role-to-dimension compatibility and the canonical currency/non-currency shape.

The semantic smoke test now covers all approved role/code pairs, unknown codes, wrong dimensions, missing fields, simultaneous unit/currency, lowercase/alias variants, and UPDATE enforcement. Execution status remains pending until the workflow is run successfully.
