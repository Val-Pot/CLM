# ContributionInput review process — SQLite reference

**Status:** integrated Command/Query reference application.  
**Scope:** Measurement, Verification and Acceptance for one ContributionInput, with explicit stage gates and immutable history.  
**Runtime boundary:** SQLite reference only. This does not publish production MCP tools or claim production database concurrency guarantees.

## Process stages

`Measurement → Verification → Acceptance → Recognition eligibility`

The process application exposes the three existing domain commands through one shared CommandDispatcher, one transaction boundary, one authorization resolver, one lock backend, and one audit writer:

| Command | Permission | Responsibility |
|---|---|---|
| `measurement.record` | `measurement.create` | Record a measurement against the MethodVersion fixed by the AgreementContributionRule |
| `contribution_input.verify` | `contribution_input.verify` | Record an immutable verification decision |
| `acceptance.decide` | `acceptance.decide` | Record an immutable acceptance decision |

The read query `contribution_input.review_process` uses `contribution_input.view_project` and returns the current stage facts, readiness flags, next action, and complete Measurement/Review histories.

## Stage gates

1. If the AgreementContributionRule requires measurement, a current MeasurementRecord using its exact MethodVersion must exist before Verification.
2. Acceptance requires a current VerificationRecord whose result is `VERIFIED`. `NOT_VERIFIED` and `NEEDS_CLARIFICATION` do not satisfy this gate.
3. If the AgreementContributionRule requires Acceptance, Recognition eligibility requires a current `ACCEPTED` decision. A rejected or missing decision does not satisfy it.
4. If measurement is required, Recognition eligibility also requires a current MeasurementRecord.
5. The process query reports `MEASUREMENT_REQUIRED`, `VERIFICATION_REQUIRED`, `ACCEPTANCE_REQUIRED`, or `READY_FOR_RECOGNITION`. It does not itself recognize a Contribution.

Verification is a required predecessor for an Acceptance decision. The AgreementContributionRule currently has no separate `verification_required` flag; therefore the process does not invent one or make Verification optional only for selected rules.

## Corrections and history

- Measurement correction creates a new MeasurementRecord and supersedes the previous current row; it never overwrites the prior value.
- Direct Measurement correction is blocked after current Verification, Acceptance, or Contribution recognition exists.
- Verification correction is blocked after an Acceptance decision exists, because it would otherwise invalidate the basis of that decision.
- Review records are append-only versions with explicit supersession. A replacement must identify the exact current record.
- Downstream changes after a later stage has consumed a result must use the downstream correction lifecycle. They must not silently mutate or invalidate an accepted result.
- Each successful command writes its AuditEvent in the same UnitOfWork. Audit failure rolls back the domain write.

## Process read model

`contribution_input.review_process` returns:
- effective AgreementContributionRule and its measurement/acceptance requirements;
- current MeasurementRecord, VerificationRecord and Acceptance identifiers/results;
- `measurement_ready`, `verification_ready`, `acceptance_ready` and `recognition_ready`;
- `process_state` and `next_action`;
- full MeasurementRecord history and Verification/Acceptance history.

Parent visibility is rechecked after Project-level query authorization. The query is read-only and does not change stage state.

## Verification

The SQLite application E2E test executes the complete sequence. The official MCP SDK E2E test `tests/mcp/test_mcp_catalog_real_sqlite_core_e2e.py` also traverses the authenticated Streamable HTTP boundary, fixed MCP tool catalogue, unified Core endpoints and real SQLite repositories for the complete sequence:
1. missing measurement blocks verification;
2. recording the required measurement advances the process;
3. positive verification advances it to acceptance;
4. acceptance advances it to recognition eligibility;
5. measurement correction after review is rejected;
6. verification supersession after acceptance is rejected;
7. historical records remain current when blocked operations fail.

The MCP adapter remains CI-only. No production MCP tool is published or approved. No MySQL DDL, migrations, or MySQL tests are included.
