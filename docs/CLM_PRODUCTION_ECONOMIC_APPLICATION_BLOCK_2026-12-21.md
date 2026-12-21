# CLM Production Economic Application — Block Contract

**Date:** 2026-12-21  
**Branch:** `sqlite/production-economic-application`  
**Parent:** `sqlite/canonical-contract-economics`  
**Persistence target:** canonical SQLite only

## Purpose

Move the existing end-to-end Agreement, Compensation and Settlement lifecycle
from a CI-only reference composition toward a controlled application surface.
The scope is the complete economic process, not another isolated command or
schema exercise.

## Existing baseline

The parent branch supplies the canonical nine-table economic persistence model,
the shared Core Command/Query dispatchers, Agreement draft and version lifecycle,
work verification/acceptance/recognition, compensation obligations, project
income events, repayment allocation, bilateral settlement confirmation and
Agreement closure. The full Founder/Executor lifecycle already has a SQLite
MCP E2E fixture.

The remaining gap is not the absence of basic lifecycle handlers. It is the
lack of a production-facing composition boundary that combines:
- the canonical economic application;
- the approved ACL policy and trusted identity mapping;
- operation-specific commands and read models;
- a closed MCP publication catalogue;
- end-to-end proof that denied operations never reach handlers and that
  cross-Project and output-visibility boundaries hold.

## Architecture decisions

1. **One economic application.** Agreement, Compensation and Settlement are
   composed over the same Core Unit of Work, repository bundle, audit writer,
   lock backend and read-only session factory.
2. **No transport authority.** Founder/Executor party roles are resolved from
   persisted AgreementParty records. Project and user identity come from the
   trusted authenticated principal. Neither role nor actor identity is accepted
   as a caller-controlled MCP field.
3. **Two authorization layers.** Core ACL permission checks are required before
   command handlers. Domain rules then enforce AgreementParty-specific powers.
   Query access is independently checked before read-model handlers.
4. **Closed publication.** The application delivery surface has separate,
   immutable command and query allow-lists. Both default to empty. Unknown
   names, wildcards, prefixes and client-selected operation dispatch are denied.
5. **MCP is not the ACL.** A registered MCP tool is only a transport binding.
   Every call must still traverse the allow-listed endpoint, Core ACL, domain
   invariants and project-scoped repositories.
6. **SQLite is canonical for this work.** No MySQL DDL, migrations, clients,
   workflows or concurrency claims are added. SQLite tests prove application
   and relational logic only.

## Operation families in scope

### Agreement
- create Agreement and manage draft parties/version;
- add contribution rules and immutable repayment policy;
- record exact-version Founder/Executor confirmations;
- publish only after all required parties confirm the same version hash;
- close only after work and economic obligations are fully resolved.

### Compensation
- verify, accept and recognize governed Executor work;
- create a version-bound obligation from accepted and recognized source inputs;
- record immutable project income and eligible expenses;
- allocate positive net income according to the published repayment policy;
- preserve exact decimal arithmetic and outstanding-principal bounds.

### Settlement
- create one pending Settlement per allocation;
- accept confirmations only from the matching persisted Agreement parties;
- transition to paid only after both Founder and Executor confirmations;
- reconcile paid and outstanding balances from canonical records.

### Queries
- Agreement summary;
- WorkItem list;
- Compensation summary;
- Settlement list.

## ACL and publication gates

The existing ACL manifest distinguishes candidate mappings from approved grants.
Candidate role mappings must not be treated as authorization. This block must
add explicit permission coverage and tests for every command and query, but no
new role grant is considered approved merely because it appears in a matrix.

Until the role-to-permission decisions are explicitly approved:
- the production command allow-list remains empty;
- the production query allow-list remains empty;
- the MCP production catalogue publishes no economic tool;
- CI-only test tools remain separate from production publication.

The role matrix must distinguish at least Founder, Executor, Project Manager,
Reviewer, Contributor and Observer. Party-derived Founder/Executor authority
must remain a second domain check and must not be inferred solely from a global
Project role.

## Delivery sequence and acceptance criteria

### E1 — Application composition and delivery gate
- expose a single SQLite economic application;
- verify all registered command/query names against exact immutable allow-lists;
- prove empty allow-lists deny before Core/read-model handlers;
- prove only exact named operations can pass the delivery gate.

### E2 — ACL completeness
- enumerate all Agreement, Compensation, Settlement commands and queries;
- map each operation to a permission code and candidate role policy;
- validate approved grants separately from candidate mappings;
- test active/inactive users, membership, project scope, role validity and
  denied-before-handler behavior;
- retain domain Founder/Executor checks independently.

### E3 — MCP tool publication
- define strict input and bounded output DTOs for each published operation;
- publish only operations present in the reviewed allow-list;
- prohibit generic operation-name dispatch and caller-supplied actor/role fields;
- test authenticated identity mapping, malformed input, denied operations,
  cross-Project isolation and output field minimization.

