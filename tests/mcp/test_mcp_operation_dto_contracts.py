"""Contract tests for the blocked MCP business-operation DTOs."""
import json
import unittest
from pathlib import Path

from pydantic import ValidationError

from tools.mcp_server.operation_dto_contracts import (
    OPERATION_DTO_CONTRACTS,
    OPERATION_ENDPOINTS,
    AcceptanceInput,
    AgreementDraftVersionInput,
    ContributionInputCreateOwnInput,
    ContributionRecognizeInput,
    EmptyFilters,
    InputValueDTO,
    LedgerAdjustInput,
    LaborTermsConfigureInput,
    LaborWorkGroupMembershipInput,
    LaborCashRefundInput,
    ProjectDecisionCreateInput,
    operation_input_schema,
    operation_output_schema,
)

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "docs" / "mcp_tool_catalog.v1.json"
FORBIDDEN_INPUT_FIELDS = {
    "actor_user_id", "actor_id", "role", "permission_code",
    "command_name", "delegation_id", "grant_id",
}
QUERY_OPERATIONS = {
    "contribution_input.review_process", "evidence.list_for_input", "evidence.list_for_measurement",
    "contribution_input.list_own", "contribution_input.list_project",
    "review.list_project", "measurement.list_project",
    "contribution.list_project", "ledger.list_own", "ledger.list_project",
    "ledger.balance_own", "ledger.balance_project", "project.decision.list", "labor_compensation.summary",
}


