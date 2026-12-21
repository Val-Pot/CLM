# CLM — Production SQLite economic authorization block

**Status:** implementation candidate; PR verification required.
**Database:** SQLite only. No MySQL DDL, migrations, runtime or tests are part of this block.

## Purpose

Connect the economic application command authorization callback to persisted SQLite role assignments rather than a CI-only fake resolver. The callback is suitable for injection into `build_sqlite_economic_application` and the shared Command Layer composition.

## Implementation

- `SQLiteAuthorizationRepository` now accepts an explicitly injected `ApprovedRolePermissionResolver`; its default remains the canonical base-manifest resolver for existing callers.
- `SQLiteEconomicAuthorizationResolver` loads the canonical ACL manifest plus the separate economic ACL extension through `build_economic_role_permission_resolver`.
- For every command, the callback reads active User, active ProjectParticipant, Project and Workspace context, persisted ProjectRoleAssignment rows, and active Workspace membership/role rows through the same active SQLite Unit of Work used by command execution.
- Actor identity is accepted only as a trusted `ActorContext`; role codes and validity intervals are read from SQLite. The callback does not accept caller-selected roles, permission codes or grant types.
- Authorization is evaluated against the combined catalog, but `ApprovedRolePermissionResolver` activates only entries present in canonical `approval_policy.approved_grants`.
- The current canonical approved-grant inventory still contains only `evidence.view / CONTRIBUTOR / OWN / CON-01`. All economic extension mappings and economic command candidates remain non-authorizing.
- No query policy is changed: Agreement economic queries continue to require active Project membership and a persisted active AgreementParty, independently of command ACL grants.

## Verification added

`tests/acl/test_sqlite_economic_authorization_runtime.py` exercises the resolver through the shared `CommandExecutionPipeline` and a real SQLite schema fixture:

- persisted Contributor assignment resolves the one canonical approved `evidence.view` grant;
- every distinct permission referenced by the economic command candidate matrix and extension is denied for FOUNDER, PROJECT_MANAGER, CONTRIBUTOR, REVIEWER, OBSERVER and CONSULTANT;
- expired role assignments are denied;
- inactive ProjectParticipant rows are denied;
- unknown permission codes fail closed.

The test is added to the Python Command Layer CI harness. The existing full MCP E2E remains an application/domain integration test with injected CI identity and authorization fixtures; it is not represented as production identity-provider validation.

## Production boundary

This block wires real SQLite role-assignment reads into the command authorization callback. It does not approve candidate economic grants, open production MCP tool allow-lists, deploy an identity provider, or claim multi-process/concurrent production locking. Those remain separate acceptance gates.

## Next acceptance gate

Before any economic MCP operation is enabled, the owner must approve the exact role-to-permission matrix and grant types. After that governance decision, implement an approval artifact and regression tests that prove only the approved rows become effective. Until then, economic commands remain denied even when a user has an active ProjectRoleAssignment.
