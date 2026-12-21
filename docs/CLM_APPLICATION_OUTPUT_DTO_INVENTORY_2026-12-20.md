# CLM — Application Output DTO Inventory and Boundary Gaps

**Date:** 2026-12-20  
**Branch:** `physical/mysql-design`  
**Status:** CI reference inventory; not a production API specification.

## 1. Purpose

This inventory records result shapes actually present in the current SQLite/CI reference implementation. It separates application handler results, explicit CI MCP DTOs, direct SQLite smoke probes, and candidate operations without implemented DTOs.

It does not authorize production Web/MCP operations, production tool exposure, a universal DTO framework, or changes to domain semantics.

## 2. Boundary rule

The Command/Query application layer has typed request envelopes and a typed Query result envelope (`ReadModel`), but no universal public response DTO registry.

- Command handlers may return domain result objects or other result values. The command pipeline owns transaction and audit lifecycle, not transport serialization.
- Query handlers must return `ReadModel`; its `data` mapping is top-level read-only, not a field-level public schema.
- Generic CI MCP probes apply bounded JSON validation but accept any bounded JSON-compatible result.
- Fixed CI MCP tools validate results against strict Pydantic DTOs.
- In-process Web/MCP fixtures use generic success envelopes; they are not HTTP serializers or production response boundaries.

Do not infer a universal output DTO framework from these contracts. Each future public operation needs an explicitly approved output shape, visibility and minimization rules before transport binding.

## 3. Implemented application result shapes

### 3.1 ContributionInput reference handler

**Source:** `tools/command_layer/contribution_input.py`  
**Handler:** `CreateContributionInputForOther`  
**Result:** `ContributionInputCreated`

Fields:
- `contribution_input_id: bytes`
- `project_id: bytes`
- `project_participant_id: bytes`
- `submitted_by_user_id: bytes`

This is an internal application result object, not a JSON DTO. Its binary UUID values require explicit transport encoding. No public visibility policy or stable serialized field names are defined.

### 3.2 ProjectDecision create reference

**Source:** `tests/project_decision_command_query_contract_test.py`  
**Command:** `project.decision.create`

The test handler returns the new `project_decision_id` as a 16-byte value. This is a CI test result, not a public response DTO; binary identifier encoding is undefined.

### 3.3 ProjectDecision list reference

**Source:** `tests/project_decision_command_query_contract_test.py`  
**Query:** `project.decision.list`

Current `ReadModel.data` shape:

```json
{
  "items": [
    {
      "id": "<binary UUID in CI fixture>",
      "title": "…",
      "decision_text": "…",
      "status": "RECORDED"
    }
  ]
}
```

This is a CI query read model only. The `id` value is binary and not directly JSON-serializable without explicit mapping. The selected fields do not constitute an approved public visibility policy. Pagination and public identifier encoding are not defined by this handler.

### 3.4 ProjectDecision acknowledgement and supersession references

**Source:** `tests/project_decision_mutation_reference_test.py`  
**Commands:** `project.decision.acknowledge`, `project.decision.supersede`

Acknowledgement result variants:
- changed: `status`, `changed`, `first_response_at`;
- same-outcome replay: `status`, `changed`.

Supersession result:
- `successor_id` (hex-encoded UUID string);
- `participant_count` (integer).

The reference handlers temporarily include private `_audit` metadata for the audit callback. The fixture dispatcher wrapper removes `_audit` before returning results. This field is internal and must never be serialized. These result shapes are CI-only, not approved public DTOs.

## 4. Explicit CI MCP DTOs

**Source:** `tools/mcp_server/ci_server.py`

The default MCP server factory advertises zero tools. The following tools exist only in the explicitly constructed CI endpoint test server:

| Tool | Fixed application operation | Input DTO | Output DTO |
|---|---|---|---|
| `ci_test.record_fixed` | `ci_test.record` | `FixedRecordInput(value)` | `FixedRecordResult(actor_user_id, value)` |
| `ci_test.whoami_fixed` | `ci_test.whoami` | `FixedWhoamiFilters(marker?)` | `FixedWhoamiResult(actor_user_id, label, marker?)` |

Both result models use Pydantic `extra="forbid"`. Results are validated after bounded JSON validation. These prove the fixed-binding mechanism; they are CI fixtures, not CLM business DTOs.

The generic `ci_test.command` and `ci_test.query` tools intentionally accept arbitrary operation names within the CI test server and return bounded generic envelopes. They are not production allow-list entries and do not establish operation-specific response contracts.

## 5. SQLite smoke probes that are not shared Application Layer DTO contracts

