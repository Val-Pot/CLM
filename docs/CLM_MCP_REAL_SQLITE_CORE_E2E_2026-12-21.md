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
| contribution_input.verify | ACL denial; registered handler is asserted not called |
| acceptance.decide | ACL denial; registered handler is asserted not called |
| contribution.recognize | ACL denial; registered handler is asserted not called |
| valuation.create | ACL denial; registered handler is asserted not called |
| evidence.attach_own | ACL denial; registered handler is asserted not called |
| measurement.evidence.attach | ACL denial; registered handler is asserted not called |
| ledger.adjust | ACL denial; registered handler is asserted not called |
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

Thus all 23 operations are invoked through their real MCP-to-Core routes: 16 successful paths and 7 deliberate ACL-denial paths. The seven denied commands retain their separate successful domain-handler coverage in the existing Command Layer contract suite; this integration test proves that an actor without the exact grant cannot reach those handlers.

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

- Python Command Layer CI runs the capability tests.
- SQLite schema validation workflow runs the real 23-operation MCP-to-Core integration test after the pinned MCP SDK is installed.
- No MySQL schema, migration, artifact or workflow is part of this block.

## Remaining boundary

This test does not approve or publish any production MCP operation. Production status remains **0 approved / 24 blocked**. It also does not yet provide a production upload HTTP route, durable capability storage, or production object-storage adapter.
