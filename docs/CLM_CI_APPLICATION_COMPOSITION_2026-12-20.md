# CLM CI Application Composition Root — 2026-12-20

## Purpose

`tools/command_layer/application.py` adds one explicit composition root for the SQLite/Python CI reference. It constructs the Command and Query registries, freezes both, wires the shared CommandDispatcher/QueryDispatcher, and exposes delivery-neutral endpoints.

## Security and completeness rules

- Every command definition is supplied explicitly by the composition caller. Its permission code, lock-plan resolver and handler are server-owned `CommandDefinition` fields.
- Every query definition is supplied explicitly with its independent access resolver and handler.
- Shared authorization resolver, lock backend factory and audit writer are mandatory inputs. There are no permissive defaults.
- Duplicate names fail during composition.
- Registries are frozen before endpoints are returned. Unknown names fail closed.
- Empty definition lists produce empty endpoints; no catalogue operation is silently enabled.
- The composition root does not infer permission grants, synthesize lock plans, or create audit events itself. Those remain obligations of the supplied, reviewed definitions and adapters.

## Test coverage

`tests/application_composition_contract_test.py` verifies:

1. both registries are built and frozen through the existing dispatcher contracts;
2. only supplied operation names are reachable;
3. empty composition does not implicitly expose domain operations;
4. duplicate command/query names fail closed;
5. missing shared authorization dependency is rejected.

## Current limitation

This is the application composition mechanism, not yet a fully populated MVP application. The repository audit still does not provide a complete, reviewed set of command/query definitions with concrete SQLite authorization resolvers, typed lock-plan resolvers and audit writers for every catalogued operation. The composition root deliberately refuses to fabricate those missing pieces.

No production API, production MCP allow-list, MySQL schema, migration or seed is changed. SQLite remains a CI reference only.