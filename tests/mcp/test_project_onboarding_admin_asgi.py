"""ASGI boundary tests for Founder-issued invitations and join-request decisions."""
import json
import unittest
import uuid

import httpx2

from tools.command_layer.core import ActorContext
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.project_onboarding_admin import create_project_onboarding_admin_app


def uuid7(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


class Verifier:
    def verify(self, token):
        if token == "valid":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "founder"),
                frozenset({"clm:mcp"}),
            )
        if token == "wrong-scope":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "founder"),
                frozenset({"clm:onboarding"}),
            )
        return None


class Resolver:
    def resolve(self, identity):
        return ActorContext(uuid.UUID(uuid7(1)).bytes)


class Service:
    def __init__(self):
        self.created = []
        self.decisions = []
        self.revoked = []

    def create_invitation(self, **kwargs):
        self.created.append(kwargs)
        return {
            "invitation_id": uuid.UUID(int=2).bytes,
            "token": "single-display-token",
            "invitation_type": kwargs["invitation_type"],
        }

    def revoke_invitation(self, **kwargs):
        self.revoked.append(kwargs)
        return {"invitation_id": kwargs["invitation_id"], "status": "REVOKED"}

    def review_join_request(self, **kwargs):
        self.decisions.append(kwargs)
        return {
            "join_request_id": kwargs["join_request_id"],
            "status": "APPROVED" if kwargs["decision"] == "APPROVE" else "REJECTED",
        }


class QueryResult:
    data = {"items": [{"status": "PENDING"}]}


class QueryEndpoint:
    def handle(self, request, actor):
        self.request = request
        self.actor = actor
        return QueryResult()


class ProjectOnboardingAdminASGITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service = Service()
        self.queries = QueryEndpoint()
        app = create_project_onboarding_admin_app(
            token_verifier=Verifier(),
            identity_resolver=Resolver(),
            onboarding_service=self.service,
            query_endpoint=self.queries,
        )
        self.client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://testserver",
        )

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_founder_can_issue_personal_invitation(self):
        response = await self.client.post(
            f"/projects/{uuid7(10)}/invitations",
            headers={"Authorization": "Bearer valid"},
            json={
                "target_role_code": "CONTRIBUTOR",
                "expires_at": "2027-01-01T00:00:00.000000Z",
                "invitation_type": "PERSONAL",
                "target_email": "person@example.com",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["token"], "single-display-token")
        self.assertEqual(self.service.created[0]["target_email"], "person@example.com")
        self.assertEqual(self.service.created[0]["actor"].actor_user_id, uuid.UUID(uuid7(1)).bytes)

    async def test_founder_can_revoke_invitation(self):
        response = await self.client.delete(
            f"/projects/{uuid7(10)}/invitations/{uuid7(12)}",
            headers={"Authorization": "Bearer valid"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "REVOKED")
        self.assertEqual(len(self.service.revoked), 1)

    async def test_founder_can_decide_join_request(self):
        response = await self.client.post(
            f"/projects/{uuid7(10)}/join-requests/{uuid7(11)}/decision",
            headers={"Authorization": "Bearer valid"},
            json={"decision": "APPROVE", "reason": "Reviewed and accepted"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "APPROVED")

    async def test_founder_can_list_pending_requests(self):
        response = await self.client.get(
            f"/projects/{uuid7(10)}/join-requests?status=PENDING",
            headers={"Authorization": "Bearer valid"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["items"][0]["status"], "PENDING")

    async def test_wrong_scope_and_unverified_bearer_are_denied(self):
        wrong_scope = await self.client.post(
            f"/projects/{uuid7(10)}/invitations",
            headers={"Authorization": "Bearer wrong-scope"},
            json={
                "target_role_code": "CONTRIBUTOR",
                "expires_at": "2027-01-01T00:00:00.000000Z",
                "invitation_type": "PUBLIC",
            },
        )
        unknown = await self.client.get(
            f"/projects/{uuid7(10)}/join-requests",
            headers={"Authorization": "Bearer unknown"},
        )
        self.assertEqual(wrong_scope.status_code, 403)
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(self.service.created, [])


if __name__ == "__main__":
    unittest.main()
