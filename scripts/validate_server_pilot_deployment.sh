#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "\${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
command -v docker >/dev/null
docker compose version >/dev/null
[[ -f .env ]] || { echo "Copy .env.server-pilot.example to .env first" >&2; exit 2; }
docker compose --env-file .env -f docker-compose.server-pilot.yml config --quiet
IMAGE="clm-server-pilot-validation:$(date +%s)"
VOLUME="clm-server-pilot-validation-$$"
cleanup() { docker volume rm "$VOLUME" >/dev/null 2>&1 || true; docker image rm "$IMAGE" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker build --pull -f Dockerfile.server-pilot -t "$IMAGE" .
docker volume create "$VOLUME" >/dev/null
docker run --rm -v "$VOLUME:/data" --entrypoint python "$IMAGE" -m tools.mcp_server.server_pilot --database /data/clm.sqlite --journal /data/command-journal.sqlite --init
docker run --rm -v "$VOLUME:/data" --entrypoint python "$IMAGE" -c "import sqlite3; c=sqlite3.connect('/data/clm.sqlite'); assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'; print('SQLite initialization PASS')"
PYTHONPATH=. python -m unittest tests.mcp.test_pilot_operations tests.mcp.test_oidc_auth tests.mcp.test_server_pilot_deployment_assets -v
echo "Deployment asset validation PASS; public deployment and real-IdP acceptance are not performed."
