# CLM ACL Command Coverage Audit — 2026-12-19

**Branch:** `physical/mysql-design`  
**Status:** CI evidence register; not an ACL approval, seed approval, production-readiness claim, or authorization to add commands.

## 1. Executive result

The repository has a structurally validated permission catalogue and candidate role matrix, plus executable command-level authorization tests for the ordinary ProjectDecision slice. It does **not** yet have executable role-to-permission authorization coverage across the approved MVP command catalogue.

The distinction matters:

- Permission catalogue validation proves that 57 permission codes and their candidate role mappings are internally consistent.
- The manifest remains `candidate`; effective seed generation is disabled.
- Only one role grant is explicitly approved: `evidence.view` for `CONTRIBUTOR` with `OWN` scope.
- ProjectDecision command fixtures use explicit in-memory direct grants. They do not prove role assignment → permission resolution.
- A design matrix listing 93 authorization cases is not the same as 93 executable CI tests.

Therefore ACL runtime readiness is **not established**.

## 2. Evidence inspected

- `docs/CLM_ACL_COMMAND_MATRIX_MVP.md`, especially §4.1–§4.6 and §2.53.
- `docs/CLM_MVP_COMMAND_QUERY_CATALOG_CI_2026-12-19.md`, §§4–5.
- `config/acl/acl-manifest.v1.json`.
- `tools/acl/validate_seed_matrix.py`.
- `tests/acl/test_seed_matrix.py`.
- `tests/project_decision_command_query_contract_test.py`.
- `tests/project_decision_mutation_reference_test.py`.
- `tools/command_layer/core.py`.

## 3. Measured coverage

| Area | Evidence in CI | Result |
|---|---|---|
| Permission catalogue | Exact set equality between role matrix and manifest; 57 unique codes | Covered structurally |
| Candidate role mapping | Scope, role set, grant type and policy constraints validated | Covered structurally, not approved/runtime |
| Approved role grants | Manifest approval list contains one grant: `evidence.view / CONTRIBUTOR / OWN` | 1 approved grant only |
| Seed activation | Manifest status is `candidate`; `effective_seed_generation=false` | Correctly disabled |
| Role mapping authorization | No demonstrated runtime resolver deriving grants from active role assignments | Not covered |
| Command registry fixed permission | ProjectDecision definitions bind permission server-side | Covered for the ProjectDecision slice |
| Positive command authorization | ProjectDecision create, acknowledgement and supersession success paths use explicit fixture grants | Covered for this slice |
| Missing exact grant | Create, acknowledgement and supersession denied without exact fixture grant | Covered for this slice |
| Own-subject restriction | Acknowledgement resolves the participant row inside the transaction and denies another participant's row | Covered for this slice |
| Project/query scope isolation | ProjectDecision Query rejects Project mismatch; cross-Project participants are rejected on create | Partially covered; command actor-scope matrix remains incomplete |
| Delegation resolution | Core guard has delegation checks; no catalogue-wide command matrix coverage established | Partial / not established per command |
| Role-assignment escalation and allowlists | Static manifest validator checks allowlists; command execution coverage across all role changes not established | Structural only |
| Conflict-of-interest rules | Some domain smoke tests cover selected review/self-verification constraints | Not a complete ACL coverage substitute |
| Audit authorization/read scope | Audit writer is exercised in command fixtures; full `audit.view` query authorization is not demonstrated by the ProjectDecision tests | Open |

The permission catalogue's 57-code count is **not** a denominator for command coverage: several commands share one permission, some catalogue permissions are query-only, some operations are system-only, and some candidate operations are conditional or blocked. A valid command-coverage denominator must be generated from the approved command catalogue with each operation classified individually.

## 4. Executable ProjectDecision authorization slice