def walk_schema(schema):
    if isinstance(schema, dict):
        yield schema
        for value in schema.values():
            yield from walk_schema(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from walk_schema(value)


class MCPOperationDTOContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(CATALOG.read_text(encoding="utf-8"))

    def test_registry_covers_exact_catalog_and_endpoint_split(self):
        catalog_names = {item["operation"] for item in self.catalog["operations"]}
        self.assertEqual(len(catalog_names), 45)
        self.assertEqual(set(OPERATION_DTO_CONTRACTS), catalog_names)
        self.assertEqual(len(OPERATION_DTO_CONTRACTS), 45)
        self.assertEqual(
            {name for name, endpoint in OPERATION_ENDPOINTS.items() if endpoint == "QueryEndpoint"},
            QUERY_OPERATIONS,
        )
        self.assertEqual(
            {name for name, endpoint in OPERATION_ENDPOINTS.items() if endpoint == "CommandEndpoint"},
            catalog_names - QUERY_OPERATIONS,
        )

    def test_every_externally_describable_input_is_project_scoped_and_strict(self):
        for operation, (input_model, _output_model) in OPERATION_DTO_CONTRACTS.items():
            with self.subTest(operation=operation):
                schema = operation_input_schema(operation)
                if operation == "evidence.upload.register":
                    self.assertIsNone(input_model)
                    self.assertIsNone(schema)
                    continue
                self.assertEqual(schema["type"], "object")
                self.assertIs(schema["additionalProperties"], False)
                self.assertEqual(schema["required"][0], "project_id")
                self.assertEqual(schema["properties"]["project_id"]["pattern"],
                                 r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-7[0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")
                property_name = "filters" if operation in QUERY_OPERATIONS else "payload"
                self.assertIn(property_name, schema["required"])
                self.assertIs(schema["properties"][property_name]["additionalProperties"], False)
                self.assertTrue(FORBIDDEN_INPUT_FIELDS.isdisjoint(input_model.model_fields))

    def test_all_output_dtos_are_closed_and_arrays_are_bounded(self):
        for operation, (_input_model, output_model) in OPERATION_DTO_CONTRACTS.items():
            with self.subTest(operation=operation):
                schema = operation_output_schema(operation)
                self.assertEqual(schema["type"], "object")
                self.assertIs(schema["additionalProperties"], False)
                for node in walk_schema(schema):
                    if node.get("type") == "array":
                        self.assertIn("maxItems", node)
                        self.assertLessEqual(node["maxItems"], 1000)
                    if node.get("type") == "string" and "pattern" not in node:
                        if "enum" in node:
                            self.assertLessEqual(len(node["enum"]), 100)
                            self.assertTrue(all(len(value) <= 128 for value in node["enum"]))
                        else:
                            self.assertIn("maxLength", node)

    def test_upload_receipt_is_not_a_client_constructible_tool_input(self):
        item = next(x for x in self.catalog["operations"]
                    if x["operation"] == "evidence.upload.register")
        self.assertEqual(item["exposure"], "blocked")
        self.assertIsNone(operation_input_schema("evidence.upload.register"))
        self.assertIn("server-created capability", " ".join(item["blockers"]))

    def test_catalog_remains_deny_by_default(self):
        self.assertEqual(self.catalog["counts"]["approved"], 0)
        self.assertEqual(self.catalog["counts"]["blocked"], 45)
        self.assertEqual(self.catalog["policy"]["production_mcp_allowlist"], [])
        for item in self.catalog["operations"]:
            self.assertEqual(item["exposure"], "blocked")

    def test_create_own_rejects_actor_override_and_invalid_input_value_dimensions(self):
        valid = {
            "contribution_type_id": "018f0000-0000-7000-8000-000000000001",
            "input_kind": "WORK",
        }
        with self.assertRaises(ValidationError):
            ContributionInputCreateOwnInput.model_validate({**valid, "actor_user_id": "spoof"})
        with self.assertRaises(ValidationError):
            InputValueDTO.model_validate({
                "value": "1.00", "value_role": "HOURS",
                "unit": "HOUR", "currency_code": "EUR",
            })
        with self.assertRaises(ValidationError):
            InputValueDTO.model_validate({"value": "1.00", "value_role": "HOURS"})

    def test_nullable_but_required_command_fields_stay_required(self):
        agreement_schema = AgreementDraftVersionInput.model_json_schema()
        self.assertTrue({"valid_to", "change_reason"}.issubset(set(agreement_schema["required"])))
        decision_schema = ProjectDecisionCreateInput.model_json_schema()
        self.assertIn("rationale", decision_schema["required"])
        with self.assertRaises(ValidationError):
            AgreementDraftVersionInput.model_validate({
                "agreement_id": "018f0000-0000-7000-8000-000000000001",
                "agreement_version_id": "018f0000-0000-7000-8000-000000000002",
                "valid_from": "2026-12-21",
                "raw_agreed_text": "raw",
                "parameterized_agreed_text": "structured",
            })
        with self.assertRaises(ValidationError):
            ProjectDecisionCreateInput.model_validate({
                "decision_id": "018f0000-0000-7000-8000-000000000001",
                "title": "Decision",
                "decision_text": "Text",
                "participants": ["018f0000-0000-7000-8000-000000000002"],
            })

    def test_current_query_filters_reject_all_client_selected_filters(self):
        with self.assertRaises(ValidationError):
            EmptyFilters.model_validate({"actor_user_id": "spoof"})
        with self.assertRaises(ValidationError):
            EmptyFilters.model_validate({"status": "ACTIVE"})


    def test_labor_compensation_dtos_validate_money_scope_and_real_utc(self):
        base = {
            "compensation_scope_id": "018f0000-0000-7000-8000-000000000001",
            "agreement_version_id": "018f0000-0000-7000-8000-000000000002",
            "scope_type": "PARTICIPANT",
            "scope_key": "participant:0004",
            "project_participant_id": "018f0000-0000-7000-8000-000000000003",
            "currency": "USD",
            "hourly_rate": "20.00",
            "risk_coefficient": "1.25",
            "cash_base_percent": "0",
        }
        self.assertEqual(LaborTermsConfigureInput.model_validate(base).cash_base_percent, "0")
        with self.assertRaises(ValidationError):
            LaborTermsConfigureInput.model_validate({**base, "hourly_rate": "0.00"})
        with self.assertRaises(ValidationError):
            LaborTermsConfigureInput.model_validate({**base, "cash_base_percent": "100.01"})
        with self.assertRaises(ValidationError):
            LaborTermsConfigureInput.model_validate({
                **base, "scope_type": "WORK_GROUP", "project_participant_id": base["project_participant_id"],
            })
        with self.assertRaises(ValidationError):
            LaborWorkGroupMembershipInput.model_validate({
                "membership_event_id": base["compensation_scope_id"],
                "work_group_id": base["agreement_version_id"],
                "project_participant_id": base["project_participant_id"],
                "occurred_at": "2026-02-30T09:00:00.000000Z",
            })
        with self.assertRaises(ValidationError):
            LaborCashRefundInput.model_validate({
                "cash_base_refund_id": base["compensation_scope_id"],
                "cash_contribution_id": base["agreement_version_id"],
                "currency": "USD", "amount": "10.00",
                "refunded_at": "2026-12-20T09:00:00.000000Z",
                "source_reference": "refund",
                "allocations": [{"cash_base_allocation_id": base["project_participant_id"], "amount": "0.00"}],
            })

    def test_labor_summary_filters_are_explicit_and_closed(self):
        from tools.mcp_server.operation_dto_contracts import LaborCompensationSummaryFilters
        value = LaborCompensationSummaryFilters.model_validate({
            "participant_id": "018f0000-0000-7000-8000-000000000001", "currency": "USD",
        })
        self.assertEqual(value.currency, "USD")
        with self.assertRaises(ValidationError):
            LaborCompensationSummaryFilters.model_validate({"status": "ACTIVE"})

    def test_nested_json_and_positive_decimal_boundaries_are_enforced(self):
        with self.assertRaises(ValidationError):
            ContributionInputCreateOwnInput.model_validate({
                "contribution_type_id": "018f0000-0000-7000-8000-000000000001",
                "input_kind": "WORK",
                "parameters": {"nested": {"a": {"b": {"c": {"d": {"e": {"f": "too deep"}}}}}}},
            })
        with self.assertRaises(ValidationError):
            AcceptanceInput.model_validate({
                "contribution_input_id": "018f0000-0000-7000-8000-000000000001",
                "decision": "ACCEPTED",
                "parameters": {"not_finite": float("nan")},
            })
        with self.assertRaises(ValidationError):
            ContributionRecognizeInput.model_validate({
                "sources": [{
                    "contribution_input_id": "018f0000-0000-7000-8000-000000000001",
                    "contribution_input_value_id": "018f0000-0000-7000-8000-000000000002",
                    "allocated_value": "0",
                    "unit": "HOUR",
                    "source_role": "LABOUR",
                }],
            })
        with self.assertRaises(ValidationError):
            LedgerAdjustInput.model_validate({
                "source_entry_id": "018f0000-0000-7000-8000-000000000001",
                "reason": "correction",
                "replacement_value": "0",
            })


if __name__ == "__main__":
    unittest.main(verbosity=2)