The following files contain executable SQLite probes, but their functions directly manipulate the fixture and are not registered as named operations through the shared Command/Query endpoint in the inspected code:

- `tests/contribution_review_commands_smoke.py`: VerificationRecord and Acceptance probes; return binary record identifiers.
- `tests/governance_policy_command_smoke.py`: GovernancePolicy lifecycle probes; direct database functions.
- `tests/governance_decision_command_smoke.py`: GovernanceDecision/electorate/vote/round probes; direct database functions and explicitly a test harness.
- `tests/project_lifecycle_smoke.py` and `tools/project_lifecycle.py`: Project status transition reference function, not a registered shared `CommandDefinition`.

These are useful domain/SQLite evidence, but their Python return values are not approved Command/Query DTOs or transport-ready contracts.

## 6. Internal-field leakage review

| Field / data | Current handling | Required DTO treatment |
|---|---|---|
| `_audit` in ProjectDecision mutation reference | Consumed by audit writer; removed by fixture dispatcher wrapper | Internal only; never serialize |
| `actor_user_id` in fixed `whoami` result | Explicitly present in CI identity probe DTO | CI-only self-identity fixture; not a general business result field |
| Raw UUID bytes in application results | Present in ContributionInput and ProjectDecision CI handlers | Encode explicitly per operation before transport |
| ACL facts, role/grant/delegation records | Resolved server-side by authorization path | Exclude from ordinary result DTOs |
| Repository, session, transaction, storage handles | Not part of inspected result DTOs | Keep internal |
| SQL/driver diagnostics | Sanitized at generic CI adapter error boundary | Never expose in public errors |

No evidence was found that requires a universal result schema at the application endpoint layer. The current split is deliberate: application operations own domain results; a fixed public transport binding owns its approved DTO and validation.

## 7. Candidate operations without implemented public DTOs

The MVP command/query catalogue includes candidate operations for Workspace/Project, Agreement, ContributionInput, Evidence, WorkLog, Verification, Acceptance, recognition, valuation, Ledger, audit and delegation. A catalogue entry is not proof that an executable handler or result DTO exists.

Before public binding, each operation needs:
1. exact command/query name and input contract;
2. result DTO with stable field names and identifier encoding;
3. Project/Workspace/object/own-subject visibility;
4. field minimization and omission rules;
5. empty, missing and historical/superseded result behavior;
6. stable application error codes and safe public descriptions;
7. bounded serialization limits and validation tests at the selected transport boundary.

Do not invent DTOs for operations that remain blocked, conditional, deferred, or unimplemented.

## 8. Verification scope

This is a source inventory of the current branch and existing CI fixtures. It does not claim production HTTP behavior, production MCP allow-list readiness, production identity, or database runtime readiness.

No schema, migration, seed, physical model, production allow-list, or production runtime changes are included.

## 9. ProjectDecision read-model completeness correction

The ACL matrix explicitly allows a Project actor with `project.decision.view` to see the participant list and acknowledgement status for a ProjectDecision. The initial CI read reference returned only decision title, text and status, omitting this approved read content. It also omitted domain fields needed to identify the decision's basis, recording actor/time and supersession lineage.

The CI reference query in `tests/project_decision_command_query_contract_test.py` now returns:
- ProjectDecision: ID, title, decision text, rationale, recording User ID, recorded timestamp, status and predecessor ID;
- participant snapshot: participant-row ID, ProjectParticipant ID, participation role, acknowledgement status and acknowledgement timestamp.

It intentionally does not return participant comments. The ACL matrix explicitly grants visibility of participant list and acknowledgement status, but does not establish a comment visibility rule. It also does not expose ACL facts, grants, permissions, repository/session handles or unrelated Project records.

The test asserts the complete decision fields and participant snapshot, including absence of comment and internal authorization fields. Raw UUID values remain internal CI read-model values; they still require explicit encoding and strict DTO validation before any JSON transport binding. This correction does not authorize a public DTO or MCP tool.

CI evidence: commit `1a8cf73c8288d89ded07baa0bd63291efa0f6ae7`; run #549 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50600965260. The full workflow, including ProjectDecision Command/Query reference contracts and official MCP SDK protocol boundary tests, completed successfully.

## 10. ProjectDecision mutation result and history verification

The CI mutation reference was audited for transport-visible result leakage and consistency:

