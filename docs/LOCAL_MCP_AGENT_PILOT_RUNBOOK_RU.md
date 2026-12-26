# Local MCP agent pilot — standalone runbook

This package runs the real protected CLM SQLite Command Layer behind the existing
MCP business-tool catalogue. It is intended for a local, two-identity acceptance
test by an external MCP agent such as Kilo. It is not a production runtime.

## Requirements

- Python 3.12
- Windows, macOS or Linux
- Network access only to install the pinned-range Python packages
- No GitHub account, repository clone, MySQL server, Clerk, Auth0 or external API

Install from the project root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-mcp-pilot.txt
```

## One-time local setup

Generate two unrelated secrets (at least 32 random characters each). Do not
commit them or send them in the source archive. In PowerShell:

```powershell
$env:CLM_ENV = "local"
$env:CLM_PILOT_LOCAL_AUTH = "1"
$env:CLM_PILOT_FOUNDER_TOKEN = "<random-founder-token>"
$env:CLM_PILOT_CONTRIBUTOR_TOKEN = "<different-random-contributor-token>"
python -m tools.mcp_server.local_pilot --init
```

The command creates `pilot-data/clm.sqlite` from the repository's canonical
SQLite schema and seeds one Project with two independent users, active
participants, Founder and Contributor Project roles, exact local identity
mappings, a BASIC process profile and one contribution type. It prints the
Project and fixture identifiers needed by the agent. It refuses to overwrite
an existing database.

## Start MCP

Keep the four environment variables in the same PowerShell session:

```powershell
python -m tools.mcp_server.local_pilot
```

The server binds only to `127.0.0.1:8765` and exposes the protected MCP endpoint
at `http://127.0.0.1:8765/mcp`. Do not change the host to a LAN/public address.

## Kilo MCP configuration

Add a local MCP server entry to Kilo's MCP configuration. The exact configuration
file depends on the installed Kilo version; use its MCP server settings UI or
configuration editor. Configure a Streamable HTTP connection to:

`http://127.0.0.1:8765/mcp`

Send the following HTTP header for the Founder identity:

`Authorization: Bearer <CLM_PILOT_FOUNDER_TOKEN>`

For the Contributor identity, use a second MCP connection/client profile with:

`Authorization: Bearer <CLM_PILOT_CONTRIBUTOR_TOKEN>`

If Kilo cannot configure per-server HTTP headers, use two separate MCP client
profiles/configurations. Never place either token in a prompt, tool argument,
repository file or shared log. The local pilot verifier maps the tokens to fixed
subjects `founder` and `contributor`; SQLite maps those exact subjects to the
two seeded CLM users.

## Test boundaries

- Every business operation goes through the existing MCP tool, Command Layer,
  guarded pilot application and SQLite adapters.
- The local two-role authorization profile is explicitly test-only. Founder
  commands are limited to the pilot command registry; Contributor receives only
  own ContributionInput creation, own work-log recording, version confirmation
  and settlement confirmation. Domain party checks still run.
- The adapter never marks email verified. PERSONAL invitation claims remain
  unavailable; do not weaken that contract.
- The pilot does not add fake business outcomes, write directly to business
  tables during execution, or accept actor/role IDs from MCP arguments.
- SQLite is the pilot database and is not a MySQL engine/concurrency proof.
- The command journal is stored separately at
  `pilot-data/command-journal.sqlite`.
- The server is loopback-only and fail-closed unless local auth is explicitly
  enabled. Production mode is rejected.

## Acceptance order for the agent

1. Connect with Founder and Contributor credentials separately.
2. List tools from both connections and confirm the same fixed protected pilot
   catalogue is published.
3. Confirm Contributor can create their own ContributionInput but cannot create
   an Agreement.
4. As Founder, create Agreement and add Founder/Executor parties.
5. Draft terms, configure repayment policy and contribution rule; both parties
   confirm, Founder publishes.
6. Contributor creates own ContributionInput and records work against the
   WorkItem.
7. Founder verifies, accepts, recognizes the contribution and completes work.
8. Founder creates the compensation obligation.
9. Founder records project income and allocates repayment; both parties confirm
   each Settlement.
10. Inspect agreement, work, compensation and settlement read models. Close the
    Agreement only when the real lifecycle rules permit it.
11. Record every MCP tool call, result, refusal and unresolved blocker in the
    supplied test log. Never bypass a refusal with SQL or fabricated state.

Use only IDs returned by the tools or the seed command. Generate UUIDv7 values
for DTO identifiers where the tool schema requires them. Keep the exact business
rules and six approved Contract & Repayment Lifecycle rules unchanged.
