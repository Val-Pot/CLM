# CLM MCP Agent Pilot — standalone package

This package is for **agent-driven testing through MCP**, not browser testing.
It contains the CLM source tree, the local-only MCP launcher, SQLite bootstrap,
two-identity local authentication, and the Kilo acceptance prompt.

## Start here

1. Read `docs/LOCAL_MCP_AGENT_PILOT_RUNBOOK_RU.md`.
2. Install dependencies from `requirements-mcp-pilot.txt`.
3. Set the four local environment variables described in the runbook.
4. Run `python -m tools.mcp_server.local_pilot --init` once.
5. Run `python -m tools.mcp_server.local_pilot`.
6. Configure Kilo to connect to `http://127.0.0.1:8765/mcp` using two
   independent MCP client identities.
7. Give Kilo `PILOT_WORKPACK/KILO_MCP_AGENT_ACCEPTANCE_PROMPT_RU.md`.

The package does not need GitHub access or a separate server. It must not be
exposed outside loopback. Do not use it in production. MySQL remains out of
scope.
