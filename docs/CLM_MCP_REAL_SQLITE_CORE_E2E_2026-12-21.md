# MCP catalogue through real SQLite Core endpoints — 2026-12-21

## Scope

This CI-only integration test exercises the fixed 23-operation MCP candidate catalogue through Streamable HTTP, the authenticated MCP adapter, the three concrete application builders, and file-backed SQLite databases.

No mock CommandEndpoint or QueryEndpoint is used. The three application surfaces are:

- Contribution Lifecycle
- Agreement Draft
- Project Decision

The test is intentionally separate from production MCP publication. The production allow-list remains empty.

## Operation coverage

| Operation | MCP-to-Core scenario |
|---|---|
| contribution_input.create_own | Success; row and audit are written through SQLite |
| contribution_input.verify | Success; real verification record and audit created |
| acceptance.decide | Success; prior acceptance superseded and audited |
| contribution.recognize | Success; source allocation, Contribution and Ledger posting created |
| valuation.create | Success; valuation and audit created |
| evidence.attach_own | Success; Actor-owned Evidence linked to Actor-owned Input |
| measurement.evidence.attach | Success; same-Project Evidence linked to MeasurementRecord |
| ledger.adjust | Success; reversal and correction records created |
| contribution_input.list_own | Successful authorized query |
| contribution_input.list_project | Successful authorized query |
| review.list_project | Successful authorized query |
| measurement.list_project | Successful authorized query |
| contribution.list_project | Successful authorized query |
| ledger.list_own | Successful authorized query |
| ledger.list_project | Successful authorized query |
| ledger.balance_own | Successful authorized query |
| ledger.balance_project | Successful authorized query |
| agreement.create | Successful SQLite mutation |
| agreement.party.add | Successful SQLite mutation |
| agreement.party.remove | Successful SQLite mutation |
| agreement.version.create_draft | Successful SQLite mutation |
| project.decision.create | Successful SQLite mutation |
| project.decision.list | Successful authorized query |

Thus all 23 operations are invoked successfully through their real MCP-to-Core routes against file-backed SQLite. The seven sensitive mutation commands are also exercised a second time with their exact grants removed; the authorization tests prove each request is rejected before its registered handler and produces no business or audit writes.

## Authorization and isolation checks

- Seven denied command handlers are wrapped with call spies; every spy remains uncalled.
- Cross-Project query access is rejected before the registered query handler.
- Inactive Project membership is rejected before the registered query handler.
- ACL denial produces no business or audit writes.
- ProjectDecision and all nine Contribution Lifecycle query outputs are checked against private-field leakage, including actor IDs, storage locators, checksums, raw JSON columns, audit IDs and permission codes.

## Server-side Evidence upload capability

`EvidenceUploadCapabilityService` composes the existing upload coordinator and a one-time capability store:

1. Validate content and authorize the exact `evidence.upload` permission.
2. Stage the object in the storage adapter.
3. Issue an opaque, short-lived capability bound to the authenticated actor and Project.
4. Resolve the capability only on the server to recover the trusted `UploadReceipt`.
5. Reject wrong-actor, wrong-Project, expired and replayed capabilities.

The client never supplies or serializes an `UploadReceipt`. The capability store is an in-process CI reference, not a production persistence or storage deployment decision.

## CI

- Python Command Layer CI: successful, including the complete upload-capability-to-Evidence-registration test.
- SQLite schema validation: successful, including all 23 successful MCP-to-Core operation paths, the seven separate denial-before-handler checks, and the existing SQLite/MCP contract sequence.
- No MySQL schema, migration, artifact or workflow is part of this block.

## Remaining boundary

This test does not approve or publish any production MCP operation. Production status remains **0 approved / 24 blocked**. It also does not yet provide a production upload HTTP route, durable capability storage, or production object-storage adapter.
