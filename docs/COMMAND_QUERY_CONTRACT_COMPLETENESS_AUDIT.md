# Command and Query Contract Completeness Audit — SQLite CI Reference

Date: 2026-12-22  
Branch: `sqlite/mcp-nested-reference-isolation`  
Scope: the three currently registered SQLite CI application surfaces. This is not a claim that the full 57-code ACL catalogue or the entire CLM MVP command matrix is implemented.

## Executive result

The machine-readable operation inventory now includes all three reusable CI composition builders:

1. Contribution lifecycle — 10 commands, 10 queries.
2. Agreement draft — 4 commands.
3. ProjectDecision — 1 command, 1 query.

Total: **15 commands and 11 queries (26 registered CI operations)**. The production MCP allow-list remains empty.

Every registered operation has at least one named executable contract-test module recorded in `docs/mcp_operation_inventory.json`. The current inventory adds `measurement.record` and `contribution_input.review_process` to the earlier 24-operation surface. The inventory guard checks exact operation-set equality, test-file existence, builder identity, and operation counts.

## Operation-level contract evidence

| Surface / operation family | Contract evidence |
|---|---|
| ContributionInput create-own | Trusted actor, own active participant, exact permission, immutable request fields, foreign Project denial, audit rollback |
| ContributionInput own/project queries | Independent read permissions, actor/participant filter protection, active membership, own visibility, project scoping, and defensive same-Project participant provenance for every returned Input |
| MeasurementRecord creation and review process | `measurement.record` validates the Input's required Agreement rule, exact MethodVersion, project, supersession and downstream lifecycle gates; `contribution_input.review_process` validates nested measurement/review histories and effective rule-assignment lineage |\n| Verification and Acceptance | Exact permissions, parent visibility, self-review/self-acceptance exclusion, Agreement rule gates, explicit supersession, immutable history, audit rollback |
| Contribution recognition | Exact permission, acceptance/measurement gates, Project and participant identity, InputValue ownership, exact Decimal allocation cap, supersession and withdrawal |
| Valuation | FULL historical profile, Agreement rule consistency, Project scope, basis continuity, supersession/withdrawal and audit rollback |
| Evidence upload registration | Authorization before storage I/O, content sniffing/size/filename checks, sealed server receipt, actor-derived ownership, duplicate locator rejection, foreign Project denial, metadata/audit rollback and staged-object cleanup |
| Evidence attachment | Own Input and Evidence ownership, Project identity, parent visibility, duplicate prevention, exact permission and audit rollback |
| Measurement Evidence attachment and binary access | Same-Project links, parent visibility, immutable measurement gate, duplicate prevention, permission checks on every binary access, provider not called before access checks |
| Ledger correction | Exact permission, foreign LedgerEntry rejection, full reversal, optional replacement, precision, entry-type compatibility, no correction of reversal/old legs, atomic audit rollback |
| Review, Measurement, Contribution and Ledger read models | Project filtering, own-participant scoping, immutable history, exact Decimal balance aggregation and server-owned EntryType direction |
| Agreement draft | Exact permission, same-Project active parties, draft-only mutation, version period/text/hash checks, foreign Agreement/Party rejection, audit rollback |
| ProjectDecision create/list | Exact create/view permissions, actor included in participant snapshot, same-Project active participants, foreign-project rollback, project-scoped read model and history preservation |

The per-operation test mapping is authoritative in the `contract_coverage` section of the inventory. The project isolation matrix is `docs/PROJECT_ISOLATION_TEST_MATRIX.md`.

## Important scope distinctions

### Registered CI contracts are not the entire ACL catalogue

The ACL catalogue contains 57 permission codes. The current CI inventory registers 26 named operations and does not implement all permissions as endpoints. A permission code appearing in a role/command matrix does not mean that a production command exists.

Notable command families and capabilities still outside the registered composition include, among others:

- Workspace and Project membership/role lifecycle;
- WorkItem and WorkLog lifecycle and correction/review workflow;
- Process Profile and MethodVersion catalog lifecycle;
- Delegation lifecycle and grant administration;
- Agreement party confirmation and version publication;
- ProjectDecision acknowledgement mutation;
- GovernancePolicy and GovernanceDecision production composition;
- audit read/export and other administrative operations.

Some have design documents, SQL fixtures, or isolated CI probes. Those artifacts are not promoted to registered application operations by this audit.

### Coverage is executable but not exhaustive fault injection

A test module mapped to an operation establishes that executable contracts exist. It does not assert that every branch, malformed value, concurrency interleaving, or injected failure point has a separate test. Remaining stage-specific and lifecycle gaps must be tracked separately rather than silently marked complete.

### ProjectDecision is a separate application surface

ProjectDecision has a reusable SQLite CI builder in `tools/command_layer/project_decision_application.py`. It is not merged into the Contribution lifecycle builder. The inventory now records it explicitly, including its create and list operations. Its read model is tested to exclude foreign Project decisions and participant rows.

### Production and persistence limits

- SQLite is a CI reference, not the canonical production database.
- No MySQL/InnoDB concurrency or locking conclusion is made here.
- The production MCP allow-list is empty.
- The CI builders and fixtures are not deployed production handlers or HTTP endpoints.
- Runtime role grants are not inferred from the ACL seed matrix; authorization resolvers remain explicit server dependencies.

## Acceptance criteria for this audit

- [x] Three CI application builders are inventoried separately.
- [x] Inventory totals equal 15 commands and 11 queries (26 operations).
- [x] All 26 registered operations have explicit test-module mappings.
- [x] An executable inventory guard checks exact coverage keys and test-file existence.
- [x] ProjectDecision cross-Project participant rejection and read-model isolation are tested.
- [x] Project isolation matrix includes all 26 registered operations.
- [x] Production MCP allow-list remains empty.
- [x] MySQL is not used.

## Conclusion

The registered SQLite CI command/query surface has a complete inventory and an executable test-module mapping. This closes the inventory and baseline contract-coverage audit for those 26 operations. It does **not** certify all 57 ACL permissions, all MVP command families, exhaustive edge-case coverage, production MCP readiness, or MySQL transaction behavior.
