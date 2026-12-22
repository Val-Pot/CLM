"""Authenticated MCP publication tests for the production economic boundary."""
import unittest

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.economic_application import (
    SQLiteEconomicApplication, AllowlistedCommandEndpoint, AllowlistedQueryEndpoint,
)
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.production_contract_application import create_authenticated_contract_business_app


def uid(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


USER_ID = uid(1)


class FakeEndpoint:
    def handle(self, request, actor):
        raise AssertionError("tool listing must not execute a business operation")


class FakeVerifier:
    def verify(self, token):
        if token != "valid":
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://issuer.example", "founder"),
            frozenset({"clm:mcp"}),
        )


class FakeResolver:
    def resolve(self, identity):
        if identity.subject != "founder":
            raise CommandError("FORBIDDEN", "unmapped identity")
        return ActorContext(USER_ID)


def economic_app(commands=frozenset(), queries=frozenset()):
    return SQLiteEconomicApplication(
        core_application=None,
        command_endpoint=AllowlistedCommandEndpoint(FakeEndpoint(), commands),
        query_endpoint=AllowlistedQueryEndpoint(FakeEndpoint(), queries),
        command_allowlist=commands,
        query_allowlist=queries,
    )


class ProductionContractPublicationTests(unittest.IsolatedAsyncioTestCase):
    async def list_tools(self, app):
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer valid"},
            ) as http_client:
                async with Client(streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )) as client:
                    return await client.list_tools()

    def build(self, application, tool_allowlist=frozenset()):
        return create_authenticated_contract_business_app(
            economic_application=application,
            token_verifier=FakeVerifier(),
            identity_resolver=FakeResolver(),
            tool_allowlist=tool_allowlist,
        )

    async def test_production_catalogue_is_empty_by_default(self):
        app = self.build(economic_app())
        listed = await self.list_tools(app)
        self.assertEqual(listed.tools, [])

    async def test_only_exactly_enabled_tool_is_published(self):
        app = self.build(
            economic_app(commands=frozenset({"agreement.create"})),
            frozenset({"clm.agreement.create"}),
        )
        listed = await self.list_tools(app)
        self.assertEqual({tool.name for tool in listed.tools}, {"clm.agreement.create"})

    async def test_tool_cannot_be_published_without_application_permission(self):
        with self.assertRaises(CommandError) as raised:
            self.build(
                economic_app(commands=frozenset({"agreement.create"})),
                frozenset({"clm.settlement.confirm"}),
            )
        self.assertEqual(raised.exception.code, "FORBIDDEN")

    async def test_query_tool_requires_query_allowlist_not_command_allowlist(self):
        with self.assertRaises(CommandError) as raised:
            self.build(
                economic_app(commands=frozenset({"contract.agreement.summary"})),
                frozenset({"clm.agreement.get_summary"}),
            )
        self.assertEqual(raised.exception.code, "FORBIDDEN")

    async def test_query_tool_is_published_when_query_allowlisted(self):
        app = self.build(
            economic_app(queries=frozenset({"contract.agreement.summary"})),
            frozenset({"clm.agreement.get_summary"}),
        )
        listed = await self.list_tools(app)
        self.assertEqual({tool.name for tool in listed.tools}, {"clm.agreement.get_summary"})


if __name__ == "__main__":
    unittest.main()