| Command / Query | Permission basis | Positive path | Negative path | Scope / subject checks |
|---|---|---|---|---|
| `project.decision.create` | `project.decision.create` | Successful atomic create with explicit grant | Missing exact grant → `FORBIDDEN` | Cross-Project participant rejected; ProjectDecision + snapshot + audit rollback |
| `project.decision.supersede` | `project.decision.create` | Successful successor creation with explicit grant | Missing exact grant → `FORBIDDEN` | Same-Project/current predecessor, self/cycle/multiple successor constraints; multi-session MySQL proof remains outstanding |
| `project.decision.acknowledge` | `project.decision.acknowledge` | Successful own-row acknowledgement with explicit grant | Missing exact grant → `FORBIDDEN` | Own participant row only; NOT_REQUIRED and invalid state rejected; idempotency and response history tested in CI reference |
| `project.decision.list` | `project.decision.view` | Query succeeds with explicit read grant | Create grant alone does not authorize Query | Project mismatch denied |

Relevant executable test locations:
- `tests/project_decision_command_query_contract_test.py`: create denial, independent Query permission, own-row guard and Project mismatch.
- `tests/project_decision_mutation_reference_test.py`: missing-grant denial for acknowledgement and supersession, own-row denial, idempotency and lifecycle cases.
- `tools/command_layer/core.py`: server-owned `CommandDefinition.permission_code`, dispatcher and in-transaction own-subject resolver.

These fixtures use explicit test grants. They do not seed or resolve real ProjectRoleAssignment / WorkspaceRoleAssignment records.

## 5. Catalogue-wide gaps

### 5.1 Ready-for-CI operations without demonstrated command-specific ACL tests

The catalogue marks the following operations READY_FOR_CI_CONTRACT, but the inspected test suite does not establish a complete executable positive/negative authorization pair for each operation:

- Workspace: `workspace.view`, `workspace.manage`.
- Project: `project.create`, `project.view`, `project.metadata.manage`.
- Delegation: `delegation.manage` create and revoke; delegated use must additionally prove original-grant and exact-scope checks.
- Audit: `audit.view`.
- Process profile: `project.process_profile.view`, `project.process_profile.manage`.
- Agreement: `agreement.create`.
- ContributionInput: `contribution_input.create_own`, `contribution_input.view_own`, `contribution_input.view_project`.

This is a gap in the inspected command-specific evidence, not a claim that no related domain or schema tests exist.

### 5.2 Conditional operations

Conditional catalogue entries must not be counted as covered merely because their permission code exists in the manifest. They need explicit prerequisites and ACL tests before being promoted:
- Workspace/Project membership transitions and role assignment.
- Project archive.
- Project participant listing.
- Profile reassignment.
- Agreement draft editing, party management, version publication and confirmation.
- Evidence upload/attach.
- WorkItem / WorkLog lifecycle and correction.
- Measurement, verification, acceptance, recognition, valuation and Ledger posting/correction.

### 5.3 Explicitly blocked, deferred or system-only

These are not missing positive tests; they must remain non-executable or trusted-system-only:
- Project arbitrary close/status transitions: `BLOCKED_DOMAIN`.
- Agreement archive/close: `BLOCKED_ACL`.
- ContributionInput edit/withdraw and Evidence detach/edit: `DEFERRED` / prohibited.
- Governance voting workflows: deferred from first MVP slice.
- Provisioning, catalog/seed mutation and AuditEvent append: trusted system/deployment/internal paths, not ordinary user commands.

### 5.4 Allocation

Allocation ACL is explicitly OPEN in the source decisions. Do not invent a permission or count Allocation as authorized by a nearby contribution permission. Its command coverage denominator stays excluded until the exact ACL decision is approved.

## 6. Role-to-permission mapping is a separate blocker

The current validator checks design consistency, including:
- exact 57-code catalogue parity;
- exact role-code set and scope compatibility;
- no business grants for Platform Operator;
- no base grants for Consultant;
- Project Manager's restricted base grants;
- elevated permissions being explicit;
- delegation allowlist and role-assignment allowlists.

It also deliberately rejects promotion while role grants remain unapproved and seed generation is disabled. The test suite confirms the manifest contains 157 pending mapping cells (41 candidate base mappings and 116 candidate explicit mappings) and exactly one approved grant.

Consequences:
1. A successful direct-grant command fixture proves only the command's guard behavior under supplied `AuthorizationFacts`.
2. It does not prove that a user's current role assignments produce those facts correctly.
3. It does not prove expiry, revocation, overlapping assignments, delegation source-grant validation or role-loss effects across all commands.
4. The candidate role matrix must not be silently treated as the production seed.

