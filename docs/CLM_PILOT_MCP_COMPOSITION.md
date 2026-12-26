# Protected SQLite Pilot MCP Composition

## Entry point

The authenticated pilot MCP application is composed by:

- `tools.mcp_server.pilot_application.build_pilot_mcp_application`

It builds both command applications itself:

1. `build_pilot_application()` for the economic and Agreement lifecycle.
2. `build_pilot_input_application()` for the participant's own ContributionInput.

The resulting ASGI application exposes one authenticated Streamable HTTP MCP endpoint at `/mcp`.

## Published tools

The fixed pilot catalogue contains 25 tools:

- 20 Agreement, work and settlement commands.
- 4 Agreement/work/compensation/settlement queries.
- `clm.contribution_input.create_own`.

The pilot catalogue includes `clm.settlement.cancel`. It does not publish unrelated CI catalog operations such as project-wide ledger mutations, evidence upload, reviewer delegation or consultant access.

The exact contract tool set is `PILOT_CONTRACT_TOOL_ALLOWLIST` in `tools/mcp_server/pilot_application.py`. It is derived from the pilot command/query allow-lists and the fixed operation map. Module import fails if a pilot command or query has no MCP mapping.

## Required composition inputs

`build_pilot_mcp_application()` receives:

- `journal_path`: separate SQLite command journal file.
- `economic_application_kwargs`: adapters and factories required by `build_pilot_application()`.
- `contribution_input_application_kwargs`: adapters and factories required by `build_pilot_input_application()`, including `query_access_resolver`.
- `token_verifier`: provider-specific verifier that validates the bearer token.
- `identity_resolver`: trusted mapping from the verified external identity to the internal user identity.
- `required_scope`: defaults to `clm:mcp`.

The two application kwargs mappings must contain the exact same objects for:

- `unit_of_work_factory`
- `read_only_session_factory`
- `authorization_resolver`
- `lock_backend_factory`
- `clock`

This prevents the Agreement and ContributionInput paths from accidentally targeting different databases or using different security adapters. Audit-event and identifier factories may remain separate.

## Security boundaries

- MCP DTOs do not accept actor IDs, project roles, grants or permission codes.
- The authenticated middleware resolves the request-scoped `ActorContext`.
- ContributionInput creation is routed only through the guarded own-subject command endpoint. Core resolves the active participant from the authenticated actor.
- Agreement commands and queries use the guarded pilot economic application and its exact command/query allow-lists.
- The pilot command journal records both command families.
- The pilot pre-commit invariant checks remain installed inside each command transaction.
- The contract tool adapter uses fixed operation mappings and strict input/output DTOs; no client-selected command name is accepted.

## Scope and deployment status

This is an authenticated **SQLite pilot composition**, not a production MCP approval or deployment.

The factory requires provider-backed token verification and identity mapping to be supplied by the deployment. It does not create user identities, project participants, project roles, process-profile versions or Agreement parties. Those records must be prepared separately before inviting a real participant.

Before a real participant uses the pilot:

1. Create and verify the ProjectProcessProfile.
2. Create the project participants and assign the intended project roles.
3. Verify the Founder and Contributor ACL grants.
4. Take and verify a recoverable backup of the SQLite database and the separate command journal.
5. Configure the real token verifier and external-identity resolver.

Production MCP allow-lists, MySQL DDL/migrations and production server startup remain unchanged.
