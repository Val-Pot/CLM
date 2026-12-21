"""CI-only real MCP SDK bridge tests for the fixed 24-operation catalogue."""
import unittest
import uuid
from types import SimpleNamespace

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.core import ActorContext, CommandError, CommandRequest
from tools.command_layer.query import QueryRequest, ReadModel
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.catalog_business_server import create_ci_authenticated_catalog_business_app
from tools.mcp_server.operation_dto_contracts import (
    OPERATION_ENDPOINTS,
    OPERATION_SURFACES,
)


PROJECT_ID = "018f0000-0000-7000-8000-000000001111"
ALICE_ID = uuid.UUID("018f0000-0000-7000-8000-000000000001").bytes
PARTICIPANT_ID = uuid.UUID("018f0000-0000-7000-8000-000000000002").bytes
CONTRIBUTION_TYPE_ID = uuid.UUID("018f0000-0000-7000-8000-000000000003").bytes
INPUT_ID = uuid.UUID("018f0000-0000-7000-8000-000000000006").bytes
DECISION_ID = uuid.UUID("018f0000-0000-7000-8000-000000000004").bytes
PARTICIPANT_ROW_ID = uuid.UUID("018f0000-0000-7000-8000-000000000005").bytes


class FakeVerifier:
    def verify(self, token):
        if token != "alice":
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://issuer.example", "alice"),
            frozenset({"clm:mcp"}),
        )


class FakeResolver:
    def resolve(self, identity):
        if (identity.issuer, identity.subject) != ("https://issuer.example", "alice"):
            raise CommandError("FORBIDDEN", "unknown identity")
        return ActorContext(ALICE_ID)


class FakeCommandEndpoint:
    def __init__(self):
        self.calls = []

    def handle(self, request, actor):
        self.calls.append((request, actor))
        if not isinstance(request, CommandRequest):
            raise AssertionError("CommandRequest required")
        if request.command_name == "contribution_input.create_own":
            return SimpleNamespace(
                contribution_input_id=INPUT_ID,
                project_participant_id=PARTICIPANT_ID,
            )
        raise AssertionError(f"unexpected command {request.command_name}")


class FakeQueryEndpoint:
    def __init__(self):
        self.calls = []

    def handle(self, request, actor):
        self.calls.append((request, actor))
        if not isinstance(request, QueryRequest):
            raise AssertionError("QueryRequest required")
        if request.query_name != "project.decision.list":
            raise AssertionError(f"unexpected query {request.query_name}")
        return ReadModel({
            "items": ({
                "id": DECISION_ID,
                "title": "Fixture decision",
                "decision_text": "A bounded test decision",
                "rationale": None,
                "recorded_by_user_id": ALICE_ID,
                "recorded_at": "2026-12-21T09:00:00.000000Z",
                "status": "RECORDED",
                "supersedes_decision_id": None,
                "participants": ({
                    "participant_row_id": PARTICIPANT_ROW_ID,
                    "project_participant_id": PARTICIPANT_ID,
                    "participation_role": "AUTHOR",
                    "acknowledgement_status": "PENDING",
                    "acknowledged_at": None,
                },),
            },),
        })


class FakeCommandRegistry:
    def __init__(self, names):
        self.definitions = {name: object() for name in names}


class FakeQueryRegistry:
    def __init__(self, names):
        self.names = set(names)

    def get(self, name):
        if name not in self.names:
            raise CommandError("INVALID_REQUEST", "query is not registered")
        return object()


class CatalogBusinessServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.command_endpoints = {surface: FakeCommandEndpoint() for surface in set(OPERATION_SURFACES.values())}
        self.query_endpoints = {surface: FakeQueryEndpoint() for surface in set(OPERATION_SURFACES.values())}
        self.applications = {}
        for surface in set(OPERATION_SURFACES.values()):
            commands = {
                name for name, owner in OPERATION_SURFACES.items()
                if owner == surface and OPERATION_ENDPOINTS[name] == "CommandEndpoint"
            }
            queries = {
                name for name, owner in OPERATION_SURFACES.items()
                if owner == surface and OPERATION_ENDPOINTS[name] == "QueryEndpoint"
            }
            self.applications[surface] = SimpleNamespace(
                command_endpoint=self.command_endpoints[surface],
                query_endpoint=self.query_endpoints[surface],
                command_registry=FakeCommandRegistry(commands),
                query_registry=FakeQueryRegistry(queries),
            )
        self.app = create_ci_authenticated_catalog_business_app(
            applications=self.applications,
            token_verifier=FakeVerifier(),
            identity_resolver=FakeResolver(),
        )

    async def test_sdk_registers_exactly_23_fixed_tools_and_omits_upload_capability(self):
        async with self.app.router.lifespan_context(self.app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                transport = streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )
                async with Client(transport) as client:
                    listed = await client.list_tools()

        names = {tool.name for tool in listed.tools}
        expected = {
            "clm." + name for name in OPERATION_ENDPOINTS
            if name != "evidence.upload.register"
        }
        self.assertEqual(names, expected)
        self.assertEqual(len(names), 23)
        self.assertNotIn("clm.evidence.upload.register", names)
        for tool in listed.tools:
            self.assertIn("project_id", tool.input_schema["properties"])
            self.assertFalse(tool.input_schema.get("additionalProperties", True))
            self.assertNotIn("actor_user_id", str(tool.input_schema))
            self.assertNotIn("permission_code", str(tool.input_schema))

    async def test_fixed_command_and_query_dispatch_with_trusted_actor_and_minimized_dto(self):
        async with self.app.router.lifespan_context(self.app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                transport = streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )
                async with Client(transport) as client:
                    command = await client.call_tool(
                        "clm.contribution_input.create_own",
                        {
                            "project_id": PROJECT_ID,
                            "payload": {
                                "contribution_type_id": str(uuid.UUID(bytes=CONTRIBUTION_TYPE_ID)),
                                "input_kind": "WORK",
                            },
                        },
                    )
                    query = await client.call_tool(
                        "clm.project.decision.list",
                        {"project_id": PROJECT_ID, "filters": {}},
                    )

        self.assertFalse(command.is_error)
        self.assertEqual(
            command.structured_content["contribution_input_id"],
            str(uuid.UUID(bytes=INPUT_ID)),
        )
        self.assertFalse(query.is_error)
        decision = query.structured_content["items"][0]
        self.assertEqual(decision["id"], str(uuid.UUID(bytes=DECISION_ID)))
        self.assertNotIn("recorded_by_user_id", decision)
        self.assertEqual(
            decision["participants"][0]["project_participant_id"],
            str(uuid.UUID(bytes=PARTICIPANT_ID)),
        )

        command_request, command_actor = self.command_endpoints[
            "clm_contribution_lifecycle_ci"
        ].calls[0]
        query_request, query_actor = self.query_endpoints[
            "project_decision_ci"
        ].calls[0]
        self.assertEqual(command_request.command_name, "contribution_input.create_own")
        self.assertEqual(command_request.project_id, uuid.UUID(PROJECT_ID).bytes)
        self.assertEqual(command_request.payload["contribution_type_id"], CONTRIBUTION_TYPE_ID)
        self.assertEqual(command_actor, ActorContext(ALICE_ID))
        self.assertEqual(query_request.query_name, "project.decision.list")
        self.assertEqual(query_request.filters, {})
        self.assertEqual(query_actor, ActorContext(ALICE_ID))

    async def test_client_cannot_override_actor_or_add_query_filters(self):
        async with self.app.router.lifespan_context(self.app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                transport = streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )
                async with Client(transport) as client:
                    command = await client.call_tool(
                        "clm.contribution_input.create_own",
                        {
                            "project_id": PROJECT_ID,
                            "payload": {
                                "contribution_type_id": str(uuid.UUID(bytes=CONTRIBUTION_TYPE_ID)),
                                "input_kind": "WORK",
                                "actor_user_id": str(uuid.UUID(bytes=ALICE_ID)),
                            },
                        },
                    )
                    top_level_spoof = await client.call_tool(
                        "clm.contribution_input.create_own",
                        {
                            "project_id": PROJECT_ID,
                            "payload": {
                                "contribution_type_id": str(uuid.UUID(bytes=CONTRIBUTION_TYPE_ID)),
                                "input_kind": "WORK",
                            },
                            "actor_user_id": str(uuid.UUID(bytes=ALICE_ID)),
                        },
                    )
                    query = await client.call_tool(
                        "clm.project.decision.list",
                        {"project_id": PROJECT_ID, "filters": {"status": "RECORDED"}},
                    )

        self.assertTrue(command.is_error)
        self.assertTrue(top_level_spoof.is_error)
        self.assertTrue(query.is_error)
        self.assertEqual(self.command_endpoints["clm_contribution_lifecycle_ci"].calls, [])
        self.assertEqual(self.query_endpoints["project_decision_ci"].calls, [])


if __name__ == "__main__":
    unittest.main()
