"""CI-only real MCP SDK bridge tests for the fixed 45-operation catalogue."""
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
    OPERATION_DTO_CONTRACTS,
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
        name = request.command_name
        if name == "contribution_input.create_own":
            return SimpleNamespace(
                contribution_input_id=INPUT_ID,
                project_participant_id=PARTICIPANT_ID,
            )
        if name == "measurement.record":
            return SimpleNamespace(
                measurement_record_id=DECISION_ID, contribution_input_id=INPUT_ID,
                method_version_id=PARTICIPANT_ID, superseded_measurement_record_id=None,
            )
        if name in {"contribution_input.verify", "acceptance.decide"}:
            return SimpleNamespace(
                record_id=DECISION_ID,
                contribution_input_id=INPUT_ID,
                result_code="VERIFIED" if name.endswith("verify") else "ACCEPTED",
                superseded_record_id=None,
            )
        if name == "contribution.recognize":
            return SimpleNamespace(
                contribution_id=DECISION_ID, source_count=1,
                superseded_contribution_id=None, initial_valuation_id=None,
            )
        if name == "valuation.create":
            return SimpleNamespace(
                contribution_valuation_id=DECISION_ID,
                contribution_id=DECISION_ID, amount="1.00",
                currency_or_unit="EUR", valuation_basis="AGREED",
                superseded_valuation_id=None,
            )
        if name == "evidence.attach_own":
            return SimpleNamespace(
                contribution_input_evidence_id=DECISION_ID,
                contribution_input_id=INPUT_ID, evidence_id=PARTICIPANT_ID,
            )
        if name == "measurement.evidence.attach":
            return SimpleNamespace(
                measurement_evidence_id=DECISION_ID,
                measurement_record_id=INPUT_ID, evidence_id=PARTICIPANT_ID,
            )
        if name == "ledger.adjust":
            return SimpleNamespace(
                correction_id=DECISION_ID, source_entry_id=INPUT_ID,
                reversal_entry_id=PARTICIPANT_ID, replacement_entry_id=None,
            )
        if name in {
            "agreement.create", "agreement.party.add", "agreement.party.remove",
            "agreement.version.create_draft",
        }:
            return SimpleNamespace(
                action_code="CI_TEST", object_type="Agreement",
                object_id=DECISION_ID, agreement_id=INPUT_ID,
            )
        if name == "project.decision.create":
            return DECISION_ID
        if name.startswith("labor_compensation."):
            return {"action_code": name, "object_type": "LABOR_COMPENSATION", "object_id": DECISION_ID}
        raise AssertionError(f"unexpected command {name}")


