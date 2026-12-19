# PD-12 — SQLite validation plan

**Stage:** SQLite model audit only.
**Status:** VALUE ROLE / UNIT CATALOGUE IMPLEMENTED — FULL SQLITE VALIDATION PENDING.
**Canonical working test environment:** SQLite derivative schema at `db/sqlite/schema.sql`.
**Not in scope:** MySQL DDL, MySQL server tests, InnoDB locking, isolation, concurrency or deployment.

## 1. Current repository facts

The current SQLite schema has 55 tables and already contains:
- `contribution_inputs`;
- `contribution_input_values`, including `UNIQUE(contribution_input_id, contribution_input_value_id)`;
- `agreement_contribution_rules`, without the new PD-12 normalized allocation fields;
- `contribution_sources`, including the exact scoped FK to `contribution_input_values`;
- `audit_events`, with append-only behavior covered by the existing semantic smoke audit;
- `work_log_corrections`, ReviewItems and the existing review-lock registry.

The current SQLite schema does **not** contain:
- `shared_result_allocations`;
- `shared_result_allocation_lines`.

Therefore the present schema cannot execute end-to-end PD-12 Allocation/WorkLogCorrection impact tests. Do not simulate these missing subject tables as temporary substitutes and do not report such tests as schema validation.

## 2. PD-12 decisions to carry into SQLite when the model is admitted

- One scalar Allocation pool per WorkItem.
- One Allocation version has one `total_value` and one `unit_or_currency`; all lines share the same scalar dimension.
- Multiple independent allocation components require separate WorkItems.
- Rule belongs to existing `agreement_contribution_rules`, not a new AllocationRule entity.
- Normalized rule fields include `shared_result_allocation_required`, `allocation_unit_or_currency`, `full_allocation_required`, and `allocation_value_role`.
- Every AllocationLine has a mandatory exact `contribution_input_value_id` belonging to the same ContributionInput.
- `value_role` is reused; no parallel semantic enum.
- Confirmed Allocation and lines are immutable; revisions create new versions.
- No Allocation/AllocationLine typed resource is added to the existing PT-03 whitelist.
- Correction-impact discovery is snapshotted through append-only AuditEvent events; Reviewer decisions are separate events.
- Normal allocation writes against an active correction-locked ContributionInput are blocked. A correction-linked remediation path is allowed only after an `impact_detected` decision.
- No automatic reallocation.

## 3. SQLite-testable business predicates after model inclusion

Once the candidate Allocation entities and the required rule fields are reconciled and explicitly admitted to the SQLite derivative schema, add tests for:

1. Exact AllocationLine → ContributionInputValue ownership; cross-input source must fail.
2. AgreementContributionRule scope: same AgreementVersion, ContributionType and Project.
3. Allocation rule enabled/disabled shape and required role/unit fields.
4. AllocationLine role/unit compatibility with its exact InputValue and parent rule.
5. Scalar-pool consistency: all lines use the Allocation's one unit/semantic role.
6. Allocation line sum does not exceed total_value; equality required only when full_allocation_required is true.
7. One effective CONFIRMED Allocation version per result series; historical versions retained.
8. Confirmed Allocation/AllocationLine payload immutability.
9. Discovery set derived from exact InputValues in the full WorkLogCorrection dependency closure, including sibling ContributionInputs reached through shared Contribution.
10. Historical superseded/withdrawn and DRAFT Allocation versions excluded from discovery.
11. One immutable discovery AuditEvent per affected effective CONFIRMED AllocationLine.
12. One Reviewer decision per discovery event; same-decision retry predicate is idempotent; opposite decision is rejected by the command predicate.
13. Missing decisions block review close.
14. impact_detected blocks close until source Allocation is superseded or withdrawn.
15. Normal allocation writes against a ContributionInput in active correction review are rejected; the explicitly correction-linked remediation predicate is the only exception.
16. Replacement Allocation lines are not added to the original discovery snapshot.
17. The three PD-12 aggregate caps are independent:
    - sum of AllocationLine.allocated_value ≤ Allocation.total_value;
    - active ContributionSource recognition per AllocationLine ≤ allocated_value;
    - active ContributionSource recognition per exact ContributionInputValue ≤ InputValue.value.
18. All numeric predicate calculations use Python `Decimal` and canonical decimal TEXT; never SQLite REAL.

## 4. What SQLite cannot prove

SQLite tests can validate row constraints and deterministic command predicates only. They cannot prove:
- Project-anchor serialization;
- concurrent command ordering or race freedom;
- InnoDB current/locking reads;
- transaction atomicity under concurrent sessions;
- deadlock detection/retry;
- production service enforcement against direct writes.

These remain outside the current SQLite acceptance boundary. Do not turn them into MySQL work before the user explicitly moves the project to that stage.

## 5. Unresolved model decisions that block schema inclusion

Do not add the two Allocation tables to `db/sqlite/schema.sql` until the remaining PD-12 choices are reconciled in the canonical ER and physical model:
- exact scalar semantic domain and the allowed value_role codes;
- normalized unit/currency code representation and compatibility rules;
- DECIMAL precision/scale family (SQLite stores canonical decimal TEXT; precision/sign/range are still command predicates);
- explicit representation of a permitted unallocated remainder when full_allocation_required is false;
- exact result-series identity and uniqueness of the effective CONFIRMED Allocation version;
- final Allocation/AllocationLine version lineage and status rules;
- exact audit discovery/decision/remediation action-code catalog and event actor semantics;
- correction-only remediation command contract and its interaction with the existing review-lock closure.