- `_audit` is used only by the transactional audit writer and is removed by the fixture dispatcher wrapper. Tests now assert that acknowledgement and supersession results do not contain `_audit`, actor identity or permission metadata.
- Same-outcome acknowledgement with a new request key now returns the same stable result shape as the initial acknowledgement, including the original `first_response_at`, with `changed=false` and no duplicate audit event.
- Replaying the same request key and payload returns the stored result without a second mutation or audit write.
- Opposite acknowledgement outcome retains the original first-response timestamp and records a separate historical response/audit event.
- Supersession returns only the successor identifier and participant count; audit context remains internal.
- ProjectDecision query reference tests now prove that a superseded predecessor remains visible alongside its successor, the predecessor retains its original participant snapshot, and the successor has a fresh snapshot.

The query still scopes results to the authorized Project. Comments remain excluded from the query result because the ACL matrix does not establish comment visibility.

CI evidence:
- Acknowledgement result consistency and leakage tests: commit `bf201dc140624bcb90db1ebe8725c0b47392bb3d`; Run #550 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601157052.
- Historical visibility and snapshot test: commit `9bbfc2565d0b74f6586f4562a6f670d6ec9ad39e`; Run #551 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601173060.

This verifies the current SQLite CI reference only. It does not assert production transport DTO readiness or concurrency guarantees beyond the test fixture.

## 11. ContributionInput command boundary and initial profile assignment

Audited the current CI implementation in `tools/command_layer/contribution_input.py` and its delegated-command tests against ACL sections 2.27, 2.28, 2.37 and 2.53.4 and the MVP command/query catalogue.

Correction made:
- `CreateContributionInputForOther` now resolves the latest `ProjectProcessProfileVersion` whose `valid_from` is not later than the command's `submitted_at`.
- It creates the initial `ContributionInputProfileAssignment` in the same UnitOfWork transaction as the ContributionInput and success AuditEvent.
- The assignment records the actual trusted Actor as `assigned_by_user_id`, uses the submission timestamp as `valid_from`, and records an explicit initial-assignment reason.
- If no effective profile exists, the command fails closed with `DOMAIN_INVARIANT`; no Input, assignment or success audit event is committed.
- Tests cover assignment persistence, absence of partial writes when no effective profile exists, and selection of the latest effective version while ignoring a future version.

CI evidence:
- Commit `a5903666f75e43cd5fe5459f9aacae87b501e71c`; Run #553 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601413628.
- Commit `a2c11dab29bfe241fc48c81a1c75e20208799130`; Run #554 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601533613.
- Intermediate Run #552 failed because it tested the new profile requirement before the fixture was updated to seed a ProjectProcessProfileVersion. The fixture was corrected in the next commit; #553 and #554 passed.

Remaining scope gaps (not silently implemented):
- The current executable CI handler is only `contribution_input.create_for_other`; a separate `create_own` reference is not present.
- There is no ContributionInput read Query reference yet, so own/project visibility, field minimization and post-exit access are not yet exercised.
- This handler stores the supplied `parameters` JSON object but does not create `ContributionInputValue` rows. Value creation and its unit/value_role/currency validation remain unverified.
- Evidence upload, parent-link creation, metadata visibility and binary delivery are not implemented by this handler and remain separate ACL boundaries. In particular, `create_for_other` Delegation does not authorize attaching Evidence to another participant's Input.
- `ContributionInputCreated` remains an internal typed result with binary UUIDs, not a public transport DTO. No public MCP tool or production allow-list entry was added.

This is SQLite CI reference work only. It does not alter the canonical schema, migrations, seeds, production runtime or MCP allow-list.

## 12. ContributionInputValue creation in the CI reference

The CI-only delegated ContributionInput command now accepts an optional `values` array and creates typed `ContributionInputValue` rows in the same UnitOfWork as the parent Input, initial profile assignment and success AuditEvent.

Implemented boundary:
- Each item has exactly `value`, `value_role`, `unit`, `currency_code`; unknown fields are rejected.
- Decimal values must arrive as strings, parse as finite Python `Decimal`, and are stored as the submitted decimal text. Binary floats, NaN and Infinity are rejected. No unapproved precision, scale, sign or range rule was introduced.
- Exactly one of `unit` and `currency_code` must be present.
- Role and dimension codes are checked against the approved `value_roles` and `unit_codes` catalogues; exact dimension and currency representation are required.
- At most 100 value rows are accepted per command.
- All items are validated before the parent Input is inserted. A bad value therefore cannot leave a partial Input, ProfileAssignment, InputValue or success AuditEvent.
- Existing SQLite schema FKs and role/dimension triggers remain the final persistence-level guard.

Tests cover multiple typed values, preservation of decimal text (including trailing zeroes), float and non-finite rejection, unknown role/unit, role/dimension mismatch, currency-shape mismatch, missing/both dimension fields and extra item fields.

