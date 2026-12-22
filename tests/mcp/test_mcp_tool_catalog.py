"""Guard for the deny-by-default MCP tool catalog."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "docs" / "mcp_tool_catalog.v1.json"
INVENTORY = ROOT / "docs" / "mcp_operation_inventory.json"


class MCPToolCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        cls.inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))

    def test_catalog_covers_exactly_the_24_registered_ci_operations(self):
        expected = {}
        for surface in self.inventory["application_surfaces"]:
            for operation in surface["commands"]:
                expected[operation["name"]] = (
                    "CommandEndpoint", surface["id"], operation["permission"],
                    operation["subject_scope"],
                )
            for operation in surface["queries"]:
                expected[operation["name"]] = (
                    "QueryEndpoint", surface["id"], operation["permission"],
                    operation["visibility"],
                )
        actual = {
            item["operation"]: (
                item["endpoint"],
                item["application_surface"],
                item["permission"],
                item.get("subject_scope", item.get("visibility")),
            )
            for item in self.catalog["operations"]
        }
        self.assertEqual(actual, expected)
        self.assertEqual(self.catalog["counts"]["operations"], 28)
        self.assertEqual(self.catalog["counts"]["commands"], 14)
        self.assertEqual(self.catalog["counts"]["queries"], 10)

    def test_tool_names_are_unique_and_fixed(self):
        names = [item["tool_name"] for item in self.catalog["operations"]]
        self.assertEqual(len(names), len(set(names)))
        for item in self.catalog["operations"]:
            self.assertEqual(item["tool_name"], "clm." + item["operation"])
            self.assertIn(item["endpoint"], {"CommandEndpoint", "QueryEndpoint"})

    def test_every_operation_is_denied_until_both_dtos_and_runtime_are_approved(self):
        self.assertEqual(self.catalog["policy"]["default_exposure"], "deny")
        self.assertEqual(self.catalog["policy"]["production_mcp_allowlist"], [])
        self.assertFalse(self.catalog["policy"]["generic_command_or_query_tools_allowed"])
        self.assertFalse(self.catalog["policy"]["client_selectable_operation_name_allowed"])
        self.assertFalse(self.catalog["policy"]["actor_or_role_fields_allowed"])
        self.assertEqual(self.catalog["counts"]["approved"], 0)
        self.assertEqual(self.catalog["counts"]["blocked"], 28)
        for item in self.catalog["operations"]:
            self.assertEqual(item["exposure"], "blocked", item["operation"])
            self.assertIn(
                item["input_schema_status"],
                {"ci_candidate_defined_not_approved", "blocked_server_created_upload_receipt"},
                item["operation"],
            )
            self.assertEqual(
                item["output_schema_status"], "ci_candidate_defined_not_approved",
                item["operation"],
            )
            self.assertEqual(
                item["dto_contract_ref"], "tools/mcp_server/operation_dto_contracts.py",
            )
            self.assertGreaterEqual(len(item["blockers"]), 2)
        self.assertIn("CI-only candidate DTOs", self.catalog["policy"]["dto_contracts"])
        upload = next(x for x in self.catalog["operations"]
                      if x["operation"] == "evidence.upload.register")
        self.assertIn("server-created capability", " ".join(upload["blockers"]))

    def test_actor_acl_and_output_boundaries_are_explicit(self):
        policy = self.catalog["policy"]
        self.assertEqual(
            policy["acl_enforcement"],
            "inside CommandEndpoint or QueryEndpoint only",
        )
        self.assertIn("ActorContext", policy["actor_source"])
        self.assertIn("strict allowlisted DTO", policy["output_policy"])
        self.assertIn("before read-only repository access", policy["query_policy"])
        self.assertIn("transaction pipeline", policy["command_policy"])


if __name__ == "__main__":
    unittest.main()
