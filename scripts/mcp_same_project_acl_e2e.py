"""Remote same-Project onboarding and ACL scenario for the deployed SQLite pilot."""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

import httpx


FOUNDER_REGISTRATION_KEY = "0190a000-0000-7000-8000-000000000149"
CONTRIBUTOR_REGISTRATION_KEY = "0190a000-0000-7000-8000-000000000002"


class ScenarioFailure(RuntimeError):
    pass


def uuid7_key(value: str) -> str:
    # The fixed keys are version-7 UUIDs; fail locally if they are edited incorrectly.
    import uuid
    parsed = uuid.UUID(value)
    if parsed.version != 7:
        raise ScenarioFailure("scenario idempotency key is not UUIDv7")
    return value


async def call(client: httpx.AsyncClient, method: str, path: str, token: str,
               *, expected: set[int], json_body: dict | None = None,
               idempotency_key: str | None = None) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    response = await client.request(method, path, headers=headers, json=json_body)
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code not in expected:
        code = payload.get("error", "non_json_response") if isinstance(payload, dict) else "invalid_response"
        raise ScenarioFailure(
            f"{method} {path}: expected HTTP {sorted(expected)}, "
            f"got {response.status_code} (error={code})"
        )
    return response.status_code, payload if isinstance(payload, dict) else {}


async def register_project(client, token: str, key: str, project_name: str, *,
                           workspace_name: str, project_description: str) -> str:
    _, payload = await call(
        client, "POST", "/registration/project", token, expected={200, 201},
        idempotency_key=uuid7_key(key),
        json_body={
            "workspace_name": workspace_name,
            "project_name": project_name,
            "project_description": project_description,
        },
    )
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise ScenarioFailure("project registration response omitted project_id")
    return project_id