CI evidence:
- Handler implementation commit `c51c366877f86f0e2a2c01b0593cdc1113e9edd2`; Run #555 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601775792.
- Command contract tests commit `d110210e5a0ea65fecf68fd2b25b9e5b32365c48`; Run #556 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601792046.

This remains a CI reference command, not a public transport DTO or production command. The accepted decimal string is preserved; the open numeric precision/scale/range/rounding decisions remain open.

## 13. ContributionInput Query visibility reference

Added CI-only named read-model handlers:
- `contribution_input.list_own` — returns only Input rows whose ProjectParticipant belongs to the trusted Actor.
- `contribution_input.list_project` — returns Input rows within the requested Project, subject to the exact `contribution_input.view_project` grant.

Both rely on QueryDispatcher's independent access resolver and QueryAccessGuard; the Actor is never accepted from query filters. Both reject unsupported filters. Values are nested under their own parent Input. UUIDs are emitted as compact hex strings in this reference read model. The result omits opaque `parameters_json`, ACL internals and unrelated fields. Values preserve exact decimal text and role/unit/currency fields.

Tests cover:
- own-only visibility and no cross-participant leakage;
- project-level visibility within Project scope;
- nested typed InputValues;
- exact permission checks;
- active ProjectParticipant requirement and denial after Project exit;
- denial of actor/participant filter overrides and unsupported filters;
- no exposure of opaque parameters or internal authorization fields.

CI evidence:
- Query handler commit `aa767afb7e992dd8e7d37a259e8b165cf9211d88`; Run #557 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601925214.
- Workflow integration and end-to-end query tests commit `37e791a353b901ffa01e7ba0c96e0d02e3a8bbe0`; Run #558 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50601969160.

This is still a SQLite CI reference. The fixture's permission resolver is test-only and is not a production ACL adapter. No public DTO, MCP tool, production allow-list entry or production runtime implementation was added.

## 14. Own ContributionInput creation reference

Added the separate `contribution_input.create_own` CI command reference, sharing the validated registration path for initial ProfileAssignment and typed InputValues while deriving the target ProjectParticipant exclusively from the trusted Actor and requested Project.

Boundary checks:
- client-supplied `project_participant_id` is rejected; the handler resolves the Actor's own active ProjectParticipant inside the command UnitOfWork;
- the CommandDefinition requires exact `contribution_input.create_own` permission and does not allow Delegation;
- actual Actor is stored as `submitted_by_user_id`;
- Input, initial ProfileAssignment, typed InputValues and success AuditEvent commit atomically;
- self-command audit action is `CONTRIBUTION_INPUT_CREATED`, with no delegation reference;
- inactive participation, missing permission and audit failure are covered by tests.

CI evidence:
- Handler commit `8517f271ff62fbc07b2234fc22b124dcc0c49cd1`; Run #559 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602125722.
- Test/workflow commit `2ea3fdd98c31c19fb33ce6746d2377af3ca585b8`; Run #560 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602172610.

This remains SQLite CI reference code only. No production runtime or MCP allow-list change was made.

## 15. Evidence metadata under parent ContributionInput visibility

The own and Project ContributionInput CI read models now include nested Evidence metadata for linked Evidence records. Fields are limited to Evidence ID, type, filename, MIME type, size, description and created timestamp. Storage provider, URI/key, checksum and content links are not returned.

The own read query is restricted to the Actor's current active ProjectParticipant row. Rejoining under a new participation row does not restore access to Inputs from the prior participation. Tests also verify same-Project foreign-key enforcement and duplicate link rejection.

CI #563 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602729083.

Upload, attachment commands and binary-content delivery remain unimplemented. PT-07 size/MIME policy and storage-service contract are unresolved; no client-supplied URI/key or MIME is accepted as a substitute. See `docs/CLM_EVIDENCE_CI_BOUNDARY_AUDIT_2026-12-20.md`.

## 16. Own Evidence attachment CI command

Added `evidence.attach_own` as a CI-only command. It accepts only Input ID, Evidence ID and optional relation description; it rejects client-supplied identity fields and delegated context. Both parent Input and Evidence must be owned by the trusted Actor in the same Project; the Input's ProjectParticipant must be active. Duplicate links are rejected with `STATE_CONFLICT`. Link creation and success AuditEvent are atomic.

Tests cover cross-participant, cross-owner and cross-Project denial, duplicate link, permission denial, unsupported payload and audit rollback. Full CI #566 SUCCESS: https://github.com/Val-Pot/CLM/actions/runs/50602919864.

Upload, MeasurementEvidence attachment and binary-content delivery remain outside this command. No production permission mapping or MCP allow-list entry was added.
