"""End-to-end acceptance tests for the CI-only MCP-to-Core reference path.

These tests exercise the official MCP SDK over Streamable HTTP, the
provider-neutral authentication boundary, real SQLite CI Command/Query
endpoints, and the deny-by-default production tool catalog. They do not
publish or simulate the 24 blocked production tools.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
import json
from pathlib import Path
import sqlite3
import unittest
import uuid
from unittest.mock import Mock

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.core import ActorContext, CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.application import create_ci_authenticated_application_app
from tests.acl.test_mcp_sdk_server_ci import MCPApplicationEndpointIntegrationTests


ROOT = Path(__file__).resolve().parents[2]
PROJECT_ID = "018f0000-0000-7000-8000-000000000011"


class AcceptanceVerifier:
    """Deterministic CI verifier; deliberately not a production token verifier."""

    def verify(self, token):
        principals = {
            "alice": VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "alice"),
                frozenset({"clm:mcp"}),
            ),
            "bob": VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "bob"),
                frozenset({"clm:mcp"}),
            ),
            "no-scope": VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "alice"),
                frozenset({"profile"}),
            ),
            "unmapped": VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "not-a-clm-user"),
                frozenset({"clm:mcp"}),
            ),
        }
        return principals.get(token)


class AcceptanceResolver:
    def resolve(self, identity):
        mapping = {
            ("https://issuer.example", "alice"): bytes.fromhex(
                "018f0000000070008000000000000001"
            ),
            ("https://issuer.example", "bob"): bytes.fromhex(
                "018f0000000070008000000000000002"
            ),
        }
        user_id = mapping.get((identity.issuer, identity.subject))
        if user_id is None:
            raise CommandError("FORBIDDEN", "identity is not mapped")
        return ActorContext(user_id)


class MCPEndToEndAcceptanceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = MCPApplicationEndpointIntegrationTests(
            "test_mcp_tools_are_explicit_ci_only_endpoint_bridges"
        )
        await self.fixture.asyncSetUp()
        self.app = create_ci_authenticated_application_app(
            command_endpoint=self.fixture.command_endpoint,
            query_endpoint=self.fixture.query_endpoint,
            token_verifier=AcceptanceVerifier(),
            identity_resolver=AcceptanceResolver(),
        )

    async def asyncTearDown(self):
        await self.fixture.asyncTearDown()

    @asynccontextmanager
    async def mcp_client(self, token):
        # The SDK session manager is single-lifecycle; each helper client gets
        # a fresh CI server/app while sharing the same Core fixture endpoints.
        app = create_ci_authenticated_application_app(
            command_endpoint=self.fixture.command_endpoint,
            query_endpoint=self.fixture.query_endpoint,
            token_verifier=AcceptanceVerifier(),
            identity_resolver=AcceptanceResolver(),
        )
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": f"Bearer {token}"},
            ) as http_client:
                transport = streamable_http_client(
                    "http://127.0.0.1:8765/mcp",
                    http_client=http_client,
                )
                async with Client(transport) as client:
                    yield client

    async def test_sdk_registry_contains_only_ci_probe_tools(self):
        async with self.mcp_client("alice") as client:
            result = await client.list_tools()
        self.assertEqual(
            {tool.name for tool in result.tools},
            {
                "ci_test.command",
                "ci_test.query",
                "ci_test.record_fixed",
                "ci_test.whoami_fixed",
            },
        )
        self.assertFalse(any(tool.name.startswith("clm.") for tool in result.tools))

    async def test_command_and_query_cross_http_auth_and_real_sqlite_core(self):
        project_id = str(uuid.UUID(bytes=self.fixture.role_project_id))
        async with self.mcp_client("alice") as client:
            command = await client.call_tool(
                "ci_test.record_fixed",
                {"project_id": project_id, "payload": {"value": "acceptance-write"}},
            )
            query = await client.call_tool(
                "ci_test.whoami_fixed",
                {"project_id": project_id, "filters": {"marker": "acceptance-read"}},
            )

        self.assertFalse(command.is_error)
        self.assertFalse(query.is_error)
        self.assertEqual(command.structured_content["value"], "acceptance-write")
        self.assertEqual(
            command.structured_content["actor_user_id"], self.fixture.alice_id.hex()
        )
        self.assertEqual(
            set(query.structured_content), {"actor_user_id", "label", "marker"}
        )
        self.assertEqual(query.structured_content["label"], "read-only-fixture")
        self.assertEqual(query.structured_content["marker"], "acceptance-read")
        self.assertEqual(
            self.fixture.command_db.execute(
                "SELECT actor_user_id,value FROM command_rows"
            ).fetchall(),
            [(self.fixture.alice_id.hex(), "acceptance-write")],
        )
        self.assertEqual(
            self.fixture.command_db.execute(
                "SELECT actor_user_id,event FROM command_audit"
            ).fetchall(),
            [(self.fixture.alice_id.hex(), "CI_TEST_COMMAND")],
        )

    async def test_actor_context_isolated_for_alice_bob_alice(self):
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        observed = []
        original_handle = self.fixture.command_endpoint.handle

        def capture(request, actor):
            observed.append(actor.actor_user_id)
            return original_handle(request, actor)

        self.fixture.command_endpoint.handle = capture
        for token in ("alice", "bob", "alice"):
            async with self.mcp_client(token) as client:
                result = await client.call_tool(
                    "ci_test.record_fixed",
                    {"project_id": project_id, "payload": {"value": token}},
                )
                if token == "bob":
                    self.assertTrue(result.is_error)
                else:
                    self.assertFalse(result.is_error)

        self.assertEqual(
            observed,
            [self.fixture.alice_id, self.fixture.bob_id, self.fixture.alice_id],
        )

    async def test_acl_denial_and_cross_project_access_are_enforced_by_core(self):
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        unrelated_project = str(uuid.UUID(bytes=bytes.fromhex(
            "018f00000000700080000000000000aa"
        )))
        async with self.mcp_client("bob") as client:
            denied_command = await client.call_tool(
                "ci_test.record_fixed",
                {"project_id": project_id, "payload": {"value": "must-not-write"}},
            )
        async with self.mcp_client("alice") as client:
            cross_project_query = await client.call_tool(
                "ci_test.whoami_fixed",
                {"project_id": unrelated_project, "filters": {}},
            )

        self.assertTrue(denied_command.is_error)
        self.assertTrue(cross_project_query.is_error)
        self.assertEqual(
            self.fixture.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fixture.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0],
            0,
        )

    async def test_missing_invalid_scope_and_unmapped_identity_fail_before_core(self):
        self.fixture.command_endpoint.handle = Mock(wraps=self.fixture.command_endpoint.handle)
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://127.0.0.1",
        ) as client:
            missing = await client.post("/mcp", json={})
            invalid = await client.post(
                "/mcp", json={}, headers={"Authorization": "Bearer invalid"}
            )
            no_scope = await client.post(
                "/mcp", json={}, headers={"Authorization": "Bearer no-scope"}
            )
            unmapped = await client.post(
                "/mcp", json={}, headers={"Authorization": "Bearer unmapped"}
            )

        self.assertEqual(missing.status_code, 401)
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(no_scope.status_code, 403)
        self.assertEqual(unmapped.status_code, 403)
        self.fixture.command_endpoint.handle.assert_not_called()

    async def test_strict_input_rejects_malformed_and_identity_smuggling_payloads(self):
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        async with self.mcp_client("alice") as client:
            malformed = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": project_id,
                    "payload": {"value": "bad", "actor_user_id": self.fixture.bob_id.hex()},
                },
            )
            smuggled = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": project_id,
                    "payload": {"value": "bad", "role_id": "admin"},
                },
            )
            unknown_operation = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "clm.ledger.adjust",
                    "project_id": project_id,
                    "payload": {"value": "not-registered"},
                },
            )

        self.assertTrue(malformed.is_error)
        self.assertTrue(smuggled.is_error)
        self.assertTrue(unknown_operation.is_error)
        self.assertEqual(
            self.fixture.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0],
            0,
        )

    async def test_query_path_is_read_only_and_does_not_leak_unbounded_read_model(self):
        project_id = str(uuid.UUID(bytes=self.fixture.role_project_id))
        async with self.mcp_client("alice") as client:
            read = await client.call_tool(
                "ci_test.whoami_fixed",
                {"project_id": project_id, "filters": {}},
            )
            write_attempt = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.write_attempt",
                    "project_id": project_id,
                    "filters": {},
                },
            )

        self.assertFalse(read.is_error)
        self.assertEqual(
            set(read.structured_content), {"actor_user_id", "label", "marker"}
        )
        self.assertTrue(write_attempt.is_error)
        connection = sqlite3.connect(self.fixture.query_db_path)
        try:
            self.assertEqual(
                connection.execute("SELECT label FROM query_fixture").fetchall(),
                [("read-only-fixture",)],
            )
        finally:
            connection.close()

    async def test_command_failure_rolls_back_write_and_audit(self):
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        self.fixture.command_db.execute(
            """CREATE TRIGGER reject_acceptance_audit
               BEFORE INSERT ON command_audit
               BEGIN SELECT RAISE(ABORT, 'private audit backend failure'); END"""
        )
        self.fixture.command_db.commit()

        async with self.mcp_client("alice") as client:
            result = await client.call_tool(
                "ci_test.record_fixed",
                {"project_id": project_id, "payload": {"value": "must-rollback"}},
            )

        self.assertTrue(result.is_error)
        self.assertEqual(
            self.fixture.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fixture.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0],
            0,
        )
        visible = "\n".join(
            block.text for block in result.content if hasattr(block, "text")
        )
        self.assertNotIn("private audit backend failure", visible)

    async def test_core_internal_error_is_sanitized_at_mcp_boundary(self):
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        secret = "private-storage-path=/srv/clm/private"
        self.fixture.command_endpoint.handle = lambda request, actor: (
            (_ for _ in ()).throw(CommandError("INTERNAL_ERROR", secret))
        )
        async with self.mcp_client("alice") as client:
            result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": project_id,
                    "payload": {"value": "error-sanitization"},
                },
            )
        self.assertTrue(result.is_error)
        visible = "\n".join(
            block.text for block in result.content if hasattr(block, "text")
        )
        self.assertIn("INTERNAL_ERROR", visible)
        self.assertNotIn(secret, visible)


class MCPProductionCatalogAcceptanceTests(unittest.TestCase):
    def test_all_24_business_operations_remain_blocked_and_unpublished(self):
        catalog = json.loads(
            (ROOT / "docs" / "mcp_tool_catalog.v1.json").read_text(encoding="utf-8")
        )
        self.assertEqual(catalog["counts"]["operations"], 24)
        self.assertEqual(catalog["counts"]["blocked"], 24)
        self.assertEqual(catalog["counts"]["approved"], 0)
        self.assertEqual(catalog["policy"]["production_mcp_allowlist"], [])
        self.assertTrue(
            all(item["exposure"] == "blocked" for item in catalog["operations"])
        )


if __name__ == "__main__":
    unittest.main()
