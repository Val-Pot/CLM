"""Protocol tests for the operation-specific CI contract MCP tools."""
from contextlib import asynccontextmanager
import unittest
import uuid
from unittest.mock import Mock

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.mcp_server.contract_business_application import create_ci_authenticated_contract_business_app
from tests.mcp.test_mcp_end_to_end_acceptance import AcceptanceResolver, AcceptanceVerifier
from tests.acl.test_mcp_sdk_server_ci import MCPApplicationEndpointIntegrationTests


EXPECTED_TOOLS = {
    "clm.agreement.get_summary",
    "clm.work.list",
    "clm.work.reviewer.assign",
    "clm.work.reviewer.revoke",
    "clm.work.consult",
    "clm.work.consultant.assign",
    "clm.work.consultant.revoke",
    "clm.compensation.get_summary",
    "clm.settlement.list",
    "clm.agreement.create",
    "clm.agreement.add_party",
    "clm.agreement.remove_party",
    "clm.agreement.create_draft_version",
    "clm.agreement.add_contribution_rule",
    "clm.agreement.confirm_version",
    "clm.agreement.publish_version",
    "clm.agreement.close",
    "clm.contract.configure_repayment_policy",
    "clm.project.configure_repayment_policy",
    "clm.work_item.create",
    "clm.work_item.complete",
    "clm.work_log.record",
    "clm.work.verify",
    "clm.work.accept",
    "clm.work.recognize",
    "clm.compensation.create_obligation",
    "clm.project_income.record",
    "clm.repayment.allocate_and_settle",
    "clm.settlement.confirm",
    "clm.settlement.cancel",
    "clm.onboarding.case.create",
    "clm.onboarding.candidate.link_user",
    "clm.onboarding.case.link_agreement",
    "clm.onboarding.case.submit_version",
    "clm.onboarding.case.activate",
    "clm.onboarding.case.withdraw",
    "clm.onboarding.case.reject",
    "clm.onboarding.case.cancel",
    "clm.onboarding.case.request_termination",
    "clm.onboarding.case.confirm_termination",
    "clm.onboarding.case.closeout",
    "clm.onboarding.case.expire",
}


class ContractBusinessMCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = MCPApplicationEndpointIntegrationTests(
            "test_mcp_tools_are_explicit_ci_only_endpoint_bridges"
        )
        await self.fixture.asyncSetUp()
        self.app = create_ci_authenticated_contract_business_app(
            command_endpoint=self.fixture.command_endpoint,
            query_endpoint=self.fixture.query_endpoint,
            token_verifier=AcceptanceVerifier(),
            identity_resolver=AcceptanceResolver(),
        )

    async def asyncTearDown(self):
        await self.fixture.asyncTearDown()

    @asynccontextmanager
    async def client(self):
        app = create_ci_authenticated_contract_business_app(
            command_endpoint=self.fixture.command_endpoint,
            query_endpoint=self.fixture.query_endpoint,
            token_verifier=AcceptanceVerifier(),
            identity_resolver=AcceptanceResolver(),
        )
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                async with Client(streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )) as mcp_client:
                    yield mcp_client

    async def test_registry_contains_only_fixed_business_tools(self):
        async with self.client() as client:
            result = await client.list_tools()
        self.assertEqual({tool.name for tool in result.tools}, EXPECTED_TOOLS)
        self.assertNotIn("ci_test.command", {tool.name for tool in result.tools})
        self.assertNotIn("clm.command", {tool.name for tool in result.tools})

    async def test_unknown_and_identity_fields_are_rejected_before_core(self):
        self.fixture.command_endpoint.handle = Mock(
            wraps=self.fixture.command_endpoint.handle
        )
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        async with self.client() as client:
            unknown = await client.call_tool(
                "clm.work.verify",
                {
                    "project_id": project_id,
                    "payload": {
                        "agreement_id": str(uuid.UUID(bytes=self.fixture.project_id)),
                        "contribution_input_id": str(uuid.UUID(bytes=self.fixture.alice_id)),
                        "comment": "verified",
                        "actor_user_id": self.fixture.bob_id.hex(),
                    },
                },
            )
        self.assertTrue(unknown.is_error)
        self.fixture.command_endpoint.handle.assert_not_called()

    async def test_project_and_version_repayment_policy_tools_have_separate_payloads(self):
        self.fixture.command_endpoint.handle = Mock(
            wraps=self.fixture.command_endpoint.handle
        )
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        agreement_id = str(uuid.UUID(bytes=self.fixture.project_id))
        version_id = str(uuid.UUID(bytes=self.fixture.alice_id))
        async with self.client() as client:
            await client.call_tool(
                "clm.project.configure_repayment_policy",
                {
                    "project_id": project_id,
                    "payload": {"currency": "TST", "allocation_rate": "0.50"},
                },
            )
        self.fixture.command_endpoint.handle.assert_called_once()
        request = self.fixture.command_endpoint.handle.call_args.args[0]
        self.assertEqual(request.command_name, "project.repayment_policy.configure")
        self.assertEqual(set(request.payload), {"currency", "allocation_rate"})

        self.fixture.command_endpoint.handle.reset_mock()
        async with self.client() as client:
            invalid_project_payload = await client.call_tool(
                "clm.project.configure_repayment_policy",
                {
                    "project_id": project_id,
                    "payload": {
                        "currency": "TST", "allocation_rate": "0.50",
                        "agreement_id": agreement_id,
                    },
                },
            )
        self.assertTrue(invalid_project_payload.is_error)
        self.fixture.command_endpoint.handle.assert_not_called()

        async with self.client() as client:
            invalid_version_payload = await client.call_tool(
                "clm.contract.configure_repayment_policy",
                {
                    "project_id": project_id,
                    "payload": {
                        "agreement_id": agreement_id,
                        "agreement_version_id": version_id,
                        "currency": "TST", "principal": "1000.00",
                        "allocation_rate": "0.50",
                    },
                },
            )
        self.assertTrue(invalid_version_payload.is_error)
        self.fixture.command_endpoint.handle.assert_not_called()

    async def test_client_cannot_choose_core_command_name_or_actor_role(self):
        async with self.client() as client:
            tools = await client.list_tools()
        for tool in tools.tools:
            self.assertNotIn("command_name", str(tool.input_schema))
            self.assertNotIn("actor_user_id", str(tool.input_schema))
            self.assertNotIn("permission_code", str(tool.input_schema))


if __name__ == "__main__":
    unittest.main(verbosity=2)
