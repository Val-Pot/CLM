import asyncio
import sqlite3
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


def assert_mcp_tool_error(testcase, result, code):
    testcase.assertTrue(result.is_error)
    testcase.assertIsNone(result.structured_content)
    visible_text = "\n".join(
        block.text for block in result.content if hasattr(block, "text")
    )
    testcase.assertIn(code, visible_text)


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

    async def test_identity_mapper_internal_failure_returns_safe_503(self):
        mapper, verifier, _, _ = auth_fixture()
        mapper.resolve = lambda identity: (_ for _ in ()).throw(
            RuntimeError("private identity database connection detail")
        )
        app = create_ci_authenticated_streamable_http_app(
            create_ci_mcp_server(), token_verifier=verifier, identity_mapper=mapper
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer alice-token"},
        ) as client:
            response = await client.post("/mcp", json={})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "server_error")
        self.assertNotIn("private identity database", response.text)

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
            concurrent_tokens = [
                "alice-token" if index % 2 == 0 else "bob-token"
                for index in range(20)
            ]
            concurrent_responses = await asyncio.gather(*[
                client.get(
                    "/__ci/whoami",
                    headers={"Authorization": f"Bearer {token}"},
                )
                for token in concurrent_tokens
            ])
        self.assertEqual(alice.status_code, 200)
        self.assertEqual(bob.status_code, 200)
        self.assertEqual(alice_again.status_code, 200)
        self.assertEqual(alice.json()["actor_user_id"], alice_id.hex())
        self.assertEqual(bob.json()["actor_user_id"], bob_id.hex())
        self.assertEqual(alice_again.json()["actor_user_id"], alice_id.hex())
        self.assertTrue(all(response.status_code == 200 for response in concurrent_responses))
        expected_actor_ids = [
            alice_id.hex() if token == "alice-token" else bob_id.hex()
            for token in concurrent_tokens
        ]
        self.assertEqual(
            [response.json()["actor_user_id"] for response in concurrent_responses],
            expected_actor_ids,
        )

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



class MCPApplicationEndpointIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import sqlite3
        import tempfile

        import json
        from pathlib import Path

        from tools.command_layer.core import (
            AuthorizationFacts,
            CommandDefinition,
            CommandDispatcher,
            CommandEndpoint,
            CommandRegistry,
            LockBackend,
            LockPlan,
        )
        from tools.command_layer.role_permissions import (
            ApprovedRolePermissionResolver,
            SQLiteRoleAssignmentReader,
        )
        from tools.command_layer.query import (
            QueryAccessFacts,
            QueryDefinition,
            QueryDispatcher,
            QueryEndpoint,
            QueryRegistry,
            ReadModel,
            ReadOnlyQueryRepository,
        )
        from tools.command_layer.sqlite_adapters import SQLiteReadOnlySession, SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
        from tools.command_layer.role_permissions import RoleAssignment
        from tools.mcp_server.ci_server import (
            create_ci_endpoint_test_server,
            create_ci_authenticated_streamable_http_app,
        )

        self.mapper, self.verifier, self.alice_id, self.bob_id = auth_fixture()
        self.project_id = uuid7_bytes(90)
        self.participant_id = uuid7_bytes(91)

        # MCP SDK executes synchronous tool handlers in worker threads.
        self.command_db = sqlite3.connect(":memory:", check_same_thread=False)
        root = Path(__file__).resolve().parents[2]
        self.command_db.executescript(
            (root / "db/sqlite/schema.sql").read_text(encoding="utf-8")
        )
        self.command_db.execute(
            "CREATE TABLE command_rows (actor_user_id TEXT NOT NULL, value TEXT NOT NULL)"
        )
        self.command_db.execute(
            "CREATE TABLE command_audit (actor_user_id TEXT NOT NULL, event TEXT NOT NULL)"
        )
        self.role_project_id = uuid7_bytes(92)
        self.role_workspace_id = uuid7_bytes(93)
        self.role_participant_id = uuid7_bytes(94)
        role_id = uuid7_bytes(95)
        assignment_id = uuid7_bytes(96)
        now = "2026-12-19T12:00:00.000000Z"
        self.command_db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.alice_id, "ACTIVE", now),
        )
        self.command_db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.role_workspace_id, "MCP CI workspace", "ACTIVE", now),
        )
        self.command_db.execute(
            """INSERT INTO projects(project_id,workspace_id,name,status,created_at)
               VALUES(?,?,?,?,?)""",
            (self.role_project_id, self.role_workspace_id, "MCP CI project", "ACTIVE", now),
        )
        self.command_db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.role_participant_id, self.role_project_id, self.alice_id, "ACTIVE", now),
        )
        self.command_db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            (role_id, "CONTRIBUTOR", "Contributor"),
        )
        self.command_db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,
                valid_from,assigned_by_user_id)
               VALUES(?,?,?,?,?)""",
            (assignment_id, self.role_participant_id, role_id,
             "2026-12-01T00:00:00.000000Z", self.alice_id),
        )
        self.command_db.commit()
        manifest = json.loads(
            (root / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
        )
        self.approved_role_resolver = ApprovedRolePermissionResolver(manifest)
        self.role_reader = SQLiteRoleAssignmentReader(self.approved_role_resolver)

        class NoopLockBackend(LockBackend):
            def lock_project_anchor(self, project_id):
                return None
            def lock_resource(self, resource_type, resource_id):
                return None

        def authorization_resolver(uow, actor, project_id, permission_code):
            if permission_code == "evidence.view":
                resolution = self.role_reader.resolve(
                    uow, actor, project_id, permission_code, now=now
                )
                if resolution is None:
                    raise CommandError("FORBIDDEN", "no approved role assignment grant")
                return resolution.facts
            return AuthorizationFacts(
                user_active=True,
                participant_active=True,
                participant_id=self.participant_id,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=actor.actor_user_id == self.alice_id,
                grant_project_id=project_id,
                grant_permission_code=permission_code,
            )

        def command_handler(context, payload):
            context.unit_of_work.execute(
                "INSERT INTO command_rows(actor_user_id, value) VALUES (?, ?)",
                (context.actor.actor_user_id.hex(), str(payload["value"])),
            )
            return {
                "actor_user_id": context.actor.actor_user_id.hex(),
                "value": str(payload["value"]),
            }

        def audit_writer(context, result):
            context.unit_of_work.execute(
                "INSERT INTO command_audit(actor_user_id, event) VALUES (?, ?)",
                (context.actor.actor_user_id.hex(), "CI_TEST_COMMAND"),
            )

        command_registry = CommandRegistry()
        command_registry.register(CommandDefinition(
            name="ci_test.record",
            permission_code="ci.test.write",
            lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
            handler=command_handler,
        ))
        command_registry.register(CommandDefinition(
            name="ci_test.role_checked",
            permission_code="evidence.view",
            lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
            handler=lambda context, payload: {
                "actor_user_id": context.actor.actor_user_id.hex(),
                "role_permission": context.permission_code,
            },
            own_subject_only=True,
            subject_participant_id_resolver=lambda uow, payload, actor, project_id: (
                uow.execute(
                    """SELECT project_participant_id FROM project_participants
                       WHERE project_id=? AND user_id=? AND status='ACTIVE'
                         AND left_at IS NULL""",
                    (project_id, actor.actor_user_id),
                ).fetchone() or (None,)
            )[0],
        ))
        command_registry.freeze()
        command_dispatcher = CommandDispatcher(
            command_registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.command_db),
            authorization_resolver=authorization_resolver,
            lock_backend_factory=lambda uow: NoopLockBackend(),
            audit_writer=audit_writer,
        )
        self.command_endpoint = CommandEndpoint(command_dispatcher)

        self.temp_db = tempfile.NamedTemporaryFile(
            prefix="clm-mcp-query-", suffix=".sqlite", delete=False
        )
        self.temp_db.close()
        self.query_db_path = self.temp_db.name
        query_connection = sqlite3.connect(self.query_db_path)
        query_connection.executescript(
            (root / "db/sqlite/schema.sql").read_text(encoding="utf-8")
        )
        query_connection.execute("CREATE TABLE query_fixture (label TEXT NOT NULL)")
        query_connection.execute(
            "INSERT INTO query_fixture(label) VALUES ('read-only-fixture')"
        )
        query_connection.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.alice_id, "ACTIVE", now),
        )
        query_connection.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.role_workspace_id, "MCP Query workspace", "ACTIVE", now),
        )
        query_connection.execute(
            """INSERT INTO projects(project_id,workspace_id,name,status,created_at)
               VALUES(?,?,?,?,?)""",
            (self.role_project_id, self.role_workspace_id, "MCP Query project", "ACTIVE", now),
        )
        query_connection.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.role_participant_id, self.role_project_id, self.alice_id, "ACTIVE", now),
        )
        query_connection.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            (role_id, "CONTRIBUTOR", "Contributor"),
        )
        query_connection.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,
                valid_from,assigned_by_user_id)
               VALUES(?,?,?,?,?)""",
            (assignment_id, self.role_participant_id, role_id,
             "2026-12-01T00:00:00.000000Z", self.alice_id),
        )
        query_connection.commit()
        query_connection.close()

        def query_access_resolver(actor, project_id, filters):
            # Query Layer access facts are resolved from a separate read-only
            # SQLite session using the same approved manifest resolver.
            with SQLiteReadOnlySession.open(self.query_db_path) as session:
                repository = ReadOnlyQueryRepository(session)
                participant = repository.fetch_one(
                    """SELECT u.status, pp.project_participant_id, pp.user_id,
                              pp.project_id, p.workspace_id
                         FROM project_participants pp
                         JOIN users u ON u.user_id=pp.user_id
                         JOIN projects p ON p.project_id=pp.project_id
                        WHERE pp.project_id=? AND pp.user_id=?
                          AND pp.status='ACTIVE' AND pp.left_at IS NULL
                          AND u.status='ACTIVE'""",
                    (project_id, actor.actor_user_id),
                )
                if participant is None:
                    return QueryAccessFacts(
                        user_active=False,
                        participant_active=False,
                        participant_user_id=actor.actor_user_id,
                        participant_project_id=project_id,
                        query_allowed=False,
                    )
                user_status, participant_id, participant_user_id, participant_project_id, workspace_id = participant
                project_roles = repository.fetch_all(
                    """SELECT pr.code, pra.valid_from, pra.valid_to
                         FROM project_role_assignments pra
                         JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                        WHERE pra.project_participant_id=?""",
                    (participant_id,),
                )
                assignments = [
                    RoleAssignment(code, "PROJECT", project_id, valid_from, valid_to)
                    for code, valid_from, valid_to in project_roles
                ]
                resolution = self.approved_role_resolver.resolve(
                    actor=actor,
                    project_id=project_id,
                    workspace_id=workspace_id,
                    participant_id=participant_id,
                    participant_user_id=participant_user_id,
                    participant_project_id=participant_project_id,
                    user_active=(user_status == "ACTIVE"),
                    participant_active=True,
                    workspace_member_active=False,
                    permission_code="evidence.view",
                    assignments=assignments,
                    now=now,
                )
                return QueryAccessFacts(
                    user_active=True,
                    participant_active=True,
                    participant_user_id=participant_user_id,
                    participant_project_id=participant_project_id,
                    query_allowed=resolution is not None,
                )

        def query_handler(repository, actor, project_id, filters):
            row = repository.fetch_one("SELECT label FROM query_fixture")
            return ReadModel({
                "actor_user_id": actor.actor_user_id.hex(),
                "label": row[0],
                "marker": filters.get("marker"),
            })

        query_registry = QueryRegistry()
        query_registry.register(QueryDefinition(
            name="ci_test.whoami",
            access_resolver=query_access_resolver,
            handler=query_handler,
        ))

        def query_write_attempt_handler(repository, actor, project_id, filters):
            repository.fetch_one(
                "INSERT INTO query_fixture(label) VALUES (?)",
                ("must-not-be-written",),
            )
            return ReadModel({"unexpected": "write succeeded"})

        query_registry.register(QueryDefinition(
            name="ci_test.write_attempt",
            access_resolver=query_access_resolver,
            handler=query_write_attempt_handler,
        ))
        query_registry.freeze()
        self.query_endpoint = QueryEndpoint(
            QueryDispatcher(query_registry, SQLiteReadOnlySessionFactory(self.query_db_path))
        )

        self.server = create_ci_endpoint_test_server(
            command_endpoint=self.command_endpoint,
            query_endpoint=self.query_endpoint,
        )
        self.app = create_ci_authenticated_streamable_http_app(
            self.server,
            token_verifier=self.verifier,
            identity_mapper=self.mapper,
        )

    async def asyncTearDown(self):
        import os

        if getattr(self, "command_db", None):
            self.command_db.close()
        if getattr(self, "query_db_path", None) and os.path.exists(self.query_db_path):
            os.unlink(self.query_db_path)

    async def _with_client(self, token: str):
        """Return nested async context managers entered/exited in the test task."""
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def opened():
            async with self.server.session_manager.run():
                async with httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=self.app),
                    base_url="http://127.0.0.1:8000",
                    headers={"Authorization": f"Bearer {token}"},
                ) as http_client:
                    async with Client(streamable_http_client(
                        "http://127.0.0.1:8000/mcp",
                        http_client=http_client,
                    )) as mcp_client:
                        yield mcp_client
        return opened()

    async def test_mcp_tools_are_explicit_ci_only_endpoint_bridges(self):
        async with await self._with_client("alice-token") as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools.tools}
            self.assertEqual(names, {"ci_test.command", "ci_test.query", "ci_test.record_fixed", "ci_test.whoami_fixed"})
            command_tool = next(tool for tool in tools.tools if tool.name == "ci_test.command")
            self.assertNotIn("actor_user_id", command_tool.input_schema["properties"])
            self.assertNotIn("actor", command_tool.input_schema["properties"])
            fixed_command = next(tool for tool in tools.tools if tool.name == "ci_test.record_fixed")
            self.assertNotIn("command_name", fixed_command.input_schema["properties"])
            fixed_query = next(tool for tool in tools.tools if tool.name == "ci_test.whoami_fixed")
            self.assertNotIn("query_name", fixed_query.input_schema["properties"])
            fixed_command_schema = fixed_command.input_schema
            self.assertEqual(
                set(fixed_command_schema["properties"]),
                {"project_id", "payload"},
            )
            payload_ref = fixed_command_schema["properties"]["payload"]["$ref"].split("/")[-1]
            payload_schema = fixed_command_schema["$defs"][payload_ref]
            self.assertIn("value", payload_schema["properties"])
            self.assertEqual(payload_schema["additionalProperties"], False)
            self.assertIn("pattern", fixed_command_schema["properties"]["project_id"])
            filters_ref = fixed_query.input_schema["properties"]["filters"]["$ref"].split("/")[-1]
            filters_schema = fixed_query.input_schema["$defs"][filters_ref]
            self.assertEqual(filters_schema["additionalProperties"], False)
            self.assertIsNotNone(fixed_command.output_schema)
            self.assertIsNotNone(fixed_query.output_schema)

    async def test_authenticated_mcp_command_uses_actor_context_and_shared_pipeline(self):
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "created-by-alice"},
                },
            )
        self.assertFalse(result.is_error)
        self.assertEqual(result.structured_content["ok"], True)
        self.assertEqual(
            result.structured_content["data"]["actor_user_id"], self.alice_id.hex()
        )
        self.assertEqual(
            self.command_db.execute(
                "SELECT actor_user_id, value FROM command_rows"
            ).fetchall(),
            [(self.alice_id.hex(), "created-by-alice")],
        )
        self.assertEqual(
            self.command_db.execute(
                "SELECT actor_user_id, event FROM command_audit"
            ).fetchall(),
            [(self.alice_id.hex(), "CI_TEST_COMMAND")],
        )

    async def test_fixed_mcp_tool_binds_one_command_and_one_query(self):
        async with await self._with_client("alice-token") as client:
            command = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "fixed-operation"},
                },
            )
            query = await client.call_tool(
                "ci_test.whoami_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {"marker": "fixed-query-marker"},
                },
            )
        self.assertFalse(command.is_error)
        self.assertEqual(command.structured_content["value"], "fixed-operation")
        self.assertEqual(
            self.command_db.execute("SELECT value FROM command_rows").fetchall(),
            [("fixed-operation",)],
        )
        self.assertFalse(query.is_error)
        self.assertEqual(query.structured_content["label"], "read-only-fixture")


    async def test_fixed_tool_schemas_reject_unknown_fields_and_invalid_values(self):
        async with await self._with_client("alice-token") as client:
            unknown_payload = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "must-not-run", "command_name": "ci_test.role_checked"},
                },
            )
            empty_value = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": ""},
                },
            )
            invalid_uuid = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": "018f0000-0000-6000-8000-000000000090",
                    "payload": {"value": "must-not-run"},
                },
            )
            unknown_filter = await client.call_tool(
                "ci_test.whoami_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {"unexpected": "field"},
                },
            )
        self.assertTrue(unknown_payload.is_error)
        self.assertTrue(empty_value.is_error)
        self.assertTrue(invalid_uuid.is_error)
        self.assertTrue(unknown_filter.is_error)
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0], 0
        )
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0], 0
        )

    async def test_fixed_tool_output_is_schema_validated_and_minimized(self):
        async with await self._with_client("alice-token") as client:
            command = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "dto-check"},
                },
            )
            query = await client.call_tool(
                "ci_test.whoami_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {"marker": "dto-marker"},
                },
            )
        self.assertFalse(command.is_error)
        self.assertEqual(
            set(command.structured_content),
            {"actor_user_id", "value"},
        )
        self.assertFalse(query.is_error)
        self.assertEqual(
            set(query.structured_content),
            {"actor_user_id", "label", "marker"},
        )
        self.assertEqual(query.structured_content["marker"], "dto-marker")

    async def test_fixed_command_rejects_endpoint_result_with_undeclared_internal_fields(self):
        self.command_endpoint.handle = lambda request, actor: {
            "actor_user_id": actor.actor_user_id.hex(),
            "value": "safe",
            "internal_acl_facts": {"permission": "hidden"},
        }
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "input"},
                },
            )
        assert_mcp_tool_error(self, result, "INTERNAL_ERROR")

    async def test_fixed_query_rejects_endpoint_result_with_undeclared_internal_fields(self):
        from tools.command_layer.query import ReadModel

        self.query_endpoint.handle = lambda request, actor: ReadModel({
            "actor_user_id": actor.actor_user_id.hex(),
            "label": "safe",
            "marker": None,
            "internal_storage_path": "/private/fixture",
        })
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.whoami_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {},
                },
            )
        assert_mcp_tool_error(self, result, "INTERNAL_ERROR")

    async def test_fixed_command_rejects_endpoint_result_with_unsupported_value(self):
        from decimal import Decimal

        self.command_endpoint.handle = lambda request, actor: {
            "actor_user_id": actor.actor_user_id.hex(),
            "value": Decimal("12.50"),
        }
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.record_fixed",
                {
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "input"},
                },
            )
        assert_mcp_tool_error(self, result, "INTERNAL_ERROR")

    async def test_mcp_command_rejects_oversized_or_deep_payload_before_dispatch(self):
        oversized = {"value": "x" * 4097}
        deeply_nested = {"value": "nested"}
        for _ in range(10):
            deeply_nested = {"nested": deeply_nested}
        async with await self._with_client("alice-token") as client:
            oversized_result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": oversized,
                },
            )
            deep_result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": deeply_nested,
                },
            )
        assert_mcp_tool_error(self, oversized_result, "INVALID_REQUEST")
        assert_mcp_tool_error(self, deep_result, "INVALID_REQUEST")
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0], 0
        )
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0], 0
        )

    async def test_mcp_query_rejects_excessive_filter_nodes_before_dispatch(self):
        filters = {f"field_{index}": index for index in range(520)}
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.whoami",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": filters,
                },
            )
        assert_mcp_tool_error(self, result, "INVALID_REQUEST")

    async def test_unexpected_endpoint_exceptions_are_sanitized_for_command_and_query(self):
        secret_detail = "database-password=must-not-leak"
        self.command_endpoint.handle = lambda request, actor: (_ for _ in ()).throw(
            RuntimeError(secret_detail)
        )
        self.query_endpoint.handle = lambda request, actor: (_ for _ in ()).throw(
            RuntimeError(secret_detail)
        )
        async with await self._with_client("alice-token") as client:
            command = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "runtime-error"},
                },
            )
            query = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.whoami",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {},
                },
            )
        for result in (command, query):
            assert_mcp_tool_error(self, result, "INTERNAL_ERROR")
            visible_text = "\\n".join(
                block.text for block in result.content if hasattr(block, "text")
            )
            self.assertNotIn(secret_detail, visible_text)

    async def test_generic_endpoint_results_reject_unsupported_values(self):
        from decimal import Decimal
        from tools.command_layer.query import ReadModel

        self.command_endpoint.handle = lambda request, actor: {
            "value": Decimal("9.99")
        }
        self.query_endpoint.handle = lambda request, actor: ReadModel({
            "value": Decimal("9.99")
        })
        async with await self._with_client("alice-token") as client:
            command = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "unsupported"},
                },
            )
            query = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.whoami",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {},
                },
            )
        assert_mcp_tool_error(self, command, "INTERNAL_ERROR")
        assert_mcp_tool_error(self, query, "INTERNAL_ERROR")

    async def test_generic_endpoint_results_enforce_json_depth_and_size_limits(self):
        from tools.command_layer.query import ReadModel

        oversized = {"value": "x" * 4097}
        deeply_nested = {"value": "nested"}
        for _ in range(10):
            deeply_nested = {"nested": deeply_nested}

        self.command_endpoint.handle = lambda request, actor: oversized
        self.query_endpoint.handle = lambda request, actor: ReadModel(deeply_nested)
        async with await self._with_client("alice-token") as client:
            command_oversized = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "input"},
                },
            )
            query_deep = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.whoami",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {},
                },
            )

        assert_mcp_tool_error(self, command_oversized, "INTERNAL_ERROR")
        assert_mcp_tool_error(self, query_deep, "INTERNAL_ERROR")

    async def test_generic_endpoint_results_enforce_json_node_and_byte_limits(self):
        from tools.command_layer.query import ReadModel

        oversized_serialized = {
            f"field_{index}": "x" * 100 for index in range(200)
        }
        excessive_nodes = {
            f"field_{index}": index for index in range(520)
        }
        self.command_endpoint.handle = lambda request, actor: oversized_serialized
        self.query_endpoint.handle = lambda request, actor: ReadModel(excessive_nodes)

        async with await self._with_client("alice-token") as client:
            command = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "input"},
                },
            )
            query = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.whoami",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {},
                },
            )

        assert_mcp_tool_error(self, command, "INTERNAL_ERROR")
        assert_mcp_tool_error(self, query, "INTERNAL_ERROR")

    async def test_payload_cannot_smuggle_actor_or_permission(self):
        reserved_payloads = [
            {"actor_user_id": self.bob_id.hex()},
            {"submitter_user_id": self.bob_id.hex()},
            {"role_id": "forged-role"},
            {"permission_code": "admin"},
            {"grant_id": "forged-grant"},
            {"grant_scope": "PROJECT"},
            {"delegation_id": "forged-delegation"},
            {"delegation_scope": "OBJECT"},
            {"metadata": {"trusted_identity": "forged"}},
        ]
        async with await self._with_client("alice-token") as client:
            for reserved_fields in reserved_payloads:
                result = await client.call_tool(
                    "ci_test.command",
                    {
                        "command_name": "ci_test.record",
                        "project_id": str(uuid.UUID(bytes=self.project_id)),
                        "payload": {"value": "forged", **reserved_fields},
                    },
                )
                assert_mcp_tool_error(self, result, "INVALID_REQUEST")
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0], 0
        )
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0], 0
        )

    async def test_mcp_query_uses_authenticated_actor_and_query_acl(self):
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.whoami",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {"marker": "from-alice"},
                },
            )
        self.assertFalse(result.is_error)
        self.assertTrue(result.structured_content["ok"])
        self.assertEqual(
            result.structured_content["data"]["actor_user_id"], self.alice_id.hex()
        )
        self.assertEqual(
            result.structured_content["data"]["label"], "read-only-fixture"
        )
        self.assertEqual(
            result.structured_content["data"]["marker"], "from-alice"
        )

    async def test_mcp_query_cannot_write_through_read_only_repository(self):
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.write_attempt",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {},
                },
            )
        assert_mcp_tool_error(self, result, "FORBIDDEN")
        connection = sqlite3.connect(self.query_db_path)
        try:
            self.assertEqual(
                connection.execute("SELECT label FROM query_fixture").fetchall(),
                [("read-only-fixture",)],
            )
        finally:
            connection.close()

    async def test_query_acl_denies_authenticated_bob(self):
        async with await self._with_client("bob-token") as client:
            result = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.whoami",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "filters": {},
                },
            )
        assert_mcp_tool_error(self, result, "FORBIDDEN")


    async def test_command_acl_denies_authenticated_bob_before_write_and_audit(self):
        async with await self._with_client("bob-token") as client:
            result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "must-not-be-written"},
                },
            )
        assert_mcp_tool_error(self, result, "FORBIDDEN")
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_rows").fetchone()[0], 0
        )
        self.assertEqual(
            self.command_db.execute("SELECT COUNT(*) FROM command_audit").fetchone()[0], 0
        )


    async def test_mcp_command_uses_database_role_assignment_and_approved_acl_resolver(self):
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.role_checked",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "payload": {},
                },
            )
        self.assertFalse(result.is_error)
        self.assertTrue(result.structured_content["ok"])
        self.assertEqual(
            result.structured_content["data"]["actor_user_id"], self.alice_id.hex()
        )
        self.assertEqual(
            result.structured_content["data"]["role_permission"], "evidence.view"
        )

    async def test_mcp_command_role_assignment_reader_denies_actor_without_project_membership(self):
        async with await self._with_client("bob-token") as client:
            result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.role_checked",
                    "project_id": str(uuid.UUID(bytes=self.role_project_id)),
                    "payload": {},
                },
            )
        assert_mcp_tool_error(self, result, "FORBIDDEN")

    async def test_unknown_command_and_query_are_not_dispatched(self):
        async with await self._with_client("alice-token") as client:
            command = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.not_registered",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "no"},
                },
            )
            query = await client.call_tool(
                "ci_test.query",
                {
                    "query_name": "ci_test.not_registered",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "filters": {},
                },
            )
        assert_mcp_tool_error(self, command, "INVALID_REQUEST")
        assert_mcp_tool_error(self, query, "INVALID_REQUEST")

    async def test_command_error_details_are_not_exposed_by_mcp_tools(self):
        secret_detail = "private-storage-path=/srv/clm/private"
        self.command_endpoint.handle = lambda request, actor: (_ for _ in ()).throw(
            CommandError("INTERNAL_ERROR", secret_detail)
        )
        async with await self._with_client("alice-token") as client:
            result = await client.call_tool(
                "ci_test.command",
                {
                    "command_name": "ci_test.record",
                    "project_id": str(uuid.UUID(bytes=self.project_id)),
                    "payload": {"value": "error-boundary"},
                },
            )
        assert_mcp_tool_error(self, result, "INTERNAL_ERROR")
        visible_text = "\n".join(
            block.text for block in result.content if hasattr(block, "text")
        )
        self.assertNotIn(secret_detail, visible_text)
        self.assertIn("Application operation failed", visible_text)