async def main() -> int:
    endpoint = os.environ.get("MCP_ENDPOINT", "").strip()
    founder = os.environ.get("CLM_TEST_FOUNDER_TOKEN", "")
    founder_registration = os.environ.get("CLM_TEST_FOUNDER_REGISTRATION_TOKEN", "") or founder
    contributor = os.environ.get("CLM_TEST_CONTRIBUTOR_TOKEN", "")
    contributor_onboarding = os.environ.get("CLM_TEST_CONTRIBUTOR_ONBOARDING_TOKEN", "") or contributor
    if not endpoint.startswith("https://") or not endpoint.endswith("/mcp"):
        print("FAIL configuration: MCP_ENDPOINT must be HTTPS and end in /mcp")
        return 2
    if not founder or not founder_registration or not contributor or not contributor_onboarding:
        print("FAIL configuration: Founder/Contributor MCP and registration/onboarding test tokens are required")
        return 2

    base = endpoint[:-4]
    timeout = httpx.Timeout(20.0, connect=10.0)
    async with httpx.AsyncClient(base_url=base, timeout=timeout) as client:
        # Both registrations are replay-safe. The Contributor's own project is
        # only an identity bootstrap; membership is created below in Founder's project.
        founder_project = await register_project(
            client, founder_registration, FOUNDER_REGISTRATION_KEY, "Founder ACL scenario project",
            workspace_name="CLM same-project ACL scenario",
            project_description="Idempotent remote E2E project for Founder/Contributor ACL verification.",
        )
        contributor_project = await register_project(
            client, contributor, CONTRIBUTOR_REGISTRATION_KEY, "Contributor auth smoke identity",
            workspace_name="CLM MCP auth smoke",
            project_description="Dedicated identity bootstrap for MCP authentication smoke tests.",
        )
        print("PASS bootstrap: Founder project and separately mapped Contributor identity exist")

        expires = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        _, invitation = await call(
            client, "POST", f"/projects/{founder_project}/invitations", founder,
            expected={201},
            json_body={
                "target_role_code": "CONTRIBUTOR",
                "expires_at": expires,
                "invitation_type": "PUBLIC",
            },
        )
        invitation_token = invitation.get("token")
        if not isinstance(invitation_token, str) or not invitation_token:
            raise ScenarioFailure("invitation response omitted its one-time claim token")
        print("PASS invitation: Founder issued a Project-scoped Contributor invitation")

        _, claim = await call(
            client, "POST", "/onboarding/claim", contributor_onboarding, expected={202},
            json_body={"invitation_token": invitation_token},
        )
        request_id = claim.get("join_request_id")
        if claim.get("status") != "PENDING" or not isinstance(request_id, str):
            raise ScenarioFailure("claim did not create a pending join request")
        if claim.get("project_id") != founder_project or claim.get("role_code") != "CONTRIBUTOR":
            raise ScenarioFailure("claim returned an unexpected Project or role")
        print("PASS claim: Contributor created a pending request in Founder's Project")
        await call(
            client, "GET", f"/projects/{founder_project}/contribution-types",
            contributor, expected={403},
        )
        print("PASS pending boundary: Contributor has no active Project access before approval")

        # A second claim must not create a second pending request.
        await call(
            client, "POST", "/onboarding/claim", contributor_onboarding, expected={409},
            json_body={"invitation_token": invitation_token},
        )
        print("PASS replay guard: duplicate invitation claim rejected with HTTP 409")

        _, pending = await call(
            client, "GET", f"/projects/{founder_project}/join-requests?status=PENDING",
            founder, expected={200},
        )
        items = pending.get("items", [])
        matching = [item for item in items if item.get("join_request_id") == request_id]
        if len(matching) != 1 or matching[0].get("target_role_code") != "CONTRIBUTOR":
            raise ScenarioFailure("Founder cannot see exactly one matching pending Contributor request")
        print("PASS Founder read: exactly one pending Contributor request is visible")

        _, decision = await call(
            client, "POST", f"/projects/{founder_project}/join-requests/{request_id}/decision",
            founder, expected={200},
            json_body={"decision": "APPROVE", "reason": "Remote same-Project ACL E2E acceptance"},
        )
        participant_id = decision.get("project_participant_id")
        if decision.get("status") != "APPROVED" or not isinstance(participant_id, str):
            raise ScenarioFailure("Founder approval did not create an active Project participant")
        print("PASS approval: Founder approval created the Contributor ProjectParticipant")
        await call(
            client, "GET", f"/projects/{founder_project}/contribution-types",
            contributor, expected={200},
        )
        print("PASS membership: Contributor can read the same Project's protected catalog after approval")

        # A terminal request cannot be approved twice; a claimed invitation cannot
        # be used to create another membership after activation.
        await call(
            client, "POST", f"/projects/{founder_project}/join-requests/{request_id}/decision",
            founder, expected={409},
            json_body={"decision": "APPROVE", "reason": "Duplicate approval must be rejected"},
        )
        await call(
            client, "POST", "/onboarding/claim", contributor_onboarding, expected={409},
            json_body={"invitation_token": invitation_token},
        )
        print("PASS lifecycle guards: duplicate approval and post-activation claim rejected")

        # Contributor may authenticate, but must not acquire Founder-only powers
        # merely because the identity is now mapped and active in this Project.
        await call(
            client, "POST", f"/projects/{founder_project}/invitations", contributor,
            expected={403},
            json_body={
                "target_role_code": "CONTRIBUTOR",
                "expires_at": expires,
                "invitation_type": "PUBLIC",
            },
        )
        await call(
            client, "GET", f"/projects/{founder_project}/join-requests?status=ALL",
            contributor, expected={403},
        )
        await call(
            client, "POST", f"/projects/{contributor_project}/invitations", founder,
            expected={403},
            json_body={
                "target_role_code": "CONTRIBUTOR",
                "expires_at": expires,
                "invitation_type": "PUBLIC",
            },
        )
        print("PASS isolation: Founder cannot administer the Contributor's separate Project")
        print("PASS ACL: same-Project Contributor cannot issue invitations or inspect Founder join requests")
        print(
            "RESULT: same-Project onboarding lifecycle passed: registration, invitation, "
            "claim, approval, duplicate/replay guards and Founder-only ACL denial."
        )
        return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except (ScenarioFailure, httpx.HTTPError) as exc:
        print(f"FAIL same-Project onboarding/ACL scenario: {type(exc).__name__}: {str(exc)[:300]}")
        sys.exit(1)
