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

## Explicit implementation gates

### 1. Valuation-based posting versus Recognition atomicity

The approved decisions select ContributionValuation when the applicable rule requires valuation, while also requiring Ledger posting to commit atomically with Recognition. The current lifecycle makes those two requirements incompatible:

1. `contribution.recognize` creates the Contribution.
2. `valuation.create` requires that Contribution to exist.
3. The valuation therefore cannot exist yet when the Recognition handler runs its posting service.

The CI service contains a VALUATION rule path, but it requires exactly one compatible active valuation and therefore cannot be used by the current create-then-value command sequence. It must not be represented as complete.

A lifecycle decision is needed before enabling this path: either provide the valuation as a validated part of Recognition so Contribution + Valuation + Ledger post atomically, or permit posting atomically with `valuation.create` instead of Recognition. The latter changes the approved atomicity decision and should not be done silently.

### 2. Contribution supersession

The approved revision policy is rule-controlled. The current implementation does not yet reverse or replace existing Ledger postings during Contribution supersession. This needs an explicit rule-level transition contract and tests before claiming LP-08 complete.

### 3. Catalog and production integration

- Exact production BalanceType and EntryType inventory remains deferred; tests use a small injected CI catalog.
- The configuration is server-owned and injected into the CI handler. No database configuration table or MySQL migration was added.
- No production command registry, production API, MCP allow-list, or MySQL artifact was changed.
- No PR was created.

## Scope boundary

Only the SQLite CI reference and its test workflow were changed. SQLite remains a CI test copy, not a MySQL compatibility proof.