The scalar pool, AgreementContributionRule storage, exact InputValue binding and correction-impact high-level decisions are already recorded. This list is limited to the unresolved details required before schema inclusion.

## 6. Exit criteria for the SQLite PD-12 slice

- Canonical ER and physical candidate specification agree on all columns and keys.
- The remaining decisions in §5 are resolved or explicitly excluded from MVP.
- SQLite schema is updated only after that reconciliation.
- Tests listed in §3 are implemented against actual schema tables, not substitute temporary tables.
- The full SQLite workflow passes on the commit containing the schema and test changes.
- The report separates PASS, OPEN, and NOT TESTABLE IN SQLITE.


## 7. Structural proposals pending user confirmation

The following candidate rules are recommended for SQLite implementation but are not yet user-approved:
- Allocation series identity is `(project_id, work_item_id)`; one effective CONFIRMED Allocation maximum per WorkItem.
- Remove stored `allocation_ratio`; derive it for display from `allocated_value / total_value`.
- Do not persist remainder or carry it forward; derive `total_value - SUM(allocated_value)` exactly for the current Allocation version.
- Require exact unit/currency code equality; no conversion inside MVP.
- Use canonical decimal TEXT in SQLite and Python `Decimal` for all arithmetic; never use SQLite REAL.
- Do not choose numeric magnitude/scale limits until the permitted value_role and unit/currency domains are enumerated.

These proposals must not be translated into DDL until the user confirms them and the missing code-domain inventory is reconciled.


## 7. Structural decisions — USER CONFIRMED

The user confirmed the proposals previously listed in this section:
- Allocation series identity is `(project_id, work_item_id)`; one effective CONFIRMED Allocation maximum per WorkItem.
- Do not store `allocation_ratio`; derive display ratio exactly from `allocated_value / total_value`.
- Do not persist or carry forward remainder; derive `total_value - SUM(allocated_value)` exactly for each Allocation version. Full-allocation rules require zero remainder.
- Exact unit/currency code equality; no conversions or aliases in MVP.
- Canonical decimal TEXT in SQLite and Python `Decimal` for all arithmetic; SQLite REAL is prohibited.
- Numeric magnitude/scale limits remain pending the approved value_role and unit/currency domains.

These decisions are approved for the SQLite model. They do not by themselves authorize adding the missing Allocation tables; the value_role and unit/currency code inventories and remaining schema details must still be reconciled.


## 8. Domain inventory gate — current finding

The repository audit in `docs/sqlite-audit/PD12_VALUE_ROLE_UNIT_CATALOG_AUDIT.md` confirms that `value_role` and unit codes are currently free-form TEXT domains in the SQLite schema; no authoritative finite code inventory is present in the seed. The existing InputValue schema also requires `unit` while allowing nullable `currency_code`, so the canonical dimension rule for monetary values is not yet expressible without further decision. These are real model gaps, not merely missing numeric p/s values. Keep Allocation tables out of the SQLite schema until the role catalogue, dimension mapping and monetary InputValue shape are decided.


## 9. User-confirmed ValueRole and UnitCode domain

The semantic role and initial unit/currency inventory blocker is closed by user decision. Apply `docs/sqlite-audit/PD12_VALUE_ROLE_UNIT_CATALOG_SPEC.md` as the normative SQLite-stage specification.

Approved roles: `EFFORT` (TIME), `QUANTITY` (QUANTITY), `CONTRACTUAL_VALUE` (CURRENCY), `MONETARY_AMOUNT` (CURRENCY).

Approved codes: `MIN`, `HOUR`, `UNIT`, `MAD`, `EUR`, `USD`, `RUB`. Monetary InputValues use `unit=NULL` and mandatory `currency_code`; non-monetary InputValues use mandatory `unit` and `currency_code=NULL`. The two fields are mutually exclusive.

Before schema admission, inventory all existing SQLite, seed and fixture values. Unknown codes block admission and require explicit mapping; no inferred or silent migration is allowed. Add `value_roles` and `unit_codes` reference tables, FKs and cross-table compatibility enforcement as specified. Then implement the positive, negative and regression cases in the specification.

The following remain open and continue to block final Allocation admission: PT-02 numeric precision/scale, magnitude and sign/range/rounding rules; any remaining Allocation lifecycle/audit structural decisions; and successful reconciliation of all canonical model documents. No MySQL DDL or MySQL tests are in scope.


## 10. ValueRole catalogue implementation checkpoint

The repository-level inventory and implementation checkpoint is complete for the tracked SQLite schema, the self-pilot seed and the semantic smoke test:
- no legacy InputValue codes were found in those inspected sources;
- the one existing InputValue fixture is `HOUR / EFFORT / NULL`;
- the SQLite schema now contains `value_roles` and `unit_codes`, their approved seed rows, nullable InputValue `unit`, FKs and insert/update dimensional-compatibility triggers;
- the semantic smoke test includes positive and negative catalogue cases.

The schema now has 57 tables (the prior 55 plus the two catalogue tables). The self-pilot bootstrap seed is unchanged because it creates no ContributionInputValue rows.

This checkpoint does not certify an external/untracked runtime database and does not claim test success. The full SQLite workflow still must run on this commit. If it fails, fix the implementation and rerun before marking the catalogue slice PASS. Allocation table admission remains blocked by the other open PD-12 decisions; MySQL DDL remains out of scope.
