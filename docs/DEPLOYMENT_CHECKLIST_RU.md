# CLM SQLite Server Pilot — checklist

## Host and build
- [ ] Linux host, Docker Engine and Compose v2 available.
- [ ] DNS points to host; inbound TCP 80/443 allowed.
- [ ] Public firewall blocks port 8765.
- [ ] Persistent volumes and off-host backup storage prepared.
- [ ] Source checkout pinned to approved commit and clean.
- [ ] scripts/validate_server_pilot_deployment.sh passes.

## OIDC and identity
- [ ] Real OIDC provider selected; HTTPS issuer and JWKS verified.
- [ ] API access-token audience and asymmetric signing algorithm configured.
- [ ] Required scopes configured: clm:mcp, clm:register, clm:onboarding as needed.
- [ ] Exact issuer+subject mappings exist and are ACTIVE.
- [ ] No email-based identity linking; no ID token used as API bearer token.
- [ ] Secrets kept outside Git and image.

## Initialization and runtime
- [ ] Compose config and Docker image build pass.
- [ ] --init run once on a new empty volume.
- [ ] SQLite integrity and schema checks pass.
- [ ] Workspace, Project, users, participants, profile, mappings and roles prepared.
- [ ] Readiness check returns READY.
- [ ] HTTPS /healthz returns 200.
- [ ] MCP initialize/list/call succeeds with a real access token.
- [ ] Restart preserves business DB and command journal.

## Acceptance and recovery
- [ ] Two independent identities tested.
- [ ] Registration and invitation/claim/approval tested.
- [ ] Cross-project reads and writes denied.
- [ ] Agreement/work/acceptance/obligation/repayment lifecycle tested.
- [ ] Invalid token, issuer, audience, expiry, scope and unmapped identity denied.
- [ ] Backup contains both databases and manifest.
- [ ] verify-backup passes.
- [ ] Restore to isolated volume and readiness check pass.
- [ ] External acceptance gate completed and reviewed.

## Go-live
- [ ] Operator explicitly approves cutover.
- [ ] Deployed commit and rollback point recorded.
- [ ] Operations owner and incident contact assigned.
- [ ] No MySQL DDL, migrations or workflows introduced.
