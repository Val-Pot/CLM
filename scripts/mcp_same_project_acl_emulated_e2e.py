"""Same-Project onboarding E2E using the in-process Core Backend emulator.

No deployed bearer tokens, GitHub secrets, SSH, or direct database mutations are
used by the scenario. The emulator authenticates synthetic Core accounts; the
CLM login boundary exchanges those identities for CLM-owned scoped credentials.
"""
from __future__ import annotations

import asyncio
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx

from tools.mcp_server.core_auth import CoreAuthUser, MockCoreAuthAdapter, MockCoreAuthTransport
from tools.mcp_server.core_auth_login import CLMHMACAccessTokenVerifier
from tools.mcp_server.server_pilot import build_server_pilot_app, initialize_database


FOUNDER_KEY = "0190a000-0000-7000-8000-000000000149"
CONTRIBUTOR_KEY = "0190a000-0000-7000-8000-000000000002"
CORE_PROVIDER = "https://core-emulator.clm.test"


class ScenarioFailure(RuntimeError):
    pass


async def request(client, method, path, token=None, *, expected, body=None, key=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    response = await client.request(method, path, headers=headers, json=body)
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code not in expected:
        error = payload.get("error", "non_json_response") if isinstance(payload, dict) else "invalid_response"
        raise ScenarioFailure(
            f"{method} {path}: expected HTTP {sorted(expected)}, "
            f"got {response.status_code} (error={error})"
        )
    return payload if isinstance(payload, dict) else {}


async def core_login(client, login, password):
    payload = await request(
        client, "POST", "/auth/core/login", expected={200},
        body={"login": login, "password": password, "type": "e-mail"},
    )
    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise ScenarioFailure("Core login did not return a CLM access token")
    return token, set(payload.get("scope", "").split())


async def register_project(client, token, key, name, workspace):
    result = await request(
        client, "POST", "/registration/project", token, expected={200, 201},
        key=key,
        body={
            "workspace_name": workspace,
            "project_name": name,
            "project_description": "Isolated Core-emulator same-Project ACL acceptance scenario.",
        },
    )
    project_id = result.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise ScenarioFailure("project registration response omitted project_id")
    return project_id


async def main():
    with tempfile.TemporaryDirectory(prefix="clm-core-emulator-e2e-") as directory:
        root = Path(directory)
        database = root / "clm.sqlite"
        journal = root / "command-journal.sqlite"
        initialize_database(database)

        core_transport = MockCoreAuthTransport((
            CoreAuthUser(
                "core-founder-e2e", "founder@clm.test", "founder-emulator-password",
                "founder@clm.test",
            ),
            CoreAuthUser(
                "core-contributor-e2e", "contributor@clm.test", "contributor-emulator-password",
                "contributor@clm.test",
            ),
        ))
        core_adapter = MockCoreAuthAdapter(core_transport, provider=CORE_PROVIDER)
        token_issuer = CLMHMACAccessTokenVerifier(
            secret="clm-core-emulator-e2e-signing-secret-32-bytes-minimum",
            issuer="https://clm-emulator.test",
            audience="clm-agent-api",
            lifetime_seconds=900,
        )
        app = build_server_pilot_app(
            database, journal,
            token_verifier=token_issuer,
            core_adapter=core_adapter,
            allowed_host="testserver",
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as client:
            founder_bootstrap, founder_bootstrap_scopes = await core_login(
                client, "founder@clm.test", "founder-emulator-password"
            )
            contributor_bootstrap, contributor_bootstrap_scopes = await core_login(
                client, "contributor@clm.test", "contributor-emulator-password"
            )
            if founder_bootstrap_scopes != {"clm:register"} or contributor_bootstrap_scopes != {"clm:register"}:
                raise ScenarioFailure("unmapped Core identities must receive registration-only tokens")
            founder_project = await register_project(
                client, founder_bootstrap, FOUNDER_KEY,
                "Founder Core-emulator ACL project", "CLM Core-emulator E2E",
            )
            contributor_project = await register_project(
                client, contributor_bootstrap, CONTRIBUTOR_KEY,
                "Contributor Core-emulator identity", "CLM Core-emulator identity bootstrap",
            )
            print("PASS Core emulator: Founder and Contributor authenticated and received registration tokens")
            print("PASS bootstrap: separate CLM identities and Projects created through public registration")

            founder, founder_scopes = await core_login(
                client, "founder@clm.test", "founder-emulator-password"
            )
            contributor, contributor_scopes = await core_login(
                client, "contributor@clm.test", "contributor-emulator-password"
            )
            required = {"clm:mcp", "clm:register", "clm:onboarding"}
            if founder_scopes != required or contributor_scopes != required:
                raise ScenarioFailure("mapped Core identities did not receive the expected CLM scopes")
            print("PASS token issuance: CLM credentials were issued after Core verification; no token secrets supplied")

            expires = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            invitation = await request(
                client, "POST", f"/projects/{founder_project}/invitations", founder,
                expected={201},
                body={
                    "target_role_code": "CONTRIBUTOR",
                    "expires_at": expires,
                    "invitation_type": "PUBLIC",
                },
            )
            invitation_token = invitation.get("token")
            if not isinstance(invitation_token, str) or not invitation_token:
                raise ScenarioFailure("invitation response omitted its one-time claim token")
            print("PASS invitation: Founder issued a Project-scoped Contributor invitation")

            claim = await request(
                client, "POST", "/onboarding/claim", contributor, expected={202},
                body={"invitation_token": invitation_token},
            )
            request_id = claim.get("join_request_id")
            if (claim.get("status") != "PENDING" or not isinstance(request_id, str)
                    or claim.get("project_id") != founder_project
                    or claim.get("role_code") != "CONTRIBUTOR"):
                raise ScenarioFailure("claim did not create the expected pending Contributor request")
            print("PASS claim: Contributor created a pending request in Founder's Project")

            await request(
                client, "GET", f"/projects/{founder_project}/contribution-types",
                contributor, expected={403},
            )
            await request(
                client, "POST", "/onboarding/claim", contributor, expected={409},
                body={"invitation_token": invitation_token},
            )
            print("PASS pending/replay boundary: no access before approval; duplicate claim rejected")

            pending = await request(
                client, "GET", f"/projects/{founder_project}/join-requests?status=PENDING",
                founder, expected={200},
            )
            matching = [
                item for item in pending.get("items", [])
                if item.get("join_request_id") == request_id
            ]
            if len(matching) != 1 or matching[0].get("target_role_code") != "CONTRIBUTOR":
                raise ScenarioFailure("Founder cannot see exactly one matching pending request")
            decision = await request(
                client, "POST",
                f"/projects/{founder_project}/join-requests/{request_id}/decision",
                founder, expected={200},
                body={"decision": "APPROVE", "reason": "Core emulator same-Project ACL E2E"},
            )
            if decision.get("status") != "APPROVED" or not isinstance(decision.get("project_participant_id"), str):
                raise ScenarioFailure("Founder approval did not create the ProjectParticipant")
            await request(
                client, "GET", f"/projects/{founder_project}/contribution-types",
                contributor, expected={200},
            )
            print("PASS approval: Founder activated Contributor; same-Project protected catalog is accessible")

            await request(
                client, "POST",
                f"/projects/{founder_project}/join-requests/{request_id}/decision",
                founder, expected={409},
                body={"decision": "APPROVE", "reason": "Duplicate approval"},
            )
            await request(
                client, "POST", "/onboarding/claim", contributor, expected={409},
                body={"invitation_token": invitation_token},
            )
            await request(
                client, "POST", f"/projects/{founder_project}/invitations", contributor,
                expected={403},
                body={
                    "target_role_code": "CONTRIBUTOR",
                    "expires_at": expires,
                    "invitation_type": "PUBLIC",
                },
            )
            await request(
                client, "GET", f"/projects/{founder_project}/join-requests?status=ALL",
                contributor, expected={403},
            )
            await request(
                client, "POST", f"/projects/{contributor_project}/invitations", founder,
                expected={403},
                body={
                    "target_role_code": "CONTRIBUTOR",
                    "expires_at": expires,
                    "invitation_type": "PUBLIC",
                },
            )
            print("PASS lifecycle/ACL: duplicate operations rejected; Contributor denied Founder-only powers")
            print("RESULT: Core-emulator-issued credentials passed same-Project onboarding and ACL E2E.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (ScenarioFailure, httpx.HTTPError) as error:
        print(f"FAIL Core-emulator same-Project E2E: {type(error).__name__}: {str(error)[:300]}")
        raise SystemExit(1)
