# CLM SQLite multi-tenant agent server pilot

**Status:** implementation candidate; not a production release until the external acceptance gate passes.

## Scope and tenancy

The service exposes the existing protected contract MCP catalogue to separately authenticated freelancer agents. It also serves the Project-scoped contribution-type catalog at `GET /projects/{project_id}/contribution-types`. A verified external identity maps by exact `(issuer, subject)` to one CLM User. `POST /registration/project` creates a private Workspace, Project, ProjectParticipant and Project-level FOUNDER assignment. One identity may create multiple projects with distinct UUIDv7 idempotency keys.

Each MCP operation remains behind the existing Command/Query authorization boundary. The server reads `config/acl/acl-manifest.v1.json` at startup and grants only role/permission pairs present in both the manifest's approved mapping and its exact `approval_policy.approved_grants` register. The existing resolver applies active validity windows, handles multiple role assignments, and enforces Project Manager precedence. An authenticated user without an approved grant in that Project is denied. The published MCP catalogue is the existing protected pilot allow-list, not arbitrary client-selected commands.

FOUNDER is a Project role only. No platform Founder role is created. Local Pilot Auth and its fixed two-token identities are not used by this server composition.

## OIDC

Configure a real OIDC provider to issue signed **access tokens** for this API. The verifier checks signature via HTTPS JWKS, exact issuer, audience, expiry, issued-at and subject. Only asymmetric algorithms from the configured allow-list are accepted (default RS256). Identity uses issuer + subject, never email matching.

Tokens require `clm:mcp` for MCP and the contribution-type catalog, `clm:register` for project creation, and `clm:onboarding` for invitation claims. Project invitation administration requires `clm:mcp`. Do not use ID tokens as API bearer tokens.

## Deployment

1. Point DNS for `CLM_DOMAIN` at the host; allow inbound TCP 80/443. UDP 443 is optional for HTTP/3.
2. Copy `.env.server-pilot.example` to `.env`, set the real domain, ACME email and OIDC values.
3. Initialize the persistent database once:

   ```sh
   docker compose --env-file .env -f docker-compose.server-pilot.yml build
   docker compose --env-file .env -f docker-compose.server-pilot.yml run --rm clm python -m tools.mcp_server.server_pilot --init
   ```

4. Start:

   ```sh
   docker compose --env-file .env -f docker-compose.server-pilot.yml up -d
   docker compose --env-file .env -f docker-compose.server-pilot.yml ps
   ```

MCP endpoint: `https://CLM_DOMAIN/mcp`. Project registration: `POST https://CLM_DOMAIN/registration/project`. Invitation routes: `POST /projects/{project_id}/invitations`, `GET /projects/{project_id}/join-requests?status=PENDING`, `POST /projects/{project_id}/join-requests/{join_request_id}/decision`, and `POST /onboarding/claim`. Contribution types: `GET /projects/{project_id}/contribution-types`. Caddy terminates HTTPS; the application port is private to the Docker network. Do not publish port 8765.

## Project registration

Use an access token carrying `clm:register` and `clm:mcp`, and a new UUIDv7 Idempotency-Key per project:

```http
POST /registration/project
Authorization: Bearer <OIDC_ACCESS_TOKEN>
Idempotency-Key: <UUIDv7>
Content-Type: application/json

{"project_name":"My project","workspace_name":"My workspace","project_description":"Project description"}
```

The verified issuer/subject determine the User. The request cannot select user, tenant or role IDs. Same key + same body replays the original result; same key + changed body is rejected. The default lifetime project limit is 10 Projects per verified issuer/subject pair; configure `CLM_MAX_PROJECTS_PER_IDENTITY` to a value from 1 to 1000.

## Backup and restore

Use the paired backup command after stopping all writes:

```sh
PYTHONPATH=. python -m tools.pilot.operations backup \
  --database /path/to/clm.sqlite \
  --journal /path/to/command-journal.sqlite \
  --destination /secure/off-host-staging \
  --quiesced
PYTHONPATH=. python -m tools.pilot.operations verify-backup \
  --manifest /secure/off-host-staging/clm-pilot-backup-<timestamp>/manifest.json
```

The command writes both SQLite files and a SHA-256 manifest to one timestamped directory, then verifies each database. Keep writes stopped for the entire two-file backup. Copy the directory to protected off-host storage. Restore both files together into a separate target, run integrity and readiness checks, and only then plan a controlled cutover.

## Explicit limitations

- SQLite is for modest traffic and low write concurrency. WAL and busy timeout do not provide MySQL row locks or multi-writer scalability.
- Only the existing protected contract pilot MCP catalogue is exposed; this is not the complete CLM surface. The contribution-type list is a separate authenticated HTTP read route, not an MCP tool.
- This is agent/MCP access, not a browser frontend.
- Evidence binary storage, notifications, billing, account recovery, IdP administration and a platform Admin console are not included.
- The real IdP must be configured and tested by the operator. `CLM_DOMAIN` is passed to the MCP SDK Host allow-list; the public hostname and hostname-with-port are accepted, while other Host values remain rejected. HTTPS, host firewall, secrets and off-host backups remain operational responsibilities.
- No MySQL DDL, migrations, driver, workflow or deployment is included.

## External acceptance gate (required before production use)

- [ ] Validate real access tokens from two different freelancer identities.
- [ ] Connect an MCP SDK client through the public HTTPS domain; verify no 421 and complete initialize/tools-list/tool-call handshake.
- [ ] Register a Project, issue a PUBLIC invitation, claim it as a second identity, and approve it as Founder.
- [ ] Read contribution types through the Project-scoped endpoint and use the returned ID in the agreement contribution rule.
- [ ] Complete a full Agreement/work/settlement payout lifecycle through MCP over the public Host header.
- [ ] Register projects for both identities and a second project for one identity.
- [ ] Confirm distinct internal Users and Project IDs.
- [ ] Verify each Founder can operate only within their own active Project.
- [ ] Attempt every published read and mutation against another freelancer's Project ID; every attempt must be denied without data disclosure.
- [ ] Reject invalid signature, wrong issuer/audience, expired token, missing scopes and unmapped identity.
- [ ] Restart containers and verify persistence.
- [ ] Restore a backup into a clean volume and verify integrity/startup.
- [ ] Confirm port 8765 is not externally reachable and no secrets are committed.
- [ ] Pass Python and SQLite CI workflows.

Passing repository CI alone is not a production sign-off.