class FakeQueryEndpoint:
    def __init__(self):
        self.calls = []

    def handle(self, request, actor):
        self.calls.append((request, actor))
        if not isinstance(request, QueryRequest):
            raise AssertionError("QueryRequest required")
        name = request.query_name
        private = {
            "storage_key": "PRIVATE_STORAGE_SENTINEL",
            "permission_code": "PRIVATE_PERMISSION_SENTINEL",
            "internal_acl_snapshot": {"permission_code": "NESTED_PRIVATE_PERMISSION_SENTINEL"},
        }
        if name == "contribution_input.review_process":
            return ReadModel({
                **private,
                "internal_actor_user_id": ALICE_ID,
                "contribution_input_id": INPUT_ID, "input_status": "SUBMITTED",
                "agreement_contribution_rule_id": DECISION_ID, "measurement_required": True,
                "acceptance_required": True, "required_method_version_id": PARTICIPANT_ID,
                "current_measurement_record_id": None, "current_verification_record_id": None,
                "current_verification_result": None, "current_acceptance_id": None,
                "current_acceptance_decision": None, "measurement_ready": False,
                "verification_ready": False, "acceptance_ready": False, "recognition_ready": False,
                "process_state": "MEASUREMENT_REQUIRED", "next_action": "measurement.record",
                "measurement_history": ({
                    "measurement_record_id": DECISION_ID, "method_version_id": PARTICIPANT_ID,
                    "measured_value": "2.5000", "unit": "UNIT", "measured_at": "2026-12-21T09:00:00.000000Z",
                    "recorded_at": "2026-12-21T09:00:00.000000Z", "status": "RECORDED",
                    "supersedes_measurement_record_id": None, **private,
                },),
                "review_history": ({
                    "record_kind": "VERIFICATION", "record_id": DECISION_ID, "result": "VERIFIED",
                    "status": "CURRENT", "recorded_at": "2026-12-21T09:00:00.000000Z",
                    "supersedes_record_id": None, **private,
                },),
            })
        if name in {"contribution_input.list_own", "contribution_input.list_project"}:
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "items": ({
                    "id": INPUT_ID, "project_participant_id": PARTICIPANT_ID,
                    "contribution_type_id": CONTRIBUTION_TYPE_ID, "input_kind": "WORK",
                    "description": "Fixture input", "occurred_at": None,
                    "submitted_at": "2026-12-21T09:00:00.000000Z", "status": "SUBMITTED",
                    **private,
                    "values": ({
                        "id": DECISION_ID, "value": "1.0000", "unit": "UNIT",
                        "value_role": "QUANTITY", "currency_code": None, **private,
                    },),
                    "evidence": ({
                        "id": PARTICIPANT_ROW_ID, "evidence_type": "DOCUMENT",
                        "filename": "fixture.pdf", "mime_type": "application/pdf",
                        "size_bytes": 64, "description": None,
                        "created_at": "2026-12-21T09:00:00.000000Z", **private,
                    },),
                },),
            })
        if name in {"evidence.list_for_input", "evidence.list_for_measurement"}:
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "items": ({
                    "id": DECISION_ID, "evidence_type": "DOCUMENT",
                    "filename": "fixture.pdf", "mime_type": "application/pdf",
                    "size_bytes": 64, "description": "Fixture evidence",
                    "created_at": "2026-12-21T09:00:00.000000Z", **private,
                },),
            })
        if name == "review.list_project":
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "verification_records": ({
                    "id": DECISION_ID, "contribution_input_id": INPUT_ID,
                    "status": "CURRENT", "reviewer_participant_id": PARTICIPANT_ID,
                    "reviewer_user_id": ALICE_ID, "occurred_at": "2026-12-21T09:00:00.000000Z",
                    "comment": "Fixture review", "supersedes_id": None,
                    "result": "VERIFIED", **private,
                },),
                "acceptances": ({
                    "id": PARTICIPANT_ROW_ID, "contribution_input_id": INPUT_ID,
                    "status": "CURRENT", "reviewer_participant_id": PARTICIPANT_ID,
                    "reviewer_user_id": ALICE_ID, "occurred_at": "2026-12-21T09:00:00.000000Z",
                    "comment": "Fixture acceptance", "supersedes_id": None,
                    "decision": "ACCEPTED", "parameters_json": "{\"private\":true}", **private,
                },),
            })
        if name == "measurement.list_project":
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "items": ({
                    "id": DECISION_ID, "contribution_input_id": INPUT_ID,
                    "method_version_id": PARTICIPANT_ID, "measured_value": "1.0000",
                    "unit": "UNIT", "measured_at": "2026-12-21T09:00:00.000000Z",
                    "recorded_at": "2026-12-21T09:00:00.000000Z", "status": "RECORDED",
                    "created_by_user_id": ALICE_ID, "supersedes_id": None, **private,
                },),
            })
        if name == "contribution.list_project":
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "items": ({
                    "id": DECISION_ID, "project_participant_id": PARTICIPANT_ID,
                    "contribution_type_id": CONTRIBUTION_TYPE_ID,
                    "recognized_at": "2026-12-21T09:00:00.000000Z",
                    "status": "ACTIVE", "created_at": "2026-12-21T09:00:00.000000Z",
                    "supersedes_id": None, **private,
                    "sources": ({
                        "contribution_input_id": INPUT_ID, "contribution_input_value_id": PARTICIPANT_ROW_ID,
                        "allocated_value": "1.0000", "unit": "UNIT", "source_role": "PRIMARY",
                        "shared_result_allocation_line_id": None, **private,
                    },),
                    "valuations": ({
                        "id": PARTICIPANT_ROW_ID, "amount": "10.00", "currency_or_unit": "EUR",
                        "valuation_basis": "Fixture basis", "valued_at": "2026-12-21T09:00:00.000000Z",
                        "agreement_version_id": None, "created_by_user_id": ALICE_ID,
                        "status": "ACTIVE", "supersedes_id": None, **private,
                    },),
                },),
            })
        if name in {"ledger.list_own", "ledger.list_project"}:
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "entries": ({
                    "id": DECISION_ID, "project_participant_id": PARTICIPANT_ID,
                    "contribution_id": INPUT_ID, "entry_type": "EARNED",
                    "balance_type_code": "LABOR", "balance_type_name": "Labor",
                    "quantity": "1.0000", "unit": "UNIT", "amount": None, "currency": None,
                    "occurred_at": "2026-12-21T09:00:00.000000Z",
                    "recorded_at": "2026-12-21T09:00:00.000000Z",
                    "source_reference": None, "reason": None,
                    "actor_user_id": ALICE_ID, **private,
                },),
            })
        if name in {"ledger.balance_own", "ledger.balance_project"}:
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "balances": ({
                    "project_participant_id": PARTICIPANT_ID, "balance_type_code": "LABOR",
                    "balance_type_name": "Labor", "value_kind": "QUANTITY",
                    "unit_or_currency": "UNIT", "total": "1.0000", **private,
                },),
            })
        if name == "labor_compensation.summary":
            return ReadModel({"items": ({
                "participant_id": PARTICIPANT_ID, "currency": "USD", "accrued": "10.00",
                "paid": "2.00", "reserved": "1.00", "reinvested": "1.00",
                "cash_limit": "8.00", "available": "5.00",
            },)})
        if name == "project.decision.list":
            return ReadModel({
                "internal_actor_user_id": ALICE_ID, **private,
                "items": ({
                    "id": DECISION_ID,
                    "title": "Fixture decision",
                    "decision_text": "A bounded test decision",
                    "rationale": None,
                    "recorded_by_user_id": ALICE_ID,
                    "storage_key": "NESTED_PRIVATE_STORAGE_SENTINEL",
                    "internal_acl_snapshot": {"permission_code": "NESTED_PRIVATE_PERMISSION_SENTINEL"},
                    "recorded_at": "2026-12-21T09:00:00.000000Z",
                    "status": "RECORDED",
                    "supersedes_decision_id": None,
                    "participants": ({
                        "participant_row_id": PARTICIPANT_ROW_ID,
                        "project_participant_id": PARTICIPANT_ID,
                        "participation_role": "AUTHOR",
                        "acknowledgement_status": "PENDING",
                        "acknowledged_at": None,
                        **private,
                    },),
                },),
            })
        raise AssertionError(f"unexpected query {name}")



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

    async def test_sdk_registers_exactly_27_fixed_tools_and_omits_upload_capability(self):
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
        self.assertEqual(len(names), 44)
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

    async def test_all_44_registered_operations_dispatch_through_fixed_endpoints(self):
        ids = [str(uuid.UUID(f"018f0000-0000-7000-8000-{index:012x}"))
               for index in range(1, 10)]
        payloads = {
            "measurement.record": {
                "contribution_input_id": ids[1], "method_version_id": ids[2],
                "measured_value": "1.00", "unit": "UNIT",
                "measured_at": "2026-12-21T09:00:00.000000Z",
            },
            "contribution_input.create_own": {"contribution_type_id": ids[0], "input_kind": "WORK"},
            "contribution_input.verify": {"contribution_input_id": ids[1], "result": "VERIFIED"},
            "acceptance.decide": {"contribution_input_id": ids[1], "decision": "ACCEPTED"},
            "contribution.recognize": {"sources": [{"contribution_input_id": ids[1], "source_role": "LABOUR"}]},
            "valuation.create": {"contribution_id": ids[2], "amount": "1.00", "currency_or_unit": "EUR", "valuation_basis": "AGREED"},
            "evidence.attach_own": {"contribution_input_id": ids[1], "evidence_id": ids[3]},
            "measurement.evidence.attach": {"measurement_record_id": ids[4], "evidence_id": ids[3]},
            "ledger.adjust": {"source_entry_id": ids[5], "reason": "CI adapter contract"},
            "agreement.create": {"agreement_id": ids[6], "agreement_type": "COLLABORATION"},
            "agreement.party.add": {"agreement_id": ids[6], "agreement_party_id": ids[7], "project_participant_id": ids[8], "party_role": "EXECUTOR"},
            "agreement.party.remove": {"agreement_id": ids[6], "agreement_party_id": ids[7]},
            "agreement.version.create_draft": {
                "agreement_id": ids[6], "agreement_version_id": ids[7],
                "valid_from": "2026-12-21", "valid_to": None,
                "raw_agreed_text": "Agreement text", "parameterized_agreed_text": "Structured terms",
                "change_reason": None,
            },

            "labor_compensation.terms.configure": {
                "compensation_scope_id": ids[0], "agreement_version_id": ids[1],
                "scope_type": "PARTICIPANT", "scope_key": "participant:test",
                "project_participant_id": ids[2], "currency": "USD",
                "hourly_rate": "10.00", "risk_coefficient": "1", "cash_base_percent": "100",
            },
            "labor_compensation.work_group.create": {"work_group_id": ids[0], "group_key": "engineering", "display_name": "Engineering"},
            "labor_compensation.work_group.member.join": {"membership_event_id": ids[0], "work_group_id": ids[1], "project_participant_id": ids[2], "occurred_at": "2026-12-21T09:00:00.000000Z"},
            "labor_compensation.work_group.member.leave": {"membership_event_id": ids[0], "work_group_id": ids[1], "project_participant_id": ids[2], "occurred_at": "2026-12-21T09:00:00.000000Z"},
            "labor_compensation.participation_type.create": {"participation_type_id": ids[0], "type_key": "founder", "display_name": "Founder"},
            "labor_compensation.participation_type.member.join": {"membership_event_id": ids[0], "participation_type_id": ids[1], "project_participant_id": ids[2], "occurred_at": "2026-12-21T09:00:00.000000Z"},
            "labor_compensation.participation_type.member.leave": {"membership_event_id": ids[0], "participation_type_id": ids[1], "project_participant_id": ids[2], "occurred_at": "2026-12-21T09:00:00.000000Z"},
            "labor_compensation.cash.record": {"cash_contribution_id": ids[0], "project_participant_id": ids[2], "currency": "USD", "amount": "10.00", "received_at": "2026-12-21T09:00:00.000000Z", "source_reference": "cash-source"},
            "labor_compensation.cash.allocate": {"cash_base_allocation_id": ids[0], "cash_contribution_id": ids[1], "compensation_scope_id": ids[2], "amount": "10.00", "allocated_at": "2026-12-21T09:00:00.000000Z"},
            "labor_compensation.cash.refund": {"cash_base_refund_id": ids[0], "cash_contribution_id": ids[1], "currency": "USD", "amount": "1.00", "refunded_at": "2026-12-21T09:00:00.000000Z", "source_reference": "refund-source", "allocations": [{"cash_base_allocation_id": ids[2], "amount": "1.00"}]},
            "labor_compensation.labor.accrue": {"labor_accrual_id": ids[0], "contribution_id": ids[1], "compensation_scope_id": ids[2]},
            "labor_compensation.payout.request": {"payout_request_id": ids[0], "labor_accrual_id": ids[1], "amount": "1.00"},
            "labor_compensation.payout.execute": {"payout_execution_id": ids[0], "payout_request_id": ids[1], "amount": "1.00", "currency": "USD", "executed_at": "2026-12-21T09:00:00.000000Z", "evidence_reference": "transfer"},
            "labor_compensation.payout.cancel": {"payout_cancellation_id": ids[0], "payout_request_id": ids[1], "amount": "1.00", "cancelled_at": "2026-12-21T09:00:00.000000Z", "reason": "cancel"},
            "labor_compensation.reinvestment.record": {"reinvestment_id": ids[0], "labor_accrual_id": ids[1], "amount": "1.00", "decision_reference": "decision"},
            "project.decision.create": {
                "decision_id": ids[8], "title": "Decision", "decision_text": "Record a decision",
                "rationale": None, "participants": [ids[8]],
            },
        }
        calls = []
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
                    for operation, (input_model, _output_model) in OPERATION_DTO_CONTRACTS.items():
                        if input_model is None:
                            continue
                        if OPERATION_ENDPOINTS[operation] == "CommandEndpoint":
                            dto = input_model.model_validate(payloads[operation]).model_dump(mode="json")
                            arguments = {"project_id": PROJECT_ID, "payload": dto}
                        else:
                            query_payload = (
                                {"contribution_input_id": ids[1]}
                                if operation in {"contribution_input.review_process", "evidence.list_for_input"}
                                else {"measurement_record_id": ids[2]}
                                if operation == "evidence.list_for_measurement"
                                else {"participant_id": ids[2], "currency": "USD"}
                                if operation == "labor_compensation.summary" else {}
                            )
                            dto = input_model.model_validate(query_payload).model_dump(mode="json")
                            arguments = {"project_id": PROJECT_ID, "filters": dto}
                        result = await client.call_tool("clm." + operation, arguments)
                        self.assertFalse(result.is_error, operation)
                        self.assertTrue(result.structured_content["ok"], operation)
                        calls.append(operation)

        expected = {
            name for name, (_input, _output) in OPERATION_DTO_CONTRACTS.items()
            if name != "evidence.upload.register"
        }
        self.assertEqual(set(calls), expected)
        for operation in expected:
            surface = OPERATION_SURFACES[operation]
            if OPERATION_ENDPOINTS[operation] == "CommandEndpoint":
                recorded = [call for call, actor in self.command_endpoints[surface].calls
                            if call.command_name == operation and actor == ActorContext(ALICE_ID)]
            else:
                recorded = [call for call, actor in self.query_endpoints[surface].calls
                            if call.query_name == operation and actor == ActorContext(ALICE_ID)]
            self.assertEqual(len(recorded), 1, operation)

    async def test_every_query_route_projects_only_approved_public_fields(self):
        query_names = [
            name for name, endpoint in OPERATION_ENDPOINTS.items()
            if endpoint == "QueryEndpoint"
        ]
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
                    for operation in query_names:
                        filters = (
                            {"contribution_input_id": str(uuid.UUID(bytes=INPUT_ID))}
                            if operation in {"contribution_input.review_process", "evidence.list_for_input"}
                            else {"measurement_record_id": str(uuid.UUID(bytes=DECISION_ID))}
                            if operation == "evidence.list_for_measurement" else {}
                        )
                        result = await client.call_tool(
                            "clm." + operation,
                            {"project_id": PROJECT_ID, "filters": filters},
                        )
                        self.assertFalse(result.is_error, operation)
                        data = result.structured_content
                        if operation in {"contribution_input.list_own", "contribution_input.list_project"}:
                            self.assertTrue(data["items"], operation)
                            self.assertTrue(data["items"][0]["values"], operation)
                            self.assertTrue(data["items"][0]["evidence"], operation)
                        elif operation == "contribution_input.review_process":
                            self.assertTrue(data["measurement_history"], operation)
                            self.assertTrue(data["review_history"], operation)
                        elif operation in {"evidence.list_for_input", "evidence.list_for_measurement"}:
                            self.assertTrue(data["items"], operation)
                            self.assertEqual(set(data["items"][0]), {
                                "id", "evidence_type", "filename", "mime_type",
                                "size_bytes", "description", "created_at",
                            })
                        elif operation == "review.list_project":
                            self.assertTrue(data["verification_records"], operation)
                            self.assertTrue(data["acceptances"], operation)
                        elif operation in {"measurement.list_project", "contribution.list_project"}:
                            self.assertTrue(data["items"], operation)
                            if operation == "contribution.list_project":
                                self.assertTrue(data["items"][0]["sources"], operation)
                                self.assertTrue(data["items"][0]["valuations"], operation)
                        elif operation in {"ledger.list_own", "ledger.list_project"}:
                            self.assertTrue(data["entries"], operation)
                        elif operation in {"ledger.balance_own", "ledger.balance_project"}:
                            self.assertTrue(data["balances"], operation)
                        elif operation == "labor_compensation.summary":
                            self.assertTrue(data["items"], operation)
                            self.assertEqual(set(data["items"][0]), {
                                "participant_id", "currency", "accrued", "paid", "reserved",
                                "reinvested", "cash_limit", "available",
                            })
                        elif operation == "project.decision.list":
                            self.assertTrue(data["items"], operation)
                            self.assertTrue(data["items"][0]["participants"], operation)
                        rendered = str(data)
                        for sentinel in (
                            "internal_actor_user_id", "actor_user_id",
                            "reviewer_user_id", "created_by_user_id",
                            "recorded_by_user_id", "storage_key",
                            "permission_code", "parameters_json",
                            "internal_acl_snapshot", "PRIVATE_STORAGE_SENTINEL",
                            "PRIVATE_PERMISSION_SENTINEL",
                            "NESTED_PRIVATE_STORAGE_SENTINEL",
                            "NESTED_PRIVATE_PERMISSION_SENTINEL",
                        ):
                            self.assertNotIn(sentinel, rendered, operation)
        self.assertEqual(len(query_names), 14)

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