## 7. Required next CI increments

Recommended order:

1. **Build an operation-level catalogue register.** One row per operation, not one row per permission. Include status, exact permission/system basis, scope, own/object/delegation guards, and test references.
2. **Add executable role resolver tests.** Resolve active role assignments and permission mappings using fixture data; test grant, no grant, inactive/expired assignment, wrong scope, revoked assignment and unknown permission. Keep candidate grants disabled unless separately approved.
3. **Add command-specific allow/deny tests.** For each executable operation: authorized actor succeeds; missing permission is denied; wrong Project/Workspace is denied; own/object restrictions and conflict rules are checked where applicable.
4. **Test Delegation separately.** Direct grant required for delegator, one transferable permission only, exact Project/object scope, active expiry, no self-delegation, no escalation.
5. **Test role assignment separately.** Founder/PM allowlists, self-escalation denial, collective Founder changes and atomic audit.
6. **Keep system-only and blocked operations in negative registry tests.** Verify ordinary user dispatch cannot invoke them.
7. **Only after role mapping approval** enable the corresponding runtime/seed path. Do not infer approval from green structural CI.

## 8. CI resolver reference added

A first executable role-to-permission resolver reference was added:

- `tools/command_layer/role_permissions.py`
- `tests/acl/test_role_permission_resolver.py`

It reads the ACL manifest and activates only mappings that are both marked `approved` and present in `approval_policy.approved_grants`. The current effective set therefore remains exactly `evidence.view / CONTRIBUTOR / OWN`.

Covered resolver cases:
- active approved ProjectRole assignment resolves to server-side `AuthorizationFacts`;
- candidate Founder/Workspace Administrator mappings remain denied;
- wrong Project/Workspace scope is ignored;
- not-yet-valid and expired assignments are ignored;
- inactive User/ProjectParticipant is denied;
- ProjectRole authorization does not incorrectly require Workspace membership;
- actor/participant identity mismatch, unknown permission and unknown scope fail closed;
- `OWN` is returned as an explicit restriction marker, not silently converted into an unrestricted Project grant.

The resolver is deliberately a pure CI reference. It accepts `RoleAssignment` records supplied by a trusted reader; it does not query the database, seed permissions, implement a production adapter, or replace the Command Layer's own-subject/object guard. The `OWN` marker must be connected to the command's server-owned target resolver before an operation is exposed.

## 9. Current conclusion

The CI now has:
1. a static ACL design validator;
2. a limited executable role-to-permission resolution contract for the one explicitly approved grant;
3. executable ProjectDecision direct-grant command checks.

It still does **not** have catalogue-wide command ACL coverage, a production DB-backed role-assignment reader, or proof of complete runtime role-to-permission behavior. Candidate mappings remain inactive and seed generation remains disabled.

Next implementation should connect the trusted role-assignment reader to the resolver in CI using the existing SQLite schema as a fixture only, then verify the complete path from role assignment through resolved authorization facts and the shared Command Layer. No production DDL or grant approval is implied.


## 10. SQLite role-assignment reader integration added

The next CI increment connects the existing schema fixture to the approved resolver:

- `tools/command_layer/role_permissions.py`: `SQLiteRoleAssignmentReader`.
- `tests/acl/test_sqlite_role_assignment_reader.py`: integration tests against the actual `db/sqlite/schema.sql` fixture.

The reader runs only inside an active Command Layer Unit of Work and loads:
- the actor's active User and active ProjectParticipant in the requested Project;
- ProjectRoleAssignment rows and their ProjectRole codes;
- an active WorkspaceMember and WorkspaceRoleAssignment rows, when such membership exists.

The existing approved resolver then applies the manifest's explicit approval list and validity intervals. The resulting `AuthorizationFacts` are passed to the shared `CommandExecutionPipeline`; the positive integration case reaches the handler only after the Project anchor phase and the `OWN` subject guard.

