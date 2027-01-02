"""Protocol tests for the operation-specific CI contract MCP tools."""
from contextlib import asynccontextmanager
import unittest
import uuid
from unittest.mock import Mock

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.mcp_server.contract_business_application import create_ci_authenticated_contract_business_app
from tools.command_layer.agreement_draft_application import AgreementMutation
from tools.command_layer.contract_lifecycle_application import ContractMutation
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
    "clm.agreement.withdraw_draft_version",
    "clm.agreement.add_contribution_rule",
    "clm.agreement.confirm_version",
    "clm.agreement.propose_version",
    "clm.agreement.publish_version",
    "clm.agreement.close",
    "clm.contract.configure_repayment_policy",
    "clm.project.configure_repayment_policy",
    "clm.work_item.create",
    "clm.work_item.complete",
    "clm.shared_result_allocation.create",
    "clm.shared_result_allocation.line.add",
    "clm.shared_result_allocation.confirm",
    "clm.shared_result_allocation.withdraw",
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

    async def test_shared_result_allocation_tools_map_to_fixed_commands(self):
        self.fixture.command_endpoint.handle = Mock(side_effect=[
            ContractMutation("shared_result_allocation.create", "SHARED_RESULT_ALLOCATION", uuid.UUID("018f0000-0000-7000-8000-000000000101").bytes, uuid.UUID("018f0000-0000-7000-8000-000000000102").bytes),
            ContractMutation("shared_result_allocation.line.add", "SHARED_RESULT_ALLOCATION_LINE", uuid.UUID("018f0000-0000-7000-8000-000000000103").bytes, uuid.UUID("018f0000-0000-7000-8000-000000000102").bytes),
            ContractMutation("shared_result_allocation.confirm", "SHARED_RESULT_ALLOCATION", uuid.UUID("018f0000-0000-7000-8000-000000000104").bytes, uuid.UUID("018f0000-0000-7000-8000-000000000102").bytes),
            ContractMutation("shared_result_allocation.withdraw", "SHARED_RESULT_ALLOCATION", uuid.UUID("018f0000-0000-7000-8000-000000000105").bytes, uuid.UUID("018f0000-0000-7000-8000-000000000102").bytes),
        ])
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        agreement_id = "018f0000-0000-7000-8000-000000000002"
        work_item_id = "018f0000-0000-7000-8000-000000000003"
        allocation_id = "018f0000-0000-7000-8000-000000000004"
        input_id = "018f0000-0000-7000-8000-000000000005"
        value_id = "018f0000-0000-7000-8000-000000000006"
        participant_id = "018f0000-0000-7000-8000-000000000007"
        rule_id = "018f0000-0000-7000-8000-000000000008"
        async with self.client() as client:
            calls = (
                ("clm.shared_result_allocation.create", {
                    "agreement_id": agreement_id, "work_item_id": work_item_id,
                    "allocation_id": allocation_id, "agreement_contribution_rule_id": rule_id,
                    "total_value": "80.00", "unit_or_currency": "TST",
                    "reason": "Executor split", "supersedes_allocation_id": None,
                }),
                ("clm.shared_result_allocation.line.add", {
                    "agreement_id": agreement_id, "allocation_id": allocation_id,
                    "allocation_line_id": "018f0000-0000-7000-8000-000000000009",
                    "project_participant_id": participant_id,
                    "contribution_input_id": input_id, "contribution_input_value_id": value_id,
                    "allocated_value": "80.00", "unit_or_currency": "TST",
                    "rationale": "Executor share",
                }),
                ("clm.shared_result_allocation.confirm", {
                    "agreement_id": agreement_id, "allocation_id": allocation_id,
                }),
                ("clm.shared_result_allocation.withdraw", {
                    "agreement_id": agreement_id, "allocation_id": allocation_id,
                }),
            )
            for tool_name, payload in calls:
                result = await client.call_tool(tool_name, {
                    "project_id": project_id, "payload": payload,
                })
                self.assertFalse(result.is_error, str(result.content))
        self.assertEqual(
            [call.args[0].command_name for call in self.fixture.command_endpoint.handle.call_args_list],
            [
                "shared_result_allocation.create",
                "shared_result_allocation.line.add",
                "shared_result_allocation.confirm",
                "shared_result_allocation.withdraw",
            ],
        )

    async def test_agreement_proposal_maps_to_fixed_founder_command(self):
        self.fixture.command_endpoint.handle = Mock(return_value=ContractMutation(
            "agreement.version.propose", "AGREEMENT_VERSION",
            uuid.UUID("018f0000-0000-7000-8000-000000000101").bytes,
            uuid.UUID("018f0000-0000-7000-8000-000000000102").bytes,
        ))
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        async with self.client() as client:
            result = await client.call_tool("clm.agreement.propose_version", {
                "project_id": project_id,
                "payload": {
                    "agreement_id": "018f0000-0000-7000-8000-000000000102",
                    "agreement_version_id": "018f0000-0000-7000-8000-000000000101",
                },
            })
            self.assertFalse(result.is_error)
        self.assertEqual(
            self.fixture.command_endpoint.handle.call_args.args[0].command_name,
            "agreement.version.propose",
        )


    async def test_agreement_draft_withdrawal_maps_to_fixed_command(self):
        self.fixture.command_endpoint.handle = Mock(return_value=ContractMutation(
            "agreement.version.withdraw_draft", "AGREEMENT_VERSION",
            uuid.UUID("018f0000-0000-7000-8000-000000000101").bytes,
            uuid.UUID("018f0000-0000-7000-8000-000000000102").bytes,
        ))
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        async with self.client() as client:
            result = await client.call_tool("clm.agreement.withdraw_draft_version", {
                "project_id": project_id,
                "payload": {
                    "agreement_id": "018f0000-0000-7000-8000-000000000102",
                    "agreement_version_id": "018f0000-0000-7000-8000-000000000101",
                    "reason": "Rejected amendment; prepare a corrected successor.",
                },
            })
            self.assertFalse(result.is_error)
        self.assertEqual(
            self.fixture.command_endpoint.handle.call_args.args[0].command_name,
            "agreement.version.withdraw_draft",
        )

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

    async def test_mutation_ids_chain_as_canonical_uuid_and_project_scope_has_no_agreement(self):
        project_id = str(uuid.UUID(bytes=self.fixture.project_id))
        agreement_id = "0194a000-0000-7000-8000-000000000001"
        agreement_bytes = uuid.UUID(agreement_id).bytes
        party_id = "0194a000-0000-7000-8000-000000000002"
        party_bytes = uuid.UUID(party_id).bytes
        participant_id = "0194a000-0000-7000-8000-000000000003"
        participant_bytes = uuid.UUID(participant_id).bytes
        income_id = "0194a000-0000-7000-8000-000000000004"
        income_bytes = uuid.UUID(income_id).bytes

        self.fixture.command_endpoint.handle = Mock(side_effect=[
            AgreementMutation("agreement.create", "AGREEMENT", agreement_bytes, agreement_bytes),
            ContractMutation("agreement.party.add", "AGREEMENT_PARTY", party_bytes, agreement_bytes),
            ContractMutation("project_income.record", "PROJECT_INCOME", income_bytes, bytes(16)),
            ContractMutation("project.repayment_policy.configure", "PROJECT_REPAYMENT_POLICY", income_bytes, bytes(16)),
        ])

        async with self.client() as client:
            created = await client.call_tool(
                "clm.agreement.create",
                {"project_id": project_id, "payload": {
                    "agreement_id": agreement_id, "agreement_type": "SERVICE",
                }},
            )
            self.assertFalse(created.is_error, str(created.content))
            returned_agreement_id = created.structured_content["object_id"]
            self.assertEqual(returned_agreement_id, agreement_id)
            self.assertEqual(created.structured_content["agreement_id"], agreement_id)

            added = await client.call_tool(
                "clm.agreement.add_party",
                {"project_id": project_id, "payload": {
                    "agreement_id": returned_agreement_id,
                    "agreement_party_id": party_id,
                    "project_participant_id": participant_id,
                    "party_role": "EXECUTOR",
                }},
            )
            self.assertFalse(added.is_error, str(added.content))
            self.assertEqual(added.structured_content["object_id"], party_id)
            self.assertEqual(added.structured_content["agreement_id"], agreement_id)

            income = await client.call_tool(
                "clm.project_income.record",
                {"project_id": project_id, "payload": {
                    "income_event_id": income_id,
                    "currency": "TST",
                    "income_amount": "100.00",
                    "eligible_expenses": "0.00",
                    "occurred_at": "2026-01-01T00:00:00.000000Z",
                    "source_reference": "canonical-id-regression",
                }},
            )
            self.assertFalse(income.is_error, str(income.content))
            self.assertEqual(income.structured_content["object_id"], income_id)
            self.assertIsNone(income.structured_content["agreement_id"])

            policy = await client.call_tool(
                "clm.project.configure_repayment_policy",
                {"project_id": project_id, "payload": {
                    "currency": "TST",
                    "allocation_rate": "0.50",
                }},
            )
            self.assertFalse(policy.is_error, str(policy.content))
            self.assertIsNone(policy.structured_content["agreement_id"])

        calls = self.fixture.command_endpoint.handle.call_args_list
        self.assertEqual(calls[1].args[0].payload["agreement_id"], agreement_bytes)
        self.assertEqual(calls[1].args[0].payload["agreement_party_id"], party_bytes)
        self.assertEqual(calls[1].args[0].payload["project_participant_id"], participant_bytes)
        self.assertEqual(calls[2].args[0].payload["income_event_id"], income_bytes)
        self.assertEqual(calls[3].args[0].command_name, "project.repayment_policy.configure")

    async def test_client_cannot_choose_core_command_name_or_actor_role(self):
        async with self.client() as client:
            tools = await client.list_tools()
        for tool in tools.tools:
            self.assertNotIn("command_name", str(tool.input_schema))
            self.assertNotIn("actor_user_id", str(tool.input_schema))
            self.assertNotIn("permission_code", str(tool.input_schema))


if __name__ == "__main__":
    unittest.main(verbosity=2)
