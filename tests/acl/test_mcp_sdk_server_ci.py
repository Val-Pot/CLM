import unittest
import uuid

from mcp import Client

from tools.command_layer.core import CommandError
from tools.mcp_server.ci_server import (
    CIIdentityMapper,
    VerifiedExternalIdentity,
    create_ci_mcp_server,
    create_ci_streamable_http_app,
)


def uuid7_bytes(seed: int) -> bytes:
    # Deterministic UUIDv7-shaped test identifiers.
    value = uuid.UUID(f"018f0000-0000-7000-8000-{seed:012x}")
    return value.bytes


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