Executable integration cases now demonstrate:
- an active database ProjectRoleAssignment for CONTRIBUTOR resolves the only approved `evidence.view / CONTRIBUTOR / OWN` mapping and reaches the shared command pipeline;
- a FOUNDER assignment does not activate candidate `project.decision.create`;
- an assignment whose `valid_to` equals the injected current time is expired;
- the reader rejects calls outside an active Unit of Work.

CI evidence:
- Commit: `7bb43808a957a2c9bffa19869dd8da4eee165646`.
- Run #396: [SQLite schema validation](https://github.com/Val-Pot/CLM/actions/runs/50526498775).
- Result: SUCCESS; ACL unit-test step completed successfully (43 tests in the ACL discovery suite).

Scope limits:
- This is a CI-only SQLite fixture reader, not a production database adapter or approved production SQL.
- Status predicates `ACTIVE` and `left_at IS NULL` are fixture-level predicates, not a new production status-policy decision.
- The pipeline test uses a no-op lock backend; it does not prove InnoDB locking, race safety, or production transaction isolation.
- `OWN` remains a restriction marker that must be paired with the command's server-owned subject/object resolver. The integration proves the existing own-subject guard path, not Evidence object ownership enforcement.
- The reader does not enable candidate mappings, generate seed data, or change the manifest's approval state.

The next meaningful ACL increment is to test object-level ownership for `evidence.view` and add focused Workspace-role reader cases (active, inactive, missing and duplicate membership), then connect exact role resolution to additional commands only when their grants and command contracts are approved.


## 11. Evidence OWN and Workspace role reader boundary tests

Added `tests/acl/test_acl_ownership_workspace_reader.py` against the canonical SQLite schema fixture.

Evidence ownership:
- The command's server-owned subject resolver looks up the Evidence row by Evidence ID and Project, then resolves the active ProjectParticipant for the Evidence `owner_user_id`.
- The shared Command Layer `own_subject_only` guard compares that owner participant with the authenticated actor's participant.
- Positive case: the actor can reach the handler for Evidence they own.
- Negative case: Evidence owned by another active Project participant is denied with `FORBIDDEN`.
- Missing Evidence fails with `NOT_FOUND` before the handler.
- This demonstrates the object-owner-to-participant path for the CI reference. It is not a production Evidence command implementation.

Workspace reader:
- Active WorkspaceMember causes its WorkspaceRoleAssignment rows to be projected into trusted `RoleAssignment` values with `WORKSPACE` scope.
- Inactive, left, or missing membership contributes no Workspace role assignments.
- Multiple WorkspaceMember rows for the same actor and Workspace fail closed (reader returns no resolution). The current SQLite fixture permits this duplicate, so this case is executable.
- A real `ApprovedRolePermissionResolver` test confirms that even an active `WORKSPACE_ADMINISTRATOR` assignment does not activate candidate `workspace.view`; no Workspace permission has been approved.

CI evidence:
- Commit: `73c06527fc52b40dae7af3b87707c938795d93db`.
- Run #399: [SQLite schema validation](https://github.com/Val-Pot/CLM/actions/runs/50526697554).
- Result: SUCCESS.
- ACL discovery suite: 52 tests, all passed.

No ACL grant was approved, no manifest status changed, and no production adapter, DDL, migration, or seed was created. The SQLite/no-op-lock test suite does not establish MySQL/InnoDB concurrency safety.


## 12. Project and Workspace candidate-scope denial tests

Extended `tests/acl/test_acl_ownership_workspace_reader.py` with explicit denial cases for the first Project/Workspace catalogue slice.

The tests use the actual SQLite schema role-assignment rows and the unchanged approved manifest:

- Workspace membership and an active Workspace Administrator assignment do not grant `project.view`.
- A Project CONTRIBUTOR assignment does not grant `project.view`; its only approved grant remains `evidence.view / OWN`.
- A Project FOUNDER assignment does not activate candidate `project.create`, `project.metadata.manage`, or `project.view`.
- A Workspace Administrator assignment does not activate candidate `workspace.view`, `workspace.manage`, or `project.create`.

