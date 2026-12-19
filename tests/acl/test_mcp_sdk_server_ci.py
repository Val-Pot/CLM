import unittest
import uuid

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.requests import Request
from starlette.responses import JSONResponse

from tools.command_layer.core import CommandError
from tools.mcp_server.ci_server import (
    CIBearerAuthMiddleware,
    CITestPrincipal,
    CIIdentityMapper,
    VerifiedExternalIdentity,
    create_ci_authenticated_streamable_http_app,
    create_ci_mcp_server,
    create_ci_streamable_http_app,
)


def uuid7_bytes(seed: int) -> bytes:
    # Deterministic UUIDv7-shaped test identifiers.
    value = uuid.UUID(f"018f0000-0000-7000-8000-{seed:012x}")
    return value.bytes


class StaticCITokenVerifier:
    """Test double: token lookup only, not JWT/OAuth verification."""

    def __init__(self, principals):
        self.principals = dict(principals)
        self.seen_tokens = []

    def verify(self, token):
        self.seen_tokens.append(token)
        return self.principals.get(token)


def auth_fixture():
    alice_identity = VerifiedExternalIdentity("https://issuer.test", "alice")
    bob_identity = VerifiedExternalIdentity("https://issuer.test", "bob")
    alice_id = uuid7_bytes(1)
    bob_id = uuid7_bytes(2)
    mapper = CIIdentityMapper({
        (alice_identity.issuer, alice_identity.subject): alice_id,
        (bob_identity.issuer, bob_identity.subject): bob_id,
    })
    verifier = StaticCITokenVerifier({
        "alice-token": CITestPrincipal(alice_identity, frozenset({"clm:mcp"})),
        "bob-token": CITestPrincipal(bob_identity, frozenset({"clm:mcp"})),
        "no-scope-token": CITestPrincipal(alice_identity, frozenset({"other:scope"})),
    })
    return mapper, verifier, alice_id, bob_id


class MCPServerSDKTests(unittest.IsolatedAsyncioTestCase):
    async def test_official_sdk_client_discovers_empty_production_allowlist(self):
        server = create_ci_mcp_server()
        async with Client(server) as client:
            tools = await client.list_tools()
            self.assertEqual(tools.tools, [])

    async def test_business_tool_cannot_be_called_when_not_allowlisted(self):
        server = create_ci_mcp_server()
        async with Client(server) as client:
            result = await client.call_tool("clm.project.summary", {})
            self.assertTrue(result.is_error)

    async def test_streamable_http_asgi_app_is_constructible(self):
        app = create_ci_streamable_http_app()
        self.assertTrue(callable(app))
        paths = {getattr(route, "path", None) for route in app.routes}
        self.assertIn("/mcp", paths)

    async def test_official_sdk_client_uses_real_streamable_http_over_asgi(self):
        mapper, verifier, _, _ = auth_fixture()
        server = create_ci_mcp_server()
        app = create_ci_authenticated_streamable_http_app(
            server, token_verifier=verifier, identity_mapper=mapper
        )
        url = "http://127.0.0.1:8000/mcp"
        async with server.session_manager.run():
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8000",
                headers={"Authorization": "Bearer alice-token"},
            ) as http_client:
                transport = streamable_http_client(url, http_client=http_client)
                async with Client(transport) as client:
                    result = await client.list_tools()
                    self.assertEqual(result.tools, [])
        self.assertGreaterEqual(verifier.seen_tokens.count("alice-token"), 2)


class MCPHTTPBearerBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_token_is_rejected_before_protocol_dispatch(self):
        mapper, verifier, _, _ = auth_fixture()
        server = create_ci_mcp_server()
        app = create_ci_authenticated_streamable_http_app(
            server, token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
        ) as client:
            response = await client.post("/mcp", json={})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "invalid_token")
        self.assertEqual(verifier.seen_tokens, [])

    async def test_invalid_token_is_rejected_with_401(self):
        mapper, verifier, _, _ = auth_fixture()
        app = create_ci_authenticated_streamable_http_app(
            create_ci_mcp_server(), token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer invalid-token"},
        ) as client:
            response = await client.post("/mcp", json={})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "invalid_token")
        self.assertEqual(verifier.seen_tokens, ["invalid-token"])

    async def test_valid_token_without_transport_scope_is_rejected_with_403(self):
        mapper, verifier, _, _ = auth_fixture()
        app = create_ci_authenticated_streamable_http_app(
            create_ci_mcp_server(), token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer no-scope-token"},
        ) as client:
            response = await client.post("/mcp", json={})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"], "insufficient_scope")

    async def test_bearer_token_in_query_string_is_not_accepted(self):
        mapper, verifier, _, _ = auth_fixture()
        app = create_ci_authenticated_streamable_http_app(
            create_ci_mcp_server(), token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
        ) as client:
            response = await client.get("/mcp?access_token=alice-token")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(verifier.seen_tokens, [])

    async def test_duplicate_authorization_headers_fail_closed(self):
        mapper, verifier, _, _ = auth_fixture()
        app = create_ci_authenticated_streamable_http_app(
            create_ci_mcp_server(), token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
        ) as client:
            response = await client.get(
                "/mcp",
                headers=[("Authorization", "Bearer alice-token"),
                         ("Authorization", "Bearer bob-token")],
            )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(verifier.seen_tokens, [])

    async def test_each_request_gets_its_own_mapped_actor_context(self):
        mapper, verifier, alice_id, bob_id = auth_fixture()
        server = create_ci_mcp_server()

        @server.custom_route("/__ci/whoami", methods=["GET"])
        async def whoami(request: Request):
            actor = request.scope["state"]["clm_actor"]
            return JSONResponse({"actor_user_id": actor.actor_user_id.hex()})

        app = create_ci_authenticated_streamable_http_app(
            server, token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
        ) as client:
            alice = await client.get(
                "/__ci/whoami", headers={"Authorization": "Bearer alice-token"}
            )
            bob = await client.get(
                "/__ci/whoami", headers={"Authorization": "Bearer bob-token"}
            )
            alice_again = await client.get(
                "/__ci/whoami", headers={"Authorization": "Bearer alice-token"}
            )
        self.assertEqual(alice.status_code, 200)
        self.assertEqual(bob.status_code, 200)
        self.assertEqual(alice_again.status_code, 200)
        self.assertEqual(alice.json()["actor_user_id"], alice_id.hex())
        self.assertEqual(bob.json()["actor_user_id"], bob_id.hex())
        self.assertEqual(alice_again.json()["actor_user_id"], alice_id.hex())

    async def test_valid_but_unmapped_identity_fails_closed(self):
        mapper, verifier, _, _ = auth_fixture()
        verifier.principals["unmapped-token"] = CITestPrincipal(
            VerifiedExternalIdentity("https://issuer.test", "unknown"),
            frozenset({"clm:mcp"}),
        )
        app = create_ci_authenticated_streamable_http_app(
            create_ci_mcp_server(), token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer unmapped-token"},
        ) as client:
            response = await client.get("/mcp")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"], "insufficient_scope")


class CIIdentityMappingTests(unittest.TestCase):
    def test_verified_issuer_subject_maps_to_internal_actor(self):
        user_id = uuid7_bytes(1)
        mapper = CIIdentityMapper({("https://issuer.test", "subject-1"): user_id})
        actor = mapper.resolve(VerifiedExternalIdentity("https://issuer.test", "subject-1"))
        self.assertEqual(actor.actor_user_id, user_id)

    def test_unknown_identity_fails_closed(self):
        mapper = CIIdentityMapper({("https://issuer.test", "subject-1"): uuid7_bytes(1)})
        with self.assertRaises(CommandError) as caught:
            mapper.resolve(VerifiedExternalIdentity("https://issuer.test", "unknown"))
        self.assertEqual(caught.exception.code, "FORBIDDEN")

    def test_unverified_input_cannot_be_used_as_identity(self):
        mapper = CIIdentityMapper({("https://issuer.test", "subject-1"): uuid7_bytes(1)})
        with self.assertRaises(CommandError):
            mapper.resolve({"issuer": "https://issuer.test", "subject": "subject-1"})


if __name__ == "__main__":
    unittest.main()
