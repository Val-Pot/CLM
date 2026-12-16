# SQLite append-only and immutability audit

Date: 2026-12-16  
Branch: `physical/mysql-design`

## Strict row-level append-only protection implemented

The SQLite DDL now contains BEFORE UPDATE and BEFORE DELETE abort triggers for five tables whose source requirements explicitly prohibit mutation of the stored row:

| Table | UPDATE | DELETE | Rationale |
|---|---|---|---|
| `audit_events` | blocked | blocked | Audit history is append-only; source also recommends DB-level trigger protection |
| `contribution_ledger_entries` | blocked | blocked | Posted ledger entries are append-only; corrections use separate records |
| `work_log_revisions` | blocked | blocked | Revision history is append-only |
| `governance_random_draws` | blocked | blocked | A recorded random draw/result is immutable |
| `governance_electorate_entries` | blocked | blocked | Electorate snapshot is immutable after capture/opening |

Total: 10 triggers. Trigger bodies abort the attempted operation; they do not rewrite data or silently ignore it.

The semantic smoke suite verifies for each table:
- valid INSERT succeeds;
- UPDATE fails;
- DELETE fails;
- the trigger inventory contains exactly the expected ten names.

GitHub Actions run **#82**, run ID **49881179899**, commit `6e6a831e70a8265fcb314d6cfa68ebc54beee71f`: **SUCCESS**; `APPEND_ONLY_AUDIT=PASS`, `APPEND_ONLY_TRIGGERS=10`.

## Deliberately not blanket-blocked

The following entities have lifecycle transitions or conditional immutability rules. A table-wide UPDATE trigger would contradict their physical specifications:

- `measurement_records`: measured payload/basis is immutable after fixation, but status may transition to SUPERSEDED.
- `method_versions`: definition must be immutable after use; unused draft/version management needs an explicit command rule.
- `verification_records`, `acceptances`, `contributions`, `contribution_valuations`: historical content is immutable, but record status may change.
- `governance_policies`, published profiles/agreements, voting snapshots: content immutability depends on publication/use state and approved lifecycle catalogues.
- `work_logs`: physical deletion prohibited; pre-lock updates require a matching WorkLogRevision in the same transaction; after lock only WorkLogCorrection is allowed.
- `work_log_corrections`, `review_items`, reviewer assignments and lock registry: lifecycle status/revoke/release updates are part of the process.
- `contribution_inputs` and `contribution_input_values`: immutable after registration; the exact application command boundary remains part of command-layer enforcement.

## Enforcement boundary

SQLite triggers protect these five strict tables in the derived test schema. They do not replace:
- database principals/privileges and migration/retention design in MySQL;
- transactional WorkLog + WorkLogRevision atomicity;
- immutable-column rather than immutable-row rules;
- status transition authorization, ACL and actor identity;
- protection from mutation through privileged migration/admin paths.

No MySQL trigger or privilege design is approved by this SQLite pass. MySQL 8.4 clean-install and transaction tests remain separate.
