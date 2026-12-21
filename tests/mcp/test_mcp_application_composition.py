import unittest
import uuid
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import Mock

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.core import ActorContext, CommandEndpoint, CommandError, CommandRequest
from tools.command_layer.query import QueryEndpoint, QueryRequest, ReadModel
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.application import create_ci_authenticated_application_app
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tools.mcp_server.sqlite_identity import SQLiteCLMIdentityResolver, SQLiteIdentityMappingRepository
from tests.acl.test_mcp_sdk_server_ci import MCPApplicationEndpointIntegrationTests


PROJECT_ID = "018f0000-0000-7000-8000-000000000011"
ALICE_ID = bytes.fromhex("018f0000000070008000000000000001")
BOB_ID = bytes.fromhex("018f0000000070008000000000000002")


class FakeVerifier:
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
        }
        return principals.get(token)


class FakeResolver:
    def resolve(self, identity):
        users = {
            ("https://issuer.example", "alice"): ALICE_ID,
            ("https://issuer.example", "bob"): BOB_ID,
        }
        user_id = users.get((identity.issuer, identity.subject))
        if user_id is None:
            raise CommandError("FORBIDDEN", "unknown identity")
        return ActorContext(user_id)


class MCPApplicationCompositionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.command_endpoint = Mock(spec=CommandEndpoint)
        self.query_endpoint = Mock(spec=QueryEndpoint)

        def command_handle(request, actor):
            self.assertIsInstance(request, CommandRequest)
            self.assertEqual(request.command_name, "ci_test.record")
            return {
                "actor_user_id": actor.actor_user_id.hex(),
                "value": request.payload["value"],
            }

        def query_handle(request, actor):
            self.assertIsInstance(request, QueryRequest)
            self.assertEqual(request.query_name, "ci_test.whoami")
            return ReadModel({
                "actor_user_id": actor.actor_user_id.hex(),
                "label": "CLM CI application",
                "marker": request.filters.get("marker"),
            })

        self.command_endpoint.handle.side_effect = command_handle
        self.query_endpoint.handle.side_effect = query_handle
        self.app = create_ci_authenticated_application_app(
            command_endpoint=self.command_endpoint,
            query_endpoint=self.query_endpoint,
            token_verifier=FakeVerifier(),
            identity_resolver=FakeResolver(),
        )

    async def test_real_mcp_http_command_and_query_reach_separate_endpoints(self):
        async with self.app.router.lifespan_context(self.app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                transport = streamable_http_client(
                    "http://127.0.0.1:8765/mcp",
                    http_client=http_client,
                )
                async with Client(transport) as client:
                    tools = await client.list_tools()
                    command = await client.call_tool(
                        "ci_test.record_fixed",
                        {"project_id": PROJECT_ID, "payload": {"value": "integration"}},
                    )
                    query = await client.call_tool(
                        "ci_test.whoami_fixed",
                        {"project_id": PROJECT_ID, "filters": {"marker": "read-path"}},
                    )

        self.assertEqual(
            {tool.name for tool in tools.tools},
            {"ci_test.command", "ci_test.query", "ci_test.record_fixed", "ci_test.whoami_fixed"},
        )
        self.assertFalse(command.is_error)
        self.assertFalse(query.is_error)
        self.assertEqual(command.structured_content["value"], "integration")
        self.assertEqual(command.structured_content["actor_user_id"], ALICE_ID.hex())
        self.assertEqual(query.structured_content["marker"], "read-path")
        self.assertEqual(query.structured_content["actor_user_id"], ALICE_ID.hex())
        command_request, command_actor = self.command_endpoint.handle.call_args.args
        query_request, query_actor = self.query_endpoint.handle.call_args.args
        self.assertEqual(command_request.command_name, "ci_test.record")
        self.assertEqual(query_request.query_name, "ci_test.whoami")
        self.assertEqual(command_actor, ActorContext(ALICE_ID))
        self.assertEqual(query_actor, ActorContext(ALICE_ID))

    async def test_alternating_users_reach_core_as_distinct_actors(self):
        actors = []
        original = self.command_endpoint.handle.side_effect

        def capture(request, actor):
            actors.append(actor)
            return original(request, actor)

        self.command_endpoint.handle.side_effect = capture
        async with self.app.router.lifespan_context(self.app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
            ) as http_client:
                for token in ("alice", "bob", "alice"):
                    http_client.headers["Authorization"] = f"Bearer {token}"
                    transport = streamable_http_client(
                        "http://127.0.0.1:8765/mcp",
                        http_client=http_client,
                    )
                    async with Client(transport) as client:
                        result = await client.call_tool(
                            "ci_test.record_fixed",
                            {"project_id": PROJECT_ID, "payload": {"value": token}},
                        )
                        self.assertFalse(result.is_error)
        self.assertEqual([a.actor_user_id for a in actors], [ALICE_ID, BOB_ID, ALICE_ID])


    async def test_real_sqlite_clm_core_endpoints_are_reached_through_mcp(self):
        fixture = MCPApplicationEndpointIntegrationTests(
            "test_mcp_tools_are_explicit_ci_only_endpoint_bridges"
        )
        await fixture.asyncSetUp()
        try:
            app = create_ci_authenticated_application_app(
                command_endpoint=fixture.command_endpoint,
                query_endpoint=fixture.query_endpoint,
                token_verifier=FakeVerifier(),
                identity_resolver=FakeResolver(),
            )
            project_id = str(uuid.UUID(bytes=fixture.role_project_id))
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
                        command = await client.call_tool(
                            "ci_test.record_fixed",
                            {"project_id": project_id, "payload": {"value": "real-core"}},
                        )
                        query = await client.call_tool(
                            "ci_test.whoami_fixed",
                            {"project_id": project_id, "filters": {"marker": "real-query"}},
                        )
            self.assertFalse(command.is_error)
            self.assertFalse(query.is_error)
            self.assertEqual(command.structured_content["value"], "real-core")
            self.assertEqual(command.structured_content["actor_user_id"], fixture.alice_id.hex())
            self.assertEqual(query.structured_content["label"], "read-only-fixture")
            self.assertEqual(query.structured_content["marker"], "real-query")
            self.assertEqual(
                fixture.command_db.execute(
                    "SELECT actor_user_id,value FROM command_rows"
                ).fetchall(),
                [(fixture.alice_id.hex(), "real-core")],
            )
            self.assertEqual(
                fixture.command_db.execute(
                    "SELECT actor_user_id,event FROM command_audit"
                ).fetchall(),
                [(fixture.alice_id.hex(), "CI_TEST_COMMAND")],
            )
        finally:
            await fixture.asyncTearDown()

    async def test_real_sqlite_core_rejects_identity_spoofing_on_command_and_query(self):
        fixture = MCPApplicationEndpointIntegrationTests(
            "test_mcp_tools_are_explicit_ci_only_endpoint_bridges"
        )
        await fixture.asyncSetUp()
        try:
            app = create_ci_authenticated_application_app(
                command_endpoint=fixture.command_endpoint,
                query_endpoint=fixture.query_endpoint,
                token_verifier=FakeVerifier(),
                identity_resolver=FakeResolver(),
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
                        forged_command = await client.call_tool(
                            "ci_test.command",
                            {
                                "command_name": "ci_test.record",
                                "project_id": str(uuid.UUID(bytes=fixture.project_id)),
                                "payload": {
                                    "value": "must-not-write",
                                    "actor_user_id": BOB_ID.hex(),
                                    "role": "Founder",
                                    "permission_code": "admin",
                                },
                            },
                        )
                        forged_query = await client.call_tool(
                            "ci_test.query",
                            {
                                "query_name": "ci_test.whoami",
                                "project_id": str(uuid.UUID(bytes=fixture.role_project_id)),
                                "filters": {
                                    "marker": "must-not-read",
                                    "user_id": BOB_ID.hex(),
                                },
                            },
                        )
            self.assertTrue(forged_command.is_error)
            self.assertTrue(forged_query.is_error)
            self.assertEqual(
                fixture.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0],
                0,
            )
            self.assertEqual(
                fixture.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0],
                0,
            )
        finally:
            await fixture.asyncTearDown()

    async def test_real_sqlite_core_denies_mapped_user_without_project_membership(self):
        fixture = MCPApplicationEndpointIntegrationTests(
            "test_mcp_tools_are_explicit_ci_only_endpoint_bridges"
        )
        await fixture.asyncSetUp()
        try:
            app = create_ci_authenticated_application_app(
                command_endpoint=fixture.command_endpoint,
                query_endpoint=fixture.query_endpoint,
                token_verifier=FakeVerifier(),
                identity_resolver=FakeResolver(),
            )
            async with app.router.lifespan_context(app):
                async with httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=app),
                    base_url="http://127.0.0.1:8765",
                    headers={"Authorization": "Bearer bob"},
                ) as http_client:
                    transport = streamable_http_client(
                        "http://127.0.0.1:8765/mcp",
                        http_client=http_client,
                    )
                    async with Client(transport) as client:
                        denied_command = await client.call_tool(
                            "ci_test.command",
                            {
                                "command_name": "ci_test.record",
                                "project_id": str(uuid.UUID(bytes=fixture.project_id)),
                                "payload": {"value": "bob-must-not-write"},
                            },
                        )
                        denied_query = await client.call_tool(
                            "ci_test.query",
                            {
                                "query_name": "ci_test.whoami",
                                "project_id": str(uuid.UUID(bytes=fixture.role_project_id)),
                                "filters": {},
                            },
                        )
            self.assertTrue(denied_command.is_error)
            self.assertTrue(denied_query.is_error)
            self.assertEqual(
                fixture.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0],
                0,
            )
            self.assertEqual(
                fixture.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0],
                0,
            )
        finally:
            await fixture.asyncTearDown()

    async def test_authentication_failure_stops_before_core_endpoint(self):
        async with self.app.router.lifespan_context(self.app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
            ) as http_client:
                response = await http_client.post("/mcp", headers={"Authorization": "Bearer no-scope"})
        self.assertEqual(response.status_code, 403)
        self.command_endpoint.handle.assert_not_called()
        self.query_endpoint.handle.assert_not_called()


    async def test_persisted_identity_mapping_reaches_real_sqlite_core_through_mcp(self):
        fixture = MCPApplicationEndpointIntegrationTests(
            "test_mcp_tools_are_explicit_ci_only_endpoint_bridges"
        )
        await fixture.asyncSetUp()
        temp = tempfile.TemporaryDirectory()
        try:
            identity_db_path = Path(temp.name) / "identity.sqlite"
            identity_db = sqlite3.connect(identity_db_path)
            identity_db.execute("PRAGMA foreign_keys=ON")
            root = Path(__file__).resolve().parents[2]
            identity_db.executescript(
                (root / "db/sqlite/schema.sql").read_text(encoding="utf-8")
            )
            identity_db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (fixture.alice_id, "ACTIVE", "2026-12-21T00:00:00.000000Z"),
            )
            identity_db.execute(
                """INSERT INTO external_identity_mappings
                   (identity_mapping_id,issuer,subject,user_id,status,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (
                    uuid.uuid4().bytes,
                    "https://issuer.example",
                    "alice",
                    fixture.alice_id,
                    "ACTIVE",
                    "2026-12-21T00:00:00.000000Z",
                ),
            )
            identity_db.commit()
            identity_db.close()

            resolver = SQLiteCLMIdentityResolver(
                SQLiteIdentityMappingRepository(
                    SQLiteReadOnlySessionFactory(identity_db_path)
                )
            )
            app = create_ci_authenticated_application_app(
                command_endpoint=fixture.command_endpoint,
                query_endpoint=fixture.query_endpoint,
                token_verifier=FakeVerifier(),
                identity_resolver=resolver,
            )
            project_id = str(uuid.UUID(bytes=fixture.role_project_id))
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
                        command = await client.call_tool(
                            "ci_test.record_fixed",
                            {"project_id": project_id, "payload": {"value": "persisted-identity"}},
                        )
                        query = await client.call_tool(
                            "ci_test.whoami_fixed",
                            {"project_id": project_id, "filters": {"marker": "persisted-identity"}},
                        )
            self.assertFalse(command.is_error)
            self.assertFalse(query.is_error)
            self.assertEqual(command.structured_content["actor_user_id"], fixture.alice_id.hex())
            self.assertEqual(query.structured_content["actor_user_id"], fixture.alice_id.hex())
            self.assertEqual(command.structured_content["value"], "persisted-identity")
            self.assertEqual(query.structured_content["marker"], "persisted-identity")
            self.assertEqual(
                fixture.command_db.execute(
                    "SELECT actor_user_id,value FROM command_rows"
                ).fetchall(),
                [(fixture.alice_id.hex(), "persisted-identity")],
            )
        finally:
            await fixture.asyncTearDown()
            temp.cleanup()



if __name__ == "__main__":
    unittest.main()
