"""HTTP boundary tests for the separately mounted invitation claim endpoint."""
import unittest
import uuid

import httpx2
from mcp.server import MCPServer

from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.onboarding_claim import create_invitation_claim_app
from tools.mcp_server.runtime import create_authenticated_streamable_http_app
from tools.command_layer.core import CommandError


class FakeVerifier:
    def verify(self, token):
        if token == "valid":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "new-subject"),
                frozenset({"clm:onboarding"}),
            )
        if token == "wrong-scope":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "new-subject"),
                frozenset({"clm:mcp"}),
            )
        if token == "both":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "unknown-ordinary-user"),
                frozenset({"clm:mcp", "clm:onboarding"}),
            )
        return None


class FakeOnboardingService:
    def __init__(self):
        self.claims = []

    def claim_invitation(self, *, principal, invitation_token):
        self.claims.append((principal, invitation_token))
        return {
            "invitation_id": uuid.UUID(int=1).bytes,
            "project_id": uuid.UUID(int=2).bytes,
            "user_id": uuid.UUID(int=3).bytes,
            "join_request_id": uuid.UUID(int=4).bytes,
            "role_code": "CONTRIBUTOR",
            "status": "PENDING",
            "created_user": True,
        }


class InvitationClaimASGITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service = FakeOnboardingService()
        self.app = create_invitation_claim_app(
            token_verifier=FakeVerifier(),
            onboarding_service=self.service,
        )
        self.client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://testserver",
        )

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_verified_scoped_principal_can_claim_with_one_time_token(self):
        response = await self.client.post(
            "/onboarding/claim",
            headers={"Authorization": "Bearer valid"},
            json={"invitation_token": "one-time-token"},
        )
        self.assertEqual(response.status_code, 202)
        payload = response.json()
        self.assertEqual(payload["user_id"], str(uuid.UUID(int=3)))
        self.assertEqual(payload["role_code"], "CONTRIBUTOR")
        self.assertEqual(self.service.claims[0][1], "one-time-token")
        self.assertEqual(
            self.service.claims[0][0].identity,
            VerifiedExternalIdentity("https://issuer.example", "new-subject"),
        )
        self.assertEqual(response.headers["cache-control"], "no-store")

    async def test_unverified_token_is_rejected_before_service(self):
        response = await self.client.post(
            "/onboarding/claim",
            headers={"Authorization": "Bearer unknown"},
            json={"invitation_token": "one-time-token"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.service.claims, [])

    async def test_token_without_dedicated_onboarding_scope_is_rejected(self):
        response = await self.client.post(
            "/onboarding/claim",
            headers={"Authorization": "Bearer wrong-scope"},
            json={"invitation_token": "one-time-token"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.service.claims, [])

    async def test_claim_body_cannot_supply_identity_or_role(self):
        response = await self.client.post(
            "/onboarding/claim",
            headers={"Authorization": "Bearer valid"},
            json={
                "invitation_token": "one-time-token",
                "user_id": str(uuid.UUID(int=999)),
                "role_code": "FOUNDER",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.service.claims, [])

    async def test_runtime_routes_claim_before_normal_identity_resolution_only_for_exact_path(self):
        class RejectingResolver:
            def resolve(self, identity):
                raise CommandError("FORBIDDEN", "identity has no CLM mapping")

        app = create_authenticated_streamable_http_app(
            token_verifier=FakeVerifier(),
            identity_resolver=RejectingResolver(),
            server=MCPServer("CLM onboarding boundary test"),
            onboarding_service=self.service,
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            claim = await client.post(
                "/onboarding/claim",
                headers={"Authorization": "Bearer valid"},
                json={"invitation_token": "one-time-token"},
            )
            ordinary = await client.post(
                "/mcp",
                headers={"Authorization": "Bearer both"},
                json={},
            )
        self.assertEqual(claim.status_code, 202)
        self.assertEqual(ordinary.status_code, 403)
        self.assertEqual(len(self.service.claims), 1)

    async def test_endpoint_is_post_only_and_not_a_general_identity_route(self):
        get_response = await self.client.get("/onboarding/claim")
        other_path = await self.client.post("/mcp", json={})
        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(other_path.status_code, 404)
        self.assertEqual(self.service.claims, [])


if __name__ == "__main__":
    unittest.main()