This confirms separation of Workspace membership from Project data access and confirms that candidate role mappings remain inert. It does not prove the positive production authorization path for these commands: there are still no approved grants for them. The tests intentionally do not promote any candidate mapping or invent an approval.

CI evidence:
- Commit: `493688d5dd66e13f83b2b2f2fb99c2e5b5321d44`.
- Run #401: [SQLite schema validation](https://github.com/Val-Pot/CLM/actions/runs/50526845639).
- Result: SUCCESS.
- ACL discovery suite: 56 tests, all passed.

No production role grants, DDL, migrations, seed generation, or production adapters were added. No-op SQLite lock fixtures do not establish InnoDB concurrency safety.


## 13. Delegation deny-by-default boundary tests

Added `tests/acl/test_delegation_acl_boundary.py` against the canonical SQLite schema fixture and the unchanged approved ACL manifest.

Evidence established:

- No Project role in the current candidate role set (FOUNDER, PROJECT_MANAGER, CONTRIBUTOR, REVIEWER, OBSERVER, CONSULTANT) resolves the unapproved `delegation.manage` permission.
- No role assignment also resolves to no permission, as expected.
- Both create and revoke command paths using `delegation.manage` fail with `FORBIDDEN` before the handler and AuditEvent writer are reached.
- Denied command paths do not create or mutate Delegation rows.
- The delegator's identity alone is not treated as a grant.

Important boundary: these tests prove the current deny-by-default ACL boundary only. They do **not** implement or prove successful Delegation creation, revocation, delegated command execution, exact object-scope matching, expiry enforcement, or the no-subdelegation / no-escalation rules. Those positive lifecycle/use contracts require a separately approved permission basis and dedicated CI reference tests. In particular, the catalogue's `READY_FOR_CI_CONTRACT` label does not override the currently unapproved role→permission mapping.

CI evidence:
- Commit: `19b3f506a46b7431080b30135db2ee07336637d6`.
- Run #403: [SQLite schema validation](https://github.com/Val-Pot/CLM/actions/runs/50527047503).
- Result: SUCCESS.
- ACL discovery suite: 61 tests, all passed.

No role grant was approved, no ACL manifest or seed status changed, and no production Delegation adapter, DDL or migration was added. SQLite/no-op lock fixtures do not establish InnoDB concurrency safety.


## 14. Delegation eligibility policy reference

Added a separate CI-only policy evaluator:

- `tools/command_layer/delegation_policy.py`
- `tests/acl/test_delegation_policy.py`

The evaluator reads the existing `delegation` section of `config/acl/acl-manifest.v1.json`. The manifest currently identifies exactly one transferable permission code: `contribution_input.create_for_other`. It also requires direct permission held by the delegator, prohibits self-delegation and subdelegation, prohibits scope widening, and requires validity checks on every use.

Tests cover:
- the exact transferable-permission allowlist (no other permission is transferable);
- Project scope equality;
- object scope preservation and narrowing, with widening or changing a delegator's object scope denied;
- self-delegation and subdelegation denial;
- direct permission requirement;
- unknown and non-transferable permission denial;
- required, positive validity interval and expiry;
- repeated validity check at use time;
- incomplete object scope rejection.

**Critical distinction:** the policy evaluator checks whether a proposed Delegation satisfies the manifest's transfer constraints. It does not prove that the delegator currently has an effective grant. The `delegator_has_direct_permission` input must be supplied by a trusted authorization resolver. In the current ACL manifest, the role mappings for both `delegation.manage` and `contribution_input.create_for_other` remain candidate/unapproved; therefore no Project role can currently create a real Delegation through the approved role resolver. The policy-positive tests are isolated reference tests, not a production authorization grant.

CI evidence:
- Policy test commit: `ae41a22bbbbf919bd7444bca7131d930af2a91a3` (initial run exposed an object-scope pair validation defect).
- Corrected implementation commit: `d4e6c618e1bf53f51650fc88516d5c34d502cab9`.
- Run #406: [SQLite schema validation](https://github.com/Val-Pot/CLM/actions/runs/50527300967) — SUCCESS.
- ACL discovery suite: 75 tests, all passed.