### E4 — Full economic E2E and reconciliation
- run Agreement creation through closure through the same unified Core and MCP
  boundary;
- include multiple WorkItems and the four-installment repayment scenario;
- independently reconcile income, expenses, allocations, settlements,
  confirmations, paid and outstanding principal from canonical SQLite tables;
- prove rollback and idempotency boundaries where specified.

### E5 — CI and release review
- run Python compile, application, ACL, MCP DTO, MCP transport and SQLite schema
  suites;
- record exact command output and remaining limitations;
- open a reviewable PR targeting the parent feature branch;
- do not merge automatically and do not change `main`.

## Explicit non-goals

- MySQL schema, migrations, adapters, CI services or InnoDB concurrency tests;
- production database deployment or claims of production readiness;
- enabling role grants without approval;
- publishing the MCP economic catalogue by default;
- automatic merge of PR #36, PR #37 or this block.

## Implementation recorded on the feature branch

- `tools/command_layer/economic_application.py` composes the existing lifecycle
  over canonical SQLite and wraps the Core endpoints in separate exact-name
  command/query gates. Both gates default to empty.
- `tools/mcp_server/contract_business_server.py` now supports fixed-name MCP
  registration under an explicit immutable tool allow-list. The CI factory
  retains its legacy full fixture catalogue; the production factory defaults
  to zero tools.
- `tools/mcp_server/production_contract_application.py` binds authenticated
  MCP publication to both application operation allow-lists and the explicit
  MCP tool allow-list. Authentication verifier and identity resolver are
  injected; no caller-supplied actor or party role is accepted.
- `config/acl/economic-application-candidate.v1.json` records proposed command
  permissions and party-scoped query visibility. These are deliberately
  candidates, not approved role grants. No permission was silently promoted
  into the authoritative ACL approval list.
- Publication tests cover empty default catalogues, exact tool publication,
  mismatched application/MCP allow-lists, and query-vs-command gate separation.
  ACL tests check full tool-operation coverage and the empty production policy.

## Current implementation boundary

E1 is implemented as a deny-by-default SQLite application boundary. The MCP
registration gate is implemented and defaults to no tools. The candidate ACL
matrix covers every economic MCP operation, but the role mappings remain
unapproved. Therefore E2's approval decision and any non-empty production
allow-list are intentionally outstanding. Full E2E execution through the new
production composition and the complete CI result remain release gates, not
assumed successes.

## E2 ACL extension registration

The canonical ACL manifest and its 58-permission seed matrix remain unchanged.
The economic command layer needs 15 additional operation permission codes,
which are held in a separate versioned extension:
`config/acl/economic-application-acl-extension.v1.json`.

The extension contains 17 role-mapping rows, all explicitly marked
`candidate`, and declares `effective_authorization=false`. Its schema is
`config/acl/economic-application-acl-extension.schema.json`. The extension
targets canonical ACL manifest version `1.0.0`; the loader rejects a version
mismatch, duplicate permission codes, non-Project scope and any non-candidate
grant.

`tools/command_layer/economic_acl.py` composes the base manifest and extension
in memory for permission-catalog lookup and ApprovedRolePermissionResolver.
The approved-grant register remains exactly the pre-existing
`evidence.view / CONTRIBUTOR / OWN` grant. Candidate extension rows are
registered for validation but remain non-authorizing. Existing ACL seed-matrix
counts and validator expectations are not modified.

Regression tests exercise every economic command mapping through the combined
resolver using otherwise-active identity and role-assignment facts, and assert
that no candidate mapping resolves to authorization.
## Production-boundary E2E coverage

The existing full contract scenario has been moved behind the new economic
application and production MCP composition in
`tests/mcp/test_contract_lifecycle_mcp_e2e.py`. The test uses injected CI
identity and authorization adapters but exercises the actual operation-specific
MCP tools, application allow-lists, Core dispatchers, SQLite Unit of Work and
read-only query path.

The scenario covers:
- Agreement creation, Founder/Executor parties, draft version, repayment policy,
  contribution rule, bilateral version confirmation and publication;
- two WorkItems, Executor work logs, Founder verification and acceptance,
  recognition and WorkItem completion;
- one CompensationObligation for 1,000 TST;
- four project-income events, four allocations of 250 TST and four bilateral
  Settlements (eight party confirmations);
- attempted early closure, final closure, post-closure denial and independent
  reconciliation of income, expenses, allocations, settlements and confirmations.

This is a CI SQLite integration test. Its injected authorization resolver is a
test fixture; it does not approve candidate production ACL grants or validate a
real external identity provider.

## E2 implementation boundary after ACL extension

The 15 economic permission codes are now registered through a separate
extension without changing the canonical 58-code ACL baseline. The 17 proposed
role mappings remain candidates. The full contract E2E test now traverses the
authenticated production MCP composition with explicitly enabled test
allow-lists and a CI-only authorization resolver. It does not approve production
role grants or validate a real identity provider.
