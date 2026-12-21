# Ledger Posting and Correction — CI implementation status

Date: 2026-12-20  
Branch: `physical/mysql-design`  
Status: CI PASS for the implemented source-posting and correction path. This is not a production release.

## Implemented

- Added `tools/command_layer/ledger_posting.py`.
- Added immutable server-owned `LedgerPostingConfig`, keyed by the exact `AgreementContributionRule` ID and versioned by a configuration version.
- EntryType definitions declare direction and reciprocal reversal EntryType. Invalid/non-reciprocal mappings are rejected at configuration construction.
- BalanceType is resolved by stable code against the existing SQLite `balance_types` catalog; inactive or missing codes fail closed.
- SOURCE posting reads only trusted ContributionSource allocations and their value roles. Client payload cannot contain LedgerEntry fields.
- Compatible sources are aggregated by rule and dimensions. Explicit `NONE` rule means recognition has no Ledger effect.
- Posting creates a batch identity and persists it in LedgerEntry.source_reference. Replaying a posting for the same Contribution/configuration version is rejected.
- Recognition calls the posting service before the shared CommandDispatcher commits, so Contribution, ContributionSources, LedgerEntries and AuditEvent share one UnitOfWork.
- `ledger.adjust` uses the fixed `ledger.adjust` permission and supports mandatory full reversal plus optional replacement. The original entry is never updated.
- A correction can target an original effective entry or the current replacement leg; an already corrected source and a reversal leg are rejected.
- Contribution withdrawal reverses all current effective posting legs in the same transaction as the status change and audit event.
- Added `tests/ledger_posting_correction_contract_test.py` and `.github/workflows/sqlite-ci-reference.yml`.

## CI evidence

- Workflow: SQLite CI Reference, run #3.
- Run ID: `50609519466`.
- Head commit: `85156194fe9d71b56f2f210292cd4af14e72d0dd`.
- Result: SUCCESS.
- Test command: `python -m unittest discover -s tests -p "*_test.py" -v`.
- Result: 219 tests passed.

## Follow-up implementation: initial valuation

The lifecycle decision is now resolved in favor of a validated optional `initial_valuation` object in `contribution.recognize`.

- The object accepts amount, currency/unit, valuation basis, and an optional AgreementVersion ID.
- Amount and currency/unit are validated; the currency/unit must exist in the unit catalog.
- Every source AgreementContributionRule must require valuation, and all sources must resolve to one AgreementVersion.
- Every source Input must have a historical FULL ProfileAssignment.
- The ContributionValuation is created before the posting service runs, inside the same UnitOfWork.
- A VALUATION Ledger Posting rule consumes that just-created active valuation.
- Contribution, ContributionSources, ContributionValuation, LedgerEntries, and both audit events commit or roll back together.
- If the configured posting rule requires valuation and the initial valuation is omitted, recognition fails and all writes roll back.
- Later valuation changes remain on the existing `valuation.create` / `valuation.withdraw` lifecycle.

CI evidence for this extension:
- Workflow run: `50609897281` (run #8).
- Head commit: `8ad86afddf9f959df044fc46032be0433efb1d6f`.
- Result: SUCCESS.
- Test command: `python -m unittest discover -s tests -p "*_test.py" -v`.
- Result: 221 tests passed.

## 3. Posting idempotency across configuration versions — implemented

- Replay protection is keyed by Contribution and AgreementContributionRule, not only by the current configuration version.
- A configuration update cannot create a second effective posting for a rule already posted for the same Contribution.
- Historical correction/reversal legs use separate reference namespaces and do not count as a new posting batch.
- Added a regression test that posts under `ci-v1`, changes the server configuration to `ci-v2`, and confirms a second posting fails with `STATE_CONFLICT` without adding LedgerEntries.

CI evidence:
- Workflow run: [#21](https://github.com/Val-Pot/CLM/actions/runs/50612032368).
- Head commit: `2771e0e9c1e7475482d377e3d79a7f126019b010`.
- Result: SUCCESS.
- Test command: `python -m unittest discover -s tests -p "*_test.py" -v`.
- Result: **225 tests passed**.

## 4. Exact decimal and EntryType compatibility — implemented

- Every non-`NONE` server posting rule now declares `value_scale` from 0 through 18.
- Source allocations and valuation amounts are checked against that scale. Excess meaningful fractional precision is rejected; no rounding occurs. Redundant trailing zeroes are accepted.
- Ledger values are written at the configured scale. Correction replacement values inherit the source entry's stored scale and cannot silently add precision.
- Decimal parsing rejects booleans, non-finite values and oversized textual inputs.
- Each CI EntryType declares its supported BalanceType codes and value kinds. Server configuration rejects a rule whose BalanceType or value kind is outside that declaration.
- Reversal EntryTypes must be reciprocal, opposite in direction, and dimension-compatible with their original EntryType.
- Runtime insertion checks the actual BalanceType/value dimensions again before writing a LedgerEntry.
- No schema change was needed: the SQLite reference stores exact decimal text. No global currency scale or production catalog matrix was invented; scale is explicit in the server-owned posting rule.

Tests added:
- excess source precision is rejected and recognition rolls back;
- redundant trailing zeroes are accepted and normalized;
- correction replacement cannot exceed the source scale;
- incompatible BalanceType and value-kind mappings fail configuration construction.

CI evidence for the complete numeric/compatibility stage:
- Workflow run: [#31](https://github.com/Val-Pot/CLM/actions/runs/50612509963).
- Tested head commit: `e6fd2c682f181d70ea2b946462f434c84fe211a3`.
- Result: SUCCESS.
- Test command: `python -m unittest discover -s tests -p "*_test.py" -v`.
- Result: **230 tests passed**.

## Explicit implementation gates

### 1. Contribution supersession — implemented in SQLite CI

The server-owned `LedgerPostingRule` now carries a `supersession_mode`:

- `REVERSE_AND_REPOST` (default): reverse every current effective posting from the predecessor Contribution, then post the successor from its own validated sources/valuation.
- `CARRY_FORWARD`: retain the predecessor's existing Ledger effect and suppress a duplicate posting for the successor under that rule.
- Rule selection is server-side. No client payload can choose the mode.
- Reversal is append-only and follows any existing correction/replacement chain, so a prior replacement—not a stale original leg—is reversed.
- If historical postings exist but the server configuration no longer contains their source rule, supersession fails closed.
- Predecessor status change, reversal corrections, successor Contribution/Sources, successor postings, and audit write share one UnitOfWork; audit failure rolls back the complete supersession.

CI coverage includes:
- REVERSE_AND_REPOST: predecessor reversal plus successor posting.
- CARRY_FORWARD: predecessor posting retained and successor duplicate suppressed.
- Audit failure: no successor, status change, correction, or reversal survives.
- Existing correction chains and withdrawal behavior remain covered by the regression suite.

### 2. Catalog and production integration

- Exact production BalanceType and EntryType inventory remains deferred; tests use a small injected CI catalog.
- The configuration is server-owned and injected into the CI handler. No database configuration table or MySQL migration was added.
- No production command registry, production API, MCP allow-list, or MySQL artifact was changed.
- No PR was created.

## Scope boundary

Only the SQLite CI reference and its test workflow were changed. SQLite remains a CI test copy, not a MySQL compatibility proof.
