"""Machine-readable inventory guard for the SQLite CI application surfaces."""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "docs" / "mcp_operation_inventory.json"


class MCPOperationInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))

    def test_production_mcp_allowlist_remains_empty(self):
        production = self.inventory["production_mcp"]
        self.assertFalse(production["implemented"])
        self.assertEqual(production["allowlist"], [])

    def test_ci_operation_inventory_counts_and_names_are_consistent(self):
        surfaces = self.inventory["application_surfaces"]
        commands = [
            operation["name"]
            for surface in surfaces
            for operation in surface["commands"]
        ]
        queries = [
            operation["name"]
            for surface in surfaces
            for operation in surface["queries"]
        ]
        self.assertEqual(len(commands), 30)
        self.assertEqual(len(queries), 14)
        self.assertEqual(len(commands), len(set(commands)))
        self.assertEqual(len(queries), len(set(queries)))
        self.assertEqual(
            self.inventory["counts"],
            {
                "ci_command_operations": len(commands),
                "ci_query_operations": len(queries),
                "production_mcp_tools": 0,
            },
        )

    def test_inventory_does_not_claim_cross_project_matrix_is_complete(self):
        isolation = self.inventory["isolation_contract"]
        self.assertEqual(
            isolation["cross_project_operation_matrix"],
            "covered_by_docs/PROJECT_ISOLATION_TEST_MATRIX.md",
        )
        self.assertEqual(
            isolation["per_operation_negative_tests"],
            "core_project_anchor_denial_complete_for_all_43_catalogued_client_tools; nested_object_cross_project_matrix_complete_for_all_44_ci_operations",
        )
        self.assertEqual(
            isolation["project_anchor_negative_tests"]["status"],
            "implemented_sqlite_ci",
        )
        self.assertEqual(
            isolation["project_anchor_negative_tests"]["total_client_callable_mcp_tools"],
            43,
        )
        self.assertTrue(
            isolation["project_anchor_negative_tests"]["nested_object_cross_project_matrix_complete"]
        )
        nested = isolation["nested_object_cross_project_matrix"]
        self.assertEqual(nested["status"], "complete_sqlite_ci")
        self.assertEqual(nested["operation_count"], 44)
        operations = {
            operation["name"]
            for surface in self.inventory["application_surfaces"]
            for operation in surface["commands"] + surface["queries"]
        }
        self.assertEqual(set(nested["operations"]), operations)
        for name, item in nested["operations"].items():
            self.assertIn(item["status"], {"tested", "not_applicable"}, name)
            self.assertTrue(item["basis"], name)
            self.assertTrue(item["tests"], name)
            for relative_path in item["tests"]:
                self.assertTrue((ROOT / relative_path).is_file(), (name, relative_path))
            if item["status"] == "not_applicable":
                self.assertEqual(item["reference_positions"], [], name)
            else:
                self.assertTrue(item["reference_positions"], name)


    def test_every_registered_operation_is_represented_in_project_isolation_matrix(self):
        matrix = (ROOT / "docs" / "PROJECT_ISOLATION_TEST_MATRIX.md").read_text(encoding="utf-8")
        operations = {
            operation["name"]
            for surface in self.inventory["application_surfaces"]
            for operation in surface["commands"] + surface["queries"]
        }
        missing = sorted(name for name in operations if f"`{name}`" not in matrix)
        self.assertEqual(missing, [])

    def test_every_registered_operation_has_existing_executable_contract_tests(self):
        operations = {
            operation["name"]
            for surface in self.inventory["application_surfaces"]
            for operation in surface["commands"] + surface["queries"]
        }
        coverage = self.inventory["contract_coverage"]
        self.assertEqual(coverage["scope"], "registered_sqlite_ci_operations_only")
        self.assertEqual(set(coverage["operations"]), operations)
        for name, item in coverage["operations"].items():
            self.assertEqual(item["status"], "tested", name)
            self.assertTrue(item["tests"], name)
            for relative_path in item["tests"]:
                self.assertTrue((ROOT / relative_path).is_file(), (name, relative_path))

    def test_ci_adapter_coverage_is_fixed_and_not_real_core_or_production_exposure(self):
        adapter = self.inventory["mcp_adapter_coverage"]
        operations = set(self.inventory["contract_coverage"]["operations"])
        self.assertEqual(adapter["status"], "ci_only_adapter_level_dispatch")
        self.assertEqual(adapter["registered_tool_count"], 43)
        self.assertEqual(set(adapter["operations"]), operations - {"evidence.upload.register"})
        self.assertEqual(
            adapter["excluded_operations"]["evidence.upload.register"],
            "Requires server-created UploadReceipt capability; no client input schema or MCP tool is registered.",
        )
        self.assertIn("tests/mcp/test_mcp_catalog_business_server.py", adapter["tests"])
        self.assertTrue(adapter["real_sqlite_mcp_core_e2e_for_all_43"])
        self.assertFalse(adapter["production_mcp_exposure"])
        self.assertFalse(self.inventory["production_mcp"]["implemented"])
        self.assertEqual(self.inventory["production_mcp"]["allowlist"], [])

    def test_ci_surfaces_are_explicitly_separate(self):
        surfaces = {surface["id"]: surface for surface in self.inventory["application_surfaces"]}
        self.assertIn("clm_contribution_lifecycle_ci", surfaces)
        self.assertIn("agreement_draft_ci", surfaces)
        self.assertIn("project_decision_ci", surfaces)
        self.assertIn("labor_compensation_ci", surfaces)
        self.assertEqual(
            surfaces["labor_compensation_ci"]["builder"],
            "tools/command_layer/labor_compensation_application.py:build_labor_compensation_application",
        )
        self.assertEqual(
            surfaces["project_decision_ci"]["builder"],
            "tools/command_layer/project_decision_application.py:build_project_decision_ci_application",
        )
        self.assertEqual(
            surfaces["agreement_draft_ci"]["builder"],
            "tools/command_layer/agreement_draft_application.py:build_agreement_draft_ci_application",
        )


if __name__ == "__main__":
    unittest.main()
