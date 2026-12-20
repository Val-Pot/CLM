# ContributionInput CI application slice

Date: 2026-12-20  
Scope: SQLite CI reference only.

## Purpose

The generic composition root in `tools/command_layer/application.py` is now
used by a concrete application slice in
`tools/command_layer/contribution_input_application.py`. This is an executable
composition of existing domain handlers, not an empty registry example.

## Registered operations

| Name | Kind | Implementation |
|---|---|---|
| `contribution_input.create_own` | Command | `CreateContributionInputForSelf` |
| `contribution_input.list_own` | Query | `read_own_contribution_inputs` |
| `contribution_input.list_project` | Query | `read_project_contribution_inputs` |

The create command has a fixed server-owned permission code, project lock
plan, and a server-side subject resolver that obtains the actor's active
ProjectParticipant from the current Unit of Work. The handler still derives
the submitter from trusted ActorContext and rejects client-supplied
ProjectParticipant selection.

The two queries have independent fixed permission codes. The injected query
access resolver must return current `QueryAccessFacts`; the QueryDispatcher
denies access before opening a read-only session. The read models reuse the
existing minimized handlers and do not expose storage keys or private evidence
locations.

## Explicit dependencies

The factory requires callers to supply:
- command authorization resolver;
- query access resolver;
- Unit of Work and read-only session factories;
- lock backend factory;
- audit event ID factory;
- ID factory and clock.

No role grants, access policy, or production adapter is inferred by the
composition module. The caller's resolvers must use trusted server-side facts.
The factory does not create Web, WhatsApp, Telegram, SMS, or production MCP
transports.

## Verification

`tests/contribution_input_application_contract_test.py` checks that the
three named operations are registered and frozen, an unregistered delegated
create operation remains unreachable, query denial occurs before read-model
SQL, and the command path cannot bypass the existing authorization resolver.

Existing domain contract suites continue to verify successful create-own
persistence, profile assignment, typed values, audit atomicity, own/project
query visibility, membership exit/rejoin behavior, and evidence minimization.

## Remaining work

This slice is not the full CLM MVP application. The next composition tranche
must add the remaining reviewed command/query families only when each has
complete handler, permission resolver, lock plan, audit behavior, and
transaction contract. Known gaps remain in Agreement/Party lifecycle,
WorkItem/WorkLog, profile lifecycle, Delegation lifecycle, review-stage reads,
Ledger/Balance reads, and audit read/export.

SQLite remains a CI reference only. No MySQL DDL, migration, production
runtime, production MCP allow-list, or PR is changed by this work.
