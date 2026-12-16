# Append-only and immutable-record audit

Date: 2026-12-16  
Branch: `physical/mysql-design`

## Scope decision

Only tables whose physical specification explicitly describes the stored record or snapshot as append-only/immutable, without requiring an in-place lifecycle update, receive SQLite UPDATE and DELETE guards in this pass.

| Table | Source-model rule | SQLite enforcement | Reason |
|---|---|---|---|
| `audit_events` | AuditEvent is append-only; application UPDATE/DELETE prohibited; specification explicitly proposes BEFORE UPDATE/DELETE triggers and a restricted DB principal | BEFORE UPDATE + BEFORE DELETE triggers | Direct, explicit requirement |
| `contribution_ledger_entries` | Posted LedgerEntry is append-only; corrections create new entries; original entry is not modified/deleted | BEFORE UPDATE + BEFORE DELETE triggers | Direct, explicit requirement |
| `work_log_revisions` | Revision history is append-only | BEFORE UPDATE + BEFORE DELETE triggers | Direct, explicit requirement |
| `governance_random_draws` | Each draw is a separate immutable record | BEFORE UPDATE + BEFORE DELETE triggers | Direct, explicit requirement |
| `governance_electorate_entries` | Electorate snapshot is immutable after opening | BEFORE UPDATE + BEFORE DELETE triggers | Direct, explicit requirement |

The triggers reject both mutation and physical deletion. They do not prevent INSERT.

## Deliberately excluded from blanket immutability

| Table / area | Why no blanket UPDATE trigger |
|---|---|
| `governance_votes` | New vote version requires closing the prior row by setting valid_to; history is versioned, not write-once at row level |
| `measurement_records` | A predecessor transitions to SUPERSEDED when a new measurement is created; measured result and basis must remain immutable, but status transition is part of the model |
| `verification_records`, `acceptances` | A predecessor transitions to SUPERSEDED when a new record is created |
| `contributions`, `contribution_valuations` | Status transitions (ACTIVE/SUPERSEDED/WITHDRAWN) are represented in the model |
| `governance_policies`, `agreement_versions`, `method_versions` | Immutability is conditional on publication/effectiveness/use; a blanket trigger would also block legitimate draft or lifecycle changes |
| `work_logs` | Before downstream lock, permitted changes are accompanied by WorkLogRevision; later correction workflow is separate |
| `work_log_corrections`, `review_items`, `reviewer_assignments` | These contain review/lifecycle state transitions and are not globally write-once |
| `contribution_ledger_corrections` | The source spec defines atomic creation and immutable source LedgerEntry, but this pass does not infer a hard delete prohibition for the correction record without an explicit retention/deletion rule |
| `evidence` and links | Evidence content/access lifecycle and link retention are governed by separate ACL/evidence commands; no blanket trigger added without an explicit metadata mutation policy |

## Implemented SQLite guards

Ten triggers are present:

- `trg_audit_events_no_update`, `trg_audit_events_no_delete`
- `trg_ledger_entries_no_update`, `trg_ledger_entries_no_delete`
- `trg_work_log_revisions_no_update`, `trg_work_log_revisions_no_delete`
- `trg_governance_random_draws_no_update`, `trg_governance_random_draws_no_delete`
- `trg_governance_electorate_entries_no_update`, `trg_governance_electorate_entries_no_delete`

The semantic smoke suite attempts UPDATE and DELETE against a valid fixture row in each table. It also verifies that all ten named triggers exist.

## Engine and operational limitations

- SQLite triggers validate the derivative test schema only. They are not MySQL migration DDL.
- MySQL protection for AuditEvent additionally requires a DB principal without UPDATE/DELETE privileges; triggers are defense in depth. A privileged administrator may still alter schema/triggers.
- Exact MySQL 8.4 trigger syntax, privilege setup, migration ordering, and legitimate system maintenance/retention operations need a clean-install test on the selected MySQL 8.4 patch.
- No trigger is a substitute for authorization in the command service. Application writes must use the designated commands and Project serialization protocol.
- This audit does not define a universal retention policy or grant an application an exception to delete immutable records.

## Result

SQLite enforcement now covers the five explicit write-once/immutable record classes above. Other entities remain intentionally unguarded pending their defined lifecycle transitions or a specific retention/immutability decision.
