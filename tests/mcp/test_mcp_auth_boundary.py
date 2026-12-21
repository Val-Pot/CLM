import asyncio
import unittest

import httpx2

from tools.command_layer.core import ActorContext, CommandError
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.mcp_server.auth import (
    BearerTokenAuthMiddleware,
    VerifiedExternalIdentity,
    VerifiedPrincipal,
)
from tools.mcp_server.runtime import (
    create_authenticated_streamable_http_app,
    create_local_mcp_server,
)


def uuid7_bytes(last: int) -> bytes:
    return bytes.fromhex("018f0000000070008000000000000000")[:-1] + bytes([last])


class FakeVerifier:
    def __init__(self, principals=None):
        self.principals = principals or {}
        self.seen = []

    def verify(self, token):
        self.seen.append(token)
        return self.principals.get(token)


class FakeIdentityResolver:
    def __init__(self, mapping=None):
        self.mapping = mapping or {}
        self.seen = []

    def resolve(self, identity):
        self.seen.append(identity)
        actor_id = self.mapping.get((identity.issuer, identity.subject))
        if actor_id is None:
            raise CommandError("FORBIDDEN", "not mapped")
        return ActorContext(actor_id)


class BearerBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.alice = uuid7_bytes(1)
        self.bob = uuid7_bytes(2)
        self.principals = {
            "alice": VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "alice-sub"),
                frozenset({"clm:mcp"}),
            ),
            "bob": VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "bob-sub"),
                frozenset({"clm:mcp"}),
            ),
            "wrong-scope": VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "alice-sub"),
                frozenset({"profile"}),
            ),
        }
        self.verifier = FakeVerifier(self.principals)
        self.resolver = FakeIdentityResolver({
            ("https://issuer.example", "alice-sub"): self.alice,
            ("https://issuer.example", "bob-sub"): self.bob,
        })
        self.seen_actors = []

        async def app(scope, receive, send):
            self.seen_actors.append(scope.get("state", {}).get("clm_actor"))
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        self.app = BearerTokenAuthMiddleware(
            app,
            token_verifier=self.verifier,
            identity_resolver=self.resolver,
        )
        self.client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_valid_bearer_resolves_internal_actor(self):
        response = await self.client.get("/", headers={"Authorization": "Bearer alice"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.seen_actors[-1], ActorContext(self.alice))
        self.assertEqual(self.resolver.seen[-1].subject, "alice-sub")

    async def test_missing_malformed_and_duplicate_authorization_are_rejected(self):
        cases = [
            {},
            {"Authorization": "Basic alice"},
            {"Authorization": "Bearer"},
            {"Authorization": "Bearer  alice"},
            {"Authorization": "Bearer alice "},
            [(b"authorization", b"Bearer alice"), (b"authorization", b"Bearer bob")],
        ]
        for headers in cases:
            with self.subTest(headers=headers):
                response = await self.client.get("/", headers=headers)
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.seen_actors, [])

    async def test_invalid_token_is_rejected(self):
        response = await self.client.get("/", headers={"Authorization": "Bearer invalid"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.seen_actors, [])

    async def test_missing_required_scope_is_forbidden(self):
        response = await self.client.get("/", headers={"Authorization": "Bearer wrong-scope"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.seen_actors, [])

    async def test_unknown_external_identity_fails_closed(self):
        self.verifier.principals["unknown"] = VerifiedPrincipal(
            VerifiedExternalIdentity("https://issuer.example", "unknown-sub"),
            frozenset({"clm:mcp"}),
        )
        response = await self.client.get("/", headers={"Authorization": "Bearer unknown"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.seen_actors, [])

    async def test_concurrent_requests_keep_actor_context_isolated(self):
        responses = await asyncio.gather(
            self.client.get("/", headers={"Authorization": "Bearer alice"}),
            self.client.get("/", headers={"Authorization": "Bearer bob"}),
            self.client.get("/", headers={"Authorization": "Bearer alice"}),
        )
        self.assertEqual([r.status_code for r in responses], [200, 200, 200])
        self.assertEqual(
            [actor.actor_user_id for actor in self.seen_actors[-3:]],
            [self.alice, self.bob, self.alice],
        )
        self.assertIsNot(self.seen_actors[-3], self.seen_actors[-1])

    async def test_verifier_failure_is_401_without_leaking_exception(self):
        class BrokenVerifier:
            def verify(self, token):
                raise RuntimeError("private verifier diagnostic")

        middleware = BearerTokenAuthMiddleware(
            self.app.app,
            token_verifier=BrokenVerifier(),
            identity_resolver=self.resolver,
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=middleware),
            base_url="http://test",
        ) as client:
            response = await client.get("/", headers={"Authorization": "Bearer secret-token"})
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("private verifier diagnostic", response.text)
        self.assertNotIn("secret-token", response.text)

    async def test_identity_resolver_outage_is_503(self):
        class BrokenResolver:
            def resolve(self, identity):
                raise RuntimeError("private mapping diagnostic")

        middleware = BearerTokenAuthMiddleware(
            self.app.app,
            token_verifier=self.verifier,
            identity_resolver=BrokenResolver(),
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=middleware),
            base_url="http://test",
        ) as client:
            response = await client.get("/", headers={"Authorization": "Bearer alice"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private mapping diagnostic", response.text)


    async def test_authenticated_runtime_factory_protects_real_mcp_http_endpoint(self):
        app = create_authenticated_streamable_http_app(
            token_verifier=self.verifier,
            identity_resolver=self.resolver,
            server=create_local_mcp_server(),
        )
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                transport = streamable_http_client(
                    "http://127.0.0.1:8765/mcp",
                    http_client=http_client,
                )
                async with Client(transport) as client:
                    tools = await client.list_tools()
        self.assertEqual(tools.tools, [])

    async def test_verified_identity_preserves_exact_issuer_and_subject(self):
        identity = VerifiedExternalIdentity("HTTPS://Issuer.Example/", "Subject-A")
        self.assertEqual(identity.issuer, "HTTPS://Issuer.Example/")
        self.assertEqual(identity.subject, "Subject-A")


if __name__ == "__main__":
    unittest.main()
