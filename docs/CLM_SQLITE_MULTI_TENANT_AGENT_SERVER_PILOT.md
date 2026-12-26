# CLM SQLite multi-tenant agent server pilot

**Status:** implementation candidate; not a production release until the external acceptance gate passes.

## Scope and tenancy

The service exposes the existing protected contract MCP catalogue to separately authenticated freelancer agents. A verified external identity maps by exact `(issuer, subject)` to one CLM User. `POST /registration/project` creates a private Workspace, Project, ProjectParticipant and Project-level FOUNDER assignment. One identity may create multiple projects with distinct UUIDv7 idempotency keys.

Each MCP operation remains behind the existing Command/Query authorization boundary. The server resolves active membership and role for the exact requested Project ID. An authenticated user without membership in that Project is denied. The published MCP catalogue is the existing protected pilot allow-list, not arbitrary client-selected commands.

FOUNDER is a Project role only. No platform Founder role is created. Local Pilot Auth and its fixed two-token identities are not used by this server composition.

## OIDC

Configure a real OIDC provider to issue signed **access tokens** for this API. The verifier checks signature via HTTPS JWKS, exact issuer, audience, expiry, issued-at and subject. Only asymmetric algorithms from the configured allow-list are accepted (default RS256). Identity uses issuer + subject, never email matching.

Tokens require `clm:mcp` for MCP and `clm:register` for project creation. Do not use ID tokens as API bearer tokens.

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

MCP endpoint: `https://CLM_DOMAIN/mcp`. Project registration: `POST https://CLM_DOMAIN/registration/project`. Caddy terminates HTTPS; the application port is private to the Docker network. Do not publish port 8765.

## Project registration

Use an access token carrying `clm:register` and `clm:mcp`, and a new UUIDv7 Idempotency-Key per project:

```http
POST /registration/project
Authorization: Bearer <OIDC_ACCESS_TOKEN>
Idempotency-Key: <UUIDv7>
Content-Type: application/json

{"project_name":"My project","workspace_name":"My workspace","project_description":"Project description"}
```

The verified issuer/subject determine the User. The request cannot select user, tenant or role IDs. Same key + same body replays the original result; same key + changed body is rejected.

## Backup and restore

Use SQLite's online backup API, not a filesystem copy of a live database:

```sh
docker compose -f docker-compose.server-pilot.yml exec clm \
  python /app/scripts/backup_sqlite.py --source /data/clm.sqlite --destination /backups
docker compose -f docker-compose.server-pilot.yml exec clm \
  python /app/scripts/backup_sqlite.py --source /data/command-journal.sqlite --destination /backups
```

Mount or copy `/backups` to protected off-host storage. For restore, stop the service, preserve current files, restore both database and journal backups, run integrity checks, then restart.

## Explicit limitations

- SQLite is for modest traffic and low write concurrency. WAL and busy timeout do not provide MySQL row locks or multi-writer scalability.
- Only the existing protected contract pilot MCP catalogue is exposed; this is not the complete CLM surface.
- This is agent/MCP access, not a browser frontend.
- Evidence binary storage, notifications, billing, account recovery, IdP administration and a platform Admin console are not included.
- The real IdP must be configured and tested by the operator. HTTPS, host firewall, secrets and off-host backups remain operational responsibilities.
- No MySQL DDL, migrations, driver, workflow or deployment is included.

## External acceptance gate (required before production use)

- [ ] Validate real access tokens from two different freelancer identities.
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