No ACL grant approval, manifest/seed promotion, production Delegation lifecycle, DDL, or migration was performed. SQLite/no-op lock tests do not establish MySQL/InnoDB concurrency safety.


## 15. Delegation use authorization reference

Extended the CI reference from eligibility checks to one-use authorization against a persisted Delegation row:

- `SQLiteDelegationUseReader` in `tools/command_layer/delegation_policy.py` loads the Delegation, its delegator ProjectParticipant and delegate User inside an active Unit of Work.
- `authorize_delegated_use` verifies the trusted actor is the designated delegate; the command permission matches; Project and target participant match; object scope matches exactly when constrained; the Delegation is ACTIVE and not revoked; the delegator participant and delegate User remain active; the delegator still holds the underlying permission directly; and the validity interval includes the current use time.
- The current delegator permission check is injected as a resolver callback and is invoked inside the active Unit of Work. A cached boolean or client-provided claim is not a valid production source.

Tests in `tests/acl/test_delegation_use_authorization.py` and `tests/acl/test_sqlite_delegation_use_reader.py` cover the policy boundary and persisted-row path, including wrong actor, permission, Project, subject participant, object, revocation, expiry, inactive parties, loss of the delegator's direct permission, and the active-UoW requirement.

**Scope of evidence:** this is a CI-only reference. The SQLite reader's direct-permission resolver is a test seam; it does not activate candidate role mappings. No successful production Delegation can currently be issued through the approved role resolver because `delegation.manage` and `contribution_input.create_for_other` remain unapproved. The tests do not implement ContributionInput creation or write business rows/AuditEvent. A production adapter must resolve the delegator's direct grant from trusted current authorization state and record the actual delegate as actor plus the Delegation ID in the same transaction.

CI evidence:
- Reader commit: `2b38113167caae4a5ac2b374962ec8efedd09b8c`.
- Run #410: [SQLite schema validation](https://github.com/Val-Pot/CLM/actions/runs/50527547764) — SUCCESS.
- ACL discovery suite: 94 tests, all passed.

No role grant approval, ACL manifest promotion, production adapter, DDL, or migration was performed. SQLite/no-op lock fixtures do not establish InnoDB concurrency safety.


## 16. Delegated ContributionInput command CI reference

Added a CI-only command handler and end-to-end dispatcher test:

- `tools/command_layer/contribution_input.py`
- `tests/acl/test_delegated_contribution_input_command.py`

The reference command `contribution_input.create_for_other` runs through the shared CommandDispatcher and CommandExecutionPipeline. It:
- accepts a target ProjectParticipant and ContributionType, but does not accept actor, submitter, Project, permission or Delegation identity from payload;
- checks the target participant is active in the requested Project and the ContributionType is active;
- records `project_participant_id` as the contribution owner and the authenticated actor as `submitted_by_user_id`;
- appends `CONTRIBUTION_INPUT_CREATED_FOR_OTHER` AuditEvent with the actual actor and the Delegation ID;
- keeps the business insert and AuditEvent in the same Unit of Work, with a forced audit failure proving rollback.

The test exercises the real SQLite `delegations`, `contribution_inputs` and `audit_events` tables, the persisted Delegation reader, the shared authorization guard and dispatcher. Negative tests cover a wrong target, revoked Delegation and attempts to smuggle actor/Delegation fields in the payload.

**Important limitation:** the fixture supplies the delegator's direct permission as a test resolver result and constructs the delegate's active authorization facts from controlled test records. It does not prove that the current role-assignment-to-permission resolver can issue either `delegation.manage` or `contribution_input.create_for_other`; both grants remain candidate/unapproved. It is not a production command, not a real MCP tool and not evidence of InnoDB concurrency safety. The handler is a CI reference and deliberately does not implement ContributionInputValue creation.

CI evidence:
- Command and test commit: `4e38617106b117881aece0f7f373f34bad89a572`.
- Run #415: [SQLite schema validation](https://github.com/Val-Pot/CLM/actions/runs/50528082869) — SUCCESS.
- ACL discovery suite: 99 tests, all passed.

No ACL grant was approved, no production adapter or MCP server was created, and no DDL or migration was added.
