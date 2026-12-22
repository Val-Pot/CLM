# MeasurementRecord lifecycle — SQLite reference application

**Status:** integrated Command/Query reference lifecycle.  
**Scope:** record a MeasurementRecord against the exact MethodVersion fixed by the ContributionInput's Agreement rule, explicit supersession, immutable history projection, downstream guards, and atomic audit.  
**Excluded:** global MeasurementMethod catalogue administration, production MCP publication, MySQL DDL/migrations/tests, and production locking guarantees.

## Decisions

1. MeasurementMethod and MethodVersion are global catalogue definitions. This Project-scoped application consumes an existing active MethodVersion; it does not mutate the global catalogue.
2. AgreementContributionRule fixes the MethodVersion for a ContributionInput. A record must use that exact version and fall inside its validity interval.
3. Initial recording creates one CURRENT MeasurementRecord. A second current record is rejected.
4. A correction creates a new row with an explicit `supersedes_measurement_record_id`. The previous row moves CURRENT → SUPERSEDED in the same UnitOfWork. Measurement content is never overwritten.
5. A correction is rejected if current VerificationRecord, Acceptance, or any ContributionSource depends on the input. Use the downstream correction lifecycle instead.
6. Record creation and supersession are audited atomically. Audit failure rolls back the entire operation.
7. `measurement.list_for_input` returns the complete version chain, including the method version used by each result.
8. SQLite remains the logical reference environment. No MySQL work or production concurrency claim is made.

## Commands and queries

- `measurement.record` — permission `measurement.create`; initial record or explicit supersession.
- `measurement.list_for_input` — permission `measurement.view`; complete history for a visible ContributionInput.

Global catalogue governance requires a separate platform-scoped command boundary; it is not represented as a Project permission.

## Acceptance coverage

The E2E suite covers method-version matching and validity, initial recording, explicit supersession, complete history projection, wrong-version and missing-supersession rejection, downstream review/recognition guards, parent visibility, and audit rollback.
