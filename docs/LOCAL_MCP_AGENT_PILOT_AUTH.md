# Local MCP agent pilot authentication

This module supplies only the local bearer-token verification adapter. It is
not a complete pilot launcher, user-registration system, or production IdP.
The protected business composition remains `build_pilot_mcp_application()` in
`tools/mcp_server/pilot_application.py`; it must still be given the real SQLite
application adapters and an identity resolver backed by the pilot database.

## Explicit enablement

Set `CLM_PILOT_LOCAL_AUTH=1` and `CLM_ENV=local`. Supply two independent random
secrets of at least 32 characters through `CLM_PILOT_FOUNDER_TOKEN` and
`CLM_PILOT_CONTRIBUTOR_TOKEN`. Do not commit the values or put them in the ZIP.
The tokens map to fixed external identities (`clm-pilot-local, founder`) and
(`clm-pilot-local, contributor`). A corresponding active identity mapping for
each subject must already exist in the SQLite database and resolve to the
correct CLM User. The adapter never creates users, participants, roles, grants,
or identity mappings.

The returned principal always has `email=None` and `email_verified=False`.
Consequently, this adapter cannot satisfy a PERSONAL invitation claim. It does
not weaken the PERSONAL invitation contract; use only the already-supported
public-invitation path where onboarding is part of the test setup.

The verifier refuses to initialize unless explicitly enabled, refuses
`CLM_ENV=production`, rejects weak or identical tokens, and fails closed for
unknown tokens. It does not replace the authorization resolver or any business
ACL checks.

## Important readiness boundary

This adapter alone does not make `python -m tools.mcp_server` a business MCP
server. That command intentionally starts the empty local protocol runtime.
A usable external-agent package additionally needs a tested local composition
entry point that provisions/opens the SQLite pilot database, binds the two
identity mappings to the intended Project participants, composes the exact
protected pilot application, and starts its authenticated Streamable HTTP
endpoint. Do not describe this adapter or the empty runtime as a runnable
end-to-end pilot.
